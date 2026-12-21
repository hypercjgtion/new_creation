"""可复用的科研统计函数库（NumPy / SciPy / pandas）。

用途
----
为「统计分析与结果解读」提供口径一致、可复算的描述统计、假设检验、
效应量与置信区间。所有函数只依赖 numpy / scipy / pandas，随机过程显式
设置种子，便于他人复跑出同一组数字。

版本说明
--------
- Python >= 3.10
- numpy >= 1.24, scipy >= 1.10, pandas >= 2.0
（FDR 校正自带 Benjamini-Hochberg，不依赖 statsmodels）

用法
----
    from stats_pipeline import load_data, audit, compare_groups
    df = load_data("data.csv")
    report = audit(df)
    res = compare_two_groups(df[df.species == "setosa"]["sepal_length"],
                             df[df.species == "versicolor"]["sepal_length"])
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import pandas as pd
from scipy import stats


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------

def fmt(x, sig: int = 3):
    """四舍五入到 sig 位有效数字（返回 float，供 JSON 序列化）。"""
    if x is None:
        return None
    x = float(x)
    if not np.isfinite(x):
        return None
    if x == 0:
        return 0.0
    return round(x, sig - int(np.floor(np.log10(abs(x)))) - 1)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _as_array(x) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    return a[np.isfinite(a)]


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

def load_data(path: str, **kwargs) -> pd.DataFrame:
    """按扩展名加载 CSV/TSV/Excel/JSON/SQLite。

    SQLite 时：kwargs 传 table= 指定表名；缺省读第一张表。
    """
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path, **kwargs)
    if suffix in (".tsv", ".tab"):
        return pd.read_csv(path, sep="\t", **kwargs)
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path, **kwargs)
    if suffix == ".json":
        return pd.read_json(path, **kwargs)
    if suffix in (".sqlite", ".db", ".sqlite3"):
        return _load_sqlite(path, **kwargs)
    raise ValueError(f"不支持的扩展名: {suffix}")


def _load_sqlite(path: str, table: str | None = None, **kwargs) -> pd.DataFrame:
    con = sqlite3.connect(path)
    cur = con.cursor()
    tables = [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    if not tables:
        raise ValueError("数据库中没有表")
    t = table or tables[0]
    schema = cur.execute(f"PRAGMA table_info({t})").fetchall()
    info = {r[1]: r[2] for r in schema}  # 列名 -> 声明类型
    df = pd.read_sql_query(f"SELECT * FROM {t}", con, **kwargs)
    con.close()
    df.attrs["sqlite_schema"] = info
    return df


# ---------------------------------------------------------------------------
# 数据质量审计
# ---------------------------------------------------------------------------

def audit(df: pd.DataFrame) -> dict:
    """返回每列的类型、缺失、重复与异常值信息。"""
    out = {
        "n_rows": int(len(df)),
        "n_columns": int(df.shape[1]),
        "columns": {},
    }
    for col in df.columns:
        s = df[col]
        numeric = pd.to_numeric(s, errors="coerce")
        n_missing = int(s.isna().sum() | numeric.isna().sum())
        info = {
            "dtype": str(s.dtype),
            "n_missing": n_missing,
            "missing_ratio": round(n_missing / len(s), 4) if len(s) else None,
            "n_unique": int(s.nunique(dropna=True)),
        }
        if pd.api.types.is_numeric_dtype(numeric) and numeric.notna().any():
            q1, q3 = numeric.quantile([0.25, 0.75])
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            info["outlier_iqr_n"] = int(((numeric < lo) | (numeric > hi)).sum())
            info["iqr_bounds"] = [float(lo), float(hi)]
        out["columns"][str(col)] = info
    out["n_duplicated_rows"] = int(df.duplicated().sum())
    return out


# ---------------------------------------------------------------------------
# 清洗
# ---------------------------------------------------------------------------

def _log(df: pd.DataFrame, action: dict) -> None:
    df.attrs["change_log"] = df.attrs.get("change_log", []) + [action]


def drop_duplicates(df: pd.DataFrame, subset=None, keep: str = "first") -> pd.DataFrame:
    """删除完全重复（或 subset 指定列重复）的行，保留首条。"""
    before = len(df)
    df2 = df.drop_duplicates(subset=subset, keep=keep).reset_index(drop=True)
    _log(df2, {"action": "drop_duplicates", "n_removed": before - len(df2),
               "subset": list(subset) if subset is not None else None,
               "n_after": len(df2)})
    return df2


def dropna_report(df: pd.DataFrame, subset=None) -> pd.DataFrame:
    """列表删除并记录删除数量与比例。"""
    before = len(df)
    df2 = df.dropna(subset=subset).reset_index(drop=True)
    _log(df2, {"action": "listwise_drop", "n_removed": before - len(df2),
               "ratio": round((before - len(df2)) / before, 4),
               "n_after": len(df2)})
    return df2


# ---------------------------------------------------------------------------
# 描述统计
# ---------------------------------------------------------------------------

def describe_continuous(df: pd.DataFrame, group_col: str | None = None) -> dict:
    """连续变量描述统计；返回 JSON 友好的嵌套 dict。

    无 group_col：{列名: {统计量: 值}}；
    有 group_col：{组值: {列名: {统计量: 值}}}。
    """
    numeric = df.select_dtypes(include=[np.number]).columns.tolist()

    def one(s: pd.Series) -> dict:
        return {
            "n": int(s.count()),
            "mean": float(s.mean()),
            "median": float(s.median()),
            "std": float(s.std(ddof=1)),
            "iqr": float(s.quantile(0.75) - s.quantile(0.25)),
            "min": float(s.min()),
            "max": float(s.max()),
            "q05": float(s.quantile(0.05)),
            "q25": float(s.quantile(0.25)),
            "q75": float(s.quantile(0.75)),
            "q95": float(s.quantile(0.95)),
            "skew": float(s.skew()),
            "kurt": float(s.kurt()),
        }

    if group_col and group_col in df.columns:
        return {str(g): {col: one(sub[col]) for col in numeric}
                for g, sub in df.groupby(group_col)}
    return {col: one(df[col]) for col in numeric}


# ---------------------------------------------------------------------------
# 假设检验
# ---------------------------------------------------------------------------

def check_normality(x, alpha: float = 0.05) -> dict:
    """正态性检验：n<50 用 Shapiro-Wilk，否则 D'Agostino-Pearson。"""
    a = _as_array(x)
    n = len(a)
    if n < 3:
        return {"method": None, "statistic": None, "p": None,
                "n": n, "normal": None, "note": "n<3 无法检验"}
    if n < 50:
        W, p = stats.shapiro(a)
        method, stat = "shapiro", float(W)
    else:
        stat, p = stats.normaltest(a)
        method, stat = "dagostino_pearson", float(stat)
    return {"method": method, "statistic": stat, "p": float(p),
            "n": n, "normal": bool(p >= alpha), "alpha": alpha}


def check_equal_variance(groups: Iterable[Sequence[float]],
                         center: str = "median") -> dict:
    """方差齐性：Levene（median 即 Brown-Forsythe，稳健）。"""
    arrs = [a for a in (_as_array(g) for g in groups) if len(a) >= 2]
    if len(arrs) < 2:
        return {"method": "levene", "statistic": None, "p": None,
                "equal_var": None, "note": "组数不足"}
    W, p = stats.levene(*arrs, center=center)
    return {"method": f"levene({center})", "statistic": float(W),
            "p": float(p), "equal_var": bool(p >= 0.05), "alpha": 0.05}


# ---------------------------------------------------------------------------
# 效应量（标量版供 bootstrap，字典版供报告）
# ---------------------------------------------------------------------------

def _cohen_d_scalar(a, b, paired: bool = False):
    a, b = _as_array(a), _as_array(b)
    na, nb = len(a), len(b)
    if paired:
        d = np.mean(a - b) / np.std(a - b, ddof=1) if na > 1 else np.nan
    else:
        sp = np.sqrt(((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1))
                     / (na + nb - 2))
        d = (np.mean(a) - np.mean(b)) / sp if sp > 0 else np.nan
    return d


def _hedges_g_scalar(a, b, paired: bool = False):
    a, b = _as_array(a), _as_array(b)
    na, nb = len(a), len(b)
    d = _cohen_d_scalar(a, b, paired=paired)
    return d * (1 - 3 / (4 * (na + nb) - 9))


def cohen_d(a, b, paired: bool = False) -> dict:
    a, b = _as_array(a), _as_array(b)
    d = _cohen_d_scalar(a, b, paired=paired)
    g = _hedges_g_scalar(a, b, paired=paired)
    return {"d": fmt(d), "hedges_g": fmt(g),
            "denominator": "diff_sd" if paired else "pooled_sd"}


def _rank_biserial_scalar(a, b):
    a, b = _as_array(a), _as_array(b)
    U = stats.mannwhitneyu(a, b, alternative="two-sided").statistic
    return 1 - 2 * U / (len(a) * len(b))


def rank_biserial_r(a, b) -> dict:
    r = _rank_biserial_scalar(a, b)
    return {"rank_biserial_r": fmt(r), "cliffs_delta": fmt(2 * r - 1)}


def _matched_rank_biserial_scalar(a, b):
    """配对 Wilcoxon 的 matched-pairs rank-biserial r（Kerby 口径，无 ties 时精确）。"""
    a, b = _as_array(a), _as_array(b)
    d = a - b
    d = d[d != 0]
    n = len(d)
    if n == 0:
        return np.nan
    W_pos = stats.wilcoxon(a, b).statistic  # scipy: 正差值的秩和
    total = n * (n + 1) / 2
    return (2 * W_pos - total) / total


def eta_squared(arrs: list[np.ndarray]) -> dict:
    allv = np.concatenate(arrs)
    ss_tot = ((allv - allv.mean()) ** 2).sum()
    ss_bet = sum(len(a) * (a.mean() - allv.mean()) ** 2 for a in arrs)
    eta2 = ss_bet / ss_tot if ss_tot > 0 else None
    k, n = len(arrs), len(allv)
    msw = sum(((a - a.mean()) ** 2).sum() for a in arrs) / (n - k) if n > k else 0.0
    omega2 = (ss_bet - (k - 1) * msw) / (ss_tot + msw) if (ss_tot + msw) > 0 else None
    return {"eta_squared": fmt(eta2), "omega_squared": fmt(omega2)}


def epsilon_squared(arrs: list[np.ndarray]) -> dict:
    H, _ = stats.kruskal(*arrs)
    n = sum(len(a) for a in arrs)
    eps = H / ((n ** 2 - 1) / (n + 1)) if n > 1 else None
    return {"epsilon_squared": fmt(eps)}


def cramers_v(contingency: np.ndarray) -> dict:
    chi2, p, dof, _ = stats.chi2_contingency(contingency, correction=False)
    n = contingency.sum()
    phi2 = chi2 / n
    r, c = contingency.shape
    v = np.sqrt(phi2 / min(r - 1, c - 1)) if min(r - 1, c - 1) > 0 else None
    return {"chi2": float(chi2), "p": float(p), "dof": int(dof),
            "cramers_v": fmt(v)}


# ---------------------------------------------------------------------------
# 两组 / 多组比较
# ---------------------------------------------------------------------------

def compare_two_groups(a, b, paired: bool = False) -> dict:
    """按正态性与方差齐性自动选择两组检验，并返回匹配的效应量 + CI。"""
    a, b = _as_array(a), _as_array(b)
    if len(a) < 2 or len(b) < 2:
        return {"status": "failed", "note": "某组样本量 <2"}
    na, nb = len(a), len(b)
    n_a = check_normality(a)
    n_b = check_normality(b)
    normal = bool(n_a["normal"] and n_b["normal"])
    es_ci = None

    if paired:
        if normal:
            t, p = stats.ttest_rel(a, b)
            method, stat, df = "paired_t", float(t), na - 1
            es = cohen_d(a, b, paired=True)
            es_ci = bootstrap_ci(lambda x, y: _hedges_g_scalar(x, y, paired=True), a, b)
        else:
            stat, p = stats.wilcoxon(a, b)
            method, df = "wilcoxon", None
            r = _matched_rank_biserial_scalar(a, b)
            es = {"matched_rank_biserial_r": fmt(r)}
            es_ci = bootstrap_ci(lambda x, y: _matched_rank_biserial_scalar(x, y), a, b)
    else:
        if normal:
            eq = check_equal_variance([a, b])
            if eq["equal_var"]:
                t, p = stats.ttest_ind(a, b, equal_var=True)
                method, stat, df = "student_t", float(t), na + nb - 2
            else:
                t, p = stats.ttest_ind(a, b, equal_var=False)
                method, stat, df = "welch_t", float(t), None
            es = cohen_d(a, b)
            es_ci = bootstrap_ci(_hedges_g_scalar, a, b)
        else:
            U, p = stats.mannwhitneyu(a, b, alternative="two-sided")
            method, stat, df = "mann_whitney_u", float(U), None
            es = rank_biserial_r(a, b)
            es_ci = bootstrap_ci(_rank_biserial_scalar, a, b)

    return {
        "status": "success",
        "method": method, "statistic": stat, "df": df,
        "p": float(p), "n1": na, "n2": nb,
        "mean1": float(np.mean(a)), "mean2": float(np.mean(b)),
        "mean_diff": float(np.mean(a) - np.mean(b)),
        "effect_size": es,
        "ci_effect_size": es_ci,
        "ci_mean_diff": welch_diff_ci(a, b),
        "normality": {"a": n_a, "b": n_b},
    }


def compare_k_groups(groups: dict[str, Sequence[float]]) -> dict:
    """≥3 组独立样本比较，自动选 ANOVA / Welch ANOVA / Kruskal-Wallis。"""
    labels = list(groups.keys())
    arrs = {k: _as_array(v) for k, v in groups.items()}
    arrs = {k: v for k, v in arrs.items() if len(v) >= 2}
    if len(arrs) < 3:
        return {"status": "failed", "note": "有效组数 <3"}
    normals = {k: check_normality(v)["normal"] for k, v in arrs.items()}
    all_normal = all(normals.values())
    if all_normal:
        eq = check_equal_variance(list(arrs.values()))
        if eq["equal_var"]:
            F, p = stats.f_oneway(*arrs.values())
            method = "one_way_anova"
        else:
            F, p = _welch_anova(list(arrs.values()))
            method = "welch_anova"
        es = eta_squared(list(arrs.values()))
    else:
        H, p = stats.kruskal(*arrs.values())
        method, F = "kruskal_wallis", float(H)
        es = epsilon_squared(list(arrs.values()))
    return {
        "status": "success",
        "method": method, "statistic": float(F), "p": float(p),
        "n_groups": len(arrs), "labels": labels,
        "normality": normals,
        "variance_equal": check_equal_variance(list(arrs.values()))["equal_var"],
        "effect_size": es,
        "group_means": {k: float(np.mean(v)) for k, v in arrs.items()},
        "group_n": {k: len(v) for k, v in arrs.items()},
    }


def _welch_anova(arrs: list[np.ndarray]):
    k = len(arrs)
    means = np.array([a.mean() for a in arrs])
    ns = np.array([len(a) for a in arrs])
    vars_ = np.array([a.var(ddof=1) for a in arrs])
    ws = ns / vars_
    grand = (ws @ means) / ws.sum()
    num = (ws @ (means - grand) ** 2) / (k - 1)
    lam = sum((1 - ws[i] / ws.sum()) ** 2 / (ns[i] - 1) for i in range(k))
    denom = 1 + 2 * (k - 2) / (k * k - 1) * lam
    F = num / denom
    df2 = (k * k - 1) / (3 * lam)
    p = stats.f.sf(F, k - 1, df2)
    return float(F), float(p)


# ---------------------------------------------------------------------------
# 置信区间
# ---------------------------------------------------------------------------

def mean_ci(x, alpha: float = 0.05) -> dict:
    a = _as_array(x)
    n = len(a)
    if n < 2:
        return {"mean": float(np.mean(a)) if n else None, "ci": None}
    m, s = np.mean(a), np.std(a, ddof=1)
    t = stats.t.ppf(1 - alpha / 2, n - 1)
    h = t * s / np.sqrt(n)
    return {"mean": float(m), "ci": [float(m - h), float(m + h)],
            "alpha": alpha, "n": n}


def welch_diff_ci(a, b, alpha: float = 0.05) -> dict:
    a, b = _as_array(a), _as_array(b)
    na, nb = len(a), len(b)
    diff = np.mean(a) - np.mean(b)
    se = np.sqrt(np.var(a, ddof=1) / na + np.var(b, ddof=1) / nb)
    v1, v2 = np.var(a, ddof=1) / na, np.var(b, ddof=1) / nb
    df = ((v1 + v2) ** 2 / (v1 ** 2 / (na - 1) + v2 ** 2 / (nb - 1))
          if na > 1 and nb > 1 else None)
    t = stats.t.ppf(1 - alpha / 2, df) if df else 1.96
    h = t * se
    return {"mean_diff": float(diff), "ci": [float(diff - h), float(diff + h)],
            "alpha": alpha, "df": fmt(df, 4)}


def corr_ci(r, n, alpha: float = 0.05) -> list[float]:
    z = np.arctanh(r)
    zc = stats.norm.ppf(1 - alpha / 2) / np.sqrt(n - 3)
    return [float(np.tanh(z - zc)), float(np.tanh(z + zc))]


def bootstrap_ci(fn, a, b, n_boot: int = 2000, seed: int = 0, alpha: float = 0.05):
    """对两组效应量做 bootstrap 百分位区间（fn 返回标量）。"""
    a, b = _as_array(a), _as_array(b)
    rng = np.random.default_rng(seed)
    est = []
    for _ in range(n_boot):
        aa = rng.choice(a, size=len(a), replace=True)
        bb = rng.choice(b, size=len(b), replace=True)
        est.append(fn(aa, bb))
    lo, hi = np.percentile(est, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return [float(lo), float(hi)]


# ---------------------------------------------------------------------------
# 多重比较校正
# ---------------------------------------------------------------------------

def benjamini_hochberg(pvals: Sequence[float]) -> list[float]:
    """Benjamini-Hochberg FDR 校正后的 q 值。

    q_(i) = min(1, min_{j>=i} (n / j) * p_(j))，按升序位置计算，再映射回原顺序。
    """
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    order = np.argsort(p)
    p_sorted = p[order]
    b = p_sorted * n / (np.arange(n) + 1.0)
    q_sorted = np.minimum.accumulate(b[::-1])[::-1]  # 反向累计最小值
    q_sorted = np.minimum(q_sorted, 1.0)
    q = np.empty(n)
    q[order] = q_sorted
    return q.tolist()


def holm_bonferroni(pvals: Sequence[float]) -> list[float]:
    """Holm 逐步校正后的 p 值。

    p̃_(i) = min(1, max_{j<=i} (n - j + 1) * p_(j))，j 为升序位置。
    """
    p = np.asarray(pvals, dtype=float)
    n = len(p)
    order = np.argsort(p)
    p_sorted = p[order]
    raw = p_sorted * (n - np.arange(n))  # 0 索引 i：乘数 n - i
    adj_sorted = np.minimum(np.maximum.accumulate(raw), 1.0)
    adj = np.empty(n)
    adj[order] = adj_sorted
    return adj.tolist()


# ---------------------------------------------------------------------------
# 相关与回归
# ---------------------------------------------------------------------------

def correlation(x, y, method: str = "auto") -> dict:
    """两连续变量相关：auto 按正态性选 Pearson / Spearman，并给 Fisher z 区间。

    说明：Spearman 的区间用 Fisher z 变换近似，样本较大时合理。
    """
    x, y = _as_array(x), _as_array(y)
    m = np.isfinite(x) & np.isfinite(y)
    x, y = x[m], y[m]
    n = len(x)
    if n < 3:
        return {"status": "failed", "note": "有效样本量 n<3"}
    if method == "auto":
        normal = bool(check_normality(x)["normal"] and check_normality(y)["normal"])
        method = "pearson" if normal else "spearman"
    if method == "pearson":
        r, p = stats.pearsonr(x, y)
    else:
        r, p = stats.spearmanr(x, y)
    return {"method": method, "r": float(r), "p": float(p), "n": n,
            "ci": corr_ci(r, n)}


def correlation_matrix(df: pd.DataFrame, method: str = "auto",
                       p_adjust: str = "BH") -> dict:
    """数值列两两相关矩阵，返回 r、p 与校正后 q。"""
    numeric = df.select_dtypes(include=[np.number])
    cols = numeric.columns.tolist()
    k = len(cols)
    rmat = np.eye(k)
    pmat = np.ones((k, k))
    methods = {}
    pairs, pvals = [], []
    for i in range(k):
        for j in range(i + 1, k):
            res = correlation(numeric[cols[i]], numeric[cols[j]], method=method)
            if res.get("status") == "failed":
                continue
            rmat[i, j] = rmat[j, i] = res["r"]
            pmat[i, j] = pmat[j, i] = res["p"]
            methods[f"{cols[i]}~{cols[j]}"] = res["method"]
            pairs.append((i, j))
            pvals.append(res["p"])
    if p_adjust == "BH":
        adj = benjamini_hochberg(pvals)
    elif p_adjust == "holm":
        adj = holm_bonferroni(pvals)
    else:
        adj = pvals
    qmat = np.ones((k, k))
    for (i, j), qv in zip(pairs, adj):
        qmat[i, j] = qmat[j, i] = qv
    return {"columns": cols, "r": rmat.tolist(), "p": pmat.tolist(),
            "q": qmat.tolist(), "adjust": p_adjust, "pair_methods": methods}


def linear_regression(X, y, feature_names=None) -> dict:
    """最小二乘多元线性回归（含截距），返回系数、SE、t、p、95% CI、
    R²/调整 R²、F 检验与标准化 β。依赖 numpy/scipy，不依赖 sklearn。

    X：二维数组或 DataFrame；y：一维数组或 Series。
    """
    if hasattr(X, "columns"):
        feature_names = X.columns.tolist()
        X = X.to_numpy(dtype=float)
    else:
        X = np.asarray(X, dtype=float)
        feature_names = feature_names or [f"x{i + 1}" for i in range(X.shape[1])]
    y = np.asarray(y, dtype=float)
    m = np.isfinite(X).all(axis=1) & np.isfinite(y)
    X, y = X[m], y[m]
    n, k = X.shape
    if n <= k + 1:
        return {"status": "failed", "note": f"样本量 n={n} 不大于参数个数 {k + 1}"}

    Xd = np.column_stack([np.ones(n), X])
    beta, _, _, _ = np.linalg.lstsq(Xd, y, rcond=None)
    yhat = Xd @ beta
    resid = y - yhat
    df_resid = n - k - 1
    ss_res = float((resid ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    ss_reg = float(((yhat - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None
    adj_r2 = 1 - (1 - r2) * (n - 1) / df_resid if r2 is not None else None
    s2 = ss_res / df_resid
    XtX_inv = np.linalg.pinv(Xd.T @ Xd)  # pinv 以容忍轻微共线性
    se = np.sqrt(np.diag(s2 * XtX_inv))
    t = beta / se
    p = 2 * stats.t.sf(np.abs(t), df_resid)
    tcrit = stats.t.ppf(0.975, df_resid)
    ci = np.column_stack([beta - tcrit * se, beta + tcrit * se])
    F = (ss_reg / k) / (ss_res / df_resid) if ss_res > 0 else np.inf
    f_p = float(stats.f.sf(F, k, df_resid))

    Xs = (X - X.mean(axis=0)) / X.std(axis=0, ddof=1)
    ys = (y - y.mean()) / y.std(ddof=1)
    beta_std = np.linalg.lstsq(Xs, ys, rcond=None)[0]

    coefs = {
        str(feature_names[i]): {
            "b": float(beta[i + 1]), "se": float(se[i + 1]),
            "t": float(t[i + 1]), "p": float(p[i + 1]),
            "ci": [float(ci[i + 1, 0]), float(ci[i + 1, 1])],
            "beta_std": float(beta_std[i]),
        } for i in range(k)
    }
    return {
        "status": "success", "n": n, "k": k, "df_resid": df_resid,
        "intercept": {"b": float(beta[0]), "se": float(se[0]),
                      "t": float(t[0]), "p": float(p[0]),
                      "ci": [float(ci[0, 0]), float(ci[0, 1])]},
        "coefficients": coefs,
        "r2": r2, "adj_r2": adj_r2,
        "f_statistic": float(F), "f_p": f_p, "resid_sd": float(np.sqrt(s2)),
    }


# ---------------------------------------------------------------------------
# 分类关联 / 事后检验
# ---------------------------------------------------------------------------

def chi_square_test(contingency) -> dict:
    """列联表关联：期望频数≥5 用 χ²，2×2 或小样本用 Fisher 精确。"""
    t = np.asarray(contingency, dtype=float)
    chi2, p, dof, expected = stats.chi2_contingency(t, correction=False)
    small = expected.min() < 5
    if t.shape == (2, 2):
        oddsratio, pf = stats.fisher_exact(t)
        return {"method": "fisher_exact", "odds_ratio": float(oddsratio),
                "p": float(pf), "expected": expected.tolist()}
    return {"method": "chi_square", "chi2": float(chi2), "df": int(dof),
            "p": float(p), "expected": expected.tolist(),
            "note": "期望频数<5，结果需谨慎" if small else None}


def posthoc_pairwise(groups: dict[str, Sequence[float]],
                     p_adjust: str = "BH") -> dict:
    """≥3 组事后两两比较：正态→Welch t（按方差齐性决定是否合并方差），
    非正态→Mann-Whitney U；对原始 p 做 BH/Holm 校正。

    若环境有 statsmodels，可用 Tukey HSD（方差齐）替代，本函数给出无
    statsmodels 依赖的等价多重复校正路径。
    """
    labels = list(groups.keys())
    arrs = {k: _as_array(v) for k, v in groups.items()}
    all_normal = all(check_normality(v)["normal"] for v in arrs.values())
    equal_var = check_equal_variance(list(arrs.values()))["equal_var"]
    pairs, pvals, stats_list = [], [], []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = arrs[labels[i]], arrs[labels[j]]
            if all_normal:
                tt, pp = stats.ttest_ind(a, b, equal_var=bool(equal_var))
                stats_list.append(float(tt))
            else:
                U, pp = stats.mannwhitneyu(a, b, alternative="two-sided")
                stats_list.append(float(U))
            pairs.append((labels[i], labels[j]))
            pvals.append(float(pp))
    adj = (benjamini_hochberg(pvals) if p_adjust == "BH"
           else holm_bonferroni(pvals))
    comparisons = {}
    for (la, lb), s, p, q in zip(pairs, stats_list, pvals, adj):
        comparisons[f"{la} vs {lb}"] = {
            "statistic": s, "p": p, f"p_{p_adjust}": q}
    return {"method": ("welch_t_pairwise" if all_normal
                       else "mann_whitney_u_pairwise"),
            "equal_var": equal_var, "adjust": p_adjust, "comparisons": comparisons}


# ---------------------------------------------------------------------------
# 高层编排
# ---------------------------------------------------------------------------

def run_full_analysis(df: pd.DataFrame, group_col: str | None = None,
                      target_col: str | None = None,
                      p_adjust: str = "BH") -> dict:
    """按数据形态一键编排：审计 → 去重 → 描述 → 组间比较/相关+回归。

    三种常见形态：
    - 有 group_col：逐数值列做组间比较 + 事后检验；
    - 有 target_col 无 group_col：相关矩阵 + 多元回归；
    - 两者都有：组间比较各特征，并对 target 做组间比较与事后检验。
    """
    report = {"audit": audit(df)}
    df2 = drop_duplicates(df)
    report["change_log"] = df2.attrs.get("change_log", [])
    report["describe"] = describe_continuous(df2, group_col=group_col)
    numeric = df2.select_dtypes(include=[np.number]).columns.tolist()
    if target_col in numeric:
        numeric = [c for c in numeric if c != target_col]

    if group_col and group_col in df2.columns:
        report["group_comparisons"] = {}
        for col in numeric:
            groups = {str(g): sub[col] for g, sub in df2.groupby(group_col)}
            report["group_comparisons"][col] = compare_k_groups(groups)
        if target_col and target_col in df2.columns:
            groups = {str(g): sub[target_col] for g, sub in df2.groupby(group_col)}
            report["target_group_comparison"] = compare_k_groups(groups)
            report["posthoc"] = posthoc_pairwise(groups, p_adjust=p_adjust)
    elif target_col and target_col in df2.columns:
        X = df2[numeric]
        y = df2[target_col]
        report["correlation_matrix"] = correlation_matrix(
            df2[[target_col] + numeric], p_adjust=p_adjust)
        report["regression"] = linear_regression(X, y, feature_names=numeric)
    return report


if __name__ == "__main__":
    # 自检：两组独立样本比较
    rng = np.random.default_rng(0)
    a = rng.normal(5.0, 0.4, 50)
    b = rng.normal(6.0, 0.5, 50)
    print(json.dumps(compare_two_groups(a, b), ensure_ascii=False, indent=2))

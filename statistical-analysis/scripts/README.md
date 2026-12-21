# scripts/stats_pipeline.py 使用说明

## 依赖与版本

- Python ≥ 3.10
- numpy ≥ 1.24
- scipy ≥ 1.10
- pandas ≥ 2.0

安装（在隔离环境）：

```bash
python -m pip install numpy scipy pandas
```

本文件不依赖 statsmodels；多重比较校正（BH、Holm）自带实现。若环境另有
`statsmodels` / `scikit-posthocs` / `pingouin`，可直接调用其事后检验函数，
结果与本文档口径一致即可。

## 运行

自检（内置两组独立样本示例）：

```bash
python stats_pipeline.py
```

作为模块使用：

```python
import stats_pipeline as sp

df = sp.load_data("data.csv")            # 或 .tsv/.xlsx/.json/.sqlite
report = sp.audit(df)                    # 类型/缺失/重复/异常审计
df = sp.drop_duplicates(df)              # 去重（记录 change_log）
df = sp.dropna_report(df, subset=["x"])  # 列表删除（记录删除数量与比例）
desc = sp.describe_continuous(df, group_col="species")
res = sp.compare_two_groups(a, b)        # 自动选检验 + 效应量 + CI
res_k = sp.compare_k_groups({"A": a, "B": b, "C": c})
```

SQLite 时先核对字段：

```python
df = sp.load_data("case.db", table="measurements")
print(df.attrs.get("sqlite_schema"))     # 列名 -> 声明类型
```

## 函数清单

| 函数 | 作用 |
|-|-|
| `load_data` | 按扩展名加载 CSV/TSV/Excel/JSON/SQLite |
| `audit` | 类型、缺失、重复、IQR 异常值审计 |
| `drop_duplicates` / `dropna_report` | 去重/列表删除并记录 |
| `describe_continuous` | 描述统计（n、均值、中位数、SD、IQR、分位数、偏度、峰度） |
| `check_normality` / `check_equal_variance` | 正态性 / 方差齐性 |
| `compare_two_groups` / `compare_k_groups` | 两组 / 多组比较（自动选方法 + 效应量 + CI） |
| `correlation` / `correlation_matrix` | 相关（Pearson/Spearman + Fisher z CI；矩阵 + BH 校正） |
| `linear_regression` | OLS 多元回归（系数、SE、t、p、CI、R²/调整 R²、标准化 β、F 检验） |
| `chi_square_test` | 列联表 χ² / Fisher 精确 + OR |
| `posthoc_pairwise` | ≥3 组事后两两比较（Welch t / Mann-Whitney U + BH/Holm） |
| `run_full_analysis` | 按数据形态一键编排（审计→清洗→描述→比较/相关+回归） |
| `cohen_d` / `rank_biserial_r` / `eta_squared` / `epsilon_squared` / `cramers_v` | 效应量 |
| `mean_ci` / `welch_diff_ci` / `corr_ci` / `bootstrap_ci` | 置信区间 |
| `benjamini_hochberg` / `holm_bonferroni` | 多重比较校正 |

## 注意事项

- 所有随机过程（bootstrap）使用 `seed` 参数，复跑需用同一 `seed`。
- 清洗记录存放在 `DataFrame.attrs["change_log"]`，交付时一并写出。
- 配对数据在调用前应先按「两者都不缺失」对齐；函数会丢弃各自缺失但不清洗配对。
- 报告数字时用 `sp.fmt(x, 3)` 统一到 3 位有效数字。

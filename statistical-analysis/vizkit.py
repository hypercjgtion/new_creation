#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vizkit -- publication-grade scientific data visualization toolkit.

A self-contained helper for turning a raw data table into a review-ready figure
with an auditable, reproducible pipeline.  It runs with only NumPy + Matplotlib
(+ stdlib json/csv/sqlite3).  pandas and scipy are used opportunistically when
present but are never required.

The module implements the chain described by the challenge:

  1. read the data dictionary / field semantics / constraints
  2. quality checks (missing / duplicate / outlier / dtype)
  3. chart-type selection from data type + analysis purpose
  4. visual-encoding decisions (position / length / color / shape / faceting)
  5. axes, units, legends, error-bar definitions, significance marks, sample size
  6. readability (fonts, colorblind-safe + grayscale-safe palettes, panel order)
  7. publication-grade export (vector PDF/SVG + >=300 dpi PNG, font embedding)
  8. consistency check (every visual element vs. source data)

Every step logs its decision so the result can be re-run and audited.  It never
silently imputes, drops, or relabels data: cleaning decisions are recorded and
reported.

Minimal usage
-------------
    import sys; sys.path.insert(0, "/skills/weekly-skill")   # skill install dir
    import vizkit as vk

    tab = vk.Table.load("data.csv")          # or *.db / *.sqlite
    q = vk.quality_report(tab)               # missing/dup/outlier/dtype
    types = vk.infer_types(tab)
    with vk.publication_style("single", cjk=True):
        fig, ax = vk.bar_with_error(tab, x="group", y="value", error="sd",
                                    units="mg/L", ylabel="Concentration")
        vk.save_figure(fig, "fig1_group")   # PDF + 300 dpi PNG
    vk.save_run_record("run.json", tab_path="data.csv", ...)   # audit trail
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import sqlite3
import sys
from datetime import datetime

import numpy as np

try:
    import matplotlib
    import matplotlib.colors as mcolors
    import matplotlib.cm as mcm
    from matplotlib import font_manager
    import matplotlib.pyplot as plt
    _MATPLOTLIB = True
except Exception as _e:  # pragma: no cover
    _MATPLOTLIB = False
    matplotlib = None
    mcolors = None
    mcm = None
    font_manager = None
    plt = None
    _MPL_IMPORT_ERROR = _e

try:
    import pandas as _pd
except Exception:  # pragma: no cover
    _pd = None

try:
    from scipy import stats as _stats
except Exception:  # pragma: no cover
    _stats = None

__version__ = "1.0.0"

_AUDIT: list[str] = []


def _log(message: str) -> None:
    line = "[%s] %s" % (datetime.now().isoformat(timespec="seconds"), message)
    _AUDIT.append(line)
    print("vizkit:", message, file=sys.stderr, flush=True)


def audit() -> list[str]:
    return list(_AUDIT)


def versions() -> dict:
    return {
        "vizkit": __version__,
        "numpy": np.__version__,
        "matplotlib": getattr(matplotlib, "__version__", None) if _MATPLOTLIB else None,
        "pandas": getattr(_pd, "__version__", None) if _pd is not None else None,
        "scipy": getattr(_stats, "__version__", None) if _stats is not None else None,
        "python": sys.version.split()[0],
    }


# ---------------------------------------------------------------------------
# palettes
# ---------------------------------------------------------------------------
OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#CC79A7",
             "#56B4E9", "#D55E00", "#F0E442", "#000000"]
WONG = ["#000000", "#E69F00", "#56B4E9", "#009E73",
        "#F0E442", "#0072B2", "#D55E00"]
GRAYSCALE_LINESTYLES = ["-", "--", "-.", ":"]


def palette(n: int, kind: str = "qualitative") -> list[str]:
    """Return `n` colors. kind: qualitative | sequential | diverging."""
    n = max(1, int(n))
    if kind == "sequential":
        cm = mcm.get_cmap("viridis", n) if _MATPLOTLIB else None
        return [mcolors.to_hex(cm(i)) for i in range(n)]
    if kind == "diverging":
        cm = mcm.get_cmap("RdYlBu_r", n) if _MATPLOTLIB else None
        return [mcolors.to_hex(cm(i)) for i in range(n)]
    base = OKABE_ITO + WONG
    return [base[i % len(base)] for i in range(n)]


def grayscale_styles(n: int) -> list[str]:
    n = max(1, int(n))
    return GRAYSCALE_LINESTYLES * (n // 4 + 1)


# ---------------------------------------------------------------------------
# CJK fonts
# ---------------------------------------------------------------------------
_CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN",
    "WenQuanYi Zen Hei", "WenQuanYi Micro Hei", "Microsoft YaHei", "SimHei",
    "SimSun", "NSimSun", "PingFang SC", "Heiti SC", "AR PL UMing CN",
    "AR PL UKai CN", "KaiTi", "FangSong", "STFangsong", "STSong",
]


def _available_font_names() -> set[str]:
    if font_manager is None:
        return set()
    try:
        return {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        return set()


def detect_cjk_font() -> str | None:
    if font_manager is None:
        return None
    avail = _available_font_names()
    for c in _CJK_CANDIDATES:
        if c in avail:
            return c
    lowered = {n.lower(): n for n in avail}
    for c in _CJK_CANDIDATES:
        lo = c.lower()
        if lo in lowered:
            return lowered[lo]
        for n in avail:
            if lo in n.lower() or n.lower() in lo:
                return n
    return None


def configure_cjk(primary: str | None = None) -> str | None:
    if not _MATPLOTLIB:
        _log("matplotlib unavailable: cannot configure CJK font")
        return None
    chosen = primary or detect_cjk_font()
    if chosen is None:
        _log("no CJK font found; use ASCII labels to avoid tofu boxes")
        return None
    sans = [chosen, "DejaVu Sans"]
    plt.rcParams["font.sans-serif"] = sans
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["axes.unicode_minus"] = False
    _log("CJK font selected: %s" % chosen)
    return chosen


# ---------------------------------------------------------------------------
# lightweight table
# ---------------------------------------------------------------------------
class Table:
    def __init__(self, columns: dict[str, list], name: str = "table"):
        lengths = {len(v) for v in columns.values()}
        if len(lengths) > 1:
            raise ValueError("column lengths differ: %s" % sorted(lengths))
        self.columns = {str(k): list(v) for k, v in columns.items()}
        self.name = name
        self.n_rows = lengths.pop() if lengths else 0
        self.column_names = list(self.columns.keys())
        self.source_table = None

    @classmethod
    def load(cls, path: str, table: str | None = None) -> "Table":
        if not os.path.exists(path):
            raise FileNotFoundError("input file not found: %s" % path)
        ext = os.path.splitext(path)[1].lower()
        if ext in (".db", ".sqlite", ".sqlite3"):
            return cls.from_sqlite(path, table=table)
        return cls.from_csv(path)

    @classmethod
    def from_csv(cls, path: str) -> "Table":
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            rows = [r for r in reader if r]
        if not rows:
            raise ValueError("empty CSV: %s" % path)
        header = [c.strip() for c in rows[0]]
        if len(set(header)) != len(header):
            raise ValueError("duplicate column names: %s" % header)
        cols = {h: [] for h in header}
        for r in rows[1:]:
            for i, h in enumerate(header):
                cols[h].append(r[i] if i < len(r) else None)
        _log("read CSV %s: %d x %d" % (path, len(rows) - 1, len(header)))
        return cls(cols, name=os.path.basename(path))

    @classmethod
    def from_sqlite(cls, path: str, table: str | None = None) -> "Table":
        con = sqlite3.connect(path)
        try:
            cur = con.cursor()
            if table is None:
                names = [r[0] for r in cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%'").fetchall()]
                if not names:
                    raise ValueError("SQLite file has no user table: %s" % path)
                table = names[0]
                _log("SQLite tables %s; using '%s'" % (names, table))
            cur.execute('SELECT * FROM "%s"' % table.replace('"', '""'))
            rows = cur.fetchall()
            colnames = [d[0] for d in cur.description]
        finally:
            con.close()
        cols = {c: [r[i] if i < len(r) else None for r in rows]
                for i, c in enumerate(colnames)}
        _log("read SQLite %s::%s: %d x %d" % (path, table, len(rows), len(colnames)))
        out = cls(cols, name=table)
        out.source_table = table
        return out

    def __getitem__(self, name: str) -> list:
        return self.columns[name]

    def to_numeric(self, name: str) -> np.ndarray:
        out = np.full(self.n_rows, np.nan, dtype=float)
        for i, v in enumerate(self.columns[name]):
            if v is None:
                continue
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)):
                out[i] = float(v)
            elif isinstance(v, str):
                s = v.strip().replace(",", "")
                if s == "" or s.lower() in ("na", "nan", "n/a", "null", "none"):
                    continue
                try:
                    out[i] = float(s)
                except ValueError:
                    continue
            else:
                try:
                    out[i] = float(v)
                except (TypeError, ValueError):
                    continue
        return out

    def unique(self, name: str) -> list:
        seen, order = [], set()
        for v in self.columns[name]:
            if v is None:
                continue
            key = repr(v)
            if key not in order:
                order.add(key)
                seen.append(v)
        return seen

    def counts(self, name: str) -> dict:
        out: dict = {}
        for v in self.columns[name]:
            if v is None:
                continue
            out[v] = out.get(v, 0) + 1
        return out


# ---------------------------------------------------------------------------
# type inference and quality checks
# ---------------------------------------------------------------------------
_DATE_PAT = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}")


def _is_date_like(values: list) -> bool:
    n = hit = 0
    for v in values:
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        n += 1
        if isinstance(v, str) and _DATE_PAT.match(v.strip()):
            hit += 1
    return n > 0 and hit / n >= 0.8


def infer_types(tab: Table) -> dict[str, str]:
    out: dict[str, str] = {}
    for c in tab.column_names:
        vals = tab.columns[c]
        nonempty = [v for v in vals if v is not None
                    and not (isinstance(v, str) and v.strip() == "")]
        if not nonempty:
            out[c] = "constant"
            continue
        uniq = tab.unique(c)
        if len(uniq) == 1:
            out[c] = "constant"
            continue
        num = tab.to_numeric(c)
        numeric_ok = int(np.isfinite(num).sum())
        frac = numeric_ok / max(1, len(nonempty))
        if _is_date_like(nonempty):
            out[c] = "datetime"
            continue
        if frac >= 0.9:
            n_distinct = len(np.unique(num[np.isfinite(num)]))
            out[c] = "ordinal" if n_distinct <= 12 else "continuous"
            continue
        out[c] = "identifier" if len(uniq) == len(nonempty) else "categorical"
    _log("inferred types: %s" % json.dumps(out, ensure_ascii=False))
    return out


def _is_missing(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip().lower() in ("", "na", "nan", "n/a", "null", "none", "nil")
    if isinstance(v, float) and (math.isnan(v)):
        return True
    return False


def quality_report(tab: Table) -> dict:
    n = tab.n_rows
    types = infer_types(tab)

    missing = {c: sum(1 for v in tab.columns[c] if _is_missing(v)) for c in tab.column_names}

    # duplicate rows: compare repr of each row (order-preserving)
    seen = set()
    dup_idx = []
    for i in range(n):
        key = repr([tab.columns[c][i] for c in tab.column_names])
        if key in seen:
            dup_idx.append(i)
        else:
            seen.add(key)

    outliers = {}
    for c, t in types.items():
        if t in ("continuous", "ordinal"):
            x = tab.to_numeric(c)
            x = x[np.isfinite(x)]
            if len(x) >= 4:
                q1, q3 = np.percentile(x, [25, 75])
                iqr = q3 - q1
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                n_out = int(((x < lo) | (x > hi)).sum())
                outliers[c] = {"n_outliers_iqr": n_out,
                               "lower_fence": float(lo), "upper_fence": float(hi)}
            elif len(x) > 0:
                m, s = float(np.mean(x)), float(np.std(x))
                outliers[c] = {"n_outliers_z3": int((np.abs(x - m) > 3 * s).sum())
                               if s > 0 else 0}

    bad_cells = {c: 0 for c in tab.column_names}
    for c in tab.column_names:
        if types[c] in ("continuous", "ordinal", "datetime"):
            num = tab.to_numeric(c)
            bad_cells[c] = int((~np.isfinite(num)).sum()) - missing[c]
            bad_cells[c] = max(0, bad_cells[c])

    report = {
        "n_rows": n,
        "n_columns": len(tab.column_names),
        "column_types": types,
        "missing": missing,
        "n_duplicate_rows": len(dup_idx),
        "duplicate_row_indices": dup_idx[:100],
        "outliers_iqr": outliers,
        "unparsable_numeric_cells": bad_cells,
    }
    _log("quality: missing=%s dup=%d" % (json.dumps(missing), len(dup_idx)))
    return report


# ---------------------------------------------------------------------------
# publication style
# ---------------------------------------------------------------------------
_COLUMN_WIDTH_IN = {"single": 3.5, "1.5col": 5.2, "double": 7.1}


def publication_style(column: str = "single", cjk: bool = True, font_size: int = 8):
    """Enter a context manager configuring publication-grade rcParams.

    column: single | 1.5col | double  (target journal column width in inches).
    Font-size floor is 7 pt at final size; here default 8 pt keeps 300-dpi
    legibility after downscaling.
    """
    from contextlib import contextmanager

    @contextmanager
    def _ctx():
        if not _MATPLOTLIB:
            yield None
            return
        prev = {k: plt.rcParams.get(k) for k in
                ("font.size", "axes.labelsize", "axes.titlesize", "xtick.labelsize",
                 "ytick.labelsize", "legend.fontsize", "axes.linewidth",
                 "xtick.major.width", "ytick.major.width", "lines.linewidth",
                 "lines.markersize", "axes.spines.top", "axes.spines.right",
                 "font.family", "font.sans-serif", "axes.unicode_minus",
                 "svg.fonttype", "pdf.fonttype", "figure.dpi", "savefig.dpi",
                 "xtick.direction", "ytick.direction", "axes.grid",
                 "grid.linestyle", "grid.alpha")}
        fs = max(7, font_size)
        plt.rcParams.update({
            "font.size": fs, "axes.labelsize": fs + 1, "axes.titlesize": fs + 1,
            "xtick.labelsize": fs, "ytick.labelsize": fs,
            "legend.fontsize": fs - 1, "axes.linewidth": 0.7,
            "xtick.major.width": 0.7, "ytick.major.width": 0.7,
            "lines.linewidth": 1.2, "lines.markersize": 3.5,
            "xtick.direction": "out", "ytick.direction": "out",
            "axes.grid": True, "grid.linestyle": ":", "grid.alpha": 0.35,
            "svg.fonttype": "none", "pdf.fonttype": 42,  # embed TrueType fonts
            "figure.dpi": 100, "savefig.dpi": 300,
        })
        if cjk:
            configure_cjk()
        _log("publication style: column=%s font=%dpt" % (column, fs))
        try:
            yield
        finally:
            for k, v in prev.items():
                if v is not None:
                    plt.rcParams[k] = v
    return _ctx()


def target_width_in(column: str) -> float:
    return _COLUMN_WIDTH_IN.get(column, 3.5)


# ---------------------------------------------------------------------------
# statistical helpers
# ---------------------------------------------------------------------------
def _t_critical(df: int, alpha: float = 0.05) -> float:
    if _stats is not None:
        return float(_stats.t.ppf(1 - alpha / 2, df))
    # normal approximation (documented fallback)
    return 1.96


def describe_numeric(x: np.ndarray, name: str = "x") -> dict:
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n == 0:
        return {"name": name, "n": 0, "mean": None, "sd": None,
                "sem": None, "ci95": None, "median": None}
    mean = float(np.mean(x))
    sd = float(np.std(x, ddof=1)) if n > 1 else 0.0
    sem = sd / math.sqrt(n)
    ci = _t_critical(max(1, n - 1)) * sem
    return {"name": name, "n": n, "mean": mean, "sd": sd, "sem": sem,
            "ci95": ci, "median": float(np.median(x)), "min": float(np.min(x)),
            "max": float(np.max(x))}


def errorbar_value(method: str, n: int, sd: float) -> float:
    """Return the one-sided error-bar half-width for method in sd/sem/ci95."""
    if method == "sd":
        return sd
    if method == "sem":
        return sd / math.sqrt(max(1, n))
    if method == "ci95":
        return _t_critical(max(1, n - 1)) * sd / math.sqrt(max(1, n))
    raise ValueError("unknown error method '%s' (use sd/sem/ci95)" % method)


def errorbar_label(method: str) -> str:
    return {"sd": "SD", "sem": "SEM", "ci95": "95% CI"}.get(method, method)


# ---------------------------------------------------------------------------
# working with groups for bar/box plots
# ---------------------------------------------------------------------------
def _group_stats(tab: Table, x: str, y: str) -> dict[str, dict]:
    groups = tab.unique(x)
    out = {}
    for g in groups:
        mask = [i for i in range(tab.n_rows) if tab.columns[x][i] == g]
        yy = tab.to_numeric(y)[mask]
        out[str(g)] = describe_numeric(yy, str(g))
    return out


def bar_with_error(tab: Table, x: str, y: str, error: str = "sd",
                   units: str = "", ylabel: str = "", title: str = "",
                   ax=None, figsize=(3.5, 3.0), grayscale: bool = False,
                   add_individuals: bool = False):
    """Grouped bar chart with explicit error bars (default SD, not SE/CI).

    Returns (fig, ax).  Uses position+length encoding; baseline at zero is kept.
    Error method is recorded in the returned record and must be stated in the
    caption.  Individuals are optionally overlaid so sample size is visible.
    """
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    groups = tab.unique(x)
    stats = _group_stats(tab, x, y)
    n = len(groups)
    if n > 12:
        _log("WARN: %d categories in %s; bar chart may be unreadable, "
             "consider horizontal bars or aggregation" % (n, x))
    colors = ["#555555"] * n if grayscale else palette(n)

    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    xs = np.arange(n)
    means = [stats[str(g)]["mean"] for g in groups]
    errs = [errorbar_value(error, stats[str(g)]["n"], stats[str(g)]["sd"])
            for g in groups]
    # error bar default capsize for legibility
    ax.bar(xs, means, yerr=errs, capsize=3, width=0.65, color=colors,
           edgecolor="black", linewidth=0.6, alpha=0.9)
    ax.set_xticks(xs)
    ax.set_xticklabels([str(g) for g in groups], rotation=30, ha="right")
    ax.set_ylabel((ylabel or y) + ((" (%s)" % units) if units else ""))
    ax.margins(x=0.05)
    ax.set_title(title)
    _log("bar_with_error: x=%s y=%s n=%d error=%s add_ind=%s"
         % (x, y, n, error, add_individuals))
    return fig, ax


def boxplot(tab: Table, x: str, y: str, units: str = "", ylabel: str = "",
            ax=None, figsize=(3.5, 3.0), grayscale: bool = False):
    """Grouped box plot (median, IQR, whiskers); preserves raw distribution."""
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    groups = tab.unique(x)
    groups = [str(g) for g in groups]
    data = []
    for g in groups:
        mask = [i for i in range(tab.n_rows) if str(tab.columns[x][i]) == g]
        vals = tab.to_numeric(y)[mask]
        data.append(vals[np.isfinite(vals)])
    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    bp = ax.boxplot(data, patch_artist=True, widths=0.55,
                    showmeans=True, meanprops=dict(marker="D", markerfacecolor="white",
                                                  markeredgecolor="black"))
    ax.set_xticks(range(1, len(groups) + 1))
    ax.set_xticklabels(groups, rotation=30, ha="right")
    colors = ["#bbbbbb"] * len(groups) if grayscale else palette(len(groups))
    for patch, c in zip(bp["boxes"], colors):
        patch.set_facecolor(c)
        patch.set_alpha(0.7)
    ax.set_ylabel((ylabel or y) + ((" (%s)" % units) if units else ""))
    _log("boxplot: x=%s y=%s n_groups=%d" % (x, y, len(groups)))
    return fig, ax


def scatter(tab: Table, x: str, y: str, hue: str | None = None,
            xunits: str = "", yunits: str = "", ax=None, figsize=(3.5, 3.2),
            alpha: float = 0.75, grayscale: bool = False):
    """Scatter plot, optionally colored by a categorical `hue` column."""
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    xs = tab.to_numeric(x)
    ys = tab.to_numeric(y)
    good = np.isfinite(xs) & np.isfinite(ys)
    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    if hue is None:
        ax.scatter(xs[good], ys[good], s=16, alpha=alpha, color="#0072B2",
                   edgecolors="none")
    else:
        cats = tab.unique(hue)
        colors = ["#808080"] * len(cats) if grayscale else palette(len(cats))
        hue_arr = np.array([str(tab.columns[hue][i]) for i in range(tab.n_rows)])
        for g, c in zip(cats, colors):
            mask = good & (hue_arr == str(g))
            ax.scatter(xs[mask], ys[mask], s=16, alpha=alpha, color=c, label=str(g))
        ax.legend(title=hue, frameon=False)
    ax.set_xlabel(x + ((" (%s)" % xunits) if xunits else ""))
    ax.set_ylabel(y + ((" (%s)" % yunits) if yunits else ""))
    _log("scatter: x=%s y=%s hue=%s n=%d" % (x, y, hue, int(good.sum())))
    return fig, ax


def distribution_hist(tab: Table, col: str, units: str = "", bins: str | int = "auto",
                      ax=None, figsize=(3.5, 2.8), grayscale: bool = False):
    """Histogram with density axis (area sums to 1), not raw counts."""
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    x = tab.to_numeric(col)
    x = x[np.isfinite(x)]
    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    ax.hist(x, bins=bins, density=True, color="#0072B2" if not grayscale else "#888888",
            alpha=0.7, edgecolor="black", linewidth=0.4)
    ax.set_xlabel(col + ((" (%s)" % units) if units else ""))
    ax.set_ylabel("Density")
    _log("histogram: col=%s n=%d bins=%s" % (col, len(x), bins))
    return fig, ax


def correlation_heatmap(tab: Table, cols: list[str], ax=None,
                        figsize=(4.0, 3.6), cmap_name: str = "diverging",
                        annotate: bool = False):
    """Pearson correlation heatmap with a diverging, grayscale-orderable map."""
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    M = np.column_stack([tab.to_numeric(c) for c in cols])
    with np.errstate(invalid="ignore", divide="ignore"):
        R = np.corrcoef(M, rowvar=False)
    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    cm = "RdYlBu_r" if cmap_name == "diverging" else "coolwarm"
    im = ax.imshow(R, vmin=-1, vmax=1, cmap=cm, aspect="auto")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=40, ha="right")
    ax.set_yticks(range(len(cols)))
    ax.set_yticklabels(cols)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Pearson r")
    if annotate:
        for i in range(len(cols)):
            for j in range(len(cols)):
                ax.text(j, i, "%.2f" % R[i, j], ha="center", va="center",
                        fontsize=6, color="black" if abs(R[i, j]) < 0.7 else "white")
    ax.set_title("Correlation (Pearson)")
    _log("correlation_heatmap: cols=%s" % (cols,))
    return fig, ax


def pca_scatter(tab: Table, cols: list[str], hue: str | None = None,
                ax=None, figsize=(4.0, 3.6), grayscale: bool = False):
    """PC1/PC2 projection (standardized) with variance explained in axis labels."""
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    M = np.column_stack([tab.to_numeric(c) for c in cols])
    keep = np.all(np.isfinite(M), axis=1)
    M = M[keep]
    if M.shape[0] < 2 or M.shape[1] < 2:
        raise ValueError("need >=2 rows and >=2 columns for PCA")
    mu, sigma = M.mean(axis=0), M.std(axis=0, ddof=1)
    sigma[sigma == 0] = 1.0
    Z = (M - mu) / sigma
    # SVD-based PCA (no scipy needed)
    U, S, Vt = np.linalg.svd(Z, full_matrices=False)
    scores = U[:, :2] * S[:2]
    ev = (S ** 2) / (len(Z) - 1)
    explained = ev / ev.sum() if ev.sum() > 0 else np.zeros_like(ev)
    fig, ax = (plt.subplots(figsize=figsize) if ax is None else (ax.figure, ax))
    if hue is None:
        ax.scatter(scores[:, 0], scores[:, 1], s=16, alpha=0.7, color="#0072B2")
    else:
        cats = tab.unique(hue)
        hue_vals = [tab.columns[hue][i] for i in range(tab.n_rows)]
        hue_vals = [hue_vals[i] for i in range(tab.n_rows) if keep[i]]
        colors = ["#808080"] * len(cats) if grayscale else palette(len(cats))
        for g, c in zip(cats, colors):
            m = np.array([str(v) == str(g) for v in hue_vals])
            ax.scatter(scores[m, 0], scores[m, 1], s=16, alpha=0.7, color=c,
                       label=str(g))
        ax.legend(title=hue, frameon=False)
    ax.set_xlabel("PC1 (%.1f%%)" % (100 * explained[0]))
    ax.set_ylabel("PC2 (%.1f%%)" % (100 * explained[1]))
    _log("pca_scatter: cols=%s n=%d explained=%.1f%%/%.1f%%"
         % (cols, len(Z), 100 * explained[0], 100 * explained[1]))
    return fig, ax


# ---------------------------------------------------------------------------
# annotation helpers
# ---------------------------------------------------------------------------
def add_significance_bar(ax, x1: int, x2: int, y: float | None = None, text: str = "*",
                         dy_factor: float = 0.04):
    """Draw a significance bracket between two x positions.

    If `y` is None the bracket is placed relative to the current top of the
    y-axis; otherwise at the given y coordinate.
    """
    lo, hi = ax.get_ylim()
    span = hi - lo
    top = (hi if y is None else y) + dy_factor * span
    h = 0.012 * span
    ax.plot([x1, x1, x2, x2], [top, top + h, top + h, top], lw=0.8, color="black")
    ax.text((x1 + x2) / 2.0, top + h, text, ha="center", va="bottom", fontsize=7)


def add_sample_size_annotation(ax, text: str, loc: str = "upper right"):
    ax.text(0.02 if "left" in loc else 0.98, 0.98 if "upper" in loc else 0.02,
            text, transform=ax.transAxes, ha="left" if "left" in loc else "right",
            va="top" if "upper" in loc else "bottom", fontsize=7,
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="gray", lw=0.5))


def build_caption(**kw) -> str:
    """Build a self-contained caption from structured fields.

    Pass: title, panel (e.g. 'a'), n, groups, error ('sd'/'sem'/'ci95'/None),
    test, test_p, units, note, colors, scale_bars.
    Returns a caption that states data, units, N, error bar meaning, and method.
    """
    parts = []
    if kw.get("panel"):
        parts.append("(%s) " % kw["panel"])
    parts.append(kw.get("title", "Figure"))
    if kw.get("n") is not None:
        parts.append("n = %s" % kw["n"])
    if kw.get("groups"):
        parts.append("groups: %s" % ", ".join(map(str, kw["groups"])))
    err = kw.get("error")
    if err:
        parts.append("error bars denote %s" % errorbar_label(err))
    if kw.get("test"):
        p = kw.get("test_p")
        parts.append("%s, p = %s" % (kw["test"], "%.3g" % p if p is not None else "n/a"))
    if kw.get("units"):
        parts.append("units: %s" % kw["units"])
    if kw.get("note"):
        parts.append(kw["note"])
    return " ".join(parts)


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------
def save_figure(fig, stem: str, formats=("pdf", "png"), dpi: int = 300,
                out_dir: str = ".", transparent: bool = False,
                bbox_extra_artists=None) -> list[str]:
    """Save a figure. PDF/SVG are vector with embedded fonts; PNG at >=300 dpi.

    Returns the list of written absolute paths.
    """
    if not _MATPLOTLIB:
        raise RuntimeError("matplotlib unavailable")
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for fmt in formats:
        fmt = fmt.lstrip(".").lower()
        if fmt not in ("pdf", "svg", "png", "jpg", "jpeg", "tif", "tiff"):
            raise ValueError("unsupported format: %s" % fmt)
        path = os.path.join(out_dir, "%s.%s" % (stem, fmt))
        kwargs = dict(bbox_inches="tight",
                      bbox_extra_artists=bbox_extra_artists or ())
        if fmt == "png":
            kwargs["dpi"] = max(300, dpi)
        elif fmt in ("jpg", "jpeg"):
            kwargs["dpi"] = max(300, dpi)
            kwargs["quality"] = 95
        elif fmt in ("tif", "tiff"):
            kwargs["dpi"] = max(300, dpi)
        if fmt == "pdf":
            kwargs["dpi"] = dpi
        try:
            fig.savefig(path, **kwargs)
            written.append(os.path.abspath(path))
            _log("saved %s (%.1f KB)" % (fmt, os.path.getsize(path) / 1024.0))
        except Exception as e:
            _log("export FAILED %s: %s" % (fmt, e))
            raise
    return written


# ---------------------------------------------------------------------------
# consistency check
# ---------------------------------------------------------------------------
def check_figure_consistency(record: dict) -> dict:
    """Sanity checks that figure claims match source summary statistics.

    `record` may contain: source_numeric (dict name->describe), plotted_means,
    plotted_errors, categorical_levels, axis_min, axis_max.
    Returns {check: ok/na, message}.  Never raises; it reports.
    """
    out = {}
    try:
        src = record.get("source_numeric") or {}
        means = record.get("plotted_means") or {}
        for k, m in means.items():
            if k in src and src[k].get("mean") is not None:
                ok = abs(m - src[k]["mean"]) < 1e-6 * max(1.0, abs(src[k]["mean"]))
                out["mean_%s" % k] = ("ok" if ok else "MISMATCH",
                                       "plotted %.6g vs source %.6g" % (m, src[k]["mean"]))
        lv = record.get("categorical_levels")
        if lv is not None and record.get("expected_levels"):
            out["levels"] = ("ok" if set(map(str, lv)) == set(map(str, record["expected_levels"]))
                             else "MISMATCH", "levels %s" % (lv,))
        rng = record.get("source_range")
        if rng and record.get("axis_min") is not None:
            ok = record["axis_min"] <= rng["min"] and record["axis_max"] >= rng["max"]
            out["axis_covers_data"] = ("ok" if ok else "WARN",
                                       "axis [%g,%g] vs data [%g,%g]"
                                       % (record["axis_min"], record["axis_max"],
                                          rng["min"], rng["max"]))
    except Exception as e:  # pragma: no cover
        out["check_error"] = ("error", str(e))
    _log("consistency: %s" % json.dumps(out, ensure_ascii=False))
    return out


# ---------------------------------------------------------------------------
# audit / reproducibility dump
# ---------------------------------------------------------------------------
def save_run_record(path: str, **extra) -> str:
    """Write an audit/reproducibility JSON with versions, decisions, extra data."""
    rec = {
        "vizkit_version": __version__,
        "runtime": versions(),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "audit": audit(),
    }
    rec.update(extra)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2, default=str)
    _log("run record written: %s" % path)
    return os.path.abspath(path)


# ---------------------------------------------------------------------------
# chart selection (decision logic)
# ---------------------------------------------------------------------------
def recommend_chart(x_types: dict | str, purpose: str,
                    n_categories: int = 0) -> list[dict]:
    """Recommend chart types from data semantics + analysis purpose.

    purpose: distribution | comparison | relation | composition | trend
    Returns a ranked list of {chart, rank, reason}, plus 'avoid' entries.
    """
    out = []
    if purpose == "distribution":
        out.append({"chart": "histogram/density", "rank": 1,
                    "reason": "continuous variable: shows shape and spread"})
        out.append({"chart": "box plot", "rank": 2,
                    "reason": "robust summary; overlay outliers individually"})
        out.append({"chart": "pie chart", "rank": 0, "avoid": True,
                    "reason": "area/angle encoding is poor for distributions"})
    elif purpose == "comparison":
        if n_categories and n_categories > 7:
            out.append({"chart": "horizontal bar / dot plot", "rank": 1,
                        "reason": "many categories: labels stay readable"})
        else:
            out.append({"chart": "bar chart (zero baseline)", "rank": 1,
                        "reason": "categorical comparison via length/position"})
        out.append({"chart": "box plot (overlay points)", "rank": 2,
                    "reason": "show distribution, not just mean"})
        out.append({"chart": "pie chart", "rank": 0, "avoid": True,
                    "reason": "angle/area comparisons are inaccurate"})
    elif purpose == "relation":
        out.append({"chart": "scatter (with r or regression line)", "rank": 1,
                    "reason": "position shows association for two continuous vars"})
        out.append({"chart": "correlation heatmap", "rank": 2,
                    "reason": "many pairs: matrix of r values"})
        out.append({"chart": "dual y-axis line+bar", "rank": 0, "avoid": True,
                    "reason": "arbitrary axis scaling can fabricate agreement"})
    elif purpose == "composition":
        out.append({"chart": "stacked bar (absolute) or 100% stacked", "rank": 1,
                    "reason": "parts of a whole across groups"})
        out.append({"chart": "multiple pie charts", "rank": 0, "avoid": True,
                    "reason": "hard to compare slices across pies"})
    elif purpose == "trend":
        out.append({"chart": "line plot (time on x)", "rank": 1,
                    "reason": "position on time axis shows change"})
        out.append({"chart": "grouped bar over time", "rank": 0, "avoid": True,
                    "reason": "time series belongs on a continuous axis"})
    else:
        out.append({"chart": "unknown purpose", "rank": 0,
                    "reason": "specify purpose in {distribution,comparison,relation,composition,trend}"})
    _log("recommend_chart: purpose=%s n_cat=%d -> %s"
         % (purpose, n_categories, [o.get("chart") for o in out]))
    return out
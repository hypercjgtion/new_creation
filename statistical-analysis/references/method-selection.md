# 方法选择与公式速查

## 1. 先问三个问题（决定方法）

1. 设计：独立 / 配对 / 单样本？
2. 组数：两组 / ≥3 组？
3. 结果变量：连续 / 有序 / 分类？连续时是否近似正态、方差是否齐？

## 2. 连续结果、两组独立

| 条件 | 方法 | scipy/实现 | 输出 |
|-|-|-|-|
| 双正态 + 方差齐 | Student t | `scipy.stats.ttest_ind(a, b, equal_var=True)` | t, df=n1+n2−2, p |
| 双正态 + 方差不齐（推荐默认） | Welch t | `scipy.stats.ttest_ind(a, b, equal_var=False)` | t, df=Welch, p |
| 非正态 | Mann–Whitney U | `scipy.stats.mannwhitneyu(a, b, alternative='two-sided')` | U, p |

正态性：`scipy.stats.shapiro`（n<50）、`scipy.stats.normaltest`（n≥50）。
方差齐性：`scipy.stats.levene(a, b, center='median')`（稳健）或 `scipy.stats.bartlett`（双正态时）。

## 3. 连续结果、两组配对

| 条件 | 方法 | 实现 |
|-|-|-|
| 差值正态 | 配对 t | `scipy.stats.ttest_rel(a, b)` |
| 差值非正态 | Wilcoxon 符号秩 | `scipy.stats.wilcoxon(a, b)` |

## 4. 连续结果、≥3 组独立

| 条件 | 方法 | 实现 |
|-|-|-|
| 正态 + 方差齐 | 单因素 ANOVA | `scipy.stats.f_oneway(g1, g2, g3, ...)` |
| 正态 + 方差不齐 | Welch ANOVA | `pingouin.welch_anova` 或手动按组加权 |
| 非正态 | Kruskal–Wallis | `scipy.stats.kruskal(g1, g2, g3, ...)` |

事后两两比较：
- ANOVA + 方差齐 → Tukey HSD（`scipy.stats.tukey_hsd` 或 `statsmodels.stats.multicomp.pairwise_tukeyhsd`）；
- ANOVA + 方差不齐 → Games–Howell（`pingouin.pairwise_gameshowell`）；
- Kruskal–Wallis → Dunn + Bonferroni/Holm（`scikit-posthocs.posthoc_dunn`）。

校正：Bonferroni（p×m）、Holm（逐步）、Benjamini–Hochberg（FDR，`statsmodels.stats.multitest.multipletests`）。报告原始 p 与校正 p。
无 statsmodels 时用 `stats_pipeline.posthoc_pairwise(groups, p_adjust='BH')`：正态→两两 Welch t + 校正；非正态→两两 Mann-Whitney U + 校正。

## 5. ≥3 组配对 / 重复测量

正态 → 重复测量 ANOVA；非正态 → Friedman（`scipy.stats.friedmanchisquare`）。

## 6. 两连续变量相关

| 条件 | 方法 | 实现 |
|-|-|-|
| 双正态 + 线性 | Pearson r | `scipy.stats.pearsonr(x, y)` |
| 单调 / 非正态 / 有序 | Spearman ρ | `scipy.stats.spearmanr(x, y)` |

相关 CI：Fisher z 变换
z = 0.5·ln((1+r)/(1−r))，CI 为 z ± z_{α/2}/√(n−3)，再反变换。

## 6b. 多元线性回归（连续因变量 + ≥1 连续自变量）

- 方法：最小二乘 OLS（含截距），`stats_pipeline.linear_regression(X, y)`。
- 输出：每个系数 b、SE、t、p、95% CI、标准化 β；R²、调整 R²、F 检验、残差 SD。
- 前提检查：线性（散点图）、独立性、残差近似正态且等方差、自变量间无严重共线性。
- 系数 CI：b ± t_{α/2, n−k−1}·SE；共线性/奇异性时用伪逆并标注。
- 解读：R² 与调整 R² 看解释比例；标准化 β 比较特征相对重要度；区分显著与解释力。

## 7. 两分类变量

| 条件 | 方法 | 实现 |
|-|-|-|
| 期望频数 ≥5 | χ² 检验 | `scipy.stats.chi2_contingency(table, correction=False)` |
| 期望频数 <5 或 2×2 小样本 | Fisher 精确 | `scipy.stats.fisher_exact(table)` |

## 8. 缺失 / 异常 / 重复处置（简要）

- 缺失：列表删除（报 n 与比例）／成对删除／中位数插补（低缺失 + 有理由）；禁当 0。
- 异常：IQR 规则 `[Q1−1.5·IQR, Q3+1.5·IQR]` 或 z>3；先核源再处置，删/缩尾都记录。
- 重复：先按 ID 查，再按全列查完全重复；只删「同一观测重复录入」。

## 9. 有效数字与 p 值写法

- 统计量、p、效应量：3 位有效数字（p 可写 2 位小数）。
- p<0.001 写 `p<0.001`，不写 `p=0.000`。
- 均值/标准差/CI 与原始数据精度一致（如原始为 0.1 单位，报 1 位小数）。
- 自由度、n：整数。

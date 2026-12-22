# result.json 输出契约（数据分析家族）

本文件是 `scripts/analyze.py` 产出的 `result.json` 字段约定，也是 `scripts/contract.py`
的默认校验依据。若 `/input/case.json` 提供了 `output_contract`/`contract`/
`result_schema`/`expected_outputs`，**以案例契约为准**，本契约只作兜底与补充。

## 必填字段

| 字段 | 类型 | 含义 |
|-|-|-|
| `case_id` | string | 从 `/input/case.json` 的 `case_id` **逐字复制**，禁止自编号 |
| `status` | string | `success` / `partial` / `failed` / `input_error`；案例契约给的枚举优先 |

## 建议字段（无内容时置 `null` 或 `[]`，不省略）

| 字段 | 类型 | 含义 |
|-|-|-|
| `summary` | string | 一句话结论（直接回答科学问题），含样本量与主要统计量 |
| `key_findings` | array | 每条发现：finding + kind + value（含效应量/p 值） |
| `data_quality` | object | 每表：行数/列数/每列缺失数/重复数/异常值/列类型 |
| `descriptive` | object | 每个数值列：n、mean、median、SD、SEM、95% CI、min/max、Q1/Q3、IQR、skew、kurtosis、normality |
| `tests` | array | 每个假设检验：变量、分组/目标、检验名、统计量、p 值（含原始 p 与校正 p）、效应量 |
| `regression` | object | 目标变量、R²、调整 R²、残差标准误、各系数（估计/SE/t/p）、F 统计量、标准化系数 |
| `correlation_matrix` | object | 数值变量名与成对 Pearson r 矩阵 |
| `pca` | object | 解释方差比、载荷、PC1/PC2 得分（≥3 个数值列且有分类标签时） |
| `figures` | array | 每个图：id、文件、图型、涉及的变量、样本量 n、分组标签 |
| `deliverables` | object | 清洗表、原始快照、报告、图的文件路径清单 |
| `quality_evidence` | object | 清洗规则、每步清洗记录、脚本版本、运行时（python/numpy/pandas/scipy/matplotlib 版本） |
| `exceptions` | array | 缺失文件、加载失败、空表、查询失败、无法解释的值（逐条，不静默） |
| `uncertainty` | array | 受缺失/异常/样本量/启发式推断影响的结论与口径 |
| `limitations` | array | 方法适用边界、未做的检验及原因 |
| `sources` | array | 实际读取的输入文件路径 |
| `changes` | array | 清洗/处理步骤摘要（规则、受影响行数、before→after） |
| `claims` | array | 每条发现：claim + kind + value + `evidence.locator`（`文件::列`） |
| `field_dictionary` | object | 每列：推断类型、字典声明、角色（label/target/feature） |
| `file_sha256` | object | 清洗表/原始快照/图文件的 SHA-256 |
| `verification` | array | 逐条 pass/fail 记录"检查了什么、哪几项通过" |
| `evidence_map` | array | 关键论断 → 来源定位的映射 |
| `runtime` | object | 语言与库版本、脚本版本、随机种子 |

## 数值约定

- 所有数值经 `json_safe` 序列化：`NaN`/`Inf` 写成 `null`，绝不写 `NaN` 字面量。
- 检验同时给「显示用 p」与 `p_raw`（未舍入），事后校正（Bonferroni/BH）用 `p_raw`。
- 误差线、置信区间必须写明口径（SD / SEM / 95% CI）与 n。

## 校验

```
python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

退出码 0 且无 `PROBLEM` 行即通过。`optional-missing` 会被 `--normalize` 补成 `null`。

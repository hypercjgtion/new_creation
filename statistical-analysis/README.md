# 统计分析与结果解读 Skill：使用与方法说明

## 是什么

一个指导 Agent 对科研数据（实验记录、随访表、问卷、组学结果、数据库导出）
完成「清洗 → 描述统计 → 假设检验 → 推断统计 → 相关/回归 → 效应量 → 置信区间 →
可视化 → 结果解释 → 可复现交付」全流程的 Skill。核心价值是把容易出错的环节
（缺失/异常/重复、统计假设、方法选择、效应量与区间、口径与单位、复现）
固化为可执行规则。

## 目录结构

```text
statistical-analysis-skill/
├── SKILL.md                        # Skill 本体（触发条件 + 完整工作流 + 禁则）
├── README.md                       # 本文件：使用与方法说明
├── SUBMISSION.md                   # 好任务 / 好作品 / 好效果
├── GITHUB_URL.txt                  # 作品公开链接
├── vizkit.py                       # 出版级可视化工具库（NumPy+Matplotlib）
├── references/
│   ├── analysis-playbook.md        # 数据形态 → 分析路径
│   ├── method-selection.md         # 方法选择与公式速查（含回归）
│   ├── effect-size-and-ci.md       # 效应量/置信区间公式、阈值、解读
│   └── output-schema.md            # result.json 输出契约与模板
├── scripts/
│   ├── stats_pipeline.py           # 可复用统计函数库（NumPy/SciPy/pandas）
│   └── README.md                   # 依赖、安装、函数清单
└── examples/
    ├── minimal-example.md          # 最小调用示例（示意输出已标明）
    ├── example_synthetic_iris.md   # 合成 iris 完整示例说明
    └── example_synthetic_iris.py   # 可运行示例（数据为合成，非正式答案）
```

## 调用方式

平台将本目录安装为 `/skills/weekly-skill` 后，Agent 在遇到统计类任务时按
`SKILL.md` 执行；执行时可导入两个工具库：

```python
import sys
sys.path.insert(0, "/skills/weekly-skill")
sys.path.insert(0, "/skills/weekly-skill/scripts")

import stats_pipeline as sp   # 清洗/审计/比较/相关/回归/效应量/CI
import vizkit as vk           # 质量审计 + 图表选型 + 出版级出图
```

## 输入 / 输出

- **输入**：`/input/case.json` + `task.md`，以及随案例提供的数据文件
  （CSV/TSV/Excel/JSON 或 SQLite 数据库）；`case.json` 中含 `output_contract`。
- **输出**（写入 `/app/output/`）：
  - `result.json`：`case_id` + 全部 `output_contract` 字段 + `status/sources/uncertainty/change_log`；
  - 可读报告（Markdown）、图表（PNG/PDF）、代码与清洗日志、中间结果表。

## 关键方法

- 清洗：去重 → 缺失处理（列表/成对/插补，记录数量）→ 异常识别（IQR/z，先核源再处置）。
- 假设：Shapiro–Wilk（n<50）/ D'Agostino（n≥50）+ QQ 图；Levene(median) 方差齐性。
- 推断：按「独立/配对 × 两组/多组 × 正态/非正态」选择 t/Welch/Mann–Whitney/Wilcoxon/ANOVA/Welch-ANOVA/Kruskal–Wallis/Friedman。
- 相关/回归：Pearson/Spearman + Fisher z 区间；OLS 多元回归（系数、CI、R²/调整 R²、标准化 β）。
- 效应量：d/g、η²/ω²、ε²、r/ρ、Cramér's V、OR，配置信区间。
- 多重比较：Tukey HSD / Games–Howell / Dunn + 校正；内置 BH、Holm 与 `posthoc_pairwise`。
- 解读：p + 效应量 + CI 三者联动，区分统计显著与实际意义。

## 依赖与版本

- Python ≥ 3.10
- numpy ≥ 1.24、scipy ≥ 1.10、pandas ≥ 2.0、matplotlib ≥ 3.7
- 安装：`python -m pip install numpy scipy pandas matplotlib`
- 无 statsmodels / pingouin / sklearn 依赖；缺失时用内置等价路径（`posthoc_pairwise`、自实现 BH/Holm）。

## 适用边界与限制

- 适用：二维表数据的两组/多组比较、相关/回归、描述统计与解释。
- 不适用：实验方案设计、样本量估算、生存分析、多层/纵向模型、贝叶斯建模、论文写作。
- 样本量不足、组内方差为 0、缺失比例过高、单位不明、共线性严重、数据库连接失败时，
  显式标记为 `partial/failed` 并说明，不硬算、不伪造。

## 自查方法

换一台机器，用提交包中的 `scripts/stats_pipeline.py`、`vizkit.py`、相同数据与相同
随机种子重跑，能否得到同一组数字；每个 `result.json` 字段能否定位到代码与中间表。

## 最小示例

```bash
python examples/example_synthetic_iris.py ./example_out
```

（合成数据，仅演示接口与流程；正式案例结果由平台按实际数据生成。）

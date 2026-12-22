# 科研多步骤数据分析 Skill（multistep-scientific-data-analysis）

把「原始数据表 → 可交回的报告」做成一条可复跑、可逐字段复核的流水线：导入 → 字段对齐 →
清洗 → 描述统计 → 假设检验 → 图表 → 报告回填。核心原则：**每一步记录规则、受影响行数与
before→after，任何数字都能回到数据行**，缺失/异常/失败不静默、不编造。

## 一句话用法

```bash
python3 /skills/weekly-skill/scripts/analyze.py --input /input --work /app/work --output /app/output \
  && python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

输入：`/input/case.json`（含 `case_id`、数据文件路径、可选数据字典/`output_contract`/列角色）
与数据文件（CSV/TSV/JSON/Excel/SQLite）。输出：`/app/output/result.json` + 清洗表 + 原始快照 +
图（PDF/PNG）+ `report.md`。

## 目录

- `SKILL.md` — 主指令（调用方式、流程、异常、自检、最小示例）
- `scripts/analyze.py` — 确定性全流程入口（单命令）
- `scripts/contract.py` — result.json 契约校验/归一
- `references/output-contract.md` — result.json 字段语义
- `references/method-selection.md` — 统计方法选择与假设校验
- `references/chart-guide.md` — 图表选型与规范
- `references/data-dictionary.md` — 数据字典/字段对齐/缺异常重复语义
- `examples/` — 最小调用示例（合成数据，标注示例）

## 关键方法

- **列类型推断**：数值列（≥50% 可解析）；整数低基数（≤15 唯一值且全整数）归为分类，
  避免把 1/2/3 的类别标签当连续预测变量。
- **清洗不静默**：缺失哨兵标记（不填补）；重复行报告（无重复录入语义不删）；
  异常 IQR 1.5× 只标记（不盖帽/不删），全部写进 change_log。
- **统计先判前提**：Shapiro 正态性；两组 Welch t / Mann-Whitney；≥3 组 Levene + ANOVA
  或 Kruskal-Wallis + 事后 Bonferroni；相关 Pearson+Spearman；回归 OLS 报 R²/调整 R²/系数 SE/t/p/F。
  每个检验给检验名、统计量、p、效应量（Cohen's d / η²）。
- **图与数字同源**：图全部由清洗表生成，报告数字由 result.json 回填，可回算。

## 依赖与降级

必需 Python 3.10+ / numpy；scipy（p 值/Shapiro/ANOVA/Kruskal）、pandas（Excel）、
matplotlib（图）可选。缺 scipy 时脚本用 numpy 版 Welch t 并明确写「未执行（缺 scipy）」，
绝不编造 p 值；缺 matplotlib 时图留空并在 result 说明。评测环境 `scientific-python` 通常全齐。

## 适用与不适用

适用：列式科研数据（连续/分类/有序）的清洗、描述统计、组间差异、相关、线性回归、
可视化与报告；CSV/TSV/JSON/Excel/SQLite 输入。
不适用：图像/地理/体数据等非表格数据的专门渲染；超出数据证据的统计建模创新；
配对/重复测量设计（需人工显式指定，脚本不自动猜测）。

## 复现与验证

```bash
python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

退出码 0 且无 `PROBLEM` 即通过。所有数字可在清洗表与 result.json 中复算，运行时版本
（python/numpy/pandas/scipy/matplotlib）写入 `runtime` 块。

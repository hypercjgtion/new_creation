# 科研多步骤数据分析 Skill — 提交说明

## 一、好任务

科研人员交给 Agent 的往往不是一道干净编程题，而是一批原始表格加一句需求：这份实验记录里
缺失值和重复记录怎么处理、几个分组之间有没有差异、结果该画成什么图、最后能不能给一份能
放进组会材料的说明。这条链的每一步都依赖上一步的产物：列角色判错、缺失被静默丢弃、异常
被无脑 3σ 删除、统计检验不看前提、图上数字与数据对不上，任何一处口径走偏，后面的数字和
图形就整体失真。

本题要求做一个可被 Agent 调用的 Skill，把「数据导入 → 字段对齐 → 清洗 → 描述统计 →
假设检验 → 可视化 → 报告回填」这条真实、高频、可检查的多步分析链做成可复跑、可复核的
最小成果。核心难点不是"会算某个统计量"，而是**让每一步都有规则、有行数、有 before→after，
让报告里的每个数字都能回到数据行**。

## 二、好作品

方案是一套「确定性脚本 + 契约校验器 + 方法判据」的组合，评测环境里一条命令完成全链：

```bash
python3 /skills/weekly-skill/scripts/analyze.py --input /input --work /app/work --output /app/output \
  && python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

关键流程：

1. **导入与字段对齐**：读 CSV/TSV/JSON/Excel/SQLite（自动编码/分隔符），推断列类型；整数
   低基数列归为分类，避免把 1/2/3 的类别标签当连续预测变量；按列名/别名匹配标签与目标列。
2. **清洗（不静默）**：缺失哨兵标记（不填补）、重复行报告（无重复录入语义不删）、异常
   IQR 1.5× 只标记（不盖帽/不删），每步写规则、受影响行数与 before→after，产出清洗表 + 原始快照。
3. **统计（先判前提）**：Shapiro 正态性；两组 Welch t / Mann-Whitney；≥3 组 Levene + ANOVA
   或 Kruskal-Wallis + 事后 Bonferroni；相关 Pearson+Spearman；回归 OLS 报 R²/调整 R²/系数
   SE/t/p/F。每个检验给检验名、统计量、p、效应量（Cohen's d / η²）。
4. **可视化与报告**：相关热图、组间箱线、散点、直方图（PDF+PNG），图与数字同源；
   `report.md` 由 result.json 回填，可回算。

输入：`/input/case.json`（case_id、数据文件、可选数据字典/`output_contract`/列角色）与数据文件。
输出：`/app/output/result.json`（含 `case_id` + 契约全字段 + `descriptive/tests/regression/
figures/quality_evidence/exceptions/uncertainty/sources/changes/runtime`）、清洗表、原始快照、
图、报告。适用边界与限制见 `README.md`。

## 三、好效果

- **正确性**：统计函数在合成回归数据（n=200）上恢复真实系数（cement 0.024≈0.02、age 0.051≈0.05），
  R² 与相关系数与已知数据形态一致；分组案例正确识别 species 三组（各 50）并对 4 个数值特征逐一检验。
- **可核验性**：清洗规则、受影响行数、检验名/统计量/p/效应量全部落进 result.json；`contract.py`
  机械校验字段齐备；清洗表与原始快照并存，任何数字可复算。
- **增益可验证**：单命令跑通全链（导入→统计→图→报告），相比"逐条读数据、手工重算、只留一张
  截图"的基础 Agent，端到端请求数降到 1–2 次，且过程留痕、失败可定位。
- **诚实性**：scipy 缺失时明确写「未执行（缺 scipy）」并降级到 numpy 版，绝不编造 p 值；
  缺失/异常/查询失败逐条列入 exceptions，不静默、不掩盖。

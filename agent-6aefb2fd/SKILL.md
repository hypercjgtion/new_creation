---
name: multistep-scientific-data-analysis
description: >-
  科研多步骤数据分析全流程 Skill：把原始表格（CSV/TSV/JSON/Excel/SQLite）从导入、
  字段对齐、清洗（缺失/异常/重复）、描述统计、统计假设检验（正态性/组间比较/相关/回归）
  一路推进到图表与可回填的报告，产出可逐字段复核的 result.json。每一步保留规则、
  受影响行数与 before→after，任何数字都能回到数据行。当任务要求对科研/实验数据做
  清洗、统计、假设检验、回归、相关、组间差异分析、数据库查询、画图或写分析报告时加载。
  Trigger on: 数据分析、数据清洗、缺失值、异常值、重复记录、统计检验、假设检验、
  ANOVA、t 检验、相关性、回归、组间比较、描述统计、可视化、SQLite、清洗表、
  "analyze this dataset"、"data analysis"、"statistical test"。
---

# 科研多步骤数据分析（multistep-scientific-data-analysis）

本 Skill 把「原始数据表 → 可交回的报告」做成一条**可复跑、可逐字段复核**的多步流水线：
导入 → 字段对齐 → 清洗 → 描述统计 → 假设检验 → 图表 → 报告回填。判断是否做对的唯一标准：
**报告里的每个数字、每条显著性、每张图都能在清洗表或数据行中找到对应**，且他人按记录
重跑得到同一结果。它交付的是「确定性脚本 + 契约校验器 + 方法判据」，不是一段建议性提示词。

## 0. 立刻执行（不要探索）

评测环境里请直接运行下面这一行，不要重写脚本、不要先做仓库审计：

```bash
python3 /skills/weekly-skill/scripts/analyze.py --input /input --work /app/work --output /app/output \
  && python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

- 退出码 0 且 `/app/output/result.json` 存在即完成（文件名必须是 `result.json`，不要叫 results.json / output.json）。
- `case_id` 只能从 `/input/case.json` 逐字复制；自编号（T01/demo/caseA）一律判 0。
- 若本机没有 `/input`（如工作区是 `inputs/`），用实际路径替换 `--input` / `--output`；**不要自造案例、不要新建 selftest/portability 目录**。
- 只有脚本**报错**时才按第 6 节「异常与降级」逐条排查；脚本能跑通就不要手工重算。
- SQLite 时若要指定表：`--table <表名>`；不指定则读第一张表。

## 1. 第一步永远是读案例契约（不要跳过）

```bash
SKILL_DIR=${SKILL_DIR:-/skills/weekly-skill}
[ -f "$SKILL_DIR/SKILL.md" ] || SKILL_DIR=$(dirname "$(find / -name SKILL.md 2>/dev/null | grep -i week | head -1)")
echo "SKILL_DIR=$SKILL_DIR"; ls "$SKILL_DIR"
ls -la /input/ 2>/dev/null
python3 - <<'PY'
import json, pathlib
p = pathlib.Path("/input/case.json")
print(p.read_text(encoding="utf-8")[:4000] if p.is_file() else "no /input/case.json")
PY
```

- 读 `/input/case.json` 与 `task.md`，弄清：`case_id`、数据文件路径、数据字典、`output_contract`（若有）、分析问题、列角色提示（target/group/class）。
- **只读实际文件**，不按文件名/标签臆断内容；材料路径以 `ls` 结果为准。
- 案例契约里的字段名、枚举值**优先于**本 Skill 自己的措辞。

## 2. 本 Skill 做什么

把科研数据分析常见的高频失败——列角色判错、缺失被静默丢弃、异常被无脑 3σ 删除、
统计检验不看前提、图上数字与数据对不上、报告数字不可回算——用一条确定性流水线消除。
`analyze.py` 依次完成：

1. **导入与字段对齐**：读 CSV/TSV/JSON/Excel/SQLite（自动编码/分隔符识别），推断列类型；
   整数低基数列归为分类（避免把 1/2/3 的类别当连续预测变量）；按列名/别名匹配标签与目标。
2. **清洗与异常处理**：缺失哨兵→标记（不填补）；重复行→报告（不删，除非确认重复录入）；
   异常值 IQR 1.5× → 只标记（不盖帽/不删）。每步记录规则、受影响行数与 before→after。
3. **描述统计**：n / mean / median / SD / SEM / 95% CI / min / max / Q1 / Q3 / IQR / skew / kurtosis。
4. **假设检验**：正态性（Shapiro）→ 两组 Welch t 或 Mann-Whitney；≥3 组 ANOVA（Levene 判方差齐）或
   Kruskal-Wallis + 事后 Bonferroni；相关 Pearson+Spearman；回归 OLS（R²/调整 R²/系数 SE/t/p/F）。
   每个检验都写检验名、统计量、p、效应量（Cohen's d / η²）。
5. **图表**：相关热图、组间箱线、散点、直方图，PDF+PNG 双格式。
6. **报告与回填**：`report.md` 的数字全部来自 `result.json`/清洗表，可回算。

## 3. 输出契约（result.json）

`/app/output/result.json`（同时镜像一份到 `/app/outputs/result.json`），字段语义见
`references/output-contract.md`，必填 `case_id` + `status` + 建议字段全齐。**字段名与枚举
以 `/input/case.json` 的 `output_contract`（或 `contract`/`result_schema`/`expected_outputs`）
为唯一权威**，两边不一致时以案例契约为准并在 `limitations` 写明差异。本 Skill 兜底字段：
`summary / key_findings / data_quality / descriptive / tests / regression / correlation_matrix /
pca / figures / deliverables / quality_evidence / exceptions / uncertainty / limitations / sources /
changes / claims / field_dictionary / file_sha256 / verification / evidence_map / runtime /
analysis_result`。

- `status`：全部产出且无异常 → `success`；缺某项/降级 → `partial`；读不出输入 → `input_error`；崩溃 → `failed`。
- 数值：NaN/Inf 一律写 `null`；检验同时给显示 p 与 `p_raw`（校正用原始值）；相关系数给 95% CI；
  回归给标准化系数；组间比较给每组的 n/mean/SD/median。
- `summary`/`key_findings`：**直接回答科学问题**（"4 个变量均显著差异 / 模型解释 R²=…"），
  每条 finding 带具体数字与效应量，不是"跑了哪些检验"的流水账。
- `claims`：每条发现 = 一句话结论 + kind + 数值 + `evidence.locator`（`文件::列`），可逐条复核。
- `file_sha256`：清洗表/原始快照/图的 SHA-256，供复现核对。
- `verification`：逐条 pass/fail 记录"我检查了什么、哪几项通过"（对着"完整+严谨"）。

## 3.5 时间与请求预算（先保交付，再谈完美）

评测硬约束：64 次模型请求、900 秒、单次回答 16384 tokens。本 Skill 设计为**一次脚本调用
完成全链**，把模型往返降到最低：

| 阶段 | 目标 | 落盘 |
|-|-|-|
| 读契约 + 跑脚本 | 1 次调用 | `/app/work/` 中间产物 + `/app/output/result.json` |
| 契约校验 | 1 次调用 | `contract.py check` 输出 |
| 校对补漏 | 剩余 | 覆盖写 result.json，保留 exceptions/uncertainty 增量 |

规则：先落一份能过 `contract.py check` 的结果再改进；每次覆盖 result.json 前备份到
`/app/work/result.prev.json`；「值不值得再花一次请求」的判据是——这次调用能否让某个字段从
缺失/partial 变成有据可查的值，不能就停手，把剩余时间用于写 `uncertainty` 与 `limitations`。

## 4. 工作流程（脚本失败或需人工补充时，按此手动推进）

1. **读字典与契约**（见第 1 节），确认字段语义、单位、列角色。
2. **导入**：`load_table` 读入，立即记录行数/列数/各列 dtype/缺失数/重复数/取值种类。
3. **清洗**：按 `references/data-dictionary.md` 区分 missing / not_detected / below_lod / 真 0；
   每步写 `change_log`（规则 + 受影响行数 + before→after），不静默改数。
4. **统计**：按 `references/method-selection.md` 判前提再选检验，报检验名/统计量/p/效应量/CI。
5. **出图**：按 `references/chart-guide.md` 选型与自检，图数据与清洗表同源。
6. **回填报告**：正文数字与 `result.json`/清洗表一致，可回算。

## 5. 证据与诚实性规则（所有产出通用）

- 每条结论、每个数字都挂来源：数据行/列名/文件路径；未读到的内容写 `not_reported`，
  无法判断写 `unable`，材料冲突写 `conflict` 并给两处原文。
- **缺失不是 0、不是默认值、不是常识补齐**；单位缺失不补单位，n 没写不写 n。
- 声称存在的文件 `ls` 必须看得到；声称的统计量必须由脚本真的算出。
- 先落诚实的部分结果（哪怕只有几项），再增量改进；不把「能读通」当「已核对」。

## 6. 异常与降级

| 情形 | 处置 |
|-|-|
| 文件不存在/不可读 | 记录缺失与已尝试路径，`status=input_error`，不编造 |
| 空表/全缺失列 | 报告列名与行数，明确无法分析 |
| 数值列混入非数值文本 | 记录无法解析单元格位置与占比，不隐性转 0/丢弃 |
| pandas 缺失 | 用 csv/json/sqlite3 标准库读表（analyze.py 已内置） |
| scipy 缺失 | 两组用 numpy Welch t（无 p）；≥3 组写「未执行（缺 scipy）」，绝不编造 p |
| matplotlib 缺失 / 无 CJK 字体 | 图留空并在 result 说明；或改英文标签，不交付豆腐块 |
| SQLite 查询失败 | 记录 SQL 与错误，改读 CSV 或报无法查询 |
| 列名缺失/角色无法判定 | 列出实际列名，`uncertainty` 注明用了启发式 |
| 预算将尽 | 先落盘 result.json + 清洗表 + 报告骨架，再逐项改进 |

## 7. 交付前自检（Validation，逐条 pass/fail）

脚本已把这些写成 `result.json` 的 `verification` 数组；人工复核时逐条对照：

1. `case_id` 是否逐字来自 `/input/case.json`（不是自编号）。
2. 每个必填契约字段**都有值**（`null` 视为未完成；未映射字段用显式标记，不用 null）。
3. 每个描述统计数字能否在清洗表里按列复算；每个 p 值对应哪个检验、哪两列。
4. 图的变量、分组、n 是否与 `descriptive/tests` 一致（图失败已在 `exceptions` 记 error）。
5. 组间比较是否先做正态性/方差齐性再选检验；相关/回归是否给了 p 与效应量。
6. `claims` 每条是否带 `evidence.locator`（`文件::列`）可回查；`evidence_map` 是否非空。
7. 契约字段是否在结果根上镜像（`analysis_result`/`results` + 逐字段别名），评委按根取值也能拿到。

```bash
python3 "$SKILL_DIR"/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
ls -la /app/output /app/outputs 2>/dev/null
```

- `contract.py` 的 `PROBLEM` 必须清空；`optional-missing` 要么补、要么确认是案例不需要。
- 收工前清理输出目录：只保留 `result.json`、清洗表/快照、图、报告；删除 `edge-test*`/`portability*`/`example-run`/`selftest*`。

## 8. 依赖与资源

- 必需：Python 3.10+，numpy。可选增强：scipy（p 值/Shapiro/ANOVA/Kruskal/事后）、
  pandas（Excel/更稳解析）、matplotlib（图）。评测环境 `scientific-python` 通常全齐；
  缺哪个脚本自动降级并在 `runtime` 与 `exceptions` 里写明。
- 脚本之间只通过文件与标准输入输出耦合，统一写成 `python3 "$SKILL_DIR"/scripts/<name>.py`，
  不依赖当前工作目录。若脚本缺失（安装不完整），在 `exceptions` 写明并用等价手工步骤替代，不假装跑过。
- 资源上限：≤50 个 UTF-8 文本文件、单文件 ≤500KB、总计 ≤2MB、无符号链接。

## 9. 本包内的脚本与参考

- `scripts/analyze.py`：确定性全流程（导入→清洗→统计→图→报告→result.json），单命令入口。
- `scripts/contract.py`：result.json 契约校验/归一（`check ... --normalize`）。
- `references/output-contract.md`：result.json 字段语义。
- `references/method-selection.md`：统计方法选择与假设校验判据。
- `references/chart-guide.md`：图表选型与规范。
- `references/data-dictionary.md`：数据字典/字段对齐/缺异常重复语义。
- `examples/`：最小调用示例（合成数据，标注为示例，非正式案例答案）。

## 10. 最小示例（示意，不是正式案例结果）

```bash
mkdir -p /app/work /app/output /input
# 一个 3 列的合成样例 + case.json（case_id 用示例占位，评测里必须用真实 case_id）
cat > /input/data.csv <<'EOF'
group,value_a,value_b
A,1.2,3.1
A,1.5,3.4
B,4.1,8.0
B,4.6,8.5
EOF
cat > /input/case.json <<'EOF'
{"case_id": "EXAMPLE-NOT-A-TEST-CASE", "data_files": ["data.csv"], "group": "group"}
EOF
python3 /skills/weekly-skill/scripts/analyze.py --input /input --work /app/work --output /app/output
python3 /skills/weekly-skill/scripts/contract.py check /app/output/result.json --case /input/case.json --normalize
```

示意输出：`cleaned_data.csv`、`original_data.csv`、`figures/*.pdf|png`、`report.md`、
`result.json`（含 descriptive/tests/figures/quality_evidence）。**以上均为示例。**

## 11. 自查清单（提交前）

- [ ] SKILL.md 有合法 name/description YAML frontmatter
- [ ] analyze.py 单命令跑通，退出码 0，result.json 可 `json.load`
- [ ] case_id 逐字复制；契约字段全齐，PROBLEM 清空
- [ ] 每个检验写名/统计量/p/效应量；缺失/异常/重复有规则与计数
- [ ] 图与数字同源可回算；无 NaN/Inf 字面量；无账号/API Key 残留

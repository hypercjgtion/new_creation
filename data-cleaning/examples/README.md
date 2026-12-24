# 最小调用示例（合成数据，仅演示接口与流程）

> 本目录是**示意示例**，用合成数据演示 Skill 的调用方式与输出结构，**不是**任何正式案例的答案或测评结果。正式测评由平台用 3 个固定案例运行。

## 输入

- `input/data.csv`：一张带人为注入故障的汇总表（8 行 × 7 列），包含：
  - 缺失哨兵 `-999`、空值、`ND`、`<0.5`；
  - 一条完全重复（S-001）、一条近似重复（`s-003`/`crp ` 与 `S-003`/`CRP`）；
  - 单位不一致（ng/mL 需换算为 mg/L）；
  - 超 QC 范围（浓度 150000 ng/mL、检出率 120%、样本量 0）。
- `input/rules.json`：数据字典 + 单位/QC 规则 + 主键（与 `reference/rules_config.example.json` 同结构）。

## 调用方式

```bash
# 方式一：已按数据字典/规则写好 rules.json（本示例）
python reference/clean_pipeline.py --config input/rules.json --input input/data.csv --output output/

# 方式二：直接由 /input/case.json 自动定位数据与字典并驱动（正式案例推荐）
python reference/run_case.py --input /input --work /app/work --output /app/output
```

## 示意输出（示例）

`cleaned_table.csv`（清洗后 6 行，去重 2 条；浓度已统一为 mg/L；`<0.5 ng/mL` → `<0.0005 mg/L`）：

```
sample_id,group,analyte,concentration_mg/L,detection_rate_%,n,note
S-001,对照组,CRP,0.0125,95.0,30,正常
S-002,处理组,CRP,0.00045,88.0,28,
S-003,处理组,CRP,0.0078,92.0,25,
S-004,对照组,IL-6,<0.0005,60.0,30,低于检出限
S-005,处理组,IL-6,150.0,120.0,0,异常高值待复核
S-006,对照组,TNF-α,0.00321,45.0,,加样量偏少
```

`quality_report.md` 的「统计口径」：缺失 5 · 未检出 1 · 低于检出限 1 · 超范围 3（与结果表逐行统计一致）。

其余输出（全部文本）：`original_snapshot.csv`（原始快照）、`change_log.jsonl`（逐条 before/after/规则/理由）、`issues.json`（字段级问题清单）、`rules_applied.json`（规则回显）、`field_dictionary.json`（字段字典：类型/单位/角色）、`statistical_assumptions.json`（分组样本量、剔除行、缺失保留口径）、`run_log.txt`、`result.json`。

**图表**：`clean_pipeline.py` 在运行时从清洗后记录生成图表（数值字段 → 分组箱线图/直方图，分类字段 → 计数条形图），并把图表选择依据写进 `result.json.chart_selection`。本示例目录**只提交文本**，PNG 图属于运行时二进制产物，不在提交包内。

## 复跑方式

删除 `output/` 后重跑上述命令即可得到一致结果（流水线无随机性，不依赖 pandas）。

# result.json 字段约定

`result.json` 是每个案例的最终结果清单，放在 `/app/output/result.json`。它必须：
- 能被 `json.load` 正常解析；
- 包含 `case_id`（从 `/input/case.json` 原样复制）；
- 包含 case.json 中 `output_contract` 声明的**全部字段**（字段名与类型以 case.json 为准）。

## 基础字段（本 Skill 统一输出）

```json
{
  "case_id": "case 标识，原样来自 case.json",
  "status": "success | partial | failed",
  "cleaned_table": "cleaned_table.csv",
  "original_snapshot": "original_snapshot.csv",
  "quality_report": "quality_report.md",
  "change_log": "change_log.jsonl",
  "issues": "issues.json",
  "rules_applied": "rules_applied.json",
  "field_dictionary": { "字段": {"inferred_type": "类型", "declared": "语义", "unit": "单位", "role": "key|target|feature"} },
  "statistical_assumptions": { "no_imputation": true, "group_field": "…", "group_sizes": {}, "records_after_cleaning": 0, "duplicate_groups_merged": 0, "out_of_range_flags": 0, "missing_preserved": 0 },
  "figures": [ {"id": "…", "file": "figure_01_boxplot.png", "type": "boxplot|histogram|bar", "field": "…", "n": 0, "groups": []} ],
  "chart_selection": { "字段": {"type": "…", "rationale": "…"} },
  "summary": {
    "input_rows": 0, "output_rows": 0, "changes": 0,
    "missing": 0, "not_detected": 0, "below_lod": 0, "out_of_range": 0
  },
  "sources": ["输入文件路径"],
  "uncertainty": ["无法判定/待人工确认的事项，逐条说明"],
  "change_records": ["关键变更的摘要（详情见 change_log.jsonl）"],
  "file_sha256": { "cleaned_table.csv": "sha256:…" },
  "run_id": "运行标识（UTC 时间戳或哈希）"
}
```

> 说明：`field_dictionary` 对应题面「数据库字段」——字段类型、单位、值域与角色（key/target/feature）；`statistical_assumptions` 对应「统计假设所依赖的记录」——只记录分组样本量、剔除行与缺失保留口径，**不推断总体统计**；`figures`/`chart_selection` 对应「图表选择」——图表与「数据形态→图型」的选择依据，图只做可视化不做推断。

## 与 output_contract 的关系

- case.json 中的 `output_contract` 是评分器要读取的字段清单。逐字段读取其名称与类型，并把本案例的实际结果填入这些字段。
- 若 `output_contract` 要求图表/代码/清洗表路径，用 `/app/output` 下的相对路径指向真实生成的文件，禁止引用不存在的路径。
- 若某字段无法完成，填入显式状态（如 `null` + 在 `uncertainty` 中说明原因），不要省略该字段，也不要编造数值。

## 诚实性

- `status=partial` 或 `failed` 时，必须写明限制（哪一步失败、缺少什么、影响哪些结论），这是合法交付，不是扣分项；伪造成功或编造缺失数据才是。
- 所有数值、结构、操作结果都来自实际运行的脚本与文件；禁止凭空填写统计量或评分。

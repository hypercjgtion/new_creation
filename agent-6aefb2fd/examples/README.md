# 最小调用示例（示意，不是正式案例答案）

本目录给出一组**合成**输入与示意输出，用于说明接口与完整使用流程；`case_id` 用
`EXAMPLE-NOT-A-TEST-CASE` 占位，评测中必须从 `/input/case.json` 逐字复制真实 id。

## 运行

```bash
python3 /skills/weekly-skill/scripts/analyze.py \
  --input examples/example_case_dir --work /tmp/example_work --output /tmp/example_out \
  && python3 /skills/weekly-skill/scripts/contract.py check /tmp/example_out/result.json \
     --case examples/example_case_dir/case.json --normalize
```

## 输入

- `example_case_dir/case.json`：case_id、数据文件、分组列提示。
- `example_case_dir/data.csv`：3 列合成数据（1 个分类分组列 + 2 个数值列）。

## 输出（示意）

- `cleaned_data.csv`、`original_data.csv`
- `figures/*.pdf|png`（相关热图/箱线/直方图，若 matplotlib 可用）
- `report.md`
- `result.json`（含 descriptive/tests/figures/quality_evidence/…；`example_result.json` 为示意节选）

以上输出均标注为示例，不冒充正式案例结果。

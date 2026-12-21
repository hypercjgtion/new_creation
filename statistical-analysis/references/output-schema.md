# result.json 输出契约与写作模板

## 1. 从 /input/case.json 读取契约

每个案例的 `/input/case.json` 中会有 `output_contract`（或类似字段）定义必须返回的字段。逐字段回填，字段名与类型**原样保留**；数值填实际计算值，无法计算填 `null` 并在 `uncertainty` 说明。禁止编造、禁止静默省略。

## 2. result.json 顶层结构（示例）

```json
{
  "case_id": "<从 case.json 读取>",
  "status": "success | partial | failed",
  "<output_contract 字段>": "<实际计算值，逐字段>",
  "summary": {
    "research_question": "……",
    "main_finding": "……（含 p、效应量、CI）"
  },
  "sources": {
    "data_file": "……",
    "data_dict": "……",
    "code": "……",
    "sha256": "……"
  },
  "uncertainty": [
    "……（假设未满足/缺失/异常/单位不明，逐条）"
  ],
  "change_log": [
    "……（清洗与重算记录，逐条）"
  ]
}
```

## 3. 状态定义

- `success`：契约字段全部可计算，假设可判定，结论可用。
- `partial`：部分完成；列出已完成项与缺失项及原因。
- `failed`：无法完成；记录失败命令/报错与可执行建议。

## 4. 可读报告结构（Markdown）

1. 研究问题与数据字典（字段口径表）；
2. 清洗说明（规则 + 数量）；
3. 描述统计表；
4. 假设检验结果；
5. 推断统计（方法、统计量、df、p、效应量、CI）；
6. 图表（引用图片路径）；
7. 结果解释（显著 vs 实际意义、限制、人工确认点）；
8. 复现信息（代码路径、版本、种子）。

## 5. 字段回填自检

- 每个 `output_contract` 字段都有值或显式 `null` + 说明；
- 每个数字都能在代码/中间表中定位；
- 单位、口径、n 与清洗日志一致；
- 无账号凭证、无 API Key、无二进制文档。

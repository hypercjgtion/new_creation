# 数据质量报告

- 生成时间: 2026-12-24T10:06:12Z
- 输入: 8 行 × 7 列（分隔符 `,`, 编码 `utf-8-sig`）
- 输出: 6 行（清洗后）

## 字段级问题清单

| 记录 | 字段 | 类型 | 原始值/数值 | 处置 |
|-|-|-|-|-|
| 4 | note | missing |  | flag_no_impute |
| 5 | concentration | missing | -999 | flag_no_impute |
| 5 | detection_rate | not_detected | ND | flag_keep |
| 5 | note | missing |  | flag_no_impute |
| 6 | note | missing |  | flag_no_impute |
| 7 | concentration | below_lod | ('<', 0.0005) | flag_keep_as_lod |
| 8 | concentration | out_of_range | 150.0 | flag_keep_justify |
| 8 | detection_rate | out_of_range | 120.0 | flag_keep_justify |
| 8 | n | out_of_range | 0 | flag_keep_justify |
| 9 | n | missing |  | flag_no_impute |

## 变更记录（共 9 条）

| 记录 | 字段 | 类型 | 前 | 后 | 规则 | 理由 |
|-|-|-|-|-|-|-|
| 2 | concentration | unit_conversion | {'value': 12.5, 'unit': 'ng/mL'} | {'value': 0.0125, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 3 | concentration | unit_conversion | {'value': 12.5, 'unit': 'ng/mL'} | {'value': 0.0125, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 4 | concentration | unit_conversion | {'value': 0.45, 'unit': 'ng/mL'} | {'value': 0.00045, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 6 | concentration | unit_conversion | {'value': 7.8, 'unit': 'ng/mL'} | {'value': 0.0078, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 7 | concentration | unit_conversion | {'value': '<0.5', 'unit': 'ng/mL'} | {'value': '<0.0005', 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 8 | concentration | unit_conversion | {'value': 150000.0, 'unit': 'ng/mL'} | {'value': 150.0, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 9 | concentration | unit_conversion | {'value': 3.21, 'unit': 'ng/mL'} | {'value': 0.00321, 'unit': 'mg/L'} | convert ng/mL->mg/L factor=0.001 | dictionary unit rule |
| 3 | sample_id|analyte | duplicate_drop | {'sample_id': 'S-001', 'group': '对照组', 'analyte': 'CRP', 'concentration': 0.0125, 'detection_rate': 95.0, 'n': 30, 'note': '正常'} | None | near-duplicate primary key | drop duplicate (keep earlier/more complete) |
| 5 | sample_id|analyte | duplicate_drop | {'sample_id': 's-003', 'group': '处理组', 'analyte': 'crp ', 'concentration': None, 'detection_rate': None, 'n': 25, 'note': None} | {'sample_id': 'S-003', 'group': '处理组', 'analyte': 'CRP', 'concentration': 0.0078, 'detection_rate': 92.0, 'n': 25, 'note': None} | near-duplicate primary key | keep more complete record |

## 统计口径

- 缺失 5 · 未检出 1 · 低于检出限 1 · 超范围 3
- 本报告所有数字均由清洗后结果表直接统计生成，与结果表一致。
- 缺失/未检出/低于检出限 均保留原语义，未作填补；未推断任何总体统计量。
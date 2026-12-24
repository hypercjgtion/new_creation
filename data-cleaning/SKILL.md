---
name: scientific-data-cleaning
description: 科研数据清洗与处理。当任务要求对科研数据（发布文献汇总表的转录、数据字典、每指标单位/质控规则、清洗工单）完成缺失值、异常值、重复记录、格式/编码与单位转换、数据质量报告，并交付可复核、可复跑的清洗结果时使用。先读数据字典再定规则，缺失只标记不填补，异常只按 QC 边界打标不造数，不推断总体统计。
---

# 科研数据清洗与处理

本 Skill 把科研数据清洗做成一条**可复跑、可逐字段核对**的流水线：**读契约 → 建规则 → 无损解析 → 逐字段清洗 → 生成报告 → 自检 → 落盘留痕**。面向「发布文献汇总表的转录 + 注入的存储/编码故障 + 数据字典 + 每指标单位/质控规则 + 清洗工单」这类固定案例。

核心引擎为 `reference/clean_pipeline.py`（配置驱动、仅依赖标准库）；`reference/run_case.py` 是读 `/input/case.json` 自动定位数据与字典、推断字段级规则并驱动的入口；结果契约见 `reference/result_schema.md`；规则配置模板见 `reference/rules_config.example.json`；报告模板见 `templates/quality_report.md`；自检脚本为 `scripts/check_result.py`；完整调用示例见 `examples/`。

引擎输出覆盖题面要求的全部方面：**五类清洗**（缺失/异常/重复/格式与单位/质量报告）+ **可视化与图表选择**（`figures` + `chart_selection`）+ **统计假设所依赖的记录**（`statistical_assumptions`：分组样本量、剔除行、缺失保留口径）+ **数据库字段与跨表主键对齐**（`field_dictionary` 记录类型/单位/角色 key-target-feature；多表时 `cross_table_alignment` 报告共享主键/值冲突/仅单表出现的主键）+ **可复核证据**（`file_sha256`、`change_log.jsonl`、`run_log.txt` 含 python/numpy/matplotlib 版本）。

## 1. 硬性红线（违反即失分）

1. **先读数据字典**，禁止凭列名或领域标签猜字段语义、单位、量纲。
2. **不推断总体统计**（这些是汇总表，不是原始实验记录）：不均值填补、不做总体参数估计。
3. **不擅自填补缺失/无效值**：缺失、未检出(ND)、低于检出限(<LOD)、真值 0 四者严格区分，只标记不填补。
4. **不静默修改**：每条改动记 `before / after / rule / reason / record`（写进 `change_log.jsonl`）。
5. **不覆盖原文件**：先在工作目录处理，原输入只读。
6. **报告数字与结果表一致**：质量报告的每个计数都由清洗后的 records 直接统计，不手写。
7. **失败如实说明**：单位不明、主键冲突、编码不可判、文件损坏时，标 `status`/`warnings`/`uncertainty`，绝不伪造。

## 2. 输入与运行时路径

用 `ls -R /input` 盘点实际文件（**不要**凭标签假设内容）。至少定位：

- `/input/case.json`：`case_id`（result.json 必须**逐字回填**）、数据/字典/规则/工单路径、`output_contract`（result.json 的字段权威来源）。
- `/input/task.md`：通用题面。
- 数据字典（字段 → 语义、类型、单位、允许范围、缺失码、是否主键）。
- 每指标单位/质控规则（单位、换算、物理/QC 上下限、检出限）。
- 清洗工单（本案例要求的具体步骤与完成标准）。
- 数据表文件（可能带编码乱码、错分隔符、BOM、科学计数法、文本数值混排）。
- `environment/resources.yaml` 及 `execution-contract`、`interface-example`：**必须读**，确认 result.json 与接口的精确格式；`output_contract` 以 `case.json` 为准。

Skill 安装于 `/skills/weekly-skill`（脚本相对路径以该目录为根）；在 `/app/work` 工作；最终结果写 `/app/output`。

## 3. 总工作流（顺序执行，每步留痕）

### Phase 0 — 读契约
读 `case.json`：提取 `case_id`、`output_contract`（逐条记下字段名与类型）、数据/字典/规则/工单路径。读 `interface-example` 与 `execution-contract`。

### Phase 1 — 构建规则配置 rules.json
把案例的**数据字典 + 单位/质控规则 + 主键 + 输出列**翻译成 `reference/rules_config.example.json` 的配置结构。这是本 Skill 的核心步骤，详见第 4 节。字典缺失的字段显式标 `type:"string"` 并列入 `warnings`，不得猜数值语义。

### Phase 2 — 运行清洗引擎
**优先**用 case 驱动入口（自动定位数据/字典、自动推断字段级规则、自动补全 `output_contract` 字段）：
```bash
python reference/run_case.py --input /input --work /app/work --output /app/output
```
若 case.json 结构不匹配或已手工写好规则，改用：
```bash
python reference/clean_pipeline.py --config <rules.json> --input <data.csv> --output /app/output
```
引擎自动完成：编码/分隔符探测 → 列名对齐字典 → 逐格语义解析（缺失/ND/LOD/百分比/区间/数值）→ 单位换算 → QC 超范围打标 → 主键去重 → 生成清洗表/原始快照/质量报告/变更日志/问题清单/规则回显/字段字典/统计假设记录 → **图表**（数值→分组箱线图/直方图，分类→计数条形图，附图表选择依据）→ result.json。**多表输入**时，`run_case.py` 额外按主键做跨表对齐，报告共享主键、值冲突、仅单表出现的主键（冲突不静默合并，列入待人工确认）。

### Phase 3 — 核对并补全（如需要）
读 `/app/output/` 各产物，逐字段核对：列名是否对齐字典、单位是否换算、缺失/ND/LOD 是否保留原语义、去重是否合理、报告计数是否与 `cleaned_table.csv` 一致。若案例有引擎未覆盖的步骤（按工单），用额外脚本执行并写进 `change_log.jsonl`，**不静默改数据**。

### Phase 4 — 自检
```bash
python scripts/check_result.py --result /app/output/result.json --case /input/case.json --outdir /app/output
```
确保 `case_id` 存在且与 `case.json` 一致、`output_contract` 必填字段齐全、引用的文件真实存在。退出码 0 才算过。

### Phase 5 — 补全 result.json
以 `reference/result_schema.md` 为兜底、`case.json` 的 `output_contract` 为准，确保 result.json 含：`case_id`、`status`、清洗表/快照/报告/变更日志/问题清单路径、`summary`（input_rows/output_rows/changes/missing/not_detected/below_lod/out_of_range）、`figures` + `chart_selection`（图表与选择依据）、`field_dictionary`（字段类型/单位/角色）、`statistical_assumptions`（分组样本量/剔除行/缺失保留口径）、`sources`、`uncertainty`（含 `warnings`）、`change_records`、`file_sha256`、`run_id`。

## 4. 从字典/规则/工单构建 rules.json（核心能力）

配置顶层字段：

| 键 | 含义 | 来源 |
|-|-|-|
| `case_id` | 从 case.json 逐字复制 | case.json |
| `primary_key` | 真实主键字段名列表 | 字典标 is_key 的字段 |
| `output_columns` | 清洗表输出列（规范字段名顺序） | 字典 + 工单 |
| `dictionary` | 规范字段 → spec 的映射 | 字典 + 规则 |

每个 `dictionary[canonical]` 的 spec：

| 键 | 含义 | 必填 |
|-|-|-|
| `aliases` | 该字段在转录表里可能出现的列名写法（含缩写/中文/带单位后缀） | 建议 |
| `type` | `string` / `float` / `integer` / `count` / `percent` | 是 |
| `description` | 语义与量纲（如分母、每克组织） | 是 |
| `source_unit` / `target_unit` / `conversion_factor` / `precision` | 单位换算（因子用精确值，仅最外层按有效位舍入） | 单位不一致时 |
| `range_min` / `range_max` | 物理/QC 上下限 | 规则有则填 |
| `missing_sentinels` / `nd_markers` | 该字段专属缺失哨兵 / 未检出写法 | 是 |
| `on_missing` / `on_nd` / `on_lod` / `on_range_violation` | 处置策略（默认 `flag_no_impute` / `flag_keep_as_nd` / `flag_keep_as_lod` / `flag_keep_justify`） | 建议 |
| `output_name` | 换算后的规范列名（可显式带目标单位） | 可选 |

构建纪律：

- **类型映射**：计数/例数 → `integer`/`count`；检出率 → `percent`；浓度等连续量 → `float`；编号/分组/备注 → `string`。
- **主键**：字典标为主键的字段进 `primary_key`；复合主键按语义顺序排列。
- **单位换算**：把案例规则里的换算关系写成精确 `conversion_factor`（如 ng/mL→mg/L 用 0.001），**不猜摩尔质量**；单位不明时不填 `conversion_factor`，引擎会保留原值并记 `warnings`。
- **缺失码**：把案例实际出现的全部写法（空串、`-999`、`-9999`、`NA`、`—`、全角空格等）列进 `missing_sentinels`；`ND`/`未检出` 等进 `nd_markers`；真值 `0` **不得**列入缺失码。
- 任何 `source=inferred` 的推断都写进 `warnings`/`uncertainty`，不静默使用。

## 5. 五类处理的字段级规则

| 类别 | 判据 | 动作（默认） |
|-|-|-|
| 缺失 | 命中 `missing_sentinels`/空串 | `flag_no_impute`：置 null、保留原始写法、计数，**不填补** |
| 未检出 ND | 命中 `nd_markers` | `flag_keep_as_nd`：保留原写法，**不当 0** |
| 低于检出限 <LOD | `<数值` 模式 | `flag_keep_as_lod`：保留 `<阈值`，阈值可随单位换算 |
| 超范围 | 数值落在 `[range_min, range_max]` 外 | `flag_keep_justify`：打标 + 说明，**默认保留不删行**，除非工单明令剔除 |
| 重复 | 主键规范化后相同（NFKC、大小写、全角、空白、标点、单位写法统一） | 保留完整度更高者，其次保留先出现者；被合并行写进变更日志，**不物理删行** |

单位换算：普通数值、百分比、`<LOD` 阈值都按显式 `conversion_factor` 换算；报告记 `from_unit→to_unit factor`。**不丢精度**：中间不四舍五入，仅最外层按 `precision` 舍入。

## 6. 异常与边界处理（可靠体验）

| 情况 | 处置 |
|-|-|
| 空表 / 全列缺失 | 不崩溃；result.json `status:"failed"` + `error`，不生成伪造统计 |
| 编码乱码无法判定 | 引擎按候选编码逐一试解，兜底 latin-1 并记 `encoding_warning`，不硬解 |
| 单位不明 | 不换算，保留原值，记 `warnings` |
| 主键冲突（规范化后相同但内容矛盾） | 按完整度择优保留，变更日志留依据；整组不可判时列入待人工确认 |
| 文件损坏 / 权限不足 | 捕获异常，写 `status:"failed"` + 具体错误，不覆盖、不伪造 |
| 重复运行 | 无随机性，幂等；相同输入+规则产出相同结果 |

## 7. 最小调用示例

见 `examples/README.md`（合成数据，仅演示接口；**非**正式案例结果）。一句话流程：

```bash
python reference/clean_pipeline.py --config examples/input/rules.json \
  --input examples/input/data.csv --output /app/output
python scripts/check_result.py --result /app/output/result.json \
  --case /input/case.json --outdir /app/output
```

## 8. 边界说明

- **不负责**：原始实验的统计建模与假设检验、图表出版级美化、数据库运维与权限治理、缺失/无效值的推断式填补与总体统计推断。
- **正式测评**：平台用 3 个固定案例分别运行基础 Agent 与加载本 Skill 的 Agent；本 Skill 不携带预生成答案或正式测试输出。

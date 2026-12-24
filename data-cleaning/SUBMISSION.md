# SUBMISSION — 科研数据清洗与处理

## 好任务

科研数据进入分析前往往要经过「很脏」的预处理：仪器导出的宽表列名是缩写，缺失值有的写成空格、有的写成 `-999`；同一个样品在多个表里出现多次，单位一处 `mg/L`、一处 `μg/mL`；异常值可能是真实高值，也可能是加样失误；数据质量报告最后一页的数字和清洗后的表对不上。这些事单看都不难，但在真实课题里必须一次做对、反复做对，并且让别人也能核对。

现有 AI Agent 的典型失效模式：不读数据字典、按列均值填缺失、把「未检测」当「检测为 0」、只删整行完全相同的重复、格式转换丢精度、质量报告靠自然语言描述且数字与结果表不一致、失败直接覆盖原文件。本作品针对这些失效模式，做一个能稳定做对、可复核、可复跑的清洗 Skill。

## 好作品

本 Skill（`scientific-data-cleaning`）把「科研数据清洗与处理」做成一条配置驱动、可复跑的流水线，覆盖题面五类处理：

- **缺失值**：严格区分「录入缺失 / 未检出(ND) / 低于检出限(<LOD) / 真值 0」，只标记不填补（`on_missing=flag_no_impute`），缺失率从清洗结果直接统计。
- **异常值**：只按数据字典的物理/QC 上下限打标（`range_min`/`range_max`），默认「保留并说明理由」，不推断、不造数；是否剔除由工单规则决定并留痕。
- **重复记录**：真实主键（样品编号、时间戳、受试者标识等）精确去重 + 近似归一（NFKC、大小写、全角、空白、标点、单位写法统一），保留完整度更高者，被合并行写进变更日志。
- **格式与单位转换**：编码/分隔符自动探测、乱码兜底并记警告、无损解析（保留原始快照）、精确因子换算、仅最外层按有效位舍入，逐条记 `before/after/rule/reason`。
- **数据质量报告**：字段级问题清单（缺失率、未检出、低于检出限、超范围、重复组、换算记录、动作与影响范围），**每个数字由清洗后的 records 直接统计**，与结果表一致。
- **可视化与图表选择**：从清洗后记录生成图表（数值字段→分组箱线图/直方图，分类字段→计数条形图），并在 `chart_selection` 记录「数据形态→图型」的选择依据；图表只做可视化，不做统计推断。
- **统计假设所依赖的记录**：`statistical_assumptions` 记录分组样本量、剔除行、缺失保留口径，供下游统计复核分母与自由度；明确不推断总体统计。
- **数据库字段**：`field_dictionary` 记录每个字段的推断类型、单位、值域与角色（key/target/feature），跨字段主键对齐。

关键流程：`读 case.json 契约 → 自动定位数据/字典并推断字段级规则（run_case.py）或手工构建 rules.json → 运行 reference/clean_pipeline.py → 生成图表 → 逐字段核对补全 → scripts/check_result.py 自检 → 落盘 result.json + 清洗表 + 原始快照 + 质量报告 + 变更日志 + 问题清单 + 规则回显 + 字段字典 + 统计假设记录 + 图表`。

输入输出与适用条件：

- **输入**：`/input/case.json`（含 `case_id`、数据/字典/规则/工单路径、`output_contract`）、`/input/task.md`、数据字典、每指标单位/质控规则、清洗工单、数据表文件。
- **输出**：`/app/output/result.json`（`case_id` + `output_contract` 全部字段 + `status`/`summary`/`figures`/`chart_selection`/`field_dictionary`/`statistical_assumptions`/`sources`/`uncertainty`/`change_records`/`file_sha256`/`run_id`），以及 `cleaned_table.csv`、`original_snapshot.csv`、`quality_report.md`、`change_log.jsonl`、`issues.json`、`rules_applied.json`、`field_dictionary.json`、`statistical_assumptions.json`、`run_log.txt`、图表 PNG（运行时生成）。
- **适用**：发布文献汇总表的转录清洗、带存储/编码故障的宽表、有数据字典与单位/质控规则的固定案例。
- **不适用**：原始实验的统计建模与假设检验、图表出版级美化、数据库运维与权限治理；缺失/无效值的推断式填补与总体统计推断（题目明文禁止）。

文件结构：`SKILL.md`（方法学与流程）、`reference/clean_pipeline.py`（清洗引擎，仅标准库+可选 numpy）、`reference/run_case.py`（case 驱动入口，自动推断字段级规则）、`reference/rules_config.example.json`（规则配置模板）、`reference/result_schema.md`（结果契约）、`templates/quality_report.md`（报告模板）、`scripts/check_result.py`（自检）、`examples/`（最小调用示例，合成数据）。

## 好效果

- **质量增益**：相比基础 Agent 的「通用脚本 + 均值填补 + 报告靠手写」，本 Skill 强制「先读字典、字段级规则、四分类不填补、报告从结果表重算」，直接消除五类典型失效模式；改动全部留痕（`before/after/rule/reason/record`），报告数字与结果表一致。
- **效率增益**：配置驱动的确定性脚本一次性完成编码修复、解析、清洗、报告、自检，减少人工改表行数与返工轮次；无随机性，相同输入+规则幂等，可复跑、可增量更新。
- **可验证性**：规则外置为可读 `rules.json`（含 `_comment` 自述）、输入编码/分隔符/警告记入 `run_log.txt` 与 `rules_applied.json`，变更逐条记入 `change_log.jsonl`；`scripts/check_result.py` 校验 `case_id` 一致、`output_contract` 必填字段齐全、引用文件真实存在。异常、单位不明、编码不可判、主键冲突、文件损坏均如实标 `status`/`warnings`/`uncertainty`，不静默修改。

> 说明：正式三个案例、白板与测评结果由平台提供；本 Skill 不携带预生成答案或正式测试输出。`SUBMISSION.md` 及全部提交文件不含任何账号凭证或 API Key。

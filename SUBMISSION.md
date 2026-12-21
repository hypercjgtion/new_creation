# 学术 PPT 模板与格式适配：真实模板继承 + 批量一致性 + 可复跑核验

## 好任务

科研人员要把一份已有学术演示迁到机构新模板时，真正的问题不是「换一套配色」，而是母版、
版式、字号、图表比例和页内空间同时变化会改变阅读，甚至把内容挤出边界。现有 Agent 的典型
失败：论文原文整段粘进默认模板、母版与版式没有真正继承；文本框溢出后把字号压到不可读；
图表被拉伸变形、图号与正文引用错位；只改封面和前三页、其余页仍是旧模板；导出 PDF 后字体
被替换、图片丢失。

本作品选择「把已有演示/研究材料**迁移或适配到真实 master/layout-based 模板**并做整册一致性
核验」作为明确问题。它交付：真实继承（母版/版式/主题字节可查）、可解释的字号与间距阶梯、
图表等比与图号绑定、批量一致性（标题/页脚/页码/留白），以及可被他人复跑并逐页核对的导出
记录。不宣称代替论文科学复评、重新作图或兼容所有商业软件。

## 好作品

使用者在 `/input` 提供任务说明、源材料、目标模板与（迁移场景下的）起始 deck。Skill 流程：

1. **盘点**：`inspect_template.py` 读目标模板的母版/layout/占位符/主题字体与主题色方案；
   `extract_deck_content.py` 只读提取起始 deck 的逐页文字、几何、表格与备注，并把嵌入图片
   原样写出（sha256 不变），供迁移重新放置不丢图。
2. **规划**：把起始 deck 内容按「问题—方法—结果—结论与限制」重新映射到目标 layout，逐页写
   唯一主张、证据 quote/locator/source、图表引用与图号，生成 `deck-model.json`。
3. **校验**：`check_deck.py` 画前拒绝悬空引用、数值与源不符、模板缺失、页标题缺失等。
4. **生成**：`make_deck.py` 以目标模板为基底 `add_slide(layout)` 生成原生 `.pptx`，保留
   master/layout/theme 原字节，禁用文本框自动缩小，溢出即报告并要求精简/拆页。
5. **读回**：`verify_deck.py` 重开 PPTX 核对内容；`verify_template.py` 额外核对母版/版式/主题
   字节一致、逐页 layout 来自模板、标题几何批量一致。
6. **导出**：`render_office.py` 用真实后端（LibreOffice+poppler）导出 PDF 与逐页 PNG，记录
   版本、页数、文字可检索与 `pdffonts` 字体嵌入；并用 `-env:UserInstallation` 隔离 LibreOffice
   profile、失败重试、`blank_pages` 近白页检测、`page_count_mismatch` 页数交叉核对与
   `available_fonts` 字体清单；无后端如实报告 `unavailable`。
7. **结果**：`result.json` 保留 case_id 与全部原始 `output_contract` 字段，加 sources/
   uncertainty（三分类）/change_records；交付可编辑 pptx、真实预览、evidence-map、notes 与
   验证记录。

核心资源：`SKILL.md`（完整流程）、`assets/layout-policy.json`（版本化字号/间距/对比度/宽度
规则）、13 个处理/校验脚本 + 1 个共享库（`scripts/pptx_utils.py`）+ 字体检查
（`check_fonts.py`）与 2 个自检脚本（`smoke_test.py`、`make_fixtures.py`）、`references/`
（规则与限制）、两个显式合成示例。依赖固定为已验证的 `python-pptx==1.0.2`。二进制
PPTX/PDF/PNG 只在运行时生成，不进入只允许文本的提交包。

## 好效果

本地合成回归由 `scripts/smoke_test.py` 实际覆盖（16 步，当前全通过）：

- 原生 PPTX 创建与**重复构建哈希一致**（确定性）：`make_deck.py`/`edit_deck.py` 保存后用
  `normalize_zip_timestamps` 固定 zip 条目时间戳，消除 python-pptx 因条目 mtime 不同导致
  的同内容重建 sha256 漂移（已实测两次构建 sha256 完全一致）；
- 目标模板 master/layout/theme **字节保留**（`verify_template.py` 13 个部件全一致）；
- 主题色方案提取（dk1/dk2/accent1 + major/minor 中英文字体）与字体可用性检查
  （`check_fonts.py`：缺字时给出 `fallback_candidates` 与本机可用的 `generic_fallback`）；
- 起始 deck 内容只读提取（含嵌入图片 sha256 不变）；
- 生成后读回：slide 数、标题、`key_numbers` 逐字、图数量、图宽高比与哈希、备注；
- 图片等比（容差 3%）、批量标题几何统一；
- 导出路径（`render_office.py`）：LibreOffice profile 隔离、重试、近白页检测、页数交叉核对、
  字体清单；本机无 LibreOffice 后端，真实 PDF 页面验收如实记录为 `unavailable`（返回 2），
  不伪造渲染结论。

除 smoke 回归外，另逐项验证了三个画前/收尾硬校验（合成输入）：`check_deck.py` 对案例固定
页数 `target_slide_count` 不匹配时报 `slide_count_mismatch`（错值返回 1、正确值返回 0）；
`check_result.py` 对 `result.case_id` 与案例不一致、引用的产物文件缺失均返回非 0 并列出
具体项。这些校验防止「页数偏离 brief」「case_id 对不上」「引用不存在的产物文件」三种
常见但难发现的错误。

两个合成示例均显式标注**非官方案例答案、非白板、非对照**。本作品在同输入、同模板、同软件
版本与页数条件下相对基础 Agent 的质量与效率增益，应由平台三案例、三重复的实际对照得出；
不能以文字自述替代。

## 创新边界（相对已有方案）

- **通用 LLM 直接排版**：能把论文段落搬进默认模板并统一配色，但母版/版式/主题没有真正继承，
  溢出靠压缩字号、图号与引用易错位，且不可复跑复核。本 Skill 保留 master/layout/theme 原字节，
  溢出即拒绝并要求精简/拆页，逐页绑定 quote/locator/source。
- **python-pptx 裸脚本或模板工具的浅层套用**：能写入文本框，但字号/间距/对比度规则不成体系，
  母版继承与图片比例靠人工逐一检查。本 Skill 用版本化 `layout-policy.json` 固定字号阶梯与下限、
  对比度、宽度模型，图片按容器等比缩放/裁切，图号与正文引用一一对应。
- **商业排版工具（PowerPoint 主题、Canva/Gamma、iSlide 等）**：交互式、易用，但多为位图或
  私有工程，批量一致性靠人工逐页核对，且不提供「源文件+模板+导出件+逐页偏差」的可复跑证据链。
  本 Skill 输出可编辑 `.pptx` + 真实 PDF/逐页 PNG，并独立读回核对母版字节、字号下限、图片等比、
  标题溢出与批量一致。
- **相邻课题**：本课题只负责模板套用、版式约束、字体颜色、图表适配与批量一致性；论文主线提炼
  与讲稿写作、机制图/通路图重绘由相邻课题承担，本 Skill 不重写论文、不重新绘制论文图。

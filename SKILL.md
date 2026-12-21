---
name: academic-ppt-template-adaptation
description: Adapt or migrate an existing academic slide deck (or research material) into a real master/layout-based PowerPoint template, preserving genuine master/layout/theme inheritance, enforcing an explicit font/spacing/contrast ladder, keeping figure aspect ratios and numbering, checking batch consistency, and producing an editable PPTX plus real PDF/PNG export checks with per-page evidence mapping. Use when asked to re-theme, migrate or re-layout an academic presentation, apply a template to slides, fix overflow/font/color/figure problems across a whole deck, or verify that a template was really applied. Requires reading source materials and producing native Office outputs, not decorative slide generation or from-scratch scientific figure creation.
---

# 学术 PPT 模板与格式适配

本 Skill 把**已有学术演示或研究材料 → 真正套用目标模板的可编辑演示**，聚焦
模板套用、版式约束、字体颜色、图表适配与批量一致性，并为每页保留证据/来源定位。
它不负责从数据推导新科学结论、重写论文、或重新绘制论文原图；原图作为等比可替换对象
保留，不宣称重建图中每个科研元素为独立 Office 图层。

**最近邻非触发请求**：只做无演示文件的科研绘图、装饰性海报、通用营销幻灯片、只生成
论文正文——这些不用本 Skill。

运行位置：`/input/case.json` 与 `task.md` 是实际输入；工作目录 `/app/work`；最终源文件、
预览与结构化结果在 `/app/output`；平台把本 Skill 安装到 `/skills/weekly-skill`。
单案例预算 64 requests / 900 s / 16384 tokens。**先写保底 `result.json`，逐步改进**，
不要把预制的正式案例内容或结论放进资源。

```bash
export SKILL=/skills/weekly-skill
export PYTHONUTF8=1
mkdir -p /app/work /app/output
find /input -maxdepth 3 -type f -print
# 若 environment/resources.yaml 存在，先读它确认可用工具与后端
```

## 0. 总原则（对应题面六要素与五方向）

1. **论文主线**：按「问题—方法—核心结果—结论与限制」组织，不照论文目录机械切块；
   每页一个可由单一来源支撑的主要主张，支撑细节放 backup 页或 `notes.limits`。
2. **页结构**：标题/正文/图表/备注映射到目标 layout 的占位符；页数与听众/时长匹配
   （约 1 页/分钟），通常至少含 title、problem、method、results、conclusion。案例给出
   **固定页数**时写入 `meta.target_slide_count`（或 `slide_count_min`/`slide_count_max`），
   由 `check_deck.py` 画前强制校验、`verify_deck.py` 读回核对。
3. **图表引用**：图号与正文引用、图注一一对应；asset 绑定真实 PDF 页号+裁剪或真实图片，
   sha256 与尺寸可查。
4. **讲解逻辑**：每页 `notes.speaker` 写「听众听懂该结论所需的一句话」而非复述页面；
   `notes.limits` 写不确定性/限制。
5. **模板约束**：真实继承 master/layout/theme；显式字号阶梯与下限；不靠自动缩小硬塞。
6. **导出渲染**：pptx 与导出 PDF/PNG 一致；字体替换、图片丢失、备注错位记入导出报告。

五方向（模板套用/版式约束/字体颜色/图表适配/批量一致性）的具体规则见
`references/template-format-rules.md` 与 `assets/layout-policy.json`。

## 1. 读取真实任务与材料，分辨三类对象

先读 case、task.md、`environment/resources.yaml`（若有）和所有原始文件。必须区分：

- **源论文/研究材料**：内容事实的唯一来源；
- **起始演示（starting deck）**：已有页、图形、备注与关系，不能当空白模板删除；
- **目标模板（target template）**：母版、layout、主题字体/主题色、版式、页脚规则。

多个 PPTX/图片并存时，按任务说明与文件实际内容辨别角色，**不从文件名猜**。
渲染/Office 后端以 resources.yaml 与运行时**实际可执行**工具为准。

案例若给出**听众/时长/固定页数**（`audience`、`time_minutes`、`slide_count` 或等价描述），
逐项记录到 `meta`：`audience`、`time_minutes`、`target_slide_count`（或
`slide_count_min`/`slide_count_max`）。这些是硬约束，不是建议；页数目标必须传给
`check_deck.py`/`verify_deck.py` 强制校验。

```bash
python "$SKILL/scripts/init_result.py" --case /input/case.json --work /app/work --output /app/output
python "$SKILL/scripts/parse_sources.py" --input /input --out /app/work/sources/inventory.json --work /app/work/sources
```

`init_result.py` 镜像 case 原始 `output_contract`，不以后来的默认键替换原契约；只认可实际
`case_id/caseId/id/caseID`（含 `case` 对象内字段），缺失则 `case_id:null` 并写理由。
材料提取只是定位帮助，不是自动科研判断。

## 2. 盘点目标模板与起始 deck

```bash
python "$SKILL/scripts/inspect_template.py" "$TARGET_TEMPLATE" --out /app/work/template-inventory.json
python "$SKILL/scripts/check_fonts.py" "$TARGET_TEMPLATE" --out /app/work/font-check.json
python "$SKILL/scripts/extract_deck_content.py" "$STARTING_DECK" --out /app/work/starting-deck.json \
  --asset-dir /app/work/deck-images
```

`inspect_template.py` 输出：母版/layout 数量、每版式占位符类型与矩形、画布尺寸、主题字体
（major/minor 的 latin/ea）与主题色方案（dk1/lt1/dk2/lt2/accent1-6/hlink/folHlink）、
已有页清单、可编辑正文版式。
`check_fonts.py` 用 `fc-list`（font-discovery）核对主题声明的 latin/ea/cs 字体是否本机可用；
缺失字体会连同 `fallback_candidates`（本机可用的相近字体）与 `generic_fallback`（按
CJK/Latin 脚本给的通用回退）一起写入 `font-check.json`。**发现缺字时**：从候选中选定一个
可用字体，把「原字体 → 回退字体」写入 deck-model 与导出报告（不静默替换），再进入生成。
`extract_deck_content.py` 输出起始 deck 逐页结构（layout、形状文字/几何/表格、备注、主题），
`--asset-dir` 时把嵌入图片**原样写出**（sha256 不变），供迁移重新放置不丢图。两脚本只读，
绝不改写源文件。

依赖 `python-pptx==1.0.2`（含 Pillow）。平台未预装且允许时
`python -m pip install python-pptx==1.0.2`。**缺失依赖、加密 PDF、字体缺失、模板无可编辑
正文版式、占位符不足、公式为图片、页数超限，均明确记录，不得生成无依据的完成结论。**

## 3. 版式规则：显式、可解释、有下限

`assets/layout-policy.json` 是版本化规则（字号阶梯、间距、对比度、宽度模型、字体配对）。
可按机构模板**收紧**具体字号/间距，但不得低于 `hard_min_*` 下限：

- 字号阶梯：封面 32 / 标题 28 / 节 24 / 正文 18 / 要点 16 / 表格与图注 12 / 页脚 10（pt）；
  正文下限 14pt、图注下限 10pt。
- 标题最多 2 行；正文按同一宽度模型保守估算行数。
- 中英文继承主题 major/minor 的 latin 与 east-asian 字体；缺字记入导出报告，不静默重排。
- 正文/标题与底色对比度 ≥4.5:1（`pptx_utils.contrast_ratio`）。
- 图表按容器等比缩放/裁切，不得拉伸；短边 ≥144pt，不达即拒绝并要求换容器/拆图；
  图号与正文引用、图注一一对应。
- 批量一致性：整册正文页标题位置、来源页脚几何、页码位置、留白与字号层级统一。

## 4. 先重组主线，再逐页映射到目标版式

对每个起始 deck 页面决定去向：**保留并 re-type 到目标 layout、合并、拆页、或按任务删除
（删除必须显式记录理由）**。每页写 `template_layout`（inspect 返回的真实名称或索引），
并把数字/单位/图号/表格行逐条绑定源 quote 与 locator。Schema 见
`references/template-format-rules.md`。

写 `/app/work/deck-model.json` 后先校验：

```bash
python "$SKILL/scripts/check_deck.py" /app/work/deck-model.json --out /app/work/model-check.json
```

`dangling_asset_reference`、`numeric_not_verbatim`、`template_missing`、
`slide_count_mismatch`（案例固定页数不匹配）等错误先修模型的源判断与页结构。
pass 只表示输入契约通过，不等于论文提取已科学复核。

## 5. 抽取真实图表，不从图片造数

asset 绑定真实 PDF 页号与归一化 crop，或真实提供的 PNG/JPEG；保留页号、crop、源 PDF 哈希、
PNG 哈希与尺寸。示意机画标 `kind:"schematic"` 并注明非实验数据。每条 supporting claim 用
`asset_id` 显式链接同页图。迁移场景里，起始 deck 已嵌入的图片直接用 `starting-deck.json`
中对应形状的 `image.path` 作 asset 的 `path`（不填 source_pdf/crop），`extract_asset.py`
原样保留并核对 sha256，再由 `make_deck.py` 重新放置。

```bash
python "$SKILL/scripts/extract_asset.py" /app/work/deck-model.json \
  --work /app/work/assets --out /app/work/deck-model-with-assets.json \
  --manifest /app/work/assets/manifest.json --dpi 240
```

## 6. 在不改动母版的前提下生成/迁移 PPTX

```bash
python "$SKILL/scripts/make_deck.py" /app/work/deck-model-with-assets.json \
  --out /app/output/presentation.pptx \
  --report /app/work/build.json \
  --policy "$SKILL/assets/layout-policy.json"
```

`meta.template.path` 指向目标模板时，生成器以模板为基底 `add_slide(layout)`，保留
master/layout/theme 原字节（`verify_template.py` 独立读回核对）。标题/正文只读继承
layout/master 字号，正文按 18pt 阶梯（≥14pt）、标题按 28pt 阶梯；**禁用文本框自动缩小**，
溢出即要求精简/拆页（`title_overflow`/`body_overflow` 写入 build.json）。模板已有起始 slide
时，除非 `meta.strip_template_slides:true`，否则不静默删除；`initial_template_slides` 记入报告。

## 7. 独立读回：模板继承 + 内容 + 版式一致性 + 实际导出

```bash
python "$SKILL/scripts/verify_deck.py" /app/work/deck-model-with-assets.json \
  /app/output/presentation.pptx --out /app/output/verification.json
python "$SKILL/scripts/verify_template.py" --template "$TARGET_TEMPLATE" \
  --deck /app/output/presentation.pptx --model /app/work/deck-model-with-assets.json \
  --policy "$SKILL/assets/layout-policy.json" --out /app/output/template-verification.json
python "$SKILL/scripts/render_office.py" /app/output/presentation.pptx \
  --model /app/work/deck-model-with-assets.json \
  --outdir /app/output/rendered --report /app/output/office-render.json
```

- `verify_deck.py` 重新打开真实 PPTX 读标题、主张、数值、表格、图片哈希与宽高比、notes。
- `verify_template.py` 核对：master/layout/theme 与模板**字节一致**、每页 layout 来自模板、
  标题位置批量一致。
- `render_office.py` 用真实后端导出 PDF 与逐页 PNG，记录版本、页数、PDF 文本可检索性与
  `pdffonts`（可用时）字体嵌入；缺后端返回 2，SVG 不冒充渲染。报告还含 `expected_slides`
  vs `pages` 的页数交叉核对、`blank_pages`（近白页检测，疑似渲染失败/内容丢失）、
  `available_fonts`（fc-list 字体清单）。
- **渲染自检**：打开 PNG 至少逐页检查长标题、主要结果页、最密图注页与含中文/公式的页面；
  若 `office-render.json` 报告 `page_count_mismatch` 或 `blank_page_detected`，先定位该页
  （字体缺失→换可用字体并记入报告；图片源失效→回到第 5 步；溢出→回到第 3-4 步精简/拆页），
  修复后**完整重跑**第 6-7 步。
- 技术检查通过不证明页面主张或证据选择科学上正确。

## 8. 导出证据与结构化结果

```bash
python "$SKILL/scripts/export_evidence.py" /app/work/deck-model-with-assets.json --outdir /app/output
python "$SKILL/scripts/check_result.py" --case /input/case.json --result /app/output/result.json
```

`check_result.py` 校验：JSON 合法、`result.case_id` 与案例 `case_id` **一致**、
`output_contract` 全部必填字段齐全、`uncertainty` 逐条带 `category`、以及 result 引用的
产物文件（pptx/pdf/png/json/md 等相对路径）在 `/app/output` 下**真实存在**。任何一项不过
都返回非 0，不得把不存在的文件或不对应的 case_id 当作已交付。

最终交付真实源 `.pptx`、`rendered/` 下实际 PDF/逐页 PNG、`presentation_model.json`、
`evidence-map.{json,md}`、`speaker-notes.md`、`verification.json`、`template-verification.json`、
`office-render.json` 与 `result.json`。模板、依赖、后端、字体、源版本、变更与未执行检查分别记录。

`result.json` 含 `case_id`、真实状态、全套原 `output_contract` 字段加
`sources`/`uncertainty`/`change_records`；`completed` 要有相应产物与验证支持，材料缺失/流程
故障/导出未完成分列 partial 或 failed 状态，不用保守声明冒充已交付。

`uncertainty` 每条必须带 `category`，按题面三类**分别**说明，不得混为一条笼统的「不确定」：

| category | 适用 |
|-|-|
| `material_missing` | 输入 case/材料/模板/起始 deck 缺失或不可读（`init_result.py` 自动填 case 不可读与无 case_id） |
| `cannot_judge` | 模板缺版式、占位符不足、字体缺失、公式为图片、图表源失效等可降级但无法完全判定 |
| `run_failed` | 依赖缺失、脚本报错、Office 导出失败、渲染后端缺失导致对应产物未产出 |

各步按真实运行结果追加：脚本报错/依赖缺失/Office 导出失败写 `run_failed`；模板缺版式/占位符
不足/字体缺失/公式为图片写 `cannot_judge`。不因保守声明把失败写成「已完成」。

## 修改给定 PPTX（编辑路径）

先备份并 inspect，记录 before hash、布局与形状清单。编辑操作写 `edits.json` 的 `ops[]`，
原稿从不覆盖；失败操作原子回退，非目标形状 XML 逐项比较。支持 `retitle`/`set_text`/
`set_notes`/`replace_image`/`set_style`/`add_evidence_footer`/`delete_slide`。超出最小编辑能力
的结构变化诚实标出，不伪造 applied。

```bash
python "$SKILL/scripts/edit_deck.py" /app/work/original.pptx /app/work/edits.json \
  --out /app/output/presentation-edited.pptx --report /app/output/edit-report.json
```

## 最小调用示例与边界

`examples/synthetic-migration/` 是显式合成的模板迁移 fixture（生成器 + 说明），
`examples/synthetic-interface/` 是原生页级接口 fixture。二者**均不是**官方案例、白板或平台
得分，其中数值只与各自 source 文件内部绑定。

```bash
python "$SKILL/scripts/make_fixtures.py"
python "$SKILL/scripts/smoke_test.py"
```

smoke 覆盖：原生生成与重复构建哈希一致、模板部件字节保留、起始 deck 内容提取、主题色提取、
母版/版式继承、字号下限、图片等比、批量一致性、确定性重建。适用范围、依赖与限制见
`references/limitations.md`。

# 版式规则与 deck-model 契约

本文档是 `SKILL.md` 的细则：`deck-model.json` 的字段契约、版式阶梯、检查项与
金标准。所有脚本按此契约读写，第三方可据此复跑并逐页核对。

## 1. deck-model.json 契约

```jsonc
{
  "meta": {
    "case_id": "string|required",
    "title": "deck title",
    "audience": "peer researchers",
    "time_minutes": 15,            // 页数预算按 ~1 页/分钟估算
    "target_slide_count": 15,       // 案例固定页数（若有）：check_deck 与 verify_deck 强制校验
    "slide_count_min": 12,          // 与 target_slide_count 二选一或并用
    "slide_count_max": 18,
    "language": "zh|en|mixed",
    "source": {"path": "...", "sha256": "...", "kind": "pdf|docx|..."},
    "template": {"path": "...", "sha256": "..."},
    "starting_deck": {"path": "...", "sha256": "..."},   // 迁移场景可选
    "strip_template_slides": false // true 时生成前清空模板自带示例页
  },
  "mainline": {
    "research_question": "...",
    "method": "...",
    "key_results": ["..."],
    "conclusion": "...",
    "limitations": ["..."]
  },
  "assets": [
    {
      "id": "fig1", "kind": "figure|table_image|schematic",
      "path": "/abs/path.png",                 // 已存在图片（复用）时填
      "source_pdf": "...", "pdf_pages": [3],    // 从 PDF 渲染时填
      "crop": [0.0, 0.0, 1.0, 1.0],             // 归一化 x0,y0,x1,y1（y 自顶向下）
      "sha256": "...", "width_px": 1200, "height_px": 900,
      "caption": "Figure 1. ..."
    }
  ],
  "slides": [
    {
      "id": "s01", "type": "title|section|content|results|conclusion|backup",
      "title": "...",
      "claim": "single main claim per slide",
      "claim_locator": {"source": "paper.pdf", "pages": [1], "quote": "..."},
      "key_numbers": ["87.4"],                   // 必须逐字出现在 claim_locator.quote
      "template_layout": "Title and Content",    // 名称或整数索引
      "bullets": [{"text": "...", "level": 0, "locator": {...}}],
      "body_text": "...",                        // 与 bullets 二选一或组合
      "figures": [{"asset_id": "fig1", "width_in": 5.0,
                   "caption": "Figure 1. ...", "caption_locator": {...}}],
      "table": {"headers": [...], "rows": [[...]], "locator": {...}},
      "notes": {"speaker": "...", "limits": "..."},
      "source_footer": "Source: Author et al., 2024, Fig. 3",
      "decision": "kept|merged|split|new|deleted",  // 相对起始 deck 的去向
      "decision_note": "..."
    }
  ]
}
```

要点：

- **每页一个主要主张**。`claim` 是一句可由单一来源支撑的陈述；支撑细节放
  backup 页或 `notes.limits`。
- **定位是事实依据**。`claim_locator`/`bullet.locator`/`caption_locator`/
  `table.locator` 必须指向真实页码/图/表，`quote` 逐字来自源文本。
- **数值逐字**。`key_numbers` 中每个数字都必须原样出现在 `claim_locator.quote`
  里；`check_deck.py` 在画前拒绝 `numeric_not_verbatim`。
- **图表可追溯**。每个 figure 通过 `asset_id` 绑定 `assets` 条目；asset 要么
  复用已有图片（`path`+`sha256`），要么声明 `source_pdf`+`pdf_pages`+`crop`。

## 2. 版式阶梯与下限（`assets/layout-policy.json`）

| 层级 | 字号(pt) | 硬下限 |
|-|-|-|
| 封面标题 | 32 | — |
| 页标题 | 28 | 标题 ≤2 行 |
| 节标题 | 24 | — |
| 正文 | 18 | ≥14 |
| 要点 | 16 | ≥14 |
| 表格/图注 | 12 | ≥10 |
| 页脚 | 10 | ≥8 |

- 行距 1.15；标题后距 6pt、要点后距 6pt。
- **禁用文本框自动缩小**：正文按宽度模型保守估算行数，溢出即要求精简或拆页，
  不靠压字号硬塞。
- 中英文继承主题 major/minor 的 latin 与 east-asian 字体；缺字记入导出报告。
- 正文/标题与底色对比度 ≥ 4.5:1（WCAG）。
- 图表按容器等比缩放/裁切，短边 ≥ 144pt，不达即拒绝并要求换容器/拆图；
  宽高比容差 3%。
- 批量一致性：整册正文页标题位置、来源页脚几何、页码位置、留白与字号层级统一
  （标题左/上位置容差 2pt）。

## 3. 宽度模型（溢出估算）

混合文本单行宽度 = Σ(字符 em 宽 × 字号)。CJK 计 1.0em、拉丁 0.52em、数字
0.55em、空格 0.26em。行数 = 贪心换行数；可用行数 = 占位符高度 / (字号 × 1.15 × 1.2)。
估算偏保守（宁可多报溢出）。

## 4. 检查项清单

- `check_deck.py`（画前）：`template_missing`、`slides_empty`、
  `dangling_asset_reference`、`figure_missing_source`、`numeric_not_verbatim`、
  `duplicate_slide_id`、`slide_count_mismatch`（案例固定页数）、
  `slide_count_below_min`/`slide_count_above_max`；警告 `locator_missing`、
  `caption_missing`、`notes_missing`。
- `make_deck.py`（生成期）：`layout_unresolved`、`figure_file_missing`、
  `aspect_distorted`、`figure_too_small`；警告 `title_overflow`、`body_overflow`；
  保存后 `normalize_zip_timestamps` 固定 zip 条目时间戳，保证同内容重建 sha256 一致。
- `verify_deck.py`（读回）：slide_count、`slide_count_vs_target`（案例固定页数）、
  layout、title_present、number 逐字、figure_count、figure aspect/hash、notes。
- `verify_template.py`（模板继承）：master/layout/theme 字节一致、
  逐页 layout 来自模板、标题几何批量一致。
- `render_office.py`（导出）：真实后端 PDF/PNG、PDF 文本可检索、`pdffonts` 字体嵌入。
- `check_result.py`（结果）：JSON 合法、case_id 与案例一致、output_contract 字段齐全、
  uncertainty 逐条带 category、引用的产物文件在 output 目录下真实存在。

## 5. 金标准与可接受范围（对应题面「参考答案/可接受范围/不确定性」）

| 判断类型 | 金标准（阈值） | 来源定位 | 不确定性分类 |
|-|-|-|-|
| 标题 ≤2 行 | `title_max_lines` | 页标题 + quote/locator | `cannot_judge`（缺字体） |
| 正文 ≥14pt、图注 ≥10pt | `hard_min_pt` | 字号阶梯 + 页级 quote | `cannot_judge` |
| 对比度 ≥4.5:1 | `contrast_min` | 主题色 + 页级元素 | `cannot_judge` |
| 图短边 ≥144pt、等比 | `figure.*` | 图号 + caption_locator | `cannot_judge`/`run_failed` |
| 数值逐字 | `numeric_not_verbatim` | display + source quote | `material_missing`（源缺失） |
| 母版/版式/主题字节一致 | `template_parts_identical` | 模板 vs 产出 | `run_failed` |

每项判断 = 阈值（参考答案）+ 页级 quote/locator/source（来源定位）+
`uncertainty` 三类之一（不确定性）。数值/结构/操作项附可复核日志（各步 report）
与版本记录（`layout-policy.json` version、源版本、`pptx_sha256`、`pdf_byte_sha256`）。

## 6. uncertainty 三类（必须分类，不得笼统一条）

| category | 适用场景 |
|-|-|
| `material_missing` | 输入 case/材料/模板/起始 deck 缺失或不可读、无 case_id |
| `cannot_judge` | 模板缺版式、占位符不足、字体缺失、公式为图片、图表源失效等可降级但无法完全判定 |
| `run_failed` | 依赖缺失、脚本报错、Office 导出失败、渲染后端缺失导致对应产物未产出 |

# 适用范围、依赖与限制

## 适用范围（触发本 Skill）

- 把已有学术演示或研究材料迁移/适配到真实 master/layout-based PowerPoint 模板；
- 对整册演示做模板套用、版式约束、字体颜色、图表适配或批量一致性修复；
- 验证一套模板是否被真正套用（母版/版式/主题继承 + 导出渲染一致）。

## 不适用范围（不应触发本 Skill）

- 只做无演示文件的科研绘图、装饰性海报、通用营销幻灯片；
- 从数据推导新科学结论、重写论文、重新绘制论文原图；
- 只生成论文正文或从零创建科学示意图（示意机画可标 `kind:"schematic"`，但不宣称重建实验图）。

## 运行环境与依赖

- 运行时输入：`/input/case.json` 与 `task.md`；工作目录 `/app/work`；产物目录 `/app/output`。
- Skill 安装位置：`/skills/weekly-skill`。
- Python 依赖：`python-pptx==1.0.2`（含 Pillow）。平台未预装时
  `python -m pip install python-pptx==1.0.2`。
- 导出后端：LibreOffice（`soffice`/`libreoffice`）+ poppler（`pdftotext`/`pdftoppm`/
  `pdffonts`）。后端缺失时 `render_office.py` 返回 2 并如实记录 `unavailable`，不伪造渲染。
- 提交包只收文本文件；二进制 pptx/PDF/PNG 只在运行时生成。

## 已知限制

- **PDF 内嵌图**：`extract_asset.py` 按页渲染 + 归一化裁剪提取位图，得到的是「页面区域的
  位图」，不重建 PDF 内的矢量图元；矢量→位图重采样会损失可无限缩放的矢量属性，已记录在
  asset 元数据中（源页 + crop + dpi + sha256）。
- **加密 PDF / 扫描件**：pdftotext/pdftoppm 对加密或纯扫描 PDF 可能无文本；此时如实记
  `material_missing` 或提示走 OCR（平台提供 ocr-tool），不补造文本。
- **公式**：源中以图片形式存在的公式按图片保留，不重建为可编辑公式对象；是否可编辑依赖
  起始 deck 是否已含可编辑公式对象。
- **宽度模型是保守估计**：`estimate_lines` 是启发式，可能对窄栏、全大写、特殊符号高估行数；
  最终以真实渲染回读为准，技术检查不代替人工目检。
- **主题色/字体解析**：读取 theme1.xml 的 `clrScheme`/`fontScheme`；若模板用外部样式
  （`fmtScheme`）而非主题定义，需在 `inspect_template.py` 输出后人工确认，无法自动覆盖全部
  私有扩展。
- **导出一致性**：pptx 与 PDF/PNG 的最终一致性依赖本机 Office 后端字体；缺字会记入
  `office-render.json` 的 fonts/pdffonts 字段，不静默替换。

## 失败处理

- 缺失依赖/字体/后端、加密源、占位符不足、页数超限 → 明确记录到 `result.json` 的
  `uncertainty`（对应 `run_failed`/`cannot_judge`/`material_missing`），不生成无依据的完成结论。
- `init_result.py` 先写保底 `result.json`，后续步骤按真实运行结果追加；部分结果必须标识其边界。
- 编辑路径：原稿先备份并记录 before hash，失败原子回退，非目标形状 XML 逐项比较。

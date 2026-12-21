# Synthetic migration fixture（合成示例，非官方案例）

这是一个**显式合成的**模板迁移示例，用于演示 Skill 的完整调用链路和最小输入输出，
**不是**平台固定案例、不是白板、不是对照答案，也不代表平台得分。示例中的数值只与
本目录生成的 `paper.pdf` 内部绑定。

生成并运行：

```bash
python scripts/make_fixtures.py     # 在 scripts/_fixtures/ 生成 template/starting/paper/figure/model
python scripts/smoke_test.py        # 端到端自检：生成→校验→读回→模板字节一致→确定性
```

生成内容（`scripts/_fixtures/`）：

| 文件 | 角色 |
|-|-|
| `template.pptx` | 目标模板（改写 dk1/dk2/accent1 与 major/minor 中英文字体） |
| `starting.pptx` | 起始 deck（旧标题、两条要点、一张内嵌图、旧备注） |
| `paper.pdf` | 源论文（两页可提取文本，含 "accuracy 87.4 percent"） |
| `figure1.png` | 示意散点图（标注 synthetic，非实验数据） |
| `deck-model.json` | 问题—方法—结果—结论 的页级主张、定位、图表引用 |

覆盖的六类要素：论文主线（mainline）、页结构（slides/type）、图表引用（assets/figures）、
讲解逻辑（notes）、模板约束（template_layout + layout-policy）、导出渲染（render_office）。

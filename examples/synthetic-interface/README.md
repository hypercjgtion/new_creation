# 页级接口示例（synthetic-interface）

本目录说明 Skill 暴露的原生页级接口（deck-model 的 slides/assets 最小结构），
供第三方在不需要完整案例的情况下理解输入形状。以下 JSON 仅为**示意**，数值不代表
任何真实论文或案例结果。

```jsonc
{
  "meta": {
    "case_id": "example-000",
    "template": {"path": "/path/to/template.pptx", "sha256": "<64-hex>"},
    "source": {"path": "/path/to/paper.pdf", "sha256": "<64-hex>", "kind": "pdf"}
  },
  "assets": [
    {"id": "fig1", "kind": "figure", "path": "/path/to/fig1.png",
     "sha256": "<64-hex>", "width_px": 1600, "height_px": 1200,
     "caption": "Figure 1. (schematic illustration, not experimental data)"}
  ],
  "slides": [
    {
      "id": "s01", "type": "results", "template_layout": "Title and Content",
      "title": "Accuracy 87.4%",
      "claim": "Method A reaches 87.4% accuracy on the test set.",
      "claim_locator": {"source": "paper.pdf", "pages": [3],
                         "quote": "accuracy 87.4 percent on the test set"},
      "key_numbers": ["87.4"],
      "figures": [{"asset_id": "fig1", "width_in": 5.0, "caption": "Figure 1."}],
      "notes": {"speaker": "Show Figure 1 and read the 87.4% number.",
                "limits": "schematic only"},
      "source_footer": "Source: paper.pdf p.3, Fig.1"
    }
  ]
}
```

完整字段与语义见 `references/template-format-rules.md`；调用顺序见 `SKILL.md`。

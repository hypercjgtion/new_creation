#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Inspect a target PowerPoint template: masters, layouts, placeholders,
theme fonts and theme color scheme. Read-only; never modifies the template.

Usage:
  python inspect_template.py TEMPLATE.pptx --out template-inventory.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("template", help="Path to target .pptx template")
    ap.add_argument("--out", required=True, help="Output JSON path")
    ap.add_argument("--policy", help="Optional layout-policy.json path")
    args = ap.parse_args()

    if not os.path.exists(args.template):
        print(f"ERROR: template not found: {args.template}", file=sys.stderr)
        return 2

    try:
        prs = Presentation(args.template)
    except Exception as e:
        print(f"ERROR: cannot open template: {e}", file=sys.stderr)
        return 3

    colors = U.theme_colors(prs)
    fonts = U.theme_fonts(prs)
    layouts = U.layout_inventory(prs)

    report = {
        "template_path": os.path.abspath(args.template),
        "template_sha256": U.sha256_file(args.template),
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "slide_width_pt": round(U.emu_to_pt(int(prs.slide_width)), 2),
        "slide_height_pt": round(U.emu_to_pt(int(prs.slide_height)), 2),
        "num_masters": len(prs.slide_masters),
        "num_slides": len(list(prs.slides)),
        "theme_colors": colors,
        "theme_fonts": fonts,
        "layouts": layouts,
    }

    # editable content layout check: at least one layout with a title + body placeholder
    content_layouts = []
    for lo in layouts:
        types = {p["type"] for p in lo["placeholders"]}
        if "title" in types and ("body" in types or "object" in types):
            content_layouts.append(lo["name"])
    report["editable_content_layouts"] = content_layouts

    U.write_json(args.out, report)
    print(json.dumps({
        "status": "ok",
        "layouts": len(layouts),
        "theme_colors": list(colors.keys()),
        "theme_fonts": {k: v.get("latin") or v.get("ea") for k, v in fonts.items()},
        "editable_content_layouts": content_layouts,
        "out": args.out,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

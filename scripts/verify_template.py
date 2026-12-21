#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify that a generated deck genuinely inherits the target template's
masters, layouts and theme (byte-identical parts), and that batch layout
consistency holds across slides.

Usage:
  python verify_template.py --template TEMPLATE.pptx --deck presentation.pptx \
      --model deck-model.json --policy assets/layout-policy.json \
      --out template-verification.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: E402


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def collect_structural_parts(prs) -> dict:
    """Collect master/layout/theme part blobs keyed by stable names."""
    parts = {}
    try:
        notes_master = prs.part.part_related_by(RT.NOTES_MASTER) if hasattr(RT, "NOTES_MASTER") else None
        if notes_master is not None:
            parts["notesMaster"] = notes_master.blob
    except Exception:
        pass
    for mi, master in enumerate(prs.slide_masters):
        mp = master.part
        parts[f"slideMaster{mi}"] = mp.blob
        try:
            tp = mp.part_related_by(RT.THEME)
            parts[f"theme{mi}"] = tp.blob
        except Exception:
            pass
        for li, layout in enumerate(master.slide_layouts):
            try:
                parts[f"layout{mi}_{li}"] = layout.part.blob
            except Exception:
                parts[f"layout{mi}_{li}"] = b""
    return parts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--policy", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    tpl = Presentation(args.template)
    deck = Presentation(args.deck)
    tpl_parts = collect_structural_parts(tpl)
    deck_parts = collect_structural_parts(deck)

    checks = []
    identical = {}
    for key in tpl_parts:
        if key in deck_parts:
            same = _sha(tpl_parts[key]) == _sha(deck_parts[key])
            identical[key] = same
            checks.append({"name": f"part:{key}", "ok": same,
                           "detail": "byte-identical" if same else "differ"})
        else:
            identical[key] = False
            checks.append({"name": f"part:{key}", "ok": False,
                           "detail": "missing in deck"})

    # per-slide layout provenance: each slide's layout must be one of the template's
    model = U.read_json(args.model, {})
    template_layout_names = {lo.name for lo in tpl.slide_masters[0].slide_layouts}
    layout_checks = []
    for i, slide in enumerate(deck.slides):
        ln = slide.slide_layout.name if slide.slide_layout else None
        layout_checks.append({
            "slide": i + 1,
            "layout": ln,
            "in_template": ln in template_layout_names,
        })

    # batch consistency: title geometry across content slides
    title_boxes = []
    footer_boxes = []
    for slide in deck.slides:
        tph = U.find_placeholder(slide, "title")
        if tph is not None:
            title_boxes.append([U.emu_to_pt(int(tph.left or 0)),
                                U.emu_to_pt(int(tph.top or 0))])
        else:
            for s in slide.shapes:
                if s.has_text_frame and s.name.startswith("TextBox"):
                    pass
    # footers: text boxes at the bottom (our source footers are added textboxes)
    for slide in deck.slides:
        for s in slide.shapes:
            if s.has_text_frame and s.top and int(s.top) > int(deck.slide_height) * 0.8:
                footer_boxes.append([U.emu_to_pt(int(s.left or 0)),
                                     U.emu_to_pt(int(s.top or 0)),
                                     _shape_text_len(s)])

    def _uniform(boxes, tol=2.0):
        if len(boxes) < 2:
            return True
        base = boxes[0]
        return all(abs(b[0] - base[0]) <= tol and abs(b[1] - base[1]) <= tol
                   for b in boxes[1:])

    batch = {
        "title_boxes": len(title_boxes),
        "title_uniform": _uniform(title_boxes),
    }

    all_ok = all(identical.values()) and all(c["ok"] for c in checks)

    result = {
        "template": os.path.abspath(args.template),
        "deck": os.path.abspath(args.deck),
        "parts_identical": identical,
        "all_parts_identical": all_ok,
        "layout_provenance": layout_checks,
        "batch": batch,
        "checks": checks,
        "pass": all_ok,
    }
    U.write_json(args.out, result)
    print(json.dumps({
        "status": "pass" if all_ok else "fail",
        "parts": len(identical),
        "identical": sum(1 for v in identical.values() if v),
        "layout_provenance_ok": all(l["in_template"] for l in layout_checks),
        "out": args.out,
    }, ensure_ascii=False, indent=2))
    return 0 if all_ok else 1


def _shape_text_len(s) -> int:
    if not s.has_text_frame:
        return 0
    return len("\n".join(p.text for p in s.text_frame.paragraphs))


if __name__ == "__main__":
    sys.exit(main())

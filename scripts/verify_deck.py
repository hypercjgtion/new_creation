#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent read-back of a generated PPTX.

Re-opens the real file and checks: per-slide layout, title/claim text, numeric
values vs the model, table text, image presence/hash/width-height ratio, and
speaker notes. This does not certify scientific correctness.

Usage:
  python verify_deck.py deck-model.json presentation.pptx --out verification.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: E402


def _sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _shape_text(shape) -> str:
    if not getattr(shape, "has_text_frame", False):
        return ""
    return "\n".join(p.text for p in shape.text_frame.paragraphs)


def _all_slide_text(slide) -> str:
    return "\n".join(_shape_text(s) for s in slide.shapes)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("pptx")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tolerance", type=float, default=0.03)
    args = ap.parse_args()

    if not os.path.exists(args.pptx):
        print("ERROR: pptx not found", file=sys.stderr)
        return 2

    model = U.read_json(args.model, {})
    slides_model = model.get("slides") or []
    assets = model.get("assets") or []
    assets_by_id = {a.get("id"): a for a in assets}

    prs = Presentation(args.pptx)
    slides_actual = list(prs.slides)

    checks = []
    errors, warnings = [], []

    def ck(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            errors.append({"code": name, "detail": detail})

    ck("slide_count", len(slides_actual) == len(slides_model),
       f"model={len(slides_model)} actual={len(slides_actual)}")

    # read-back against the case's fixed slide-count contract (when declared)
    meta = model.get("meta") or {}
    target = meta.get("target_slide_count")
    if target is not None:
        try:
            ck("slide_count_vs_target", len(slides_actual) == int(target),
               f"actual={len(slides_actual)} target={int(target)}")
        except (TypeError, ValueError):
            warnings.append({"code": "slide_count_invalid",
                             "reason": f"target_slide_count not an integer: {target!r}"})

    n = min(len(slides_model), len(slides_actual))
    for i in range(n):
        sm = slides_model[i]
        sa = slides_actual[i]
        sid = sm.get("id") or f"s{i+1}"
        text = _all_slide_text(sa)

        layout_name = sa.slide_layout.name if sa.slide_layout else None
        ck(f"{sid}:layout", layout_name is not None, f"layout={layout_name}")

        # title presence
        if sm.get("title"):
            ck(f"{sid}:title_present", sm["title"].strip() in text,
               f"title={sm['title'][:60]!r}")

        # numeric verbatim: declared key numbers must appear in the rendered text
        for num in (sm.get("key_numbers") or []):
            ns = re.sub(r"[\s,]", "", str(num))
            present = ns in re.sub(r"[\s,]", "", text)
            ck(f"{sid}:number:{num}", present, f"num={num}")

        # figures
        expected_figs = sm.get("figures") or []
        actual_pics = [s for s in sa.shapes
                       if s.shape_type == MSO_SHAPE_TYPE.PICTURE or getattr(s, "image", None) is not None]
        ck(f"{sid}:figure_count", len(actual_pics) == len(expected_figs),
           f"model={len(expected_figs)} actual={len(actual_pics)}")
        for pi, pic in enumerate(actual_pics):
            try:
                img = pic.image
                blob = img.blob
                w, h = pic.width, pic.height
                ar = (w / h) if h else 0
                # find matching model asset
                if pi < len(expected_figs):
                    aid = expected_figs[pi].get("asset_id")
                    asset = assets_by_id.get(aid) if aid else None
                    if asset and asset.get("width_px") and asset.get("height_px"):
                        exp_ar = asset["width_px"] / asset["height_px"]
                        err = abs(ar - exp_ar) / exp_ar
                        ck(f"{sid}:fig{pi}:aspect", err <= args.tolerance,
                           f"ar={ar:.3f} expected={exp_ar:.3f} err={err:.4f}")
                    if asset and asset.get("sha256"):
                        got = _sha(blob)
                        ck(f"{sid}:fig{pi}:hash", got == asset["sha256"],
                           f"sha256 match={got == asset['sha256']}")
            except Exception as e:
                warnings.append({"code": "image_inspect_failed", "slide": sid, "reason": str(e)})

        # notes
        note_model = (sm.get("notes") or {}).get("speaker") or ""
        note_actual = ""
        try:
            if sa.has_notes_slide:
                note_actual = sa.notes_slide.notes_text_frame.text
        except Exception:
            pass
        if note_model:
            ck(f"{sid}:notes", note_model.strip()[:40] in note_actual,
               f"expected={note_model.strip()[:40]!r}")

    result = {
        "pptx": os.path.abspath(args.pptx),
        "pptx_sha256": U.sha256_file(args.pptx),
        "slides_model": len(slides_model),
        "slides_actual": len(slides_actual),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "pass": len(errors) == 0,
    }
    U.write_json(args.out, result)
    print(json.dumps({"status": "pass" if result["pass"] else "fail",
                      "checks": len(checks), "errors": len(errors),
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

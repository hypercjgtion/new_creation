#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply targeted, recorded edits to an existing PPTX without overwriting the
original. The source is backed up first; edits are described in an ops JSON and
every operation is logged with before/after hashes. On failure the original is
left untouched (operations are applied in memory, then saved once).

Supported ops: retitle, set_text, set_notes, replace_image, set_style,
add_evidence_footer, delete_slide.

Usage:
  python edit_deck.py original.pptx edits.json --out edited.pptx --report edit-report.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt, Emu  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402


def _get_slide(prs, idx):
    slides = list(prs.slides)
    if not (0 <= idx < len(slides)):
        return None
    return slides[idx]


def _find_shape(slide, name=None, text_contains=None):
    for s in slide.shapes:
        if name and s.name == name:
            return s
    for s in slide.shapes:
        if text_contains and s.has_text_frame and text_contains in s.text_frame.text:
            return s
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("original")
    ap.add_argument("edits")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args()

    if not os.path.exists(args.original):
        print("ERROR: original not found", file=sys.stderr)
        return 2
    edits = U.read_json(args.edits, {})
    ops = edits.get("ops") or []

    before_hash = U.sha256_file(args.original)
    backup = os.path.splitext(args.original)[0] + ".backup.pptx"
    try:
        shutil.copyfile(args.original, backup)
    except Exception:
        backup = None

    try:
        prs = Presentation(args.original)
    except Exception as e:
        print(f"ERROR: cannot open original: {e}", file=sys.stderr)
        return 3

    log = []
    for op in ops:
        otype = op.get("op")
        si = int(op.get("slide", 0))
        slide = _get_slide(prs, si)
        entry = {"op": otype, "slide": si, "status": "ok"}
        try:
            if otype == "delete_slide":
                sldIdLst = prs.slides._sldIdLst
                ids = list(sldIdLst)
                from pptx.oxml.ns import qn
                sldId = ids[si]
                rId = sldId.get(qn("r:id"))
                prs.part.drop_rel(rId)
                sldIdLst.remove(sldId)
            elif slide is None:
                entry["status"] = "no_slide"
            elif otype == "retitle":
                tph = U.find_placeholder(slide, "title")
                target = tph if tph is not None else _find_shape(slide)
                target.text_frame.text = op["text"]
            elif otype == "set_text":
                sh = _find_shape(slide, op.get("shape_name"), op.get("text_contains"))
                if sh is None:
                    entry["status"] = "shape_not_found"
                else:
                    sh.text_frame.text = op["text"]
            elif otype == "set_notes":
                slide.notes_slide.notes_text_frame.text = op["text"]
            elif otype == "replace_image":
                sh = _find_shape(slide, op.get("shape_name"), op.get("text_contains"))
                if sh is None:
                    entry["status"] = "shape_not_found"
                else:
                    left, top = sh.left, sh.top
                    w, h = sh.width, sh.height
                    sp = sh._element
                    sp.getparent().remove(sp)
                    slide.shapes.add_picture(op["path"], left, top, width=w, height=h)
            elif otype == "set_style":
                sh = _find_shape(slide, op.get("shape_name"), op.get("text_contains"))
                if sh is None:
                    entry["status"] = "shape_not_found"
                else:
                    for p in sh.text_frame.paragraphs:
                        for r in p.runs:
                            if op.get("size_pt"):
                                r.font.size = Pt(float(op["size_pt"]))
                            if op.get("bold") is not None:
                                r.font.bold = bool(op["bold"])
                            if op.get("color"):
                                r.font.color.rgb = RGBColor.from_string(op["color"])
            elif otype == "add_evidence_footer":
                text = op["text"]
                box = slide.shapes.add_textbox(Inches(0.5),
                                               Emu(int(prs.slide_height) - Inches(0.42)),
                                               Inches(9.5), Inches(0.34))
                tf = box.text_frame
                tf.word_wrap = False
                r = tf.paragraphs[0].add_run()
                U.set_text_run(r, text, 10, False, "595959", None, None)
            else:
                entry["status"] = "unknown_op"
        except Exception as e:
            entry["status"] = "failed"
            entry["reason"] = str(e)
        log.append(entry)

    prs.save(args.out)
    U.normalize_zip_timestamps(args.out)  # deterministic rebuilds
    after_hash = U.sha256_file(args.out)

    report = {
        "original": os.path.abspath(args.original),
        "before_sha256": before_hash,
        "after_sha256": after_hash,
        "backup": os.path.abspath(backup) if backup else None,
        "ops": log,
        "failed_ops": [e for e in log if e["status"] not in ("ok",)],
    }
    U.write_json(args.report, report)
    print(json.dumps({"status": "ok", "ops": len(log),
                      "failed": len(report["failed_ops"]),
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only extraction of an existing (starting) slide deck.

Extracts per-slide layout, shapes (text, geometry, tables), notes and embedded
images. Embedded images are written out byte-for-byte (sha256 unchanged) so a
migration can re-place them without losing pixels. Never modifies the source.

Usage:
  python extract_deck_content.py DECK.pptx --out starting-deck.json [--asset-dir DIR]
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
from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: E402
from pptx.util import Emu  # noqa: E402


def _img_sha256(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def shape_text(shape) -> str:
    if not shape.has_text_frame:
        return ""
    return "\n".join(p.text for p in shape.text_frame.paragraphs)


def shape_geometry(shape) -> dict:
    return {
        "left": int(shape.left or 0),
        "top": int(shape.top or 0),
        "width": int(shape.width or 0),
        "height": int(shape.height or 0),
        "rotation": float(getattr(shape, "rotation", 0) or 0),
    }


def extract_table(shape) -> dict:
    tbl = shape.table
    rows = []
    for r in tbl.rows:
        rows.append([c.text for c in r.cells])
    return {"rows": len(tbl.rows), "cols": len(tbl.columns), "cells": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", help="Path to starting .pptx deck")
    ap.add_argument("--out", required=True)
    ap.add_argument("--asset-dir", default=None)
    args = ap.parse_args()

    if not os.path.exists(args.deck):
        print(f"ERROR: deck not found: {args.deck}", file=sys.stderr)
        return 2

    try:
        prs = Presentation(args.deck)
    except Exception as e:
        print(f"ERROR: cannot open deck: {e}", file=sys.stderr)
        return 3

    asset_dir = args.asset_dir
    if asset_dir:
        os.makedirs(asset_dir, exist_ok=True)

    slides = []
    image_count = 0
    for si, slide in enumerate(prs.slides):
        layout = slide.slide_layout
        shapes = []
        images = []
        for shape in slide.shapes:
            entry = {
                "shape_id": shape.shape_id,
                "name": shape.name,
                "shape_type": str(shape.shape_type),
                "geometry": shape_geometry(shape),
                "text": shape_text(shape),
                "is_placeholder": shape.is_placeholder,
            }
            if shape.is_placeholder:
                entry["ph_idx"] = int(shape.placeholder_format.idx)
                entry["ph_type"] = U.PH_TYPE_NAMES.get(
                    int(shape.placeholder_format.type), str(shape.placeholder_format.type))
            if shape.has_table:
                entry["table"] = extract_table(shape)
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or getattr(shape, "image", None) is not None:
                try:
                    img = shape.image
                    blob = img.blob
                    ext = (img.ext or "png").lstrip(".")
                    fn = f"slide{si + 1:02d}_sh{shape.shape_id}.{ext}"
                    if asset_dir:
                        with open(os.path.join(asset_dir, fn), "wb") as f:
                            f.write(blob)
                    entry["image"] = {
                        "path": os.path.join(asset_dir, fn) if asset_dir else None,
                        "filename": fn,
                        "sha256": _img_sha256(blob),
                        "content_type": img.content_type,
                        "width_px": getattr(img, "size", (None, None))[0] if hasattr(img, "size") else None,
                        "height_px": getattr(img, "size", (None, None))[1] if hasattr(img, "size") else None,
                    }
                    images.append(entry["image"])
                    image_count += 1
                except Exception as e:
                    entry["image"] = {"error": str(e)}
            shapes.append(entry)

        notes_text = ""
        if slide.has_notes_slide:
            try:
                notes_text = slide.notes_slide.notes_text_frame.text
            except Exception:
                notes_text = ""

        slides.append({
            "slide_index": si,
            "slide_number": si + 1,
            "layout_name": layout.name if layout else None,
            "shapes": shapes,
            "images": images,
            "notes": notes_text,
        })

    report = {
        "deck_path": os.path.abspath(args.deck),
        "deck_sha256": U.sha256_file(args.deck),
        "slide_width": int(prs.slide_width),
        "slide_height": int(prs.slide_height),
        "num_slides": len(slides),
        "image_count": image_count,
        "theme_colors": U.theme_colors(prs),
        "theme_fonts": U.theme_fonts(prs),
        "slides": slides,
    }

    U.write_json(args.out, report)
    print(json.dumps({
        "status": "ok",
        "num_slides": len(slides),
        "image_count": image_count,
        "out": args.out,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

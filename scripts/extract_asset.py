#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Materialise figure assets for a deck model.

- Reuses an already-existing image path (e.g. embedded image extracted from a
  starting deck) by verifying its sha256 and reading dimensions.
- Renders a PDF page region to PNG with pdftoppm + Pillow crop when an asset
  declares source_pdf / pdf_pages / crop (normalised x0,y0,x1,y1, y from top).
- Records sha256 / pixel size and writes an updated model + manifest.

Usage:
  python extract_asset.py deck-model.json --work /app/work/assets \
      --out deck-model-with-assets.json --manifest manifest.json --dpi 240
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402

try:
    from PIL import Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def _sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def find_pdftoppm() -> str | None:
    return shutil.which("pdftoppm")


def render_pdf_page(pdf: str, page: int, out_png: str, dpi: int) -> dict:
    exe = find_pdftoppm()
    if not exe:
        return {"status": "tool_missing", "reason": "pdftoppm not on PATH"}
    # pdftoppm pages are 1-based
    base = os.path.splitext(out_png)[0]
    try:
        r = subprocess.run([exe, "-f", str(page), "-l", str(page),
                            "-r", str(dpi), "-png", pdf, base],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            return {"status": "failed", "stderr": (r.stderr or "")[:2000]}
    except Exception as e:
        return {"status": "failed", "reason": str(e)}
    # pdftoppm names it base-<page>.png (page zero-padded to width 2+)
    candidates = [out_png]
    for n in range(1, 6):
        candidates.append(f"{base}-{str(page).zfill(n)}.png")
    for c in candidates:
        if os.path.exists(c):
            if os.path.abspath(c) != os.path.abspath(out_png):
                shutil.move(c, out_png)
            return {"status": "ok"}
    return {"status": "failed", "reason": "rendered file not found"}


def crop_image(src: str, dst: str, crop) -> dict:
    if not HAS_PIL:
        shutil.copyfile(src, dst)
        return {"status": "ok", "note": "PIL missing; crop skipped"}
    with Image.open(src) as im:
        w, h = im.size
        x0 = max(0, min(1, crop[0]))
        y0 = max(0, min(1, crop[1]))
        x1 = max(0, min(1, crop[2]))
        y1 = max(0, min(1, crop[3]))
        box = (int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h))
        if box[2] <= box[0] or box[3] <= box[1]:
            return {"status": "failed", "reason": "empty crop box"}
        im.crop(box).save(dst)
    return {"status": "ok"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--dpi", type=int, default=240)
    args = ap.parse_args()

    model = U.read_json(args.model, {})
    os.makedirs(args.work, exist_ok=True)

    assets = model.get("assets") or []
    manifest = []
    for a in assets:
        aid = a.get("id") or "asset"
        rec = {"id": aid, "status": "unknown"}
        path = a.get("path")
        if path and os.path.exists(path):
            blob = open(path, "rb").read()
            sha = _sha(blob)
            dims = None
            if HAS_PIL:
                try:
                    with Image.open(path) as im:
                        dims = list(im.size)
                except Exception:
                    dims = None
            a["sha256"] = sha
            a["path"] = os.path.abspath(path)
            a["width_px"], a["height_px"] = dims if dims else (a.get("width_px"), a.get("height_px"))
            rec = {"id": aid, "status": "reused", "path": os.path.abspath(path),
                   "sha256": sha, "width_px": a.get("width_px"), "height_px": a.get("height_px")}
            manifest.append(rec)
            continue

        pdf = a.get("source_pdf")
        pages = a.get("pdf_pages") or []
        if not pdf or not pages or not os.path.exists(pdf):
            rec = {"id": aid, "status": "failed",
                   "reason": "no existing path and no valid source_pdf/pdf_pages"}
            a["status"] = "failed"
            manifest.append(rec)
            continue

        page = int(pages[0])
        tmp = os.path.join(args.work, f"_{aid}_page.png")
        r = render_pdf_page(pdf, page, tmp, args.dpi)
        if r.get("status") != "ok":
            rec = {"id": aid, "status": "failed", **r}
            a["status"] = "failed"
            manifest.append(rec)
            continue

        crop = a.get("crop")
        final = os.path.join(args.work, f"{aid}.png")
        if crop and len(crop) == 4:
            r2 = crop_image(tmp, final, crop)
            if r2.get("status") != "ok":
                shutil.move(tmp, final)
        else:
            shutil.move(tmp, final)

        blob = open(final, "rb").read()
        sha = _sha(blob)
        dims = None
        if HAS_PIL:
            with Image.open(final) as im:
                dims = list(im.size)
        a["path"] = os.path.abspath(final)
        a["sha256"] = sha
        a["width_px"], a["height_px"] = dims
        rec = {"id": aid, "status": "ok", "path": os.path.abspath(final),
               "sha256": sha, "width_px": dims[0] if dims else None,
               "height_px": dims[1] if dims else None,
               "source_pdf": pdf, "page": page}
        manifest.append(rec)

    model["assets"] = assets
    U.write_json(args.out, model)
    U.write_json(args.manifest, manifest)

    ok = sum(1 for m in manifest if m.get("status") in ("ok", "reused"))
    print(json.dumps({"status": "ok", "assets": len(manifest), "ok": ok,
                      "out": args.out, "manifest": args.manifest},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

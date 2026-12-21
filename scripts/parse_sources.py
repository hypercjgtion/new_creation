#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Parse and inventory source materials (paper PDFs, text, images).

For PDFs, prefers the system pdftotext binary and records page offsets. Read-only.
Never fabricates content; a failed parse is recorded, not guessed.

Usage:
  python parse_sources.py --input /input --out /app/work/sources/inventory.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402

PDF_EXTS = {".pdf"}
TEXT_EXTS = {".txt", ".md", ".json", ".csv", ".xml", ".yaml", ".yml", ".tex"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp"}


def find_pdftotext() -> str | None:
    return shutil.which("pdftotext")


def parse_pdf(path: str, out_txt: str) -> dict:
    exe = find_pdftotext()
    if not exe:
        return {"status": "tool_missing", "path": path, "reason": "pdftotext not on PATH"}
    try:
        r = subprocess.run([exe, "-enc", "UTF-8", path, out_txt],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            return {"status": "failed", "path": path,
                    "stderr": (r.stderr or "")[:2000]}
    except Exception as e:
        return {"status": "failed", "path": path, "reason": str(e)}

    if not os.path.exists(out_txt) or os.path.getsize(out_txt) == 0:
        # Retry with -layout to keep column structure
        try:
            subprocess.run([exe, "-enc", "UTF-8", "-layout", path, out_txt],
                           capture_output=True, text=True, timeout=120)
        except Exception:
            pass
    if not os.path.exists(out_txt):
        return {"status": "empty", "path": path, "reason": "no text produced"}

    # split pages with form feeds
    text = open(out_txt, "r", encoding="utf-8", errors="replace").read()
    pages = text.split("\f")
    # drop trailing empty page if the PDF ended with form feed
    while pages and pages[-1].strip() == "":
        pages.pop()
    return {
        "status": "ok",
        "path": path,
        "sha256": U.sha256_file(path),
        "text_file": out_txt,
        "chars": len(text),
        "pages": len(pages),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="Input directory to scan")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None, help="Work dir for extracted text")
    args = ap.parse_args()

    if not os.path.isdir(args.input):
        print(f"ERROR: input dir not found: {args.input}", file=sys.stderr)
        return 2

    work = args.work or os.path.join(os.path.dirname(args.out), "sources")
    os.makedirs(work, exist_ok=True)

    files = []
    for root, _dirs, names in os.walk(args.input):
        for n in sorted(names):
            if n.startswith("."):
                continue
            files.append(os.path.join(root, n))

    parsed = []
    for fp in files:
        ext = os.path.splitext(fp)[1].lower()
        rec = {"path": fp, "ext": ext, "size": os.path.getsize(fp),
               "sha256": U.sha256_file(fp)}
        if ext in PDF_EXTS:
            base = os.path.splitext(os.path.basename(fp))[0]
            txt = os.path.join(work, base + ".txt")
            rec["kind"] = "pdf"
            rec.update(parse_pdf(fp, txt))
        elif ext in TEXT_EXTS:
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    t = f.read()
                rec["kind"] = "text"
                rec["chars"] = len(t)
                rec["text_file"] = fp
                rec["status"] = "ok"
            except Exception as e:
                rec["kind"] = "text"
                rec["status"] = "failed"
                rec["reason"] = str(e)
        elif ext in IMAGE_EXTS:
            rec["kind"] = "image"
            rec["status"] = "ok"
        else:
            rec["kind"] = "other"
            rec["status"] = "unknown"
        parsed.append(rec)

    U.write_json(args.out, {"input_dir": os.path.abspath(args.input),
                            "files": parsed})
    ok = sum(1 for r in parsed if r.get("status") == "ok")
    print(json.dumps({"status": "ok", "files": len(parsed), "parsed_ok": ok,
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

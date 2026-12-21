#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export a PPTX to PDF + per-page PNG using a real Office backend (LibreOffice),
then extract text/font info with poppler tools. Honest reporting: a missing
backend yields exit code 2 and status 'unavailable', never a fabricated render.

Usage:
  python render_office.py presentation.pptx --model deck-model.json \
      --outdir /app/output/rendered --report office-render.json [--dpi 150]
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


def which(name):
    return shutil.which(name)


def find_office() -> str | None:
    for cand in ("soffice", "libreoffice"):
        p = which(cand)
        if p:
            return p
    # common Linux paths
    for p in ("/usr/bin/soffice", "/usr/bin/libreoffice", "/opt/libreoffice/program/soffice"):
        if os.path.exists(p):
            return p
    return None


def run(cmd, timeout=300):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, "", "command not found"
    except Exception as e:
        return 1, "", str(e)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--model", default=None)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--dpi", type=int, default=150)
    args = ap.parse_args()

    if not os.path.exists(args.pptx):
        print("ERROR: pptx not found", file=sys.stderr)
        return 2

    os.makedirs(args.outdir, exist_ok=True)
    office = find_office()
    report = {
        "pptx": os.path.abspath(args.pptx),
        "pptx_sha256": U.sha256_file(args.pptx),
        "renderer": office or None,
        "status": "unknown",
        "pdf": None,
        "pages": 0,
        "pngs": [],
        "pdf_text_searchable": None,
        "fonts": None,
        "errors": [],
    }

    if not office:
        report["status"] = "unavailable"
        report["errors"].append({"code": "office_backend_missing",
                                 "detail": "no soffice/libreoffice on PATH"})
        U.write_json(args.report, report)
        print(json.dumps({"status": "unavailable", "reason": "office backend missing"},
                         ensure_ascii=False))
        return 2

    # convert to PDF; isolate a LibreOffice profile so concurrent runs do not clash
    pdf_dir = os.path.join(args.outdir, "pdf")
    os.makedirs(pdf_dir, exist_ok=True)
    profile = os.path.join(args.outdir, ".lo_profile")
    cmd = [office, "--headless", f"-env:UserInstallation=file://{os.path.abspath(profile)}",
           "--convert-to", "pdf", "--outdir", pdf_dir, os.path.abspath(args.pptx)]
    rc, out, err = run(cmd)
    pdf_name = os.path.splitext(os.path.basename(args.pptx))[0] + ".pdf"
    pdf_path = os.path.join(pdf_dir, pdf_name)
    if rc != 0 or not os.path.exists(pdf_path):
        # one retry without the profile flag (some builds reject -env)
        rc2, out2, err2 = run([office, "--headless", "--convert-to", "pdf",
                               "--outdir", pdf_dir, os.path.abspath(args.pptx)])
        if rc2 == 0 and os.path.exists(pdf_path):
            rc, err = 0, ""
        else:
            err = (err or "") or (err2 or "")
    if rc != 0 or not os.path.exists(pdf_path):
        report["status"] = "failed"
        report["errors"].append({"code": "pdf_convert_failed", "returncode": rc,
                                 "stderr": (err or "")[:2000]})
        U.write_json(args.report, report)
        print(json.dumps({"status": "failed", "returncode": rc, "stderr": (err or "")[:500]},
                         ensure_ascii=False))
        return 3
    report["pdf"] = os.path.abspath(pdf_path)
    report["pdf_byte_sha256"] = U.sha256_file(pdf_path)

    # expected slide count (read the pptx read-only) for page-count cross-check
    expected_slides = None
    try:
        from pptx import Presentation
        expected_slides = len(list(Presentation(args.pptx).slides))
        report["expected_slides"] = expected_slides
    except Exception as e:
        report["errors"].append({"code": "slide_count_unreadable", "detail": str(e)})

    # PDF text searchability
    pdt = which("pdftotext")
    if pdt:
        txt_path = os.path.join(pdf_dir, "rendered.txt")
        rc2, _, _ = run([pdt, "-enc", "UTF-8", pdf_path, txt_path])
        if rc2 == 0 and os.path.exists(txt_path):
            txt = open(txt_path, "r", encoding="utf-8", errors="replace").read()
            report["pdf_text_searchable"] = len(txt.strip()) > 0
            report["pdf_text_chars"] = len(txt)

    # font embedding
    pdf_fonts = which("pdffonts")
    if pdf_fonts:
        rc3, stdout, _ = run([pdf_fonts, pdf_path])
        if rc3 == 0:
            report["fonts"] = stdout.strip()

    # per-page PNG via pdftoppm
    ppm = which("pdftoppm")
    if ppm:
        png_base = os.path.join(args.outdir, "page")
        rc4, _, _ = run([ppm, "-r", str(args.dpi), "-png", pdf_path, png_base])
        if rc4 == 0:
            pngs = sorted(f for f in os.listdir(args.outdir) if f.startswith("page") and f.endswith(".png"))
            report["pngs"] = [os.path.abspath(os.path.join(args.outdir, f)) for f in pngs]
            report["pages"] = len(pngs)

    # blank-page detection (all-white pages suggest a failed render/content loss)
    if report["pngs"]:
        try:
            from PIL import Image
            blank = []
            for png in report["pngs"]:
                with Image.open(png).convert("L") as im:
                    small = im.resize((64, 48))
                    extrema = small.getextrema()
                    # near-white mean => blank
                    pixels = list(small.getdata())
                    mean = sum(pixels) / len(pixels)
                    if mean > 250:
                        blank.append(os.path.basename(png))
            report["blank_pages"] = blank
            if blank:
                report["errors"].append({"code": "blank_page_detected",
                                         "detail": f"{len(blank)} near-white page(s): {blank[:8]}"})
        except Exception as e:
            report["errors"].append({"code": "blank_detect_failed", "detail": str(e)})

    # page-count cross-check
    if expected_slides is not None and report["pages"] and report["pages"] != expected_slides:
        report["errors"].append({"code": "page_count_mismatch",
                                 "expected": expected_slides, "actual": report["pages"]})

    # font availability (font-discovery: fc-list)
    fclist = which("fc-list")
    if fclist:
        rc6, stdout, _ = run([fclist, ":file", "family"])
        if rc6 == 0:
            report["available_fonts"] = (stdout or "").strip()[:8000]

    # page count fallback from pdfinfo if pdftoppm missing
    if report["pages"] == 0:
        pdfinfo = which("pdfinfo")
        if pdfinfo:
            rc5, stdout, _ = run([pdfinfo, pdf_path])
            if rc5 == 0:
                for line in stdout.splitlines():
                    if line.startswith("Pages:"):
                        report["pages"] = int(line.split(":")[1].strip())

    report["status"] = "ok"
    U.write_json(args.report, report)
    print(json.dumps({
        "status": "ok",
        "pdf": report["pdf"],
        "pages": report["pages"],
        "expected_slides": report.get("expected_slides"),
        "blank_pages": report.get("blank_pages", []),
        "text_searchable": report["pdf_text_searchable"],
        "out": args.report,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

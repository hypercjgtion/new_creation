#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check whether a template's declared theme fonts are actually available on
this machine (font-discovery via fc-list), so missing fonts are recorded rather
than silently substituted at render time.

Usage:
  python check_fonts.py TEMPLATE.pptx --out font-check.json
  python check_fonts.py --fonts-json theme-fonts.json --out font-check.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402


def fc_families() -> set:
    exe = shutil.which("fc-list")
    if not exe:
        return set()
    try:
        r = subprocess.run([exe, "family"], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return set()
        return {line.strip().lower() for line in r.stdout.splitlines() if line.strip()}
    except Exception:
        return set()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("template", nargs="?", default=None)
    ap.add_argument("--fonts-json", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    fonts = {}
    if args.fonts_json:
        data = U.read_json(args.fonts_json, {})
        fonts = data.get("theme_fonts", data)
    elif args.template and os.path.exists(args.template):
        try:
            fonts = U.theme_fonts(Presentation(args.template))
        except Exception as e:
            print(f"ERROR: cannot read template fonts: {e}", file=sys.stderr)
            return 2
    else:
        print("ERROR: provide TEMPLATE.pptx or --fonts-json", file=sys.stderr)
        return 2

    available = fc_families()
    declared = set()
    for mf in fonts.values():
        if not isinstance(mf, dict):
            continue
        for lang in ("latin", "ea", "cs"):
            t = (mf.get(lang) or "").strip()
            if t:
                declared.add(t)

    CJK_HINT = re.compile("[\u4e00-\u9fff]|noto sans cjk|source han|simsun|simhei|"
                          "yahei|songti|heiti|kaiti|fangsong|ming|gothic", re.I)
    CJK_FALLBACKS = ("Noto Sans CJK SC", "Source Han Sans SC", "SimHei", "Microsoft YaHei", "SimSun")
    LATIN_FALLBACKS = ("Arial", "Calibri", "Helvetica", "Liberation Sans", "DejaVu Sans")

    def _candidates(fam):
        f = fam.lower()
        return sorted({a for a in available if f and (f in a or a in f)})[:5]

    def _generic(font_name):
        pool = CJK_FALLBACKS if CJK_HINT.search(font_name) else LATIN_FALLBACKS
        for name in pool:
            if name.lower() in available:
                return name
        return None

    checks = []
    missing = []
    for t in sorted(declared):
        hit = t.lower() in available
        fam = t.lower().split(",")[0].strip()
        partial = any(fam in a for a in available) if fam else False
        candidates = _candidates(fam)
        checks.append({"font": t, "available": hit, "partial_match": partial})
        if not hit:
            missing.append({
                "font": t,
                "partial_match": partial,
                "fallback_candidates": candidates,
                "generic_fallback": _generic(t),
                "advice": ("use an available fallback and record the substitution"
                           if (partial or candidates or _generic(t))
                           else "no candidate found; substitute at render and record"),
            })

    report = {
        "font_backend": "fc-list" if available else "unavailable",
        "declared_fonts": sorted(declared),
        "available_sample": sorted(available)[:30],
        "missing": missing,
        "checks": checks,
        "all_present": len(missing) == 0,
    }
    U.write_json(args.out, report)
    print(json.dumps({"status": "ok", "declared": len(declared),
                      "missing": len(missing), "font_backend": report["font_backend"],
                      "out": args.out}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

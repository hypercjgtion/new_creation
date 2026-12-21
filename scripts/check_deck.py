#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate a deck-model.json before generation (draw-time rejection).

Checks structural contract, dangling asset references, numeric-verbatim binding
against the slide's own locator quotes, and note/limit coverage. 'pass' means the
input contract is satisfied, NOT that the scientific extraction is reviewed.

Usage:
  python check_deck.py deck-model.json --out model-check.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402

NUM_RE = re.compile(r"\d+(?:[.,]\d+)?%?")


def norm(s: str) -> str:
    return re.sub(r"[\s,]", "", s or "")


def _numbers_in(text: str) -> set:
    return {norm(m) for m in NUM_RE.findall(text or "")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model", help="deck-model.json path")
    ap.add_argument("--out", required=True)
    ap.add_argument("--policy", default=None)
    args = ap.parse_args()

    model = U.read_json(args.model, {})
    errors, warnings = [], []

    meta = model.get("meta") or {}
    if not meta.get("template"):
        errors.append({"code": "template_missing",
                       "detail": "meta.template is required (path/sha256 of target template)"})

    slides = model.get("slides")
    if not isinstance(slides, list) or not slides:
        errors.append({"code": "slides_empty", "detail": "slides must be a non-empty list"})
        slides = slides or []

    # Fixed audience/time/slide-count contract: the case may pin an exact page
    # count (or a range). Enforce it here so a deck that drifts from the brief is
    # rejected before generation rather than discovered after export.
    target = meta.get("target_slide_count")
    lo = meta.get("slide_count_min")
    hi = meta.get("slide_count_max")
    n_slides = len(slides)
    if target is not None:
        try:
            if n_slides != int(target):
                errors.append({"code": "slide_count_mismatch",
                               "detail": f"model has {n_slides} slides, case target is {int(target)}"})
        except (TypeError, ValueError):
            warnings.append({"code": "slide_count_invalid",
                             "detail": f"target_slide_count not an integer: {target!r}"})
    if lo is not None and n_slides < int(lo):
        errors.append({"code": "slide_count_below_min",
                       "detail": f"model has {n_slides} slides, minimum is {int(lo)}"})
    if hi is not None and n_slides > int(hi):
        errors.append({"code": "slide_count_above_max",
                       "detail": f"model has {n_slides} slides, maximum is {int(hi)}"})

    assets = model.get("assets") or []
    asset_ids = {a.get("id") for a in assets if a.get("id")}
    asset_by_id = {a.get("id"): a for a in assets}

    seen_ids = set()
    for si, s in enumerate(slides):
        sid = s.get("id") or f"slide{si}"
        if sid in seen_ids:
            errors.append({"code": "duplicate_slide_id", "slide": sid})
        seen_ids.add(sid)

        stype = s.get("type") or "content"
        if stype in ("title", "section"):
            continue
        if not s.get("title"):
            warnings.append({"code": "title_missing", "slide": sid})

        loc = s.get("claim_locator") or s.get("locator")
        if stype in ("content", "results", "conclusion") and not loc:
            warnings.append({"code": "locator_missing", "slide": sid,
                             "detail": "content slides should carry claim_locator"})

        # figures
        for fi, fig in enumerate(s.get("figures") or []):
            aid = fig.get("asset_id")
            if aid and aid not in asset_ids:
                errors.append({"code": "dangling_asset_reference",
                               "slide": sid, "figure": fi, "asset_id": aid})
            if not aid and not fig.get("path"):
                errors.append({"code": "figure_missing_source",
                               "slide": sid, "figure": fi,
                               "detail": "figure needs asset_id or inline path"})
            if not fig.get("caption"):
                warnings.append({"code": "caption_missing", "slide": sid, "figure": fi})

        # table rows numeric verbatim
        tbl = s.get("table")
        if tbl:
            rows = tbl.get("rows") or []
            if not tbl.get("locator"):
                warnings.append({"code": "table_locator_missing", "slide": sid})

        # numeric verbatim: numbers explicitly declared must appear in the quote
        declared = s.get("key_numbers") or []
        q = (loc or {}).get("quote") or ""
        qnum = _numbers_in(q)
        for n in declared:
            if norm(str(n)) and norm(str(n)) not in qnum:
                errors.append({"code": "numeric_not_verbatim", "slide": sid,
                               "number": n,
                               "detail": "declared key_number not present in locator quote"})

        # notes coverage
        notes = s.get("notes") or {}
        if stype in ("content", "results", "conclusion") and not notes.get("speaker"):
            warnings.append({"code": "notes_missing", "slide": sid,
                             "detail": "content slides should have speaker notes"})

    # assets referenced but never used (warning)
    used_assets = set()
    for s in slides:
        for fig in s.get("figures") or []:
            if fig.get("asset_id"):
                used_assets.add(fig["asset_id"])
    for a in assets:
        if a.get("id") and a["id"] not in used_assets:
            warnings.append({"code": "unused_asset", "asset_id": a["id"]})

    result = {
        "model": os.path.abspath(args.model),
        "slides": len(slides),
        "assets": len(assets),
        "slide_count_contract": {
            "target": target, "min": lo, "max": hi, "actual": len(slides),
        },
        "errors": errors,
        "warnings": warnings,
        "pass": len(errors) == 0,
    }
    U.write_json(args.out, result)
    print(json.dumps({"status": "pass" if result["pass"] else "fail",
                      "errors": len(errors), "warnings": len(warnings),
                      "out": args.out}, ensure_ascii=False, indent=2))
    if errors:
        for e in errors[:10]:
            print("  ERR", e.get("code"), e.get("slide"), e.get("detail", ""))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())

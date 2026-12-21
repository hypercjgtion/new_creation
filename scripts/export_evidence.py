#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Export the evidence mapping, speaker notes and a clean presentation model
from the deck model so a third party can re-run and re-check page by page.

Usage:
  python export_evidence.py deck-model.json --outdir /app/output
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402


def _loc_str(loc) -> str:
    if not loc:
        return ""
    parts = []
    if loc.get("source"):
        parts.append(str(loc["source"]))
    if loc.get("pages"):
        parts.append("p." + ",".join(str(p) for p in loc["pages"]))
    if loc.get("table"):
        parts.append("Table " + str(loc["table"]))
    if loc.get("figure"):
        parts.append("Fig. " + str(loc["figure"]))
    return "; ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()

    model = U.read_json(args.model, {})
    os.makedirs(args.outdir, exist_ok=True)

    slides = model.get("slides") or []

    # 1. clean presentation model
    U.write_json(os.path.join(args.outdir, "presentation_model.json"), model)

    # 2. evidence map json
    evidence = []
    for s in slides:
        loc = s.get("claim_locator") or s.get("locator") or {}
        rec = {
            "slide_id": s.get("id"),
            "type": s.get("type"),
            "title": s.get("title"),
            "claim": s.get("claim"),
            "locator": loc,
            "locator_str": _loc_str(loc),
            "figures": [{"asset_id": f.get("asset_id"), "caption": f.get("caption"),
                         "locator": f.get("caption_locator") or f.get("locator") or {}}
                        for f in (s.get("figures") or [])],
            "bullets": [{"text": b.get("text"), "locator": b.get("locator") or {}}
                        for b in (s.get("bullets") or [])],
            "table_locator": (s.get("table") or {}).get("locator") or {},
        }
        evidence.append(rec)
    U.write_json(os.path.join(args.outdir, "evidence-map.json"),
                 {"meta": model.get("meta"), "slides": evidence})

    # 3. evidence map markdown
    lines = ["# Evidence map", ""]
    meta = model.get("meta") or {}
    if meta.get("title"):
        lines += [f"Deck: {meta['title']}", ""]
    for s in slides:
        lines += [f"## {s.get('id')} · {s.get('type')} — {s.get('title', '')}", ""]
        if s.get("claim"):
            lines += [f"**Claim:** {s['claim']}", ""]
        if loc := (s.get("claim_locator") or s.get("locator")):
            lines += [f"- Locator: `{_loc_str(loc)}`", ""]
            if loc.get("quote"):
                lines += [f"- Quote: “{loc['quote']}”", ""]
        for f in (s.get("figures") or []):
            fl = f.get("caption_locator") or f.get("locator") or {}
            lines += [f"- Figure: {f.get('caption', '')} — `{_loc_str(fl)}`", ""]
        for b in (s.get("bullets") or []):
            bl = b.get("locator") or {}
            lines += [f"- {b.get('text', '')} `{_loc_str(bl)}`", ""]
        lines += [""]
    open(os.path.join(args.outdir, "evidence-map.md"), "w", encoding="utf-8").write("\n".join(lines))

    # 4. speaker notes
    notes_lines = ["# Speaker notes", ""]
    for s in slides:
        n = s.get("notes") or {}
        notes_lines += [f"## {s.get('id')} · {s.get('title', '')}", ""]
        if n.get("speaker"):
            notes_lines += [n["speaker"], ""]
        if n.get("limits"):
            notes_lines += [f"*Limits:* {n['limits']}", ""]
        notes_lines += [""]
    open(os.path.join(args.outdir, "speaker-notes.md"), "w", encoding="utf-8").write("\n".join(notes_lines))

    print(json.dumps({
        "status": "ok",
        "slides": len(slides),
        "files": ["presentation_model.json", "evidence-map.json", "evidence-map.md",
                  "speaker-notes.md"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

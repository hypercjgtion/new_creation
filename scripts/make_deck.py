#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate an editable .pptx by applying a deck model to a real target template.

The template is opened as the base, so its masters, layouts, theme fonts and
theme colors are genuinely inherited (the slide parts reference the template's
parts; nothing is re-created from a blank presentation). Slides are added via
`add_slide(layout)`, keeping layout->master->theme inheritance.

Automatic font shrinking is DISABLED: overflow is estimated conservatively and
reported so the caller trims/splits content instead of squashing it illegibly.

Usage:
  python make_deck.py deck-model.json --out presentation.pptx \
      --report build.json [--layout-preview layout-preview.svg] [--policy assets/layout-policy.json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt, Emu  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR  # noqa: E402

DEFAULT_POLICY = {
    "font_ladder_pt": {"cover_title": 32, "slide_title": 28, "section_header": 24,
                       "body": 18, "bullet": 16, "table": 12, "caption": 12, "footer": 10},
    "hard_min_pt": {"body": 14, "caption": 10, "footer": 8},
    "title_max_lines": 2,
    "spacing": {"title_space_after_pt": 6, "bullet_space_after_pt": 6, "line_spacing": 1.15},
    "width_model": {"cjk_em": 1.0, "latin_em": 0.52, "digit_em": 0.55, "space_em": 0.26},
    "figure": {"min_short_edge_pt": 144, "aspect_tolerance": 0.03},
}


def _drop_all_slides(prs):
    """Remove every slide from the presentation (templates' sample slides)."""
    from pptx.oxml.ns import qn
    sldIdLst = prs.slides._sldIdLst
    for sldId in list(sldIdLst):
        rId = sldId.get(qn("r:id"))
        prs.part.drop_rel(rId)
        sldIdLst.remove(sldId)


def _shape_box_pt(shape) -> dict:
    return {"left": U.emu_to_pt(int(shape.left or 0)),
            "top": U.emu_to_pt(int(shape.top or 0)),
            "width": U.emu_to_pt(int(shape.width or 0)),
            "height": U.emu_to_pt(int(shape.height or 0))}


def _fit_report(text: str, box, size_pt: float, policy: dict, max_lines: int | None = None) -> dict:
    wm = policy["width_model"]
    lines = U.estimate_lines(text, box["width"], size_pt,
                             cjk_em=wm["cjk_em"], latin_em=wm["latin_em"])
    line_h = size_pt * policy["spacing"]["line_spacing"] * 1.2
    capacity = int(box["height"] / line_h) if line_h > 0 else 0
    ok = lines <= capacity
    if max_lines is not None:
        ok = ok and lines <= max_lines
    return {"text": text, "size_pt": size_pt, "est_lines": lines,
            "capacity_lines": capacity, "ok": ok}


def _write_title(shape, text: str, size_pt: float, ea_font: str | None,
                 color_hex: str | None) -> None:
    tf = shape.text_frame
    tf.word_wrap = True
    tf.text = text
    p = tf.paragraphs[0]
    for r in p.runs:
        r.font.size = Pt(size_pt)
        r.font.bold = True
        if color_hex:
            r.font.color.rgb = RGBColor.from_string(color_hex)
        if ea_font:
            U.set_text_run(r, r.text, size_pt, True, color_hex, None, ea_font)


def _write_body(shape, bullets, body_text, size_pt: float, ea_font: str | None,
                color_hex: str | None, policy: dict) -> None:
    tf = shape.text_frame
    tf.word_wrap = True
    tf.clear()
    if body_text:
        p = tf.paragraphs[0]
        r = p.add_run()
        U.set_text_run(r, body_text, size_pt, False, color_hex, None, ea_font)
        p.space_after = Pt(policy["spacing"]["bullet_space_after_pt"])
        p.line_spacing = policy["spacing"]["line_spacing"]
    for b in (bullets or []):
        text = b.get("text", "")
        level = int(b.get("level", 0))
        if len(tf.paragraphs) == 1 and not tf.paragraphs[0].runs and not body_text:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.level = level
        p.space_after = Pt(policy["spacing"]["bullet_space_after_pt"])
        p.line_spacing = policy["spacing"]["line_spacing"]
        r = p.add_run()
        U.set_text_run(r, text, size_pt, False, color_hex, None, ea_font)


def _add_footer(slide, text: str, size_pt: float, ea_font: str | None,
                color_hex: str | None, prs) -> None:
    """Place a source/evidence footer text box at the bottom-left, uniform across
    slides (batch consistency)."""
    left = Inches(0.5)
    top = Emu(int(prs.slide_height) - Inches(0.42))
    width = Inches(9.5)
    height = Inches(0.34)
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = False
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    p = tf.paragraphs[0]
    r = p.add_run()
    U.set_text_run(r, text, size_pt, False, color_hex, None, ea_font)


def _place_figures(slide, figures, assets_by_id, prs, policy, content_box, report):
    """Place figures preserving aspect ratio. Returns list of figure reports."""
    figs = []
    n = len(figures)
    if n == 0:
        return figs
    min_short = policy["figure"]["min_short_edge_pt"]
    tol = policy["figure"]["aspect_tolerance"]
    for i, fig in enumerate(figures):
        aid = fig.get("asset_id")
        asset = assets_by_id.get(aid) if aid else None
        path = fig.get("path") or (asset.get("path") if asset else None)
        frep = {"index": i, "asset_id": aid, "caption": fig.get("caption"), "status": "ok"}
        if not path or not os.path.exists(path):
            frep["status"] = "missing_image"
            report.setdefault("errors", []).append(
                {"code": "figure_file_missing", "asset_id": aid, "path": path})
            figs.append(frep)
            continue
        try:
            pic = slide.shapes.add_picture(path, Inches(0), Inches(0))
        except Exception as e:
            frep["status"] = "add_failed"
            frep["reason"] = str(e)
            figs.append(frep)
            continue
        # aspect ratio from actual pixels
        w_px, h_px = asset.get("width_px"), asset.get("height_px")
        if not w_px or not h_px:
            from PIL import Image
            with Image.open(path) as im:
                w_px, h_px = im.size
        native_ar = w_px / h_px if h_px else 1.0

        # target width: explicit width_in, else share the content box horizontally
        target_w = fig.get("width_in")
        gap = 0.2
        if target_w:
            w_in = float(target_w)
        elif n == 1:
            w_in = min(content_box["width"] / 72.0 * 0.9, 6.5)
        else:
            w_in = (content_box["width"] / 72.0 - gap * (n - 1)) / n
        h_in = w_in / native_ar

        # vertical: content box top, capped to fit
        max_h = content_box["height"] / 72.0 * 0.72
        if h_in > max_h:
            h_in = max_h
            w_in = h_in * native_ar

        # horizontal position
        if n == 1:
            x_in = content_box["left"] / 72.0 + (content_box["width"] / 72.0 - w_in) / 2
        else:
            x_in = content_box["left"] / 72.0 + i * (w_in + gap)
        y_in = content_box["top"] / 72.0

        pic.left = Inches(x_in)
        pic.top = Inches(y_in)
        pic.width = Inches(w_in)
        pic.height = Inches(h_in)

        # aspect check
        placed_ar = w_in / h_in
        ar_err = abs(placed_ar - native_ar) / native_ar if native_ar else 0
        if ar_err > tol:
            frep["status"] = "aspect_distorted"
            frep["aspect_error"] = round(ar_err, 4)
            report.setdefault("errors", []).append(
                {"code": "aspect_distorted", "asset_id": aid, "aspect_error": round(ar_err, 4)})

        short_pt = min(w_in, h_in) * 72.0
        frep["short_edge_pt"] = round(short_pt, 1)
        if short_pt < min_short:
            frep["status"] = "too_small"
            report.setdefault("errors", []).append(
                {"code": "figure_too_small", "asset_id": aid, "short_edge_pt": round(short_pt, 1),
                 "min": min_short})

        # caption below the figure
        cap = fig.get("caption")
        if cap:
            cap_box = slide.shapes.add_textbox(
                Inches(x_in), Inches(y_in + h_in + 0.06), Inches(w_in), Inches(0.5))
            ctf = cap_box.text_frame
            ctf.word_wrap = True
            cp = ctf.paragraphs[0]
            cr = cp.add_run()
            U.set_text_run(cr, cap, policy["font_ladder_pt"]["caption"], False,
                           "555555", None, "inherit")
        frep["geometry"] = {"left_in": round(x_in, 3), "top_in": round(y_in, 3),
                            "width_in": round(w_in, 3), "height_in": round(h_in, 3)}
        figs.append(frep)
    return figs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--layout-preview", default=None)
    ap.add_argument("--policy", default=None)
    args = ap.parse_args()

    model = U.read_json(args.model, {})
    meta = model.get("meta") or {}
    template_path = (meta.get("template") or {}).get("path")
    if not template_path or not os.path.exists(template_path):
        print("ERROR: meta.template.path missing or not found", file=sys.stderr)
        return 2

    policy = DEFAULT_POLICY
    if args.policy and os.path.exists(args.policy):
        policy = U.read_json(args.policy, policy)
        for k, v in DEFAULT_POLICY.items():
            policy.setdefault(k, v)

    prs = Presentation(template_path)
    colors = U.theme_colors(prs)
    fonts = U.theme_fonts(prs)
    # theme body color: default dark from dk1/dk2, title uses dk2/accent1
    body_hex = colors.get("dk1", "000000")
    title_hex = colors.get("dk2") or colors.get("accent1") or "1F4E79"
    footer_hex = "595959"
    major = fonts.get("majorFont") or {}
    minor = fonts.get("minorFont") or {}
    ea_font = minor.get("ea") or major.get("ea") or None

    slides = model.get("slides") or []
    assets = model.get("assets") or []
    assets_by_id = {a.get("id"): a for a in assets}

    initial_slides = len(list(prs.slides))
    if meta.get("strip_template_slides"):
        _drop_all_slides(prs)
        initial_slides_after = 0
    else:
        initial_slides_after = initial_slides

    report = {
        "template_path": os.path.abspath(template_path),
        "template_sha256": U.sha256_file(template_path),
        "initial_template_slides": initial_slides,
        "slides_after_strip": initial_slides_after,
        "theme_colors": colors,
        "theme_fonts": fonts,
        "ea_font": ea_font,
        "slides": [],
        "errors": [],
        "warnings": [],
    }

    ladder = policy["font_ladder_pt"]
    for si, s in enumerate(slides):
        sid = s.get("id") or f"s{si + 1:02d}"
        stype = s.get("type") or "content"
        layout = U.resolve_layout(prs, s.get("template_layout"))
        if layout is None:
            report["errors"].append({"code": "layout_unresolved", "slide": sid,
                                     "ref": s.get("template_layout")})
            layout = prs.slide_masters[0].slide_layouts[6]  # Blank fallback
        slide = prs.slides.add_slide(layout)
        srep = {"id": sid, "type": stype, "layout": layout.name,
                "layout_index": int(s.get("template_layout")) if isinstance(s.get("template_layout"), int) else None}

        # Title
        title_ph = U.find_placeholder(slide, "title")
        title = s.get("title") or ""
        title_size = ladder["cover_title"] if stype == "title" else (
            ladder["section_header"] if stype == "section" else ladder["slide_title"])
        if title_ph:
            _write_title(title_ph, title, title_size, ea_font, title_hex)
            box = _shape_box_pt(title_ph)
            fit = _fit_report(title, box, title_size, policy,
                              max_lines=None if stype == "title" else policy["title_max_lines"])
            srep["title_fit"] = fit
            if not fit["ok"]:
                report["warnings"].append({"code": "title_overflow", "slide": sid, **fit})
        elif title:
            # no title placeholder: add textbox at uniform position (batch consistency)
            tbox = slide.shapes.add_textbox(Inches(0.5), Inches(0.35), Inches(12.33), Inches(0.9))
            _write_title(tbox, title, title_size, ea_font, title_hex)

        # Content area box (for figures) — fallback when no body placeholder
        content_box = {"left": Inches(0.5), "top": Inches(1.7),
                       "width": Inches(12.33), "height": Inches(4.6)}

        # Body
        body_ph = U.find_placeholder(slide, "body") or U.find_placeholder(slide, "object")
        bullets = s.get("bullets") or []
        body_text = s.get("body_text") or ""
        if (bullets or body_text):
            if body_ph:
                _write_body(body_ph, bullets, body_text, ladder["body"], ea_font, body_hex, policy)
                content_box = _shape_box_pt(body_ph)
                # estimate fit
                size_pt = ladder["body"]
                wm = policy["width_model"]
                total_lines = 0
                texts = [body_text] + [b.get("text", "") for b in bullets]
                for t in texts:
                    total_lines += U.estimate_lines(t, content_box["width"], size_pt,
                                                    cjk_em=wm["cjk_em"], latin_em=wm["latin_em"])
                line_h = size_pt * policy["spacing"]["line_spacing"] * 1.2
                capacity = int(content_box["height"] / line_h) if line_h else 0
                srep["body_fit"] = {"est_lines": total_lines, "capacity_lines": capacity,
                                    "ok": total_lines <= capacity}
                if total_lines > capacity:
                    report["warnings"].append({"code": "body_overflow", "slide": sid,
                                               "est_lines": total_lines, "capacity_lines": capacity})
            else:
                # no body placeholder: add a text box in the content area
                bbox = slide.shapes.add_textbox(Inches(0.5), Inches(1.7), Inches(12.33), Inches(4.6))
                _write_body(bbox, bullets, body_text, ladder["body"], ea_font, body_hex, policy)

        # Figures
        figs = s.get("figures") or []
        if figs:
            fig_reports = _place_figures(slide, figs, assets_by_id, prs, policy,
                                         content_box, report)
            srep["figures"] = fig_reports
            # if figures placed, body text should have been trimmed; move body up if both present
        srep["num_figures"] = len(figs)

        # Footer / source
        src = s.get("source_footer") or ""
        if src:
            _add_footer(slide, src, ladder["footer"], ea_font, footer_hex, prs)

        # Speaker notes
        notes = s.get("notes") or {}
        note_text = notes.get("speaker") or ""
        if notes.get("limits"):
            note_text = (note_text + "\n[Limits] " + notes["limits"]).strip()
        if note_text:
            try:
                slide.notes_slide.notes_text_frame.text = note_text
                srep["notes_chars"] = len(note_text)
            except Exception as e:
                report["warnings"].append({"code": "notes_write_failed", "slide": sid,
                                           "reason": str(e)})

        report["slides"].append(srep)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    prs.save(args.out)
    U.normalize_zip_timestamps(args.out)  # deterministic rebuilds (fixed zip mtimes)
    report["output_sha256"] = U.sha256_file(args.out)

    U.write_json(args.report, report)
    print(json.dumps({
        "status": "ok",
        "slides": len(slides),
        "errors": len(report["errors"]),
        "warnings": len(report["warnings"]),
        "out": args.out,
        "sha256": report["output_sha256"],
    }, ensure_ascii=False, indent=2))
    if report["errors"]:
        for e in report["errors"][:10]:
            print("  ERR", e.get("code"), e.get("slide"), e.get("detail", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())

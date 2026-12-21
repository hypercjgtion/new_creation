#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build synthetic fixtures for smoke-testing the PPT adaptation skill.

Creates:
  - a target template with a modified theme (custom colors/fonts) and 11 layouts
  - a starting deck with text, an embedded figure, notes
  - a source PDF (text) and a figure PNG
  - a deck-model.json referencing them

These are explicitly synthetic, NOT official cases or answers.
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE_TYPE  # noqa: E402
from lxml import etree  # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))


def set_theme(prs):
    """Inject a custom color scheme + fonts into theme1.xml."""
    master = prs.slide_masters[0]
    tp = master.part.part_related_by(U.RT.THEME)
    root = etree.fromstring(tp.blob)
    clr = root.find(".//a:themeElements/a:clrScheme", U.NS)
    # overwrite dk1/lt1/dk2/lt2/accent1
    for name, val in (("dk1", "1A1A2E"), ("lt1", "FFFFFF"), ("dk2", "0F3460"),
                      ("lt2", "EAF2F8"), ("accent1", "16537E")):
        el = clr.find("a:" + name, U.NS)
        if el is None:
            continue
        for child in list(el):
            el.remove(child)
        srgb = etree.SubElement(el, "{%s}srgbClr" % U.A_NS)
        srgb.set("val", val)
    fs = root.find(".//a:themeElements/a:fontScheme", U.NS)
    for mf in ("majorFont", "minorFont"):
        f = fs.find("a:" + mf, U.NS)
        if f is None:
            continue
        latin = f.find("a:latin", U.NS)
        if latin is not None:
            latin.set("typeface", "Arial")
        ea = f.find("a:ea", U.NS)
        if ea is None:
            ea = etree.SubElement(f, "{%s}ea" % U.A_NS)
        ea.set("typeface", "Microsoft YaHei")
    # write back the modified blob into the theme part
    tp._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    # re-parse and store as bytes
    tp._blob = etree.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def build_template(path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    set_theme(prs)
    prs.save(path)
    return path


def build_starting_deck(path, figure_path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    lay = prs.slide_masters[0].slide_layouts[1]
    s = prs.slides.add_slide(lay)
    s.shapes.title.text = "Old title: baseline results"
    body = s.placeholders[1].text_frame
    body.text = "Old bullet one\nOld bullet two"
    s.notes_slide.notes_text_frame.text = "Old note."
    # embed figure
    s.shapes.add_picture(figure_path, Inches(7), Inches(2.2), width=Inches(5))
    prs.save(path)
    return path


def build_figure(path, color=(22, 83, 126), size=(1200, 900)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([80, 80, 1120, 820], outline=color, width=12)
    d.line([120, 700, 1080, 200], fill=color, width=8)
    d.line([120, 200, 1080, 700], fill=(200, 200, 200), width=6)
    d.text((150, 100), "Synthetic scatter (not experimental data)", fill=(0, 0, 0))
    im.save(path)
    return path


def build_pdf(path):
    # A minimal PDF with extractable text (two pages).
    pages = [
        "Synthetic Study 2026\n\nResearch question: does method A outperform baseline B?\n"
        "We report accuracy 87.4 percent on the test set (Table 1).\n",
        "Method A uses a two-stage pipeline. Figure 1 shows the comparison.\n"
        "Limitation: single dataset, no external validation.\n",
    ]
    objects = []
    objects.append("<< /Type /Catalog /Pages 2 0 R >>")
    objects.append("<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>")
    offsets = []
    for i, text in enumerate(pages):
        idx = 3 + i
        content = f"BT /F1 12 Tf 72 720 Td ({text.replace(chr(10), ' ')}) Tj ET"
        objs = [f"{idx} 0 obj", "<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 612 792] /Contents {idx + 2} 0 R "
                f"/Resources << /Font << /F1 {idx + 3} 0 R >> >> >>", "endobj"]
        cobj = [f"{idx + 2} 0 obj", f"<< /Length {len(content)} >>", "stream", content,
                "endstream", "endobj"]
        fobj = [f"{idx + 3} 0 obj", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", "endobj"]
        offsets.append((idx, objs, cobj, fobj))
    out = ["%PDF-1.4"]
    positions = {}
    pos = 0
    for line in out:
        pos += len(line.encode()) + 1
    # simpler: build sequentially tracking offsets
    body = []
    positions = {}
    pos = len("%PDF-1.4\n".encode())
    for name, objs, cobj, fobj in offsets:
        positions[name] = pos
        for chunk in objs:
            body.append(chunk)
            pos += len(chunk.encode()) + 1
        positions[name + 2] = pos
        for chunk in cobj:
            body.append(chunk)
            pos += len(chunk.encode()) + 1
        positions[name + 3] = pos
        for chunk in fobj:
            body.append(chunk)
            pos += len(chunk.encode()) + 1
    # catalog and pages objects
    cat_pos = pos
    body.append("1 0 obj")
    body.append("<< /Type /Catalog /Pages 2 0 R >>")
    body.append("endobj")
    pages_pos = pos + sum(len((x + "\n").encode()) for x in body[-3:])
    body.append("2 0 obj")
    body.append("<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>")
    body.append("endobj")
    positions[1] = cat_pos
    positions[2] = pages_pos
    # xref
    xref_pos = pos + sum(len((x + "\n").encode()) for x in body[9:])  # approx
    # final assembly with proper xref
    final = ["%PDF-1.4"]
    final += body
    # build xref table
    xref_start = sum(len((l + "\n").encode()) for l in final)
    maxobj = max(positions.keys())
    xref = ["xref", f"0 {maxobj + 1}"]
    xref.append("0000000000 65535 f ")
    for i in range(1, maxobj + 1):
        p = positions.get(i, 0)
        xref.append(f"{p:010d} 00000 n ")
    final += xref
    final += [f"trailer", f"<< /Size {maxobj + 1} /Root 1 0 R >>", "startxref",
              str(xref_start), "%%EOF"]
    open(path, "wb").write("\n".join(final).encode("latin-1"))
    return path


def build_deck_model(template, starting, pdf, figure_png):
    model = {
        "meta": {
            "case_id": "synthetic-case-001",
            "title": "Synthetic migration demo",
            "audience": "peer researchers",
            "time_minutes": 10,
            "language": "mixed",
            "source": {"path": os.path.abspath(pdf), "sha256": U.sha256_file(pdf), "kind": "pdf"},
            "template": {"path": os.path.abspath(template), "sha256": U.sha256_file(template)},
            "starting_deck": {"path": os.path.abspath(starting), "sha256": U.sha256_file(starting)},
            "strip_template_slides": False,
        },
        "mainline": {
            "research_question": "Does method A outperform baseline B?",
            "method": "Two-stage pipeline",
            "key_results": ["accuracy 87.4%"],
            "conclusion": "Method A is better on the test set.",
            "limitations": ["single dataset, no external validation"],
        },
        "assets": [
            {"id": "fig1", "kind": "figure", "path": os.path.abspath(figure_png),
             "sha256": U.sha256_file(figure_png), "width_px": 1200, "height_px": 900,
             "caption": "Figure 1. Synthetic comparison (schematic, not experimental data)."}
        ],
        "slides": [
            {"id": "s01", "type": "title", "template_layout": "Title Slide",
             "title": "Synthetic Study 2026",
             "claim": "Title slide",
             "claim_locator": {"source": os.path.basename(pdf), "pages": [1]},
             "source_footer": "Synthetic fixture - not an official case"},
            {"id": "s02", "type": "content", "template_layout": "Title and Content",
             "title": "Research question",
             "claim": "Does method A outperform baseline B?",
             "claim_locator": {"source": os.path.basename(pdf), "pages": [1],
                               "quote": "does method A outperform baseline B"},
             "bullets": [
                 {"text": "Compare method A vs baseline B", "level": 0,
                  "locator": {"source": os.path.basename(pdf), "pages": [1]}},
             ],
             "notes": {"speaker": "Motivate the comparison.", "limits": "Single study"},
             "source_footer": "Source: Synthetic PDF p.1"},
            {"id": "s03", "type": "results", "template_layout": "Title and Content",
             "title": "Accuracy 87.4%",
             "claim": "Method A reaches 87.4% accuracy on the test set.",
             "claim_locator": {"source": os.path.basename(pdf), "pages": [1],
                               "quote": "accuracy 87.4 percent on the test set"},
             "key_numbers": ["87.4"],
             "figures": [{"asset_id": "fig1", "width_in": 5.0,
                          "caption": "Figure 1. Synthetic comparison (schematic).",
                          "caption_locator": {"source": os.path.basename(pdf), "pages": [2]}}],
             "notes": {"speaker": "Show Figure 1; note the 87.4% number.",
                       "limits": "schematic only"},
             "source_footer": "Source: Synthetic PDF p.1-2, Fig.1"},
            {"id": "s04", "type": "conclusion", "template_layout": "Title and Content",
             "title": "Conclusion and limits",
             "claim": "Method A outperforms baseline B, with limits.",
             "claim_locator": {"source": os.path.basename(pdf), "pages": [2],
                               "quote": "single dataset, no external validation"},
             "bullets": [
                 {"text": "Method A outperforms baseline B", "level": 0,
                  "locator": {"source": os.path.basename(pdf), "pages": [1]}},
                 {"text": "Limit: single dataset, no external validation", "level": 0,
                  "locator": {"source": os.path.basename(pdf), "pages": [2]}},
             ],
             "notes": {"speaker": "Close with limits.", "limits": "single dataset"},
             "source_footer": "Source: Synthetic PDF p.2"},
        ],
    }
    return model


def main():
    work = os.path.join(OUT, "_fixtures")
    os.makedirs(work, exist_ok=True)
    template = os.path.join(work, "template.pptx")
    starting = os.path.join(work, "starting.pptx")
    figure = os.path.join(work, "figure1.png")
    pdf = os.path.join(work, "paper.pdf")
    build_template(template)
    build_figure(figure)
    build_starting_deck(starting, figure)
    build_pdf(pdf)
    model = build_deck_model(template, starting, pdf, figure)
    json.dump(model, open(os.path.join(work, "deck-model.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "work": work,
                      "files": sorted(os.listdir(work))}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

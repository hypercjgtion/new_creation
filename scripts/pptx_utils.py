#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared library for the academic PPT template-adaptation skill.

Pure helpers: no network, no side effects on source files. All functions that
read a PPTX are read-only. Kept dependency-light: python-pptx + lxml + Pillow.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import unicodedata
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Tuple

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Emu, Pt
from lxml import etree

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS = {"a": A_NS}

# Placeholder type names (idx -> human name), from python-pptx PP_PLACEHOLDER_TYPE
PH_TYPE_NAMES = {
    0: "body", 1: "title", 2: "subtitle", 3: "date", 4: "footer",
    5: "slide_number", 6: "header", 7: "object", 8: "chart", 9: "table",
    10: "clip_art", 11: "dgm", 12: "media", 13: "sld_image", 14: "picture",
}

CJK_RE = re.compile(
    "[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]"
)


# --------------------------------------------------------------------------- #
# File / hash helpers
# --------------------------------------------------------------------------- #
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: str, default: Any = None) -> Any:
    # utf-8-sig transparently strips a UTF-8 BOM, which some toolchains emit.
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    # JSON serialisation is deterministic enough for build-reproducibility checks.


def normalize_zip_timestamps(path: str, fixed_time=(1980, 1, 1, 0, 0, 0)) -> None:
    """Rewrite an OOXML archive so every zip entry carries one fixed timestamp.

    python-pptx stamps each zip entry with the current time, so two builds with
    byte-identical content still differ by their entry mtimes and therefore by
    sha256. Normalising the mtimes makes a rebuild deterministic without touching
    any content byte. Used by make_deck.py / edit_deck.py right after save.
    """
    tmp = path + ".normalize.tmp"
    try:
        with zipfile.ZipFile(path, "r") as zin:
            with zipfile.ZipFile(tmp, "w") as zout:
                for item in sorted(zin.infolist(), key=lambda i: i.filename):
                    data = zin.read(item.filename)
                    entry = zipfile.ZipInfo(item.filename, date_time=fixed_time)
                    entry.compress_type = item.compress_type
                    entry.external_attr = item.external_attr
                    entry.create_system = item.create_system
                    entry.flag_bits = item.flag_bits
                    zout.writestr(entry, data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# --------------------------------------------------------------------------- #
# Color / contrast helpers (WCAG 2.x)
# --------------------------------------------------------------------------- #
def hex_to_rgb(hexstr: str) -> Tuple[int, int, int]:
    h = hexstr.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"bad hex color: {hexstr!r}")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _channel_lum(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    r, g, b = rgb
    return 0.2126 * _channel_lum(r) + 0.7152 * _channel_lum(g) + 0.0722 * _channel_lum(b)


def contrast_ratio(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    l1, l2 = relative_luminance(rgb1), relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def is_valid_hex(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    return re.fullmatch(r"[0-9a-fA-F]{6}", v.strip().lstrip("#")) is not None


# --------------------------------------------------------------------------- #
# Text width model (conservative overflow estimation)
# --------------------------------------------------------------------------- #
def is_cjk(ch: str) -> bool:
    return bool(CJK_RE.match(ch))


def text_width_pt(text: str, font_size_pt: float,
                  cjk_em: float = 1.0, latin_em: float = 0.52) -> float:
    """Estimate single-line width in points for a mixed CJK/Latin string."""
    width = 0.0
    for ch in text:
        if ch in " \t":
            width += 0.26 * font_size_pt
        elif is_cjk(ch):
            width += cjk_em * font_size_pt
        elif ch.isdigit():
            width += 0.55 * font_size_pt
        else:
            width += latin_em * font_size_pt
    return width


def estimate_lines(text: str, width_pt: float, font_size_pt: float,
                   cjk_em: float = 1.0, latin_em: float = 0.52) -> int:
    """Conservative line count for a text block of given usable width."""
    text = text.strip()
    if not text:
        return 0
    if width_pt <= 0:
        return 1
    # First try whole-string width; if it fits on one line, done.
    if text_width_pt(text, font_size_pt, cjk_em, latin_em) <= width_pt:
        return 1
    # Otherwise greedy wrap by characters (no word-splitting for CJK, word-aware
    # fallback is intentionally conservative).
    lines = 0
    cur = 0.0
    for ch in text:
        w = 0.26 * font_size_pt if ch in " \t" else (
            cjk_em * font_size_pt if is_cjk(ch) else
            0.55 * font_size_pt if ch.isdigit() else latin_em * font_size_pt)
        if cur + w > width_pt and cur > 0:
            lines += 1
            cur = w
        else:
            cur += w
    return lines + 1


# --------------------------------------------------------------------------- #
# Theme inspection
# --------------------------------------------------------------------------- #
def theme_element(prs: Presentation):
    """Return the lxml root of the first slide master's theme part, or None."""
    try:
        master = prs.slide_masters[0]
        theme_part = master.part.part_related_by(RT.THEME)
        return etree.fromstring(theme_part.blob)
    except Exception:
        return None


def theme_colors(prs: Presentation) -> Dict[str, str]:
    root = theme_element(prs)
    if root is None:
        return {}
    clr = root.find(".//a:themeElements/a:clrScheme", NS)
    if clr is None:
        return {}
    out: Dict[str, str] = {}
    for child in clr:
        name = etree.QName(child).localname
        s = child.find("a:srgbClr", NS)
        if s is not None and s.get("val"):
            out[name] = s.get("val").upper()
            continue
        sysc = child.find("a:sysClr", NS)
        if sysc is not None:
            v = sysc.get("lastClr") or sysc.get("val")
            if v:
                out[name] = v.upper()
    return out


def theme_fonts(prs: Presentation) -> Dict[str, Dict[str, str]]:
    root = theme_element(prs)
    if root is None:
        return {}
    fs = root.find(".//a:themeElements/a:fontScheme", NS)
    if fs is None:
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for key in ("majorFont", "minorFont"):
        f = fs.find("a:" + key, NS)
        entry: Dict[str, str] = {}
        if f is not None:
            for lang in ("latin", "ea", "cs"):
                el = f.find("a:" + lang, NS)
                if el is not None:
                    entry[lang] = el.get("typeface") or ""
        out[key] = entry
    return out


# --------------------------------------------------------------------------- #
# Master / layout / placeholder inventory
# --------------------------------------------------------------------------- #
def layout_inventory(prs: Presentation) -> List[Dict[str, Any]]:
    out = []
    for mi, master in enumerate(prs.slide_masters):
        for li, layout in enumerate(master.slide_layouts):
            phs = []
            for ph in layout.placeholders:
                phs.append({
                    "idx": int(ph.placeholder_format.idx),
                    "type": PH_TYPE_NAMES.get(int(ph.placeholder_format.type),
                                              str(ph.placeholder_format.type)),
                    "type_id": int(ph.placeholder_format.type),
                    "name": ph.name,
                    "left": int(ph.left or 0),
                    "top": int(ph.top or 0),
                    "width": int(ph.width or 0),
                    "height": int(ph.height or 0),
                })
            out.append({
                "master_index": mi,
                "layout_index": li,
                "name": layout.name or "",
                "placeholders": phs,
            })
    return out


def resolve_layout(prs: Presentation, ref: Any) -> Optional[Any]:
    """Resolve a layout by name (str) or index (int). Returns layout object."""
    layouts = list(prs.slide_masters[0].slide_layouts)
    if ref is None:
        # default to 'Title and Content' or first content-ish layout
        for lo in layouts:
            if lo.name in ("Title and Content", "标题和内容"):
                return lo
        return layouts[1] if len(layouts) > 1 else layouts[0]
    if isinstance(ref, int):
        return layouts[ref] if 0 <= ref < len(layouts) else None
    name = str(ref).strip()
    for lo in layouts:
        if lo.name == name:
            return lo
    # fallback: case-insensitive substring
    for lo in layouts:
        if name.lower() in (lo.name or "").lower():
            return lo
    return None


def emu_to_pt(v: int) -> float:
    return v / 12700.0


# --------------------------------------------------------------------------- #
# Placeholder helpers
# --------------------------------------------------------------------------- #
def find_placeholder(slide, ph_type: str, idx: Optional[int] = None) -> Optional[Any]:
    for ph in slide.placeholders:
        ptype = PH_TYPE_NAMES.get(int(ph.placeholder_format.type), "unknown")
        if ptype == ph_type:
            if idx is None or int(ph.placeholder_format.idx) == idx:
                return ph
    return None


def set_text_run(run, text: str, size_pt: Optional[float] = None,
                 bold: Optional[bool] = None, color_hex: Optional[str] = None,
                 font_name: Optional[str] = None, ea_font: Optional[str] = None) -> None:
    run.text = text
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.font.bold = bold
    if color_hex is not None:
        from pptx.dml.color import RGBColor
        run.font.color.rgb = RGBColor.from_string(color_hex)
    if font_name:
        run.font.name = font_name
    if ea_font:
        # east-asian font must be set on the rPr XML
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find("{%s}ea" % A_NS)
        if ea is None:
            ea = etree.SubElement(rPr, "{%s}ea" % A_NS)
        ea.set("typeface", ea_font)


def add_paragraph(tf, text: str, level: int = 0, size_pt: Optional[float] = None,
                  bold: Optional[bool] = None, color_hex: Optional[str] = None,
                  font_name: Optional[str] = None, ea_font: Optional[str] = None,
                  space_after_pt: Optional[float] = None, line_spacing: Optional[float] = None,
                  bullet: Optional[bool] = None) -> Any:
    p = tf.add_paragraph()
    p.level = level
    if space_after_pt is not None:
        p.space_after = Pt(space_after_pt)
    if line_spacing is not None:
        p.line_spacing = line_spacing
    if bullet is not None:
        # python-pptx does not expose bullet directly; leave inheriting.
        pass
    r = p.add_run()
    set_text_run(r, text, size_pt, bold, color_hex, font_name, ea_font)
    return p


# --------------------------------------------------------------------------- #
# Generic helpers
# --------------------------------------------------------------------------- #
def norm_num(s: str) -> str:
    """Normalise a numeric-ish string: strip grouping spaces/commas and unit-less."""
    s = re.sub(r"[\s,]", "", s)
    s = re.sub(r"(\d)\.0+(?=[^\d]|$)", r"\1", s)
    return s


def find_case_id(obj: Any) -> Optional[str]:
    """Recover case_id from common shapes without inventing one."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        for key in ("case_id", "caseId", "caseID", "id"):
            if key in obj and obj[key] is not None and obj[key] != "":
                return str(obj[key])
        for key in ("case", "task"):
            v = obj.get(key)
            found = find_case_id(v)
            if found:
                return found
    return None

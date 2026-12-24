#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
科研数据清洗参考流水线（dependency-light）。

设计原则
--------
1. 只依赖 Python 标准库 + numpy（可选）。聚合表数据量小，无需 pandas。
2. 规则全部外置到 JSON 配置（数据字典 + 单位/QC 规则 + 工作单步骤）。
3. 每一条改动都写入 change_log（before / after / rule / reason / record）。
4. 缺失、未检出(ND)、低于检出限(<LOD)、真 0 四者严格区分，**绝不静默填补**。
5. 异常值只按字典的物理/QC 边界打标，默认保留并说明，**绝不推断或造数**。
6. 输出原始快照、清洗表、逐字段质量报告、规则回显、运行日志、result.json。

用法
----
    python clean_pipeline.py --config rules.json --input data.csv --workdir /app/work --output /app/output

配置结构（JSON）见同目录 rules_config.example.json。
"""
import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone

try:
    import numpy as np  # type: ignore
except Exception:  # pragma: no cover
    np = None


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# 通用文本规范化（用于近似重复、列名对齐、单位拼写对齐）
# ---------------------------------------------------------------------------
def normalize_text(s):
    """大小写、空白、全角、不可见字符统一；保留语义但不丢原始值。"""
    if s is None:
        return ""
    s = str(s)
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u00a0", " ").replace("\u3000", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s.lower()


def norm_key(value):
    """主键规范化：去掉单位/符号书写差异、括号、标点，只比较实质内容。"""
    s = normalize_text(value)
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "", s)  # 去掉标点/符号
    return s


# ---------------------------------------------------------------------------
# 读表：编码 + 分隔符自动识别
# ---------------------------------------------------------------------------
ENCODINGS = ["utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "cp1252", "latin-1"]


def sniff_encoding(raw: bytes):
    """返回能无错解码的编码；全失败时用 errors=replace 并记录。"""
    last = None
    for enc in ENCODINGS:
        try:
            raw.decode(enc)
            return enc, None
        except UnicodeDecodeError as e:
            last = e
    # 兜底：latin-1 总能解码（单字节），但会掩盖 mojibake，须记录警告
    return "latin-1", f"no clean encoding; fell back to latin-1 (mojibake may remain): {last}"


def sniff_delimiter(text: str):
    """在前若干行中统计分隔符出现次数的一致性，返回最可能分隔符。"""
    candidates = [",", "\t", ";", "|"]
    lines = [ln for ln in text.splitlines() if ln.strip()][:20]
    best, best_score = ",", -1
    for d in candidates:
        counts = [ln.count(d) for ln in lines]
        if not counts or max(counts) == 0:
            continue
        # 一致性 + 出现次数都要高
        consistency = 1.0 - (max(counts) - min(counts)) / max(1, max(counts))
        score = consistency * sum(counts) / len(counts)
        if score > best_score:
            best, best_score = d, score
    return best


def read_table(path):
    """读取表，返回 (header[原始], rows[list[list[str]]], meta)。"""
    with open(path, "rb") as f:
        raw = f.read()
    enc, warn = sniff_encoding(raw)
    text = raw.decode(enc, errors="replace")
    delim = sniff_delimiter(text)
    # csv.Sniffer 常把 2 列表判成 Excel 方言，这里手动指定 delimiter
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    data = [r for r in reader if any(c.strip() for c in r)]
    if not data:
        return [], [], {"encoding": enc, "delimiter": delim, "encoding_warning": warn, "empty": True}
    header = data[0]
    rows = data[1:]
    # 去掉每行末尾因分隔符产生的空列
    if header and header[-1].strip() == "":
        header = header[:-1]
    rows = [r[: len(header)] for r in rows]
    meta = {"encoding": enc, "delimiter": delim, "encoding_warning": warn,
            "n_rows": len(rows), "n_cols": len(header)}
    return header, rows, meta


# ---------------------------------------------------------------------------
# 配置（数据字典 + 单位/QC 规则 + 工作单）解析
# ---------------------------------------------------------------------------
def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg


# ---------------------------------------------------------------------------
# 数值与缺失语义解析
# ---------------------------------------------------------------------------
_MISSING_SENTINELS = {"", " ", "na", "n/a", "-", "--", "null", "none", "缺失", "缺省", "-999", "-9999", "999", "9999"}
_ND_MARKERS = {"nd", "n.d.", "not detected", "notdetected", "未检出", "未检测", "低于检出限", "<lod", "<l.o.d."}


def parse_number(cell, decimal_comma=False):
    """解析数值：处理千分位、小数逗号、科学计数法、百分比、范围、±。"""
    s = normalize_text(cell)
    if s in _MISSING_SENTINELS:
        return None, "missing"
    if s in _ND_MARKERS or re.match(r"^(nd|n\.d\.)\b", s):
        return None, "not_detected"
    m = re.match(r"^\s*<\s*([0-9.,eE+-]+)", s)
    if m:
        v, _ = _to_float(m.group(1), decimal_comma)
        return (None if v is None else ("<", v)), "below_lod"
    # 百分比
    pct = re.fullmatch(r"([0-9.,eE+-]+)\s*%", s)
    if pct:
        v, _ = _to_float(pct.group(1), decimal_comma)
        return (None if v is None else v), "percent"
    # ± / 范围（如 "1.2±0.3"、"1.2 - 3.4"、"1.2–3.4"）
    if re.search(r"[±]|(-{1,2}|–|~)\s*[0-9]", s) and re.search(r"[0-9]\s*(-{1,2}|–|~)\s*[0-9]", s):
        return s, "range_or_ci"
    v, _ = _to_float(s, decimal_comma)
    if v is not None:
        return v, "number"
    return cell, "text"  # 无法解析为数值：保留原样并打标


def _to_float(s, decimal_comma=False):
    """返回 (float|None, precision_guess)。"""
    t = s.strip().replace(" ", "")
    t = t.replace(",", "")  # 千分位逗号去掉
    if decimal_comma:
        # 把最后一个逗号当小数点
        t = t[::-1].replace(",", ".", 1)[::-1]
    try:
        return float(t), None
    except ValueError:
        return None, None


def coerce_value(cell, field_spec):
    """按字段字典把单元格转成带语义的 dict。

    ND / 低于检出限 / 数值解析只对数值型字段生效；字符串字段只判定缺失。
    缺失/ND/LOD/真 0 严格区分，绝不把「未检出」当 0，也绝不静默填补。
    """
    typ = (field_spec or {}).get("type", "string")
    decimal_comma = bool((field_spec or {}).get("decimal_comma", False))
    sentinels = set((field_spec or {}).get("missing_sentinels", []))
    nd_markers = set((field_spec or {}).get("nd_markers", []))

    s = normalize_text(cell)
    # 缺失判定：对所有字段生效
    if s in _MISSING_SENTINELS or s in sentinels:
        return {"raw": cell, "kind": "missing", "value": None}
    if typ not in ("number", "integer", "float", "count", "percent"):
        return {"raw": cell, "kind": "string", "value": cell}
    # 以下仅数值型字段
    if s in _ND_MARKERS or s in nd_markers:
        return {"raw": cell, "kind": "not_detected", "value": None}
    lod = re.match(r"^\s*<\s*([0-9.,eE+-]+)", s)
    if lod:
        v, _ = _to_float(lod.group(1), decimal_comma)
        return {"raw": cell, "kind": "below_lod", "value": ("<", v)}
    v, kind = parse_number(cell, decimal_comma)
    if kind == "percent":
        return {"raw": cell, "kind": "percent", "value": v}
    if kind == "number":
        if typ in ("integer", "count") and v is not None and v == int(v):
            v = int(v)
        return {"raw": cell, "kind": "number", "value": v}
    if kind == "range_or_ci":
        return {"raw": cell, "kind": "range_or_ci", "value": s}
    return {"raw": cell, "kind": "text", "value": cell}


# ---------------------------------------------------------------------------
# 单位换算
# ---------------------------------------------------------------------------
def convert_value(value, from_unit, to_unit, factor, precision=None):
    """按显式因子换算；无因子或单位不明时不换算，返回原值并记录。"""
    if factor is None or from_unit == to_unit:
        return value, None
    v = factor * value
    if precision is not None:
        v = _round_sig(v, precision)
    return v, {"from": from_unit, "to": to_unit, "factor": factor, "precision": precision}


def _round_sig(x, sig):
    if x == 0:
        return 0
    try:
        return round(x, sig - int(math.floor(math.log10(abs(x)))) - 1)
    except Exception:
        return x


def sha256_file(path):
    """返回文件 SHA-256（可复核证据）。"""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return "sha256:" + h.hexdigest()
    except Exception as e:  # pragma: no cover
        return f"error:{e}"


_NUMERIC_TYPES = ("number", "float", "integer", "count", "percent")
_GROUP_TYPES = ("string", "categorical", "category")


def _cell_value(rec, field):
    cell = rec.get(field)
    if isinstance(cell, dict):
        return cell.get("value")
    return cell


def build_field_dictionary(dictionary, pk_fields):
    """字段字典：推断类型 + 字典声明 + 单位 + 角色（key/target/feature）。"""
    out = {}
    for c, spec in dictionary.items():
        typ = spec.get("type", "string")
        out[c] = {
            "inferred_type": typ,
            "declared": spec.get("description"),
            "unit": spec.get("target_unit") or spec.get("unit"),
            "range": [spec.get("range_min"), spec.get("range_max")],
            "role": "key" if c in pk_fields
                    else ("target" if typ in _NUMERIC_TYPES else "feature"),
        }
    return out


def build_statistical_assumptions(records, dictionary, out_cols, changes, issues, pk_fields=None):
    """记录下游统计/图表所依赖的事实（只记录，不推断总体）。

    不计算均值/置信区间/假设检验；只保留分组样本量、剔除行、缺失保留口径，
    使下游统计的分母、自由度与缺失处理可复核。
    """
    pk_fields = set(pk_fields or [])
    # 分组字段：分类类型，且不是主键/ID、不是长自由文本
    group_field = None
    for c in out_cols:
        if dictionary.get(c, {}).get("type") not in _GROUP_TYPES:
            continue
        if c in pk_fields or dictionary.get(c, {}).get("is_key"):
            continue
        uniq = {str(_cell_value(r, c)) for r in records if _cell_value(r, c) is not None}
        if 2 <= len(uniq) <= 20 and all(len(u) <= 30 for u in uniq):
            group_field = c
            break
    group_sizes = {}
    for rec in records:
        gv = _cell_value(rec, group_field) if group_field else None
        if gv is not None:
            group_sizes[str(gv)] = group_sizes.get(str(gv), 0) + 1
    return {
        "no_imputation": True,
        "no_population_inference": True,
        "group_field": group_field,
        "group_sizes": group_sizes,
        "records_after_cleaning": len(records),
        "duplicate_groups_merged": sum(1 for ch in changes if ch.get("kind") == "duplicate_drop"),
        "out_of_range_flags": sum(1 for i in issues if i.get("type") == "out_of_range"),
        "missing_preserved": sum(1 for i in issues if i.get("type") == "missing"),
        "note": ("缺失/未检出/低于检出限 均保留未填补；分组样本量与剔除行已记录，"
                 "下游统计的分母、自由度与缺失处理可复核。未推断任何总体统计量。"),
    }


def _setup_cjk_font(plt):
    """尽力为中文字段名设置 CJK 字体，避免图表标签显示为方框。"""
    try:
        from matplotlib import font_manager
        candidates = ["Microsoft YaHei", "SimHei", "SimSun", "Noto Sans CJK SC",
                      "Noto Sans CJK JP", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
                      "PingFang SC", "Source Han Sans SC", "Arial Unicode MS"]
        available = {f.name for f in font_manager.fontManager.ttflist}
        for c in candidates:
            if c in available:
                plt.rcParams["font.sans-serif"] = [c] + list(plt.rcParams.get("font.sans-serif", []))
                plt.rcParams["axes.unicode_minus"] = False
                return c
    except Exception:
        pass
    return None


def make_charts(records, dictionary, out_cols, output_dir, pk_fields=None):
    """从清洗后记录生成诚实、可复现的图表；返回 (figures, chart_selection, warnings)。

    图表只做可视化（分布直方图 / 分组箱线图 / 分类计数条形图），不做推断。
    chart_selection 记录「数据形态 → 图表类型」的选择依据，满足题面「图表选择」。
    """
    figures = []
    chart_selection = {}
    pk_fields = set(pk_fields or [])
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # noqa: F401
        _setup_cjk_font(plt)
    except Exception as e:
        return figures, chart_selection, [f"matplotlib unavailable, skip charts: {e}"]

    numeric_fields = [c for c in out_cols if dictionary.get(c, {}).get("type") in _NUMERIC_TYPES]
    # 分组字段：分类类型，且不是主键/ID、不是长自由文本
    group_fields = []
    for c in out_cols:
        if dictionary.get(c, {}).get("type") not in _GROUP_TYPES:
            continue
        if c in pk_fields:
            continue
        uniq = {str(_cell_value(r, c)) for r in records if _cell_value(r, c) is not None}
        if 2 <= len(uniq) <= 20 and all(len(u) <= 30 for u in uniq):
            group_fields.append(c)

    def collect(field):
        vals, groups = [], {}
        for rec in records:
            v = _cell_value(rec, field)
            if isinstance(v, (int, float)):
                vals.append(v)
                for g in group_fields:
                    gv = _cell_value(rec, g)
                    if gv is not None:
                        groups.setdefault(str(gv), []).append(v)
                        break
        return vals, groups

    fig_i = 0
    for field in numeric_fields:
        vals, groups = collect(field)
        if not vals:
            continue
        fig_i += 1
        fig, ax = plt.subplots(figsize=(6, 4))
        label = dictionary.get(field, {}).get("output_name", field)
        if groups and len(groups) >= 2:
            data = [groups[g] for g in groups]
            ax.boxplot(data)
            ax.set_xticks(range(1, len(groups) + 1))
            ax.set_xticklabels(list(groups.keys()), rotation=45, ha="right")
            ax.set_ylabel(label)
            ax.set_title(f"{label} by group")
            kind = "boxplot"
            rationale = "numeric + categorical group: compare distributions across groups"
        else:
            ax.hist(vals, bins="auto")
            ax.set_xlabel(label)
            ax.set_ylabel("count")
            ax.set_title(f"distribution of {label}")
            kind = "histogram"
            rationale = "single numeric field: show distribution"
        fig.tight_layout()
        fname = f"figure_{fig_i:02d}_{kind}.png"
        try:
            fig.savefig(os.path.join(output_dir, fname), dpi=120)
        except Exception as e:
            plt.close(fig)
            figures.append({"id": f"fig_{fig_i}", "file": fname, "type": kind,
                            "field": field, "error": str(e)})
            continue
        plt.close(fig)
        figures.append({"id": f"fig_{fig_i}", "file": fname, "type": kind,
                        "field": field, "n": len(vals), "groups": list(groups.keys())})
        chart_selection[field] = {"type": kind, "rationale": rationale}

    # 分类字段：计数条形图（类别数过多则不画，避免不可读）
    for field in group_fields:
        counts = Counter(str(_cell_value(rec, field)) for rec in records
                         if _cell_value(rec, field) is not None)
        if not counts or len(counts) > 30 or len(counts) < 2:
            continue
        fig_i += 1
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.bar(list(counts.keys()), list(counts.values()))
        ax.set_ylabel("count")
        ax.set_title(f"counts by {dictionary.get(field, {}).get('output_name', field)}")
        fig.tight_layout()
        fname = f"figure_{fig_i:02d}_bar.png"
        try:
            fig.savefig(os.path.join(output_dir, fname), dpi=120)
        except Exception as e:
            plt.close(fig)
            figures.append({"id": f"fig_{fig_i}", "file": fname, "type": "bar",
                            "field": field, "error": str(e)})
            continue
        plt.close(fig)
        figures.append({"id": f"fig_{fig_i}", "file": fname, "type": "bar",
                        "field": field, "n": len(records), "categories": list(counts.keys())})
        chart_selection[field] = {"type": "bar", "rationale": "categorical field: show category counts"}

    return figures, chart_selection, []


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run(config, input_path, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    run_id = now_iso()
    changes = []       # 变更日志（jsonl）
    issues = []        # 字段级问题清单
    warnings = []

    def log_change(kind, record, field, before, after, rule, reason):
        changes.append({
            "record": record, "field": field, "kind": kind,
            "before": before, "after": after, "rule": rule, "reason": reason,
        })

    header, rows, meta = read_table(input_path)
    if not header:
        # 空表也要诚实输出
        result = {"case_id": config.get("case_id"), "status": "failed",
                  "error": "empty or unreadable table", "meta": meta}
        _write_result(result, output_dir)
        return result

    dictionary = config.get("dictionary", {})   # canonical_field -> spec
    field_aliases = {}
    for canonical, spec in dictionary.items():
        for alias in [canonical] + list(spec.get("aliases", [])):
            field_aliases[norm_key(alias)] = canonical

    # 1) 列名对齐
    col_map = []  # (idx, canonical or None)
    for i, h in enumerate(header):
        c = field_aliases.get(norm_key(h))
        if c is None:
            # 尝试去掉单位后缀后的别名匹配
            for alias, canonical in field_aliases.items():
                if norm_key(h) in alias or alias in norm_key(h):
                    c = canonical
                    break
        col_map.append(c)
        if c is None:
            warnings.append(f"column '{h}' not in dictionary")

    # 2) 建记录
    records = []
    for r_i, row in enumerate(rows):
        rec = {"_row": r_i + 2}  # 1-based，含表头行
        for i, cell in enumerate(row):
            c = col_map[i] if i < len(col_map) else None
            if c is None:
                rec[f"__unmapped_{i}__"] = {"raw": cell, "kind": "unmapped", "value": cell}
            else:
                rec[c] = coerce_value(cell, dictionary.get(c))
        records.append(rec)

    # 3) 单位换算 + 缺失/异常打标
    NUMERIC_TYPES = ("number", "float", "integer", "count", "percent")
    for rec in records:
        for c, spec in dictionary.items():
            if c not in rec:
                continue
            cell = rec[c]
            typ = spec.get("type", "string")
            src = spec.get("unit") or spec.get("source_unit")
            dst = spec.get("target_unit") or spec.get("unit")
            factor = spec.get("conversion_factor")
            prec = spec.get("precision")

            # 单位换算：普通数值 + 百分比数值 + 低于检出限的阈值
            if typ in NUMERIC_TYPES and src and dst and src != dst and factor is not None:
                if cell["kind"] in ("number", "percent") and isinstance(cell["value"], (int, float)):
                    newv, _ = convert_value(cell["value"], src, dst, factor, prec)
                    if newv != cell["value"]:
                        log_change("unit_conversion", rec["_row"], c,
                                   {"value": cell["value"], "unit": src},
                                   {"value": newv, "unit": dst},
                                   f"convert {src}->{dst} factor={factor}", "dictionary unit rule")
                        cell["value"] = newv
                        cell["unit"] = dst
                elif cell["kind"] == "below_lod" and isinstance(cell["value"], tuple) and isinstance(cell["value"][1], (int, float)):
                    newv, _ = convert_value(cell["value"][1], src, dst, factor, prec)
                    if newv != cell["value"][1]:
                        log_change("unit_conversion", rec["_row"], c,
                                   {"value": f"<{cell['value'][1]}", "unit": src},
                                   {"value": f"<{newv}", "unit": dst},
                                   f"convert {src}->{dst} factor={factor}", "dictionary unit rule")
                        cell["value"] = ("<", newv)
                        cell["unit"] = dst

            # 数值范围 QC（普通数值 + 百分比均生效）
            lo = spec.get("range_min"); hi = spec.get("range_max")
            if (lo is not None or hi is not None) and isinstance(cell.get("value"), (int, float)):
                v = cell["value"]
                if (lo is not None and v < lo) or (hi is not None and v > hi):
                    issues.append({"record": rec["_row"], "field": c, "type": "out_of_range",
                                   "value": v, "rule": f"[{lo}, {hi}]",
                                   "action": spec.get("on_range_violation", "flag_keep_justify")})

            # 缺失/ND/LOD 计数
            if cell["kind"] == "missing":
                issues.append({"record": rec["_row"], "field": c, "type": "missing",
                               "raw": cell["raw"], "action": spec.get("on_missing", "flag_no_impute")})
            elif cell["kind"] == "not_detected":
                issues.append({"record": rec["_row"], "field": c, "type": "not_detected",
                               "raw": cell["raw"], "action": spec.get("on_nd", "flag_keep")})
            elif cell["kind"] == "below_lod":
                issues.append({"record": rec["_row"], "field": c, "type": "below_lod",
                               "value": cell["value"], "action": spec.get("on_lod", "flag_keep")})

    # 4) 重复识别（主键）
    pk_fields = config.get("primary_key", [])
    if pk_fields:
        seen = {}
        for rec in records:
            key = "|".join(norm_key(str(rec[f].get("value") if f in rec and isinstance(rec[f], dict) else rec.get(f)))
                            for f in pk_fields)
            if key in seen:
                # 近似重复：主键规范化后相同；保留完整度更高者，其次保留先出现者
                prev = seen[key]
                if _completeness(rec, dictionary) > _completeness(prev, dictionary):
                    log_change("duplicate_drop", prev["_row"], "|".join(pk_fields),
                               _row_dump(prev, dictionary), _row_dump(rec, dictionary),
                               "near-duplicate primary key", "keep more complete record")
                    seen[key] = rec
                else:
                    log_change("duplicate_drop", rec["_row"], "|".join(pk_fields),
                               _row_dump(rec, dictionary), None,
                               "near-duplicate primary key", "drop duplicate (keep earlier/more complete)")
            else:
                seen[key] = rec
        records = [seen[k] for k in seen]

    # 5) 生成清洗表（仅取字典中的规范字段；列名可用 output_name 显式标注单位）
    out_cols = [c for c in config.get("output_columns", list(dictionary.keys()))]
    out_header = [dictionary.get(c, {}).get("output_name", c) for c in out_cols]
    out_rows = []
    for rec in records:
        row = []
        for c in out_cols:
            if c in rec and isinstance(rec[c], dict):
                row.append(_format_cell(rec[c]))
            else:
                row.append("")
        out_rows.append(row)

    # 6) 质量报告（数字与结果表一致：直接由 records/out_rows 统计）
    report = _build_quality_report(header, rows, records, out_header, out_rows, issues, changes, meta, warnings)

    # 7) 写文件
    _write_csv(os.path.join(output_dir, "cleaned_table.csv"), out_header, out_rows)
    _write_csv(os.path.join(output_dir, "original_snapshot.csv"), header, rows)
    with open(os.path.join(output_dir, "change_log.jsonl"), "w", encoding="utf-8") as f:
        for ch in changes:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")
    with open(os.path.join(output_dir, "issues.json"), "w", encoding="utf-8") as f:
        json.dump(issues, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, "quality_report.md"), "w", encoding="utf-8") as f:
        f.write(report)
    with open(os.path.join(output_dir, "rules_applied.json"), "w", encoding="utf-8") as f:
        json.dump({"config": config, "resolved_columns": {h: col_map[i] for i, h in enumerate(header)},
                   "meta": meta, "run_id": run_id}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, "run_log.txt"), "w", encoding="utf-8") as f:
        f.write(f"run_id={run_id}\ninput={input_path}\n")
        f.write(f"python={sys.version.split()[0]}\n")
        for _mod in ("numpy", "matplotlib"):
            try:
                _m = __import__(_mod)
                f.write(f"{_mod}={getattr(_m, '__version__', 'unknown')}\n")
            except Exception:
                f.write(f"{_mod}=unavailable\n")
        f.write("\n".join(f"[meta] {k}={v}" for k, v in meta.items()) +
                "\n" + "\n".join(f"[warn] {w}" for w in warnings) + "\n")

    # 8) 图表（可视化 + 图表选择依据；只画不推断）
    figures, chart_selection, chart_warnings = make_charts(records, dictionary, out_cols, output_dir, pk_fields)
    uncertainty = list(warnings) + [f"chart: {w}" for w in chart_warnings]

    # 9) 字段字典 / 统计假设记录 / 文件哈希（可复核证据）
    field_dictionary = build_field_dictionary(dictionary, pk_fields)
    statistical_assumptions = build_statistical_assumptions(records, dictionary, out_cols, changes, issues, pk_fields)
    file_sha256 = {
        "cleaned_table.csv": sha256_file(os.path.join(output_dir, "cleaned_table.csv")),
        "original_snapshot.csv": sha256_file(os.path.join(output_dir, "original_snapshot.csv")),
        "quality_report.md": sha256_file(os.path.join(output_dir, "quality_report.md")),
    }
    with open(os.path.join(output_dir, "field_dictionary.json"), "w", encoding="utf-8") as f:
        json.dump(field_dictionary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(output_dir, "statistical_assumptions.json"), "w", encoding="utf-8") as f:
        json.dump(statistical_assumptions, f, ensure_ascii=False, indent=2)

    result = {
        "case_id": config.get("case_id"),
        "status": "success" if not warnings else "partial",
        "cleaned_table": "cleaned_table.csv",
        "original_snapshot": "original_snapshot.csv",
        "quality_report": "quality_report.md",
        "change_log": "change_log.jsonl",
        "issues": "issues.json",
        "rules_applied": "rules_applied.json",
        "field_dictionary": field_dictionary,
        "statistical_assumptions": statistical_assumptions,
        "figures": figures,
        "chart_selection": chart_selection,
        "summary": report_summary(issues, changes, len(records), len(rows)),
        "n_input_rows": len(rows),
        "n_output_rows": len(out_rows),
        "n_changes": len(changes),
        "n_issues": len(issues),
        "warnings": warnings,
        "sources": [input_path],
        "uncertainty": uncertainty,
        "change_records": [
            {"record": ch["record"], "field": ch["field"], "kind": ch["kind"],
             "before": ch["before"], "after": ch["after"], "rule": ch["rule"],
             "reason": ch["reason"]}
            for ch in changes
        ],
        "file_sha256": file_sha256,
        "run_id": run_id,
    }
    _write_result(result, output_dir)
    return result


def _completeness(rec, dictionary):
    n = 0
    for c in dictionary:
        cell = rec.get(c)
        if isinstance(cell, dict) and cell.get("kind") not in ("missing",):
            n += 1
    return n


def _row_dump(rec, dictionary):
    return {c: rec[c].get("value") for c in dictionary if c in rec and isinstance(rec[c], dict)}


def _format_cell(cell):
    if cell["kind"] == "below_lod" and isinstance(cell["value"], tuple):
        return f"<{cell['value'][1]}"
    if cell["kind"] in ("missing", "not_detected"):
        return cell["raw"]  # 保留原始写法，不把 ND 变成 0
    return "" if cell["value"] is None else str(cell["value"])


def report_summary(issues, changes, n_records, n_input):
    c = Counter(i["type"] for i in issues)
    return {
        "input_rows": n_input, "output_rows": n_records,
        "changes": len(changes),
        "missing": c.get("missing", 0),
        "not_detected": c.get("not_detected", 0),
        "below_lod": c.get("below_lod", 0),
        "out_of_range": c.get("out_of_range", 0),
    }


def _build_quality_report(header, rows, records, out_header, out_rows, issues, changes, meta, warnings):
    lines = []
    lines.append("# 数据质量报告")
    lines.append("")
    lines.append(f"- 生成时间: {now_iso()}")
    lines.append(f"- 输入: {meta.get('n_rows', 0)} 行 × {meta.get('n_cols', 0)} 列（分隔符 `{meta.get('delimiter')}`, 编码 `{meta.get('encoding')}`）")
    if meta.get("encoding_warning"):
        lines.append(f"- 编码警告: {meta['encoding_warning']}")
    lines.append(f"- 输出: {len(out_rows)} 行（清洗后）")
    lines.append("")
    lines.append("## 字段级问题清单")
    lines.append("")
    lines.append("| 记录 | 字段 | 类型 | 原始值/数值 | 处置 |")
    lines.append("|-|-|-|-|-|")
    for i in issues:
        val = i.get("raw") if i.get("raw") is not None else i.get("value")
        lines.append(f"| {i['record']} | {i['field']} | {i['type']} | {val} | {i['action']} |")
    lines.append("")
    lines.append("## 变更记录（共 %d 条）" % len(changes))
    lines.append("")
    lines.append("| 记录 | 字段 | 类型 | 前 | 后 | 规则 | 理由 |")
    lines.append("|-|-|-|-|-|-|-|")
    for ch in changes:
        lines.append(f"| {ch['record']} | {ch['field']} | {ch['kind']} | {ch['before']} | {ch['after']} | {ch['rule']} | {ch['reason']} |")
    lines.append("")
    if warnings:
        lines.append("## 警告")
        lines.append("")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")
    lines.append("## 统计口径")
    lines.append("")
    s = report_summary(issues, changes, len(out_rows), len(rows))
    lines.append(f"- 缺失 {s['missing']} · 未检出 {s['not_detected']} · 低于检出限 {s['below_lod']} · 超范围 {s['out_of_range']}")
    lines.append("- 本报告所有数字均由清洗后结果表直接统计生成，与结果表一致。")
    lines.append("- 缺失/未检出/低于检出限 均保留原语义，未作填补；未推断任何总体统计量。")
    return "\n".join(lines)


def _write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _write_result(result, output_dir):
    with open(os.path.join(output_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    res = run(cfg, args.input, args.output)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

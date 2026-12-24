#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_case.py — 由 /input/case.json 驱动的清洗入口（best-effort，确定性）。

职责
----
1. 读 /input/case.json，按语义角色定位 数据文件 / 数据字典 / 单位·QC 规则 / 清洗工单。
2. 把「数据字典 + 规则」自动翻译成 clean_pipeline.py 需要的 config（rules.json 结构）。
3. 调用 clean_pipeline.run() 跑完整清洗 + 图表 + 报告 + result.json。
4. 确保 result.json 含 case_id 与 output_contract 声明的全部字段。

用法
----
    python run_case.py --input /input --work /app/work --output /app/output
    python run_case.py --input /input --output /app/output --case /input/case.json

本脚本是「按数据字典推断字段级处理策略」的自动化实现；若 case.json 结构不匹配，
则以 SKILL.md 第 4 节的人工构建 rules.json 为准，本脚本只作兜底。
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import clean_pipeline  # reference/clean_pipeline.py 需在 sys.path 内


# ---------------------------------------------------------------------------
# 字典 / 规则 → config 的自动翻译
# ---------------------------------------------------------------------------
_NUMERIC = ("number", "float", "integer", "count", "percent")

_HEADER_ALIASES = {
    "field": ["field", "column", "name", "字段", "列名", "指标", "变量"],
    "type": ["type", "dtype", "类型", "数据类型"],
    "unit": ["unit", "单位", "target_unit", "规范单位"],
    "source_unit": ["source_unit", "原始单位", "raw_unit"],
    "range_min": ["range_min", "min", "下限", "最小", "物理下限"],
    "range_max": ["range_max", "max", "上限", "最大", "物理上限"],
    "missing_codes": ["missing_codes", "缺失", "缺失码", "sentinel", "missing_sentinels"],
    "is_key": ["is_key", "key", "主键", "primary_key"],
    "description": ["description", "semantic", "语义", "描述", "说明"],
    "aliases": ["aliases", "alias", "别名", "同义词"],
    "conversion_factor": ["conversion_factor", "factor", "换算系数", "系数"],
    "precision": ["precision", "有效位", "sig_digits"],
}


def _norm(s):
    return re.sub(r"[\s_\-（）()【】\[\]]+", "", str(s or "").lower())


def _resolve_header(col, mapping):
    k = _norm(col)
    for canonical, aliases in mapping.items():
        if k in [_norm(a) for a in aliases]:
            return canonical
    return None


def _split_codes(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v]
    s = str(v)
    return [x for x in re.split(r"[,;，；|]", s) if x.strip()]


def _to_num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except Exception:
        return None


def build_dictionary_from_table(header, rows):
    """把字典表（每行一个字段）翻译成 config.dictionary。"""
    resolved = {}
    for i, h in enumerate(header):
        c = _resolve_header(h, _HEADER_ALIASES)
        if c:
            resolved[i] = c
    dictionary = {}
    for row in rows:
        spec = {}
        field = None
        for i, cell in enumerate(row):
            c = resolved.get(i)
            if c is None:
                continue
            if c == "field":
                field = str(cell).strip()
            elif c == "type":
                spec["type"] = str(cell).strip().lower()
            elif c == "unit":
                spec["target_unit"] = str(cell).strip()
            elif c == "source_unit":
                spec["source_unit"] = str(cell).strip()
            elif c == "range_min":
                spec["range_min"] = _to_num(cell)
            elif c == "range_max":
                spec["range_max"] = _to_num(cell)
            elif c == "missing_codes":
                spec["missing_sentinels"] = _split_codes(cell)
            elif c == "is_key":
                spec["is_key"] = str(cell).strip().lower() in ("1", "true", "yes", "是", "y")
            elif c == "description":
                spec["description"] = str(cell).strip()
            elif c == "aliases":
                spec["aliases"] = _split_codes(cell)
            elif c == "conversion_factor":
                spec["conversion_factor"] = _to_num(cell)
            elif c == "precision":
                p = _to_num(cell)
                spec["precision"] = int(p) if p is not None else None
        if field:
            if spec.get("source_unit") and spec.get("target_unit") is None:
                spec["target_unit"] = spec["source_unit"]
            if spec.get("target_unit") and spec.get("source_unit") is None:
                spec["source_unit"] = spec["target_unit"]
            spec.setdefault("type", "string")
            spec.setdefault("missing_sentinels", ["-999", "-9999", ""])
            spec.setdefault("nd_markers", ["ND", "n.d.", "未检出"])
            spec.setdefault("aliases", [field])
            dictionary[field] = spec
    return dictionary


def build_dictionary_from_json(obj):
    """把 {field: spec} 的 JSON 字典翻译成 config.dictionary。"""
    dictionary = {}
    for field, spec in obj.items():
        if not isinstance(spec, dict):
            spec = {"type": "string", "description": str(spec)}
        s = dict(spec)
        if "unit" in s and "target_unit" not in s:
            s["target_unit"] = s["unit"]
        if "unit" in s and "source_unit" not in s:
            s["source_unit"] = s["unit"]
        s.setdefault("type", "string")
        s.setdefault("missing_sentinels", ["-999", "-9999", ""])
        s.setdefault("nd_markers", ["ND", "n.d.", "未检出"])
        s.setdefault("aliases", [str(field)])
        dictionary[str(field)] = s
    return dictionary


def _read_dictionary(path):
    """读字典文件：CSV/TSV 表或 JSON 对象。"""
    with open(path, "rb") as f:
        raw = f.read()
    if path.lower().endswith(".json"):
        return build_dictionary_from_json(json.loads(raw.decode("utf-8", errors="replace")))
    text, enc, _ = clean_pipeline.decode_bytes(raw)
    rows, delim = clean_pipeline.parse_table_text(text)
    if not rows:
        return {}
    return build_dictionary_from_table(rows[0], rows[1:])


def _find_file(case, keys, base):
    if isinstance(case, dict):
        for k in keys:
            v = case.get(k)
            if isinstance(v, str):
                p = v if os.path.isabs(v) else os.path.join(base, v)
                if os.path.exists(p):
                    return p
            elif isinstance(v, list) and v and isinstance(v[0], str):
                p = v[0] if os.path.isabs(v[0]) else os.path.join(base, v[0])
                if os.path.exists(p):
                    return p
    for k in keys:
        p = os.path.join(base, k)
        if os.path.exists(p):
            return p
    return None


def _list_data_files(case, base):
    files = []
    if isinstance(case, dict):
        for k in ("data_files", "data", "tables", "table_files"):
            v = case.get(k)
            if isinstance(v, str):
                files.append(v)
            elif isinstance(v, list):
                files.extend([x for x in v if isinstance(x, str)])
    # 统一为绝对路径（case.json 内可能是相对路径）
    files = [os.path.abspath(p) if not os.path.isabs(p) else p for p in files]
    files = [p for p in files if os.path.isfile(p)]
    # 兜底：/input 下所有 csv/tsv/txt（排除明显的字典/规则文件）
    skip = {"dict", "dictionary", "rules", "rule", "qc", "workorder", "工单", "字典"}
    for root, _d, fns in os.walk(base):
        for fn in sorted(fns):
            low = fn.lower()
            if not low.endswith((".csv", ".tsv", ".txt", ".dat")):
                continue
            if any(s in _norm(fn) for s in skip):
                continue
            p = os.path.abspath(os.path.join(root, fn))
            if p not in files:
                files.append(p)
    return files


def build_config(case, input_dir):
    """从 case.json 构建 clean_pipeline 的 config。"""
    case_id = (case or {}).get("case_id") if isinstance(case, dict) else None

    # 字典：优先内联 dict，其次文件路径（CSV/TSV/JSON）
    dictionary = {}
    if isinstance(case, dict) and isinstance(case.get("dictionary"), dict):
        dictionary = build_dictionary_from_json(case["dictionary"])
    elif isinstance(case, dict) and isinstance(case.get("data_dictionary"), dict):
        dictionary = build_dictionary_from_json(case["data_dictionary"])
    else:
        dict_path = _find_file(case, ["dictionary", "data_dictionary", "dict", "数据字典"], input_dir)
        dictionary = _read_dictionary(dict_path) if dict_path else {}

    # 主键：优先 case.json 显式声明，否则取字典 is_key 的字段
    pk = case.get("primary_key") if isinstance(case, dict) else None
    if isinstance(pk, str):
        pk = [pk]
    if not pk:
        pk = [f for f, s in dictionary.items() if s.get("is_key")]
    if not pk and dictionary:
        pk = [next(iter(dictionary.keys()))]

    out_cols = case.get("output_columns") if isinstance(case, dict) else None
    if isinstance(out_cols, str):
        out_cols = [out_cols]
    if not out_cols:
        out_cols = list(dictionary.keys())

    return {
        "case_id": case_id,
        "primary_key": pk,
        "output_columns": out_cols,
        "dictionary": dictionary,
    }


def ensure_contract_fields(result, case, output_dir):
    """把 output_contract 声明的字段补进 result.json（缺的置 null，不省略）。"""
    if not isinstance(case, dict):
        return result
    oc = case.get("output_contract")
    if isinstance(oc, list):
        for f in oc:
            if isinstance(f, str):
                result.setdefault(f, None)
    elif isinstance(oc, dict):
        req = oc.get("required") or list(oc.get("properties", {}).keys()) or []
        for f in req:
            if isinstance(f, str):
                result.setdefault(f, None)
    return result


def _col_index(header, field, dictionary):
    """在清洗表表头里定位主键字段的列号（先 output_name 后规范名/别名）。"""
    candidates = [dictionary.get(field, {}).get("output_name"), field]
    candidates += list(dictionary.get(field, {}).get("aliases", []))
    for c in candidates:
        if c is None:
            continue
        for i, h in enumerate(header):
            if clean_pipeline.norm_key(h) == clean_pipeline.norm_key(c):
                return i
    return None


def align_tables(cleaned_paths, dictionary, pk_fields):
    """跨表主键对齐（数据库字段/跨表主键对齐）。

    对多张清洗后的表，按主键对齐，报告：共享主键、值冲突（同键不同值）、
    仅存在于部分表的主键。不强行合并，冲突整组列入待人工确认。
    """
    tables = {}
    for name, path in cleaned_paths:
        header, rows, _meta = clean_pipeline.read_table(path)
        if not header:
            tables[name] = {"header": [], "key_rows": {}, "n": 0}
            continue
        idxs = [(f, _col_index(header, f, dictionary)) for f in pk_fields]
        key_rows = {}
        for r in rows:
            key = "|".join(clean_pipeline.norm_key(r[i]) if i is not None and i < len(r) else ""
                           for _f, i in idxs)
            if key.strip("|") == "":
                continue
            # 存整行（含非主键列），用于跨表值冲突检测
            key_rows[key] = {header[j] if j < len(header) else f"col{j}":
                             (r[j] if j < len(r) else None)
                             for j in range(len(header))}
        tables[name] = {"header": header, "key_rows": key_rows, "n": len(key_rows)}

    names = list(tables.keys())
    all_keys = set()
    for t in tables.values():
        all_keys |= set(t["key_rows"].keys())
    conflicts = []
    shared = 0
    only_in = {n: 0 for n in names}
    for key in sorted(all_keys):
        present = [n for n in names if key in tables[n]["key_rows"]]
        if len(present) < 2:
            only_in[present[0]] += 1
            continue
        shared += 1
        vals = {n: tables[n]["key_rows"][key] for n in present}
        ref = vals[present[0]]
        if any(vals[n] != ref for n in present[1:]):
            conflicts.append({"key": key, "tables": present, "values": vals})

    return {
        "n_tables": len(names),
        "tables": names,
        "n_keys": len(all_keys),
        "n_shared_keys": shared,
        "n_keys_only_in_one_table": only_in,
        "n_conflicts": len(conflicts),
        "conflicts": conflicts[:50],
        "action": "key_conflict rows are reported for manual resolution; no silent merge",
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--case", default=None)
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)

    case_path = args.case or os.path.join(args.input, "case.json")
    case = {}
    if os.path.exists(case_path):
        try:
            with open(case_path, "r", encoding="utf-8-sig") as f:
                case = json.load(f)
        except Exception as e:
            case = {"case_id": "unknown", "_case_parse_error": str(e)}

    files = _list_data_files(case, args.input)
    if not files:
        result = {"case_id": (case or {}).get("case_id", "unknown"),
                  "status": "failed", "error": "no data files found",
                  "sources": [], "uncertainty": ["no_table_files_found"]}
        clean_pipeline._write_result(result, args.output)
        print(json.dumps(result, ensure_ascii=False))
        return 1

    # 优先用第一个数据文件（单表转录）；多表时逐表处理并合并记录在 result.tables
    config = build_config(case, args.input)
    results = {}
    cleaned_paths = []  # (relname, cleaned_table.csv 绝对路径)
    for i, fp in enumerate(files):
        out_sub = args.output if len(files) == 1 else os.path.join(args.output, f"table_{i:02d}")
        os.makedirs(out_sub, exist_ok=True)
        res = clean_pipeline.run(config, fp, out_sub)
        rel = os.path.relpath(fp, args.input)
        results[rel] = res
        cleaned_paths.append((rel, os.path.join(out_sub, "cleaned_table.csv")))

    if len(files) == 1:
        final = results[list(results.keys())[0]]
    else:
        # 跨表主键对齐（数据库字段 / 跨表主键对齐）
        alignment = align_tables(cleaned_paths, config.get("dictionary", {}), config.get("primary_key", []))
        with open(os.path.join(args.output, "cross_table_alignment.json"), "w", encoding="utf-8") as f:
            json.dump(alignment, f, ensure_ascii=False, indent=2)
        # 多表：合并摘要，result.json 指向各子目录
        final = {
            "case_id": config.get("case_id"),
            "status": "partial" if any(r.get("status") == "partial" for r in results.values()) else "success",
            "tables": {k: {"result": "table_%02d/result.json" % i, "summary": v.get("summary")}
                       for i, (k, v) in enumerate(results.items())},
            "cross_table_alignment": alignment,
            "sources": list(results.keys()),
            "uncertainty": [],
        }
        clean_pipeline._write_result(final, args.output)

    final = ensure_contract_fields(final, case, args.output)
    clean_pipeline._write_result(final, args.output)
    print(json.dumps(final, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

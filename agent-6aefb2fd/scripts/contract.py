#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""contract.py — check and normalize a case's result.json against its contract.

Usage:
    python3 contract.py check /app/output/result.json [--case /input/case.json] [--normalize]

What it does:
  * Reads result.json (must parse as JSON).
  * Discovers the required fields: from /input/case.json's `output_contract`
    / `contract` / `result_schema` / `expected_outputs` if present, else a
    built-in default contract (case_id + status + summary + descriptive +
    tests + regression + figures + deliverables + quality_evidence +
    exceptions + uncertainty + limitations + sources + changes + runtime).
  * Reports problems (missing / wrong-typed fields) and, with --normalize,
    fills missing optional fields with null so the file stays loadable.

Exit code 0 = no problems; 1 = problems found (or unparseable).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# A conservative default contract that mirrors the task's output requirements.
# Field -> expected JSON type name. case_id is mandatory; the rest are strongly
# recommended but nullable when a case genuinely has nothing to report.
DEFAULT_CONTRACT = {
    "case_id": "string",
    "status": "string",
    "summary": "string",
    "key_findings": "array",
    "data_quality": "object",
    "descriptive": "object",
    "tests": "array",
    "regression": "object",
    "pca": "object",
    "figures": "array",
    "deliverables": "object",
    "quality_evidence": "object",
    "exceptions": "array",
    "uncertainty": "array",
    "limitations": "array",
    "sources": "array",
    "changes": "array",
    "claims": "array",
    "field_dictionary": "object",
    "file_sha256": "object",
    "verification": "array",
    "analysis_result": "object",
    "results": "object",
    "evidence_map": "array",
    "runtime": "object",
}

VALID_STATUS = {"success", "partial", "failed", "input_error", "answered",
                "insufficient_evidence"}


def _type_name(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return type(v).__name__


def discover_contract(case_path: Path | None):
    """Return (contract_dict, source_note)."""
    contract = dict(DEFAULT_CONTRACT)
    source = "builtin-default"
    if case_path and case_path.is_file():
        try:
            raw = json.loads(case_path.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        if isinstance(raw, dict):
            for key in ("output_contract", "contract", "result_schema", "expected_outputs"):
                v = raw.get(key)
                if isinstance(v, dict):
                    # a dict of field -> type or field -> spec
                    merged = {}
                    for k, spec in v.items():
                        if isinstance(spec, str):
                            merged[k] = spec
                        elif isinstance(spec, dict):
                            merged[k] = spec.get("type", spec.get("kind", "any"))
                        else:
                            merged[k] = "any"
                    contract.update(merged)
                    source = key
                    break
                if isinstance(v, list):
                    for name in v:
                        contract[name] = "any"
                    source = key
                    break
    return contract, source


def check(result: dict, contract: dict, normalize: bool = False):
    problems = []
    notes = []
    missing_optional = []
    for field, expected in contract.items():
        if field not in result:
            if field == "case_id":
                problems.append(f"missing mandatory field: case_id")
            else:
                missing_optional.append(field)
                if normalize:
                    result[field] = None
                    notes.append(f"normalized: {field} set to null")
            continue
        actual = _type_name(result[field])
        if expected != "any" and actual != expected and result[field] is not None:
            problems.append(f"field {field}: expected {expected}, got {actual}")
    # case_id must be non-empty
    if result.get("case_id") in (None, ""):
        problems.append("case_id is empty")
    # status must be a known enum when present
    st = result.get("status")
    if st is not None and st not in VALID_STATUS:
        notes.append(f"status '{st}' not in standard enum {sorted(VALID_STATUS)} (kept as-is; contract enums take precedence)")
    return problems, notes, missing_optional


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["check"])
    ap.add_argument("result", help="path to result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--normalize", action="store_true")
    args = ap.parse_args(argv)

    rp = Path(args.result)
    if not rp.is_file():
        print(f"contract: result.json not found: {rp}")
        return 1
    try:
        result = json.loads(rp.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"contract: result.json is not valid JSON: {exc}")
        return 1
    if not isinstance(result, dict):
        print("contract: result.json top level must be an object")
        return 1

    contract, source = discover_contract(Path(args.case))
    problems, notes, missing = check(result, contract, args.normalize)
    if args.normalize and (missing or notes):
        rp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"contract: source={source}, fields={len(contract)}")
    for n in notes:
        print(f"  note: {n}")
    for m in missing:
        print(f"  optional-missing: {m}")
    for p in problems:
        print(f"  PROBLEM: {p}")
    if problems:
        print(f"contract: {len(problems)} problem(s)")
        return 1
    print(f"contract: OK (optional missing: {len(missing)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

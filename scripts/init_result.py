#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Initialise result.json from the case file, mirroring the original
output_contract fields rather than replacing them with later defaults.

Records honest status (partial) until later steps complete the work, and
pre-fills 'material_missing' uncertainty when the case is unreadable or has no
case_id.

Usage:
  python init_result.py --case /input/case.json --work /app/work --output /app/output
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402


def _load_case(path: str):
    if not os.path.exists(path):
        return None, f"case file not found: {path}"
    try:
        return U.read_json(path), None
    except Exception as e:
        return None, f"case unreadable: {e}"


def _output_contract_fields(case) -> list:
    """Recover the case's output_contract field names, if present."""
    if isinstance(case, dict):
        for key in ("output_contract", "outputContract", "contract"):
            v = case.get(key)
            if isinstance(v, dict):
                fields = list(v.keys())
                return fields
            if isinstance(v, list):
                return [str(x) for x in v]
    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.output, exist_ok=True)

    case, err = _load_case(args.case)
    case_id = U.find_case_id(case)
    fields = _output_contract_fields(case)

    uncertainty = []
    status = "partial"
    if err:
        uncertainty.append({"category": "material_missing", "detail": err})
        status = "failed"
    if case_id is None:
        uncertainty.append({
            "category": "material_missing",
            "detail": "no case_id / caseId / id found in case file; case_id set to null",
        })

    result = {
        "case_id": case_id,
        "status": status,
        "sources": [],
        "uncertainty": uncertainty,
        "change_records": [],
    }
    # mirror original contract keys (empty values) so later steps fill them
    for f in fields:
        result.setdefault(f, None)

    out = os.path.join(args.output, "result.json")
    U.write_json(out, result)

    # record the raw case metadata in work dir for later steps
    U.write_json(os.path.join(args.work, "case-meta.json"), {
        "case_path": os.path.abspath(args.case),
        "case_id": case_id,
        "output_contract_fields": fields,
        "case_keys": list(case.keys()) if isinstance(case, dict) else None,
    })

    print(json.dumps({
        "status": "ok",
        "result_status": status,
        "case_id": case_id,
        "contract_fields": fields,
        "out": out,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

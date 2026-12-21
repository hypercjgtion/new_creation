#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Validate result.json against the original case's output_contract, and record
honest status / uncertainty / change records. Never fabricates completeness.

Checks:
  1. JSON parses and result is an object;
  2. result.case_id equals the case's case_id (not merely present);
  3. every output_contract field is present;
  4. uncertainty is a list and every entry carries a category;
  5. any file-like value referenced by the result actually exists under the
     output directory (relative paths only).

Usage:
  python check_result.py --case /input/case.json --result /app/output/result.json
  python check_result.py --case /input/case.json --result /app/output/result.json --output-dir /app/output
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402

# Extensions we expect a result.json to reference as deliverable artifacts.
_ARTIFACT_EXTS = (".pptx", ".pdf", ".png", ".jpg", ".jpeg", ".svg",
                  ".json", ".md", ".csv", ".tsv", ".txt", ".log")


def _contract_fields(case) -> list:
    if isinstance(case, dict):
        for key in ("output_contract", "outputContract", "contract"):
            v = case.get(key)
            if isinstance(v, dict):
                return list(v.keys())
            if isinstance(v, list):
                return [str(x) for x in v]
    return []


def _iter_pathlike(result):
    """Yield every string value that looks like a relative artifact path."""
    stack = [result]
    seen = set()
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, dict):
            for v in node.values():
                stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, str):
            s = node.strip()
            if (s and "://" not in s and not s.startswith("/")
                    and not s.startswith("\\") and s.lower().endswith(_ARTIFACT_EXTS)):
                yield s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--output-dir", default=None,
                    help="dir against which relative artifact paths are resolved (default: result dir)")
    args = ap.parse_args()

    case = U.read_json(args.case, {}) if os.path.exists(args.case) else {}
    result = U.read_json(args.result, {}) if os.path.exists(args.result) else {}

    outdir = os.path.abspath(args.output_dir or os.path.dirname(os.path.abspath(args.result)))
    fields = _contract_fields(case)
    missing = [f for f in fields if f not in result]
    filled = [f for f in fields if result.get(f) not in (None, "", [], {})]

    case_id = U.find_case_id(case)
    issues = []

    if "case_id" not in result:
        issues.append("result missing case_id")
    elif case_id is not None and str(result.get("case_id")) != str(case_id):
        issues.append(f"case_id mismatch: result={result.get('case_id')!r} case={case_id!r}")

    if "status" not in result:
        issues.append("result missing status")

    if not isinstance(result.get("uncertainty"), list):
        issues.append("uncertainty must be a list")
    else:
        for i, u in enumerate(result["uncertainty"]):
            if not isinstance(u, dict) or "category" not in u:
                issues.append(f"uncertainty[{i}] missing category")

    # referenced artifact files must actually exist (relative to output dir)
    missing_files = []
    for p in sorted(set(_iter_pathlike(result))):
        if not os.path.exists(os.path.join(outdir, p)):
            missing_files.append(p)
    if missing_files:
        issues.append(f"referenced files missing ({len(missing_files)}): "
                      + ", ".join(missing_files[:15]))

    report = {
        "result": os.path.abspath(args.result),
        "output_dir": outdir,
        "case_id": case_id,
        "contract_fields": fields,
        "missing_fields": missing,
        "filled_fields": filled,
        "missing_files": missing_files,
        "issues": issues,
        "ok": len(missing) == 0 and not issues,
    }
    U.write_json(os.path.join(outdir, "result-check.json"), report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

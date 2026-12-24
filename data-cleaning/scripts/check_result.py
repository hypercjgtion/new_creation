#!/usr/bin/env python3
"""Validate /app/output/result.json against the case output_contract.

Usage:
    python3 check_result.py                 # use default paths
    python3 check_result.py --result PATH --case PATH --outdir PATH

Exit code 0 = all checks passed; non-zero = problems found. The script only
reports problems; it does not modify any file. It is defensive: unknown or
missing contract fields are reported, not assumed.
"""
import argparse
import json
import os
import sys


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as e:
        return {"__error__": f"invalid JSON: {e}"}


def required_fields(contract):
    """Best-effort extraction of required field names from an output_contract."""
    if contract is None:
        return []
    if isinstance(contract, list):
        return [x for x in contract if isinstance(x, str)]
    if isinstance(contract, dict):
        req = contract.get("required")
        if isinstance(req, list):
            return [x for x in req if isinstance(x, str)]
        # JSON-schema style: properties whose names are keys
        props = contract.get("properties")
        if isinstance(props, dict):
            return list(props.keys())
        if "fields" in contract and isinstance(contract["fields"], list):
            return [x for x in contract["fields"] if isinstance(x, str)]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", default="/app/output/result.json")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--outdir", default="/app/output")
    args = ap.parse_args()

    problems = []

    result = load_json(args.result)
    if result is None:
        print(f"FAIL: result.json not found at {args.result}")
        return 1
    if isinstance(result, dict) and "__error__" in result:
        print(f"FAIL: {result['__error__']}")
        return 1
    if not isinstance(result, dict):
        print("FAIL: result.json must be a JSON object")
        return 1

    case = load_json(args.case)
    if case is None:
        print("WARN: case.json not found; cannot check case_id/contract against it")
    elif isinstance(case, dict) and "__error__" in case:
        print(f"WARN: case.json {case['__error__']}")
    elif not isinstance(case, dict):
        print("WARN: case.json is not an object")

    # 1) case_id present and matches case.json (when available)
    if "case_id" not in result:
        problems.append("result.json missing 'case_id'")
    else:
        if isinstance(case, dict) and isinstance(case.get("case_id"), str):
            if result["case_id"] != case["case_id"]:
                problems.append(
                    f"case_id mismatch: result={result['case_id']!r} case={case['case_id']!r}"
                )

    # 2) required contract fields present
    contract = case.get("output_contract") if isinstance(case, dict) else None
    req = required_fields(contract)
    if req:
        missing = [f for f in req if f not in result]
        if missing:
            problems.append(f"missing required output_contract fields: {missing}")
    else:
        print("WARN: no required fields extracted from output_contract; "
              "verify manually that all mandatory fields are present")

    # 3) referenced image files exist (scan string values for likely paths)
    for key, val in result.items():
        if isinstance(val, str) and val.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            candidate = val if os.path.isabs(val) else os.path.join(args.outdir, val)
            if not os.path.exists(candidate):
                problems.append(f"referenced image not found: {key}={val!r}")

    if problems:
        for p in problems:
            print(f"FAIL: {p}")
        return 1

    print("OK: result.json has case_id, all extracted required fields, and "
          "referenced images exist.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

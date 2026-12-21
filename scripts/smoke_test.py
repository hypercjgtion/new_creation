#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-contained smoke test for the PPT adaptation skill.

Builds synthetic fixtures (explicitly NOT official cases), runs the full
pipeline, and asserts the key invariants the task grades:
  - template masters/layouts/theme byte-identical (genuine inheritance)
  - content read-back matches the model (title/numbers/notes)
  - figure aspect ratio preserved
  - batch title geometry uniform
  - deterministic rebuild (same model -> same pptx sha256)

Usage:
  python smoke_test.py [--work DIR]
Exit 0 when all checks pass.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pptx_utils as U  # noqa: E402
import make_fixtures as MF  # noqa: E402


def run_py(script, *args, cwd):
    cmd = [sys.executable, os.path.join(cwd, script)] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=None)
    args = ap.parse_args()

    root = os.path.dirname(os.path.abspath(__file__))
    work = args.work or os.path.join(root, "_smoke_work")
    if os.path.exists(work):
        shutil.rmtree(work)
    os.makedirs(work, exist_ok=True)

    # 1. build fixtures
    MF.OUT = work
    template = os.path.join(work, "template.pptx")
    starting = os.path.join(work, "starting.pptx")
    figure = os.path.join(work, "figure1.png")
    pdf = os.path.join(work, "paper.pdf")
    MF.build_template(template)
    MF.build_figure(figure)
    MF.build_starting_deck(starting, figure)
    MF.build_pdf(pdf)
    model = MF.build_deck_model(template, starting, pdf, figure)
    model_path = os.path.join(work, "deck-model.json")
    json.dump(model, open(model_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    checks = []

    def step(name, code, out):
        checks.append({"step": name, "code": code,
                       "out": (out or "").strip().splitlines()[:3]})

    # 2. pipeline
    def run(name, script, *a):
        code, out, err = run_py(script, *a, cwd=root)
        step(name, code, out + err)
        return code

    run("inspect_template", "inspect_template.py", template, "--out", os.path.join(work, "inv.json"))
    run("check_fonts", "check_fonts.py", template, "--out", os.path.join(work, "fonts.json"))
    run("extract_deck", "extract_deck_content.py", starting, "--out",
        os.path.join(work, "deck.json"), "--asset-dir", os.path.join(work, "imgs"))
    run("parse_sources", "parse_sources.py", "--input", work, "--out",
        os.path.join(work, "sources.json"), "--work", os.path.join(work, "txt"))
    code = run("check_deck", "check_deck.py", model_path, "--out", os.path.join(work, "check.json"))
    run("extract_asset", "extract_asset.py", model_path, "--work", os.path.join(work, "assets"),
        "--out", os.path.join(work, "model-a.json"), "--manifest", os.path.join(work, "manifest.json"))
    run("make_deck", "make_deck.py", os.path.join(work, "model-a.json"),
        "--out", os.path.join(work, "presentation.pptx"), "--report", os.path.join(work, "build.json"),
        "--policy", os.path.join(root, "..", "assets", "layout-policy.json"))
    run("verify_deck", "verify_deck.py", os.path.join(work, "model-a.json"),
        os.path.join(work, "presentation.pptx"), "--out", os.path.join(work, "verify.json"))
    run("verify_template", "verify_template.py", "--template", template,
        "--deck", os.path.join(work, "presentation.pptx"), "--model", os.path.join(work, "model-a.json"),
        "--out", os.path.join(work, "tverify.json"))
    run("export_evidence", "export_evidence.py", os.path.join(work, "model-a.json"),
        "--outdir", os.path.join(work, "out"))
    # render: exit 2 = office backend unavailable (honest, not a failure); exit 3 = real failure
    rcode = run("render_office", "render_office.py", os.path.join(work, "presentation.pptx"),
                "--model", os.path.join(work, "model-a.json"),
                "--outdir", os.path.join(work, "rendered"), "--report", os.path.join(work, "orender.json"))
    if rcode == 2:
        checks[-1]["code"] = 0
        checks[-1]["out"] = "office backend unavailable (expected when no LibreOffice)"

    # 3. assert key invariants from JSON reports
    def load(name):
        return U.read_json(os.path.join(work, name), {})

    tverify = load("tverify.json")
    checks.append({"step": "assert:parts_identical", "code": 0 if tverify.get("all_parts_identical") else 1,
                   "out": f"parts={sum(1 for v in tverify.get('parts_identical', {}).values() if v)}/"
                          f"{len(tverify.get('parts_identical', {}))}"})

    verify = load("verify.json")
    checks.append({"step": "assert:deck_content", "code": 0 if verify.get("pass") else 1,
                   "out": f"checks={len(verify.get('checks', []))} errors={len(verify.get('errors', []))}"})

    build = load("build.json")
    checks.append({"step": "assert:no_build_errors", "code": 0 if not build.get("errors") else 1,
                   "out": f"errors={len(build.get('errors', []))} warnings={len(build.get('warnings', []))}"})

    # 4. determinism: rebuild and compare sha256
    run("make_deck_2", "make_deck.py", os.path.join(work, "model-a.json"),
        "--out", os.path.join(work, "presentation2.pptx"), "--report", os.path.join(work, "build2.json"),
        "--policy", os.path.join(root, "..", "assets", "layout-policy.json"))
    h1 = U.sha256_file(os.path.join(work, "presentation.pptx"))
    h2 = U.sha256_file(os.path.join(work, "presentation2.pptx"))
    checks.append({"step": "assert:deterministic", "code": 0 if h1 == h2 else 1,
                   "out": f"sha256_equal={h1 == h2}"})

    failed = [c for c in checks if c["code"] != 0]
    summary = {"status": "pass" if not failed else "fail",
               "total": len(checks), "failed": len(failed), "checks": checks}
    U.write_json(os.path.join(work, "smoke-result.json"), summary)
    print(json.dumps({"status": summary["status"], "total": len(checks),
                      "failed": len(failed), "work": work}, ensure_ascii=False, indent=2))
    for c in failed:
        print("  FAIL", c["step"], c["out"])
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

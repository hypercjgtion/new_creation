#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal, runnable example for the research-data-visualization Skill.

This script creates a *synthetic* dataset (150 rows x 5 columns, three groups)
that is structurally similar to a classic labeled multivariate dataset.  It is
ILLUSTRATIVE ONLY -- it is not a formal test case and contains no prepared
answer for any benchmark case.

Run from any directory:
    python example_synthetic_iris.py <output_dir>

Requires: numpy, matplotlib (pandas/scipy optional).  Set SKILL_DIR to the
directory that contains vizkit.py if it is not importable directly.
"""

import csv
import os
import random
import sys

import numpy as np

# vizkit.py lives in the submission root, i.e. the parent of this file.
SKILL_DIR = os.environ.get("SKILL_DIR", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, SKILL_DIR)

import vizkit as vk  # noqa: E402


def make_synthetic_iris(path: str) -> str:
    random.seed(7)
    header = ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"]
    params = {
        "setosa": (5.0, 3.4, 1.5, 0.25),
        "versicolor": (5.9, 2.8, 4.3, 1.3),
        "virginica": (6.6, 3.0, 5.6, 2.0),
    }
    rows = [header]
    for species, (m1, m2, m3, m4) in params.items():
        for _ in range(50):
            rows.append([
                round(random.gauss(m1, 0.3), 2),
                round(random.gauss(m2, 0.3), 2),
                round(random.gauss(m3, 0.4), 2),
                round(random.gauss(m4, 0.1), 2),
                species,
            ])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    return path


def main(out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    data_path = make_synthetic_iris(os.path.join(out_dir, "synthetic_iris.csv"))

    # 1) load, infer types, quality report
    tab = vk.Table.load(data_path)
    q = vk.quality_report(tab)
    types = vk.infer_types(tab)
    print("types:", types)
    print("quality summary:", {k: q[k] for k in
          ("n_rows", "n_columns", "missing", "n_duplicate_rows", "outliers_iqr")})

    # 2) chart selection from data semantics
    print("recommend comparison:", vk.recommend_chart(types, "comparison", 3)[0]["chart"])
    print("recommend relation  :", vk.recommend_chart(types, "relation")[0]["chart"])

    # 3) figures under publication style
    with vk.publication_style("single", cjk=True):
        fig, _ = vk.bar_with_error(tab, x="species", y="petal_length", error="sd",
                                   units="cm", ylabel="Petal length", title="Petal length by species")
        vk.save_figure(fig, "fig1_bar_species", out_dir=out_dir)

        fig, _ = vk.scatter(tab, x="petal_length", y="petal_width", hue="species",
                            xunits="cm", yunits="cm")
        vk.save_figure(fig, "fig2_scatter_petal", out_dir=out_dir)

        fig, _ = vk.pca_scatter(tab, cols=["sepal_length", "sepal_width",
                                           "petal_length", "petal_width"], hue="species")
        vk.save_figure(fig, "fig3_pca", out_dir=out_dir)

        fig, _ = vk.correlation_heatmap(tab, cols=["sepal_length", "sepal_width",
                                                   "petal_length", "petal_width"], annotate=True)
        vk.save_figure(fig, "fig4_correlation", out_dir=out_dir)

    # 4) caption + reproducibility record
    cap = vk.build_caption(title="Petal length by species", n=tab.n_rows,
                           groups=tab.unique("species"), error="sd", units="cm",
                           note="Error bars = SD; y-axis starts at zero.")
    print("caption:", cap)
    vk.save_run_record(os.path.join(out_dir, "run_record.json"),
                       source_file=data_path, column_types=types, quality=q, caption=cap)

    # 5) consistency check (example hook)
    rec = vk.describe_numeric(tab.to_numeric("petal_length"), "petal_length")
    check = vk.check_figure_consistency({
        "source_numeric": {"petal_length": rec},
        "plotted_means": {"petal_length": rec["mean"]},
    })
    print("consistency check:", check)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "./example_out"
    main(out)
    print("done. example output written to", os.path.abspath(out))
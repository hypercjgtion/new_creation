# 最小调用示例（示意输出，非正式案例答案）

本示例证明 Skill 的接口与完整使用流程可独立复跑，使用的数据是**合成数据**，仅作示意，与平台正式案例无关。

## 调用方式

```bash
# 1) 依赖：numpy + matplotlib（pandas/scipy 可选）
python -c "import numpy, matplotlib; print('ok')"

# 2) 运行示例（在提交包目录下）
python examples/example_synthetic_iris.py ./example_out
```

脚本完成：读数据 → 类型推断 → 质量报告 → 图表选型 → 出图（柱图/散点/PCA/相关热图）→ 图注 → 复现记录 → 一致性复核。

## 示意输出（示例）

- `fig1_bar_species.pdf` / `.png`：三分组柱状图，误差线 = SD，y 轴从 0 开始。
- `fig2_scatter_petal.pdf` / `.png`：按类着色的散点图，轴标有单位。
- `fig3_pca.pdf` / `.png`：PCA 双主成分，轴标注 PC1/PC2 方差解释率。
- `fig4_correlation.pdf` / `.png`：Pearson 相关热图，发散色图带色标。
- `run_record.json`：版本 + 决策日志 + 清洗规则，供复核。

示例运行打印（示意）：

```text
types: {'sepal_length': 'continuous', 'sepal_width': 'continuous',
        'petal_length': 'continuous', 'petal_width': 'continuous',
        'species': 'categorical'}
quality summary: {'n_rows': 150, 'n_columns': 5, 'missing': {...0...},
                  'n_duplicate_rows': 0, 'outliers_iqr': {...}}
recommend comparison: bar chart (zero baseline)
recommend relation  : scatter (with r or regression line)
caption: Petal length by species n = 150 groups: setosa, versicolor, virginica
         error bars denote SD units: cm Error bars = SD; y-axis starts at zero.
```

以上均为示例；正式案例的图、数值与 `result.json` 由平台在执行时按实际数据生成。
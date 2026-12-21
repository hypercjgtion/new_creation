# 最小调用示例

> 以下数据为**示意数据**，输出为**示意输出**，仅用于说明接口与完整流程，不是任何正式案例的答案。

## 输入

`data.csv`：

```csv
group,x
A,5.2
A,5.4
A,4.9
A,5.1
A,5.3
B,6.1
B,6.3
B,5.9
B,6.0
B,6.4
```

任务：比较 A、B 两组的连续指标 x 是否有差异，报告描述统计、检验、效应量与置信区间。

## 调用

```python
import stats_pipeline as sp

df = sp.load_data("data.csv")
report = sp.audit(df)                          # 审计：缺失/重复/异常
df = sp.drop_duplicates(df)                    # 去重
a = df[df.group == "A"]["x"]
b = df[df.group == "B"]["x"]
desc = sp.describe_continuous(df, group_col="group")
res = sp.compare_two_groups(a, b)              # 自动选 Welch/Student/Mann-Whitney
```

## 示意输出（标明为示例）

```json
{
  "audit": {"n_rows": 10, "n_duplicated_rows": 0, "columns": {"x": {"dtype": "float64", "n_missing": 0}}},
  "describe": {
    "A": {"x": {"n": 5, "mean": 5.18, "std": 0.192}},
    "B": {"x": {"n": 5, "mean": 6.14, "std": 0.207}}
  },
  "comparison": {
    "method": "welch_t",
    "statistic": -7.61,
    "df": null,
    "p": 0.0003,
    "mean_diff": -0.96,
    "effect_size": {"d": -4.8, "hedges_g": -4.3},
    "ci_mean_diff": [-1.29, -0.63]
  }
}
```

## 说明

- `method` 由正态性与方差齐性自动决定（示例数据样本过小，仅为接口演示）。
- `effect_size` 与 `ci_effect_size`、`ci_mean_diff` 与检验口径配套。
- 真实分析时须先执行完整清洗、假设检验与结果解释，按 `SKILL.md` 第 2–13 节输出 `result.json`。

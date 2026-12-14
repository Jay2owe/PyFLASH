# Table And Categorical Summary Plots

## Use This When

Use these plots when the output is a compact table or categorical summary rather
than a continuous marker chart. They are useful for cohort description,
precomputed p-value audits, and checking how metadata levels are distributed
across groups.

## Main Functions

| Function | Registry name | Best for |
|---|---|---|
| [`plot_baseline_characteristics`](../functions/plot_baseline_characteristics.md) | `baseline_characteristics` | Clinical or cohort baseline table from explicit age/sex/treatment-style columns. |
| [`plot_significance_audit_table`](../functions/plot_significance_audit_table.md) | `significance_audit_table` | Generic precomputed p-value audit as a table or matrix. |
| [`plot_category_counts`](../functions/plot_category_counts.md) | `category_counts` | Grouped or stacked counts/proportions for one categorical metadata column. |

## Data Requirements

`plot_baseline_characteristics` and `plot_category_counts` read a summary table
from a `Batch`, experiment-like object, or raw `pandas.DataFrame` wrapped through
the DataFrame adapter.

`plot_significance_audit_table` is intentionally generic. It can read an
in-memory DataFrame, a CSV/Excel path, or a table-like object. Pass
`pvalue_cols` to choose exact p-value columns, or leave it unset to infer numeric
columns whose finite values look like p-values.

## Outputs

Baseline and significance-audit table outputs are saved under the standard
`Tables/` figure subfolder when `save=True`. Category counts are saved under a
categorical-counts plot subfolder. All saved SVGs use editable text through
PyFLASH's shared `save_fig` path.

`baseline_characteristics` and `category_counts` are describe-layer exempt
because they are descriptive summaries. `significance_audit_table` is
describe-layer covered because it emits structured p-value audit records when
the report collector is active.

## Examples

Baseline table:

```python
from PyFLASH.plotting import plot_baseline_characteristics

plot_baseline_characteristics(
    batch,
    columns={"age": "Age", "sex": "Sex", "sleep_treatment": "SleepTreatment"},
    factor="Diagnosis",
)
```

Generic p-value audit:

```python
from PyFLASH.plotting import plot_significance_audit_table

plot_significance_audit_table(
    audit_table=audit_df,
    row_label_col="metric",
    pvalue_cols=["p_age", "p_sex", "p_treatment"],
    aesthetic="table",
)
```

Categorical counts:

```python
from PyFLASH.plotting import plot_category_counts

plot_category_counts(
    batch,
    category="Sex",
    factor="Diagnosis",
    kind="stacked",
    normalize=True,
)
```

## Illustrated examples

Use the [practice data](../examples/README.md). For examples using `P` and `exp`, start with this Python setup.

```python
import PyFLASH.plotting as P
from example_data import build_example_data

ex = build_example_data(fig_path="figures")
exp = ex.experiment
```


### Baseline characteristics

![plot_baseline_characteristics](../gallery/images/plot_baseline_characteristics.svg)

```python
import numpy as np
from PyFLASH import from_dataframe

summary = ex.summary.copy()
summary["AgeYears"] = 70 + 3 * summary["x1"]
summary["Sex"] = np.where(np.arange(len(summary)) % 2, "Female", "Male")
summary["SleepTreatment"] = np.where(summary["Condition"].eq("C"), "Yes", "No")
baseline_exp = from_dataframe(
    summary,
    group_col="Condition",
    subject_col="AnimalName",
    fig_path=TMP,
)
P.plot_baseline_characteristics(
    baseline_exp,
    columns={
        "age": "AgeYears",
        "sex": "Sex",
        "sleep_treatment": "SleepTreatment",
    },
    factor="Condition",
    save=True,
)
```

| Parameter | Meaning |
|---|---|
| `columns` | Explicit baseline field mapping, such as age, sex, and treatment columns. |
| `factor` | Summary-table column used to split the table into groups. |
| `groups` | Optional group order/subset. |
| `filter_by` / `specificity` | Optional row filter before summarising. |

[All inputs and options for `plot_baseline_characteristics`](../functions/plot_baseline_characteristics.md)


### Category counts

![plot_category_counts](../gallery/images/plot_category_counts.svg)

```python
P.plot_category_counts(
    exp,
    category="Cohort",
    factor="Condition",
    kind="stacked",
    normalize=True,
    save=True,
)
```

| Parameter | Meaning |
|---|---|
| `category` | Categorical summary column to count. |
| `by` / `factor` | Grouping mode or factor column for the x-axis. |
| `kind` | `"grouped"` for side-by-side bars or `"stacked"` for stacked bars. |
| `normalize` | Plot proportions instead of raw counts. |

[All inputs and options for `plot_category_counts`](../functions/plot_category_counts.md)


### Significance audit table

![plot_significance_audit_table](../gallery/images/plot_significance_audit_table.svg)

```python
import pandas as pd

audit = pd.DataFrame({
    "metric": [
        "Marker1 Count",
        "Marker2 Count",
        "Marker3 Intensity",
        "Signal",
    ],
    "p_group": [0.018, 0.42, 0.073, 0.004],
    "p_cohort": [0.31, 0.026, 0.58, 0.14],
    "p_interaction": [0.049, 0.66, 0.009, 0.21],
})
P.plot_significance_audit_table(
    exp,
    audit_table=audit,
    row_label_col="metric",
    pvalue_cols=["p_group", "p_cohort", "p_interaction"],
    column_labels={
        "p_group": "Group",
        "p_cohort": "Cohort",
        "p_interaction": "Interaction",
    },
    aesthetic="table",
    title="Significance audit",
    save=True,
)
```

| Parameter | Meaning |
|---|---|
| `audit_table` | DataFrame or table-like object containing precomputed p-values. |
| `path` | CSV/Excel file path used when `audit_table` is not supplied. |
| `row_label_col` | Column to use as the row label. If omitted, PyFLASH chooses a likely text label column. |
| `pvalue_cols` | Exact p-value columns. If omitted, numeric columns in the 0-1 range are inferred. |

[All inputs and options for `plot_significance_audit_table`](../functions/plot_significance_audit_table.md)

## See Also

- [Mean bars](mean-bars.md)
- [Column selection](../parameters/column-selection.md)
- [Conditions and factors](../parameters/conditions-and-factors.md)
- [Figure folders](../outputs/figure-folders.md)

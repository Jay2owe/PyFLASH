# Model Summary Plots

## Use This When

Use these plots when you want a compact numeric-analysis summary rather than a
standard group bar chart or relationship matrix.

This family covers power curves, PCA biplots, volcano plots, timecourse growth
curves, and precomputed model-result matrices. They help summarize design
strength, multicolumn structure, group-vs-control marker changes, longitudinal
trends, or already-fitted model screens.

## Illustrated examples

Use the [practice data](../examples/README.md). For examples using `P` and `exp`, start with this Python setup.

```python
import PyFLASH.plotting as P
from example_data import build_example_data

ex = build_example_data(fig_path="figures")
exp = ex.experiment
```


### Marker pca

![plot_marker_pca](../gallery/images/plot_marker_pca.svg)

```python
P.plot_marker_pca(
    exp,
    columns=[
        "Marker1_Count",
        "Marker2_Count",
        "Marker3_Count",
        "Marker1_IntDenMean",
        "Marker2_IntDenMean",
        "Marker3_IntDenMean",
    ],
    save=True,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `batch` | `Batch`, experiment-like object, or `DataFrame` | required | Data source containing a summary table. |
| `data_cols` | list-like or `None` | `None` | Numeric feature columns for PCA. Alias: `columns`. |
| `data_col_contains`, `data_col_regex`, `data_col_exclude` | string/list filters | `None`, `None`, `None` | Discover feature columns. Aliases: `column_strings`, `regex_string`, `exclude`. |
| `hue_column` | string | `'Condition'` | Summary column used to color points. If missing, all points use one level. |

[All inputs and options for `plot_marker_pca`](../functions/plot_marker_pca.md)


### Model result matrix

![plot_model_result_matrix](../gallery/images/plot_model_result_matrix.svg)

```python
import pandas as pd

model_results = pd.DataFrame(
    [
        {"outcome": "Signal", "label": "Signal", "group": "A", "profile": "x1 + x2", "r2": 0.82, "p": 0.001, "q": 0.006},
        {"outcome": "Signal", "label": "Signal", "group": "B", "profile": "x1 + x2", "r2": 0.61, "p": 0.012, "q": 0.036},
        {"outcome": "Signal", "label": "Signal", "group": "C", "profile": "x1 + x2", "r2": 0.44, "p": 0.080, "q": 0.160},
        {"outcome": "Marker1_Count", "label": "Marker1 Count", "group": "A", "profile": "x1 + x2", "r2": 0.18, "p": 0.330, "q": 0.500},
        {"outcome": "Marker1_Count", "label": "Marker1 Count", "group": "B", "profile": "x1 + x2", "r2": 0.24, "p": 0.220, "q": 0.410},
        {"outcome": "Marker1_Count", "label": "Marker1 Count", "group": "C", "profile": "x1 + x2", "r2": 0.39, "p": 0.041, "q": 0.090},
    ]
)
P.plot_model_result_matrix(
    exp,
    model_table=model_results,
    row_label_col="label",
    group_col="group",
    profile_col="profile",
    value_col="r2",
    title="Model result matrix",
    palette="Greens",
    save=True,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `path` | path-like or `None` | `None` | CSV file containing model-result rows. |
| `table_attr` | string or `None` | `None` | Attribute/table name to read from a PyFLASH object. |
| `row_col` | string | `'outcome'` | Column containing the outcome or metric key. |
| `row_label_col` | string or `None` | inferred | Display label for each row. |

[All inputs and options for `plot_model_result_matrix`](../functions/plot_model_result_matrix.md)


### Power curve

![plot_power_curve](../gallery/images/plot_power_curve.svg)

```python
P.plot_power_curve(effect_sizes=(0.2, 0.5, 0.8), n_range=(2, 20), save=False)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `batch` | object or `None` | `None` | Optional object used for save-path resolution. |
| `effect_sizes` | sequence of floats | `(0.2, 0.5, 0.8)` | Standardized effects to plot. |
| `n_range` | `(int, int)` | `(2, 30)` | Inclusive per-group sample-size range. |
| `alpha` | float | `0.05` | Significance threshold used in power calculations. |

[All inputs and options for `plot_power_curve`](../functions/plot_power_curve.md)


### Timecourse

![plot_timecourse](../gallery/images/plot_timecourse.svg)

```python
P.plot_timecourse(
    ex.timecourse,
    column="Response",
    time_col="Timepoint",
    group_col="Condition",
    time_map={"T1": 1, "T2": 2, "T3": 4, "T4": 8},
    save=False,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `batch` | `Batch`, experiment-like object, or `DataFrame` | required | Data source containing a summary table. |
| `column` | string | required | Numeric response column to fit and plot. |
| `time_col` | string | `'Time'` | Column containing time labels or values. |
| `group_col` | string | `'Genotype'` | Column whose levels get separate curves. |

[All inputs and options for `plot_timecourse`](../functions/plot_timecourse.md)


### Volcano

![plot_volcano](../gallery/images/plot_volcano.svg)

```python
P.plot_volcano(
    exp,
    filtered_columns=[
        "Marker1_Count",
        "Marker2_Count",
        "Marker3_Count",
        "Marker1_IntDenMean",
        "Marker2_IntDenMean",
        "Marker3_IntDenMean",
    ],
    control="A",
    save=True,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `data_cols` | list-like or `None` | `None` | Numeric columns to screen. Alias: `filtered_columns`. |
| `data_col_contains`, `data_col_regex`, `data_col_exclude` | string/list filters | `None`, `None`, `None` | Discover screened columns. Aliases: `column_strings`, `regex_string`, `exclude`. |
| `split_by` | string | `'conditions'` | Group by conditions or by a factor-style column. Alias: `by`. |
| `factor` | string or `None` | `None` | Explicit factor column for group-vs-control panels. |

[All inputs and options for `plot_volcano`](../functions/plot_volcano.md)

## Input Data

`plot_volcano`, `plot_marker_pca`, and `plot_timecourse` read a subject-level
summary table from a `Batch` or experiment-like object. They also accept raw
`pandas.DataFrame` input through the DataFrame adapter when grouping and subject
columns are provided.

`plot_model_result_matrix` reads a long-form precomputed result table from a
`Batch`, `Experiment`, `MiniExperiment`, `DataFrameExperiment`, raw
`pandas.DataFrame`, table-like object, or CSV path. PyFLASH objects can provide
the table through `.summary`, a named `.summaries` entry, `.data`, or a named
attribute.

`plot_power_curve` does not need a data table. Its optional `batch` argument is
used only to resolve a default save folder.

## Main Functions

| Function | Registry name | Use |
|---|---|---|
| [`plot_volcano`](../functions/plot_volcano.md) | `volcano` | Group-vs-control effect and p-value screen across many columns. |
| [`plot_marker_pca`](../functions/plot_marker_pca.md) | `marker_pca` | PCA biplot of subject-level marker profiles. |
| [`plot_timecourse`](../functions/plot_timecourse.md) | `timecourse` | Growth-curve fit by group across an ordered time variable. |
| [`plot_model_result_matrix`](../functions/plot_model_result_matrix.md) | `model_result_matrix` | Heatmap of precomputed model values across outcomes, groups, and profiles. |
| [`plot_power_curve`](../functions/plot_power_curve.md) | `power_curve` | Statistical power as sample size changes. |

## Common Options

Use [`data_cols`](../parameters/column-selection.md) or discovery filters for
volcano and PCA feature selection. Use [`filter_by`](../parameters/specificity.md)
to focus on one region, timepoint, sex, or diagnosis. `plot_volcano` supports
filter queues; `plot_marker_pca` and `plot_timecourse` apply one filter context
per call.

For volcano plots, `control` chooses the reference group, `p_threshold` controls
the horizontal significance line, and `label_points` controls which marker names
are drawn.

For PCA, `hue_column` chooses point colors and `standardize=True` prevents
large-magnitude measurements from dominating the components.

For timecourse plots, `time_map` maps labels such as `"WeekEight"` to numeric
times, and `model` is `"auto"`, `"linear"`, `"exponential"`, or `"logistic"`.

For model-result matrices, map the long-form table columns with `row_col`,
`group_col`, `profile_col`, and `value_col`. Optional `p_col` and `q_col` add
raw/FDR significance markers to the editable in-cell text. R2-like values use a
green sequential palette by default and scale from `0` to the observed maximum
rounded up to the nearest `0.1`; override colours with `cmap` or `palette`.

## Outputs

Volcano returns a plotting-run result and saves one SVG per non-control group
when `save=True`.

PCA, timecourse, and power plots return Matplotlib figures by default. With
`return_data=True`, they also return reusable numeric data: PCA scores/loadings,
timecourse fit dictionaries, or a power table. `plot_model_result_matrix`
returns the filtered source table, value matrix, p/q matrices, cell annotations,
and one structured record per cell.

`plot_model_result_matrix` is describe-layer `covered`. `power_curve` is
describe-layer `exempt`. `volcano`, `marker_pca`, and `timecourse` are currently
describe-layer `unreviewed`: use their returned objects or saved figures until
structured report records are added.

## Examples

Volcano screen:

```python
from PyFLASH.plotting import plot_volcano

plot_volcano(
    batch,
    data_col_contains=["_Count", "_Volume"],
    control="Control",
    p_threshold=0.05,
)
```

PCA with reusable data:

```python
from PyFLASH.plotting import plot_marker_pca

fig, pca = plot_marker_pca(
    batch,
    data_cols=["GFAP_Count", "Iba1_Count", "NeuN_Count"],
    hue_column="Diagnosis",
    return_data=True,
)
```

Power curve:

```python
from PyFLASH.plotting import plot_power_curve

fig, power = plot_power_curve(
    effect_sizes=(0.5, 0.8),
    n_range=(4, 20),
    observed=0.6,
    observed_n=8,
    return_data=True,
)
```

Precomputed model-result matrix:

```python
from PyFLASH.plotting import plot_model_result_matrix

out = plot_model_result_matrix(
    path="model_results.csv",
    row_label_col="label",
    group_col="Diagnosis",
    profile_col="predictor",
    value_col="r2",
    palette="Greens",
)
```

## Interpretation

Volcano plots are screening plots. They show percent change and unadjusted
p-values for each selected column; do not treat them as a full multiple-testing
pipeline.

PCA shows the dominant axes of variation in the selected numeric columns.
Loadings indicate which columns align with each component; point separation is
descriptive unless followed by a formal model.

Power curves use assumed standardized effects. They help judge design
sensitivity but do not prove that a study is adequately powered for every
marker or model.

Timecourse fits depend on the chosen numeric time mapping and available points.
Check returned fit dictionaries before quoting model parameters.

Model-result matrices are renderers, not model fitters. Check the upstream
pipeline or CSV provenance before interpreting the displayed values.

## See Also

- [Statistics options](../parameters/statistics-options.md)
- [Column selection](../parameters/column-selection.md)
- [Power statistics](../statistics/power.md)
- [Multiple testing](../statistics/multiple-testing.md)
- [Linear models](../statistics/linear-models.md)
- [Structured results](../statistics/structured-results.md)

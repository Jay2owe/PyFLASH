# Regression Plots

## Use This When

Use regression plots when you need to inspect a fitted relationship between
variables, or when you want to summarize many joint regression models in a
single heatmap.

Use [`plot_regressions`](../functions/plot_regressions.md) for visible pairwise
fits and [`plot_multivariable_regression_matrix`](../functions/plot_multivariable_regression_matrix.md)
when each cell should be fit from subject-level rows, such as
`outcome ~ predictor_1 + predictor_2`. Use
[`plot_model_result_matrix`](../functions/plot_model_result_matrix.md) when the
model fitting has already happened and you have a long-form result table. Use
[`plot_correlation_contrast`](../functions/plot_correlation_contrast.md) when the
question is how a correlation itself *differs between groups* — e.g. a coupling
that is present in one group and lost in others. Use
[`plot_coefficient_contrast`](../functions/plot_coefficient_contrast.md) for the
same shape of question asked about *slopes* rather than correlations — e.g. a
decline that is steeper in one group than another. The two can disagree when
groups differ in spread, so pick the one matching the claim you are making.

Use [`plot_association_coefficients`](../functions/plot_association_coefficients.md)
to show several association slopes with confidence intervals across the same
groups, with association-specific covariates and an overall joint bootstrap
test. Its fixed statistics panel distinguishes group estimates, selected
reference comparisons and the overall result without resizing the image.

## Illustrated examples

Use the [practice data](../examples/README.md). For examples using `P` and `exp`, start with this Python setup.

```python
import PyFLASH.plotting as P
from example_data import build_example_data

ex = build_example_data(fig_path="figures")
exp = ex.experiment
```


### Association coefficients

![plot_association_coefficients](../gallery/images/plot_association_coefficients.svg)

```python
from pathlib import Path
import PyFLASH.plotting as P
from example_data import build_example_data

folder = Path("model_examples").resolve()
folder.mkdir(exist_ok=True)
exp = build_example_data(fig_path=str(folder)).experiment
associations = {"Intensity": {"x": "x1", "y": "Signal"},
                "Count": {"x": "x1", "y": "Marker1_Count"}}
fig = P.plot_association_coefficients(
    exp, associations=associations, factor="Condition", reference="A",
    bootstrap_resamples=100, random_state=17, save=False)
```

[All inputs and options for `plot_association_coefficients`](../functions/plot_association_coefficients.md)


### Coefficient contrast

![plot_coefficient_contrast](../gallery/images/plot_coefficient_contrast.svg)

```python
from pathlib import Path
import PyFLASH.plotting as P
from example_data import build_example_data

folder = Path("model_examples").resolve()
folder.mkdir(exist_ok=True)
exp = build_example_data(fig_path=str(folder)).experiment
fig = P.plot_coefficient_contrast(
    exp, x="x1", y=["Signal", "Marker1_Count"], factor="Condition",
    reference="A", save=False)
```

[All inputs and options for `plot_coefficient_contrast`](../functions/plot_coefficient_contrast.md)


### Correlation contrast

![plot_correlation_contrast](../gallery/images/plot_correlation_contrast.svg)

```python
P.plot_correlation_contrast(
    exp,
    x="x1",
    y=["Signal", "Marker1_Count", "Marker2_Count"],
    factor="Condition",
    reference="A",
    significance="omnibus",
    save=True,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `x` | `str` | required | Anchor column correlated against every measure (one column). |
| `y` | `str`, list-like, or `None` | `None` | Measure column(s). If `None`, measures are discovered from `filtered_columns` / `column_strings` / `regex_string`. |
| `factor` | `str` or `None` | `None` | Grouping factor whose ordered levels form the x-axis (e.g. `"Diagnosis"`). Without it, conditions are used. Alias: `split_by`. |
| `reference` | `str` or `None` | `None` | Baseline group every other group is contrasted against. Defaults to the first group. Alias: `control`. |

[All inputs and options for `plot_correlation_contrast`](../functions/plot_correlation_contrast.md)


### Multivariable regression matrix

![plot_multivariable_regression_matrix](../gallery/images/plot_multivariable_regression_matrix.svg)

```python
P.plot_multivariable_regression_matrix(
    exp,
    filtered_columns=["Signal"],
    predictors={"Predictors": ["x1", "x2"]},
    by="all",
    save=True,
)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `data_cols` | list-like or `None` | `None` | Outcome columns. If discovered broadly, predictor columns are removed from the outcome list. Alias: `filtered_columns`. |
| `predictors` | mapping or iterable | required | Predictor-set definitions, usually `{"label": ["col1", "col2"]}`. |
| `split_by` | string | `'conditions'` | Panel by conditions, by `"all"`, or by a factor. Alias: `by`. |
| `factor` | string or `None` | `None` | Explicit factor column for panels. |

[All inputs and options for `plot_multivariable_regression_matrix`](../functions/plot_multivariable_regression_matrix.md)


### Regressions

![plot_regressions](../gallery/images/plot_regressions.svg)

```python
P.plot_regressions(exp, x="x1", y="Signal", combine=True, save=True)
```

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `x`, `y` | string or sequence | required | Columns to plot. If either is a list, PyFLASH runs all requested combinations. |
| `split_by` | string | `'conditions'` | Plot by conditions, by `"all"`, or by a factor mode. Alias: `by`. |
| `factor` | string or `None` | `None` | Explicit factor column for grouping. |
| `test` | string | `'pearsonr'` | Correlation annotation method: Pearson, Spearman, Kendall, or aliases `p`, `s`, `k`. |

[All inputs and options for `plot_regressions`](../functions/plot_regressions.md)

## Input Data

Regression plots read subject-level numeric columns from `.summary`. They accept
`Batch`, `Experiment`, and other experiment-like objects. They also accept raw
`pandas.DataFrame` input when you supply grouping metadata such as `group_col`
and `subject_col`.

Both functions support row filtering through `filter_by`/`specificity` and ROI
selection through `roi` when ROI-specific summaries exist.

`plot_model_result_matrix` also accepts PyFLASH objects, raw `pandas.DataFrame`
tables, CSV paths, and table-like objects. For PyFLASH objects, it can read the
result table from `.summary`, `.summaries`, `.data`, or a named attribute.

## Main Functions

| Function | Registry name | Use |
|---|---|---|
| [`plot_regressions`](../functions/plot_regressions.md) | `regressions` | Scatter plots with fitted lines, one per group or one combined overlay. |
| [`plot_association_coefficients`](../functions/plot_association_coefficients.md) | `association_coefficients` | Several adjusted group slopes and intervals, selected reference comparisons, and a joint bootstrap test. |
| [`plot_multivariable_regression_matrix`](../functions/plot_multivariable_regression_matrix.md) | `multivariable_regression_matrix` | Heatmap of model metrics across outcomes and predictor sets. |
| [`plot_model_result_matrix`](../functions/plot_model_result_matrix.md) | `model_result_matrix` | Heatmap renderer for precomputed model-result tables. |
| [`plot_correlation_contrast`](../functions/plot_correlation_contrast.md) | `correlation_contrast` | Slopegraph of an `x`-vs-measures correlation across an ordered group factor, with Fisher r-to-z / ACAT omnibus significance vs a reference. |
| [`plot_coefficient_contrast`](../functions/plot_coefficient_contrast.md) | `coefficient_contrast` | Same slopegraph for regression *coefficients* (standardized beta or raw slope), with OLS `x * group` interaction significance vs a reference. |

## Common Options

For `plot_association_coefficients`, `comparison_test="bootstrap_wald"` keeps
the default pooled-model two-sided bootstrap-SE Wald comparisons. Choose
`comparison_test="ols_t"` for separate two-group ordinary least-squares t-tests;
`comparison_tail="two"`, `"less"` or `"greater"` states the alternative.
These choices do not change the plotted slopes, intervals or joint test.
`show_stats_summary=False` hides its panel while preserving the canvas and
plotting-area dimensions. See the function page for scaling and cohort details.

For the two contrast slopegraphs, `x_axis_width_scale` changes only the plotted
x-axis/data-region width relative to the figure canvas. Lower values pull the
group ticks closer together without changing the total figure size. `node_size`
sets the group-node marker diameter in points. `show_ci=True` draws per-node
confidence intervals by default with short horizontal caps; set `show_ci=False`
to hide them.

`plot_regressions` uses `x` and `y` columns. Either can be a list; list inputs
run a queue of plots. `normalize_x` and `normalize_y` can be `True`, `False`, a
target `(min, max)` range, or `"Z-score"`.

`test` selects the correlation method used for the fitted-pair annotation:
Pearson, Spearman, or Kendall with the same aliases as the matrix functions.
`combine=True` overlays all groups in one axes; otherwise each group is saved as
a separate figure.

`plot_multivariable_regression_matrix` uses `data_cols` for outcomes and
`predictors` for model predictor sets. `predictors` must be a mapping such as
`{"Age terms": ["age", "age_squared"]}`. `value` chooses the heatmap value:
`"r2"`, `"adj_r2"`, `"p"`, or `"q"`.

For R2-like matrix values, the colorbar defaults to `0` through the observed
maximum rounded up to the nearest `0.1`, rather than always `0` to `1`. Use
`palette="Greens"` or another seaborn palette name for sequential model-fit
heatmaps.

`plot_model_result_matrix` uses `row_col`, `group_col`, `profile_col`, and
`value_col` to map a long-form results table into a matrix. `p_col` and `q_col`
add raw/FDR markers to the editable in-cell text. When `group_col` is supplied,
group labels span their profile columns and individual profile labels are shown
below them.

## Outputs

`plot_regressions` returns the plotting-run result dictionary. Each leaf result
contains the group name, correlation coefficient, p-value, and Matplotlib
regression artist. With `save=True`, figures are written under `Regressions/`.

`plot_multivariable_regression_matrix` returns one dictionary entry per panel.
Each panel includes `models`, `values`, `p_values`, `q_values`, and dropped-axis
lists. With `save=True`, it writes one combined SVG under
`Multivariable Regression/Matrices/`.

`plot_model_result_matrix` returns the filtered source table, value matrix,
p/q matrices, annotations, and one record per matrix cell. With `save=True`, it
writes one SVG under `Model Results/`.

All three registry entries are describe-layer `covered`: when the PyFLASH
report collector is active, they emit structured correlation, multivariable
regression, or precomputed model-result records.

## Examples

Pairwise fit per condition:

```python
from PyFLASH.plotting import plot_regressions

fits = plot_regressions(
    batch,
    x="Age",
    y="GFAP_Count",
    normalize_x=False,
    normalize_y=False,
    save=False,
)
```

Multivariable model heatmap:

```python
from PyFLASH.plotting import plot_multivariable_regression_matrix

matrix = plot_multivariable_regression_matrix(
    batch,
    data_cols=["GFAP_Count", "Iba1_Count"],
    predictors={"Age model": ["Age", "AgeSquared"], "Sex": ["SexCode"]},
    split_by="all",
    value="q",
    save=False,
)
```

Precomputed model-result heatmap:

```python
from PyFLASH.plotting import plot_model_result_matrix

matrix = plot_model_result_matrix(
    batch,
    model_table="model_results",
    row_label_col="label",
    group_col="Diagnosis",
    profile_col="predictor",
    value_col="r2",
    palette="Greens",
)
```

## Interpretation

A regression plot is a visual check of the relationship in the selected rows.
Look at the point cloud, group sizes, and axis scaling before interpreting the
p-value annotation.

The multivariable matrix summarizes model fit, not coefficient direction. Use
the returned `models` dictionary when you need `coefficients`, `n`, `df_model`,
`df_resid`, or rank-deficiency details.

The model-result matrix does not fit models; it visualizes the values in the
provided table. Audit the upstream model output before quoting the heatmap.

For pipeline-scale correlation discovery, prefer [`correlation`](../functions/correlation.md)
or [`adjusted_correlation`](../functions/adjusted_correlation.md); those
functions combine matrix screening with selected regression plots and saved
manifests.

## See Also

- [Matrix Plots](matrix-plots.md)
- [Column selection](../parameters/column-selection.md)
- [Groups and factors](../parameters/conditions-and-factors.md)
- [Correlation statistics](../statistics/correlation.md)
- [Linear models](../statistics/linear-models.md)
- [Structured results](../statistics/structured-results.md)

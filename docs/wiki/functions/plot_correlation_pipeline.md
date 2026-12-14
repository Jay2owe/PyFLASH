# plot_correlation_pipeline


<a id="summary"></a>

## Overview

`plot_correlation_pipeline` is the plotting-module compatibility wrapper for
the full [`correlation`](correlation.md) pipeline. Registry name:
`correlation_pipeline`.

The wrapper keeps every public `plot_*` function reachable through
`PyFLASH.spec.PLOT_REGISTRY` while still forwarding directly to
`PyFLASH.pipeline.correlation`.

## Quick example

Use a loaded [batch](../object-types/batch.md) for this example.

```python
from PyFLASH import correlation

correlation(
    batch,
    data_cols=["Marker1_Count", "Marker2_Count"],
    gate="p",
)
```

<a id="signature"></a>

## Syntax

```text
plot_correlation_pipeline(
    experiment,
    filtered_columns=None,
    data_cols=None,
    against_columns=None,
    against_data_cols=None,
    by="all",
    factor=None,
    specificity=None,
    split_by=None,
    filter_by=None,
    roi=None,
    save=True,
    column_strings=None,
    regex_string=None,
    exclude="",
    data_col_contains=None,
    data_col_regex=None,
    data_col_exclude=None,
    against_column_strings=None,
    against_regex_string=None,
    against_exclude="",
    against_data_col_contains=None,
    against_data_col_regex=None,
    against_data_col_exclude=None,
    tests=("pearsonr", "spearmanr", "kendalltau"),
    require="and",
    gate="p",
    alpha=0.05,
    min_n=3,
    max_regressions=12,
    regression_factor=None,
    regression_test="pearsonr",
    regression_combine=True,
    normalize_x=False,
    normalize_y=False,
    tick_label_size=20,
    value_matrices="p",
    plot_pvalue_matrices=None,
    plot_qvalue_matrices=None,
    plot_difference_matrices=False,
    difference_comparisons=None,
    difference_gate=None,
    difference_alpha=None,
    difference_test="fisher_z",
    plot_difference_signed=True,
    plot_difference_absolute=True,
    plot_difference_pvalue_matrices=True,
    plot_difference_qvalue_matrices=False,
    plot_difference_gate_matrix=True,
    run_label=None,
    if_exists="overwrite",
    write_manifest=True,
    montage=True,
    conditions=None,
    condition_col="Condition",
    factor_cols=None,
    animal_col="AnimalName",
    group_list=None,
    groups=None,
    group_col=None,
    group_cols=None,
    subject_col=None,
    dataframe_kwargs=None,
)
```

## Parameters

See the [correlation parameters](correlation.md#parameters) for accepted columns, comparisons and correction settings.

## Returns

A dictionary with the same [tables and file locations as correlation](correlation.md#returns).

## Accessing results

Assign the default single-call return value to `result` before running this block.

```python
print(list(result))
for key, value in result.items():
    print(key, type(value).__name__)
```

<a id="examples"></a>

## Worked examples

Prefer the registry short-name or the top-level pipeline function:

```python
from PyFLASH import correlation

correlation(
    batch,
    data_cols=["Marker1_Count", "Marker2_Count"],
    gate="p",
)
```

The equivalent plotting-wrapper call is:

```python
from PyFLASH.plotting import plot_correlation_pipeline

plot_correlation_pipeline(
    batch,
    data_cols=["Marker1_Count", "Marker2_Count"],
    gate="p",
)
```

<a id="example-figure"></a>

## Visualisation

![The Pearson matrix is one output of the pipeline](../gallery/images/plot_correlation_pipeline.svg)

The Pearson matrix is one output of the pipeline. Change data_cols to choose the measurements. The colour encodes correlation, not significance.

Start in the [practice examples folder](../examples/README.md).

```python
from pathlib import Path
import PyFLASH.plotting as P
from example_data import build_example_data

folder = Path("model_examples").resolve()
folder.mkdir(exist_ok=True)
exp = build_example_data(fig_path=str(folder)).experiment
P.plot_correlation_pipeline(
    exp, data_cols=["x1", "Signal", "Marker1_Count"],
    gate="p", max_regressions=1, save=True)
```

<a id="see-also"></a>

## Related functions

- [`correlation`](correlation.md)
- [Matrix plots](../plot-types/matrix-plots.md)
- [Correlation statistics](../statistics/correlation.md)

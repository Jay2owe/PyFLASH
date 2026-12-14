# plot_ecdf


<a id="summary"></a>

## Overview

`plot_ecdf` draws empirical cumulative distribution curves for marker-level
values. It is registered as `ecdf` in `PyFLASH.spec.PLOT_REGISTRY`.

Use it when you want to compare distributions without choosing histogram bins.

## Quick example

Use a loaded [batch](../object-types/batch.md) for this example.

```python
from PyFLASH.plotting import plot_ecdf

result = plot_ecdf(
    batch,
    marker="GFAP",
    x_attr="Volume",
    save=False,
)

print(result.get("group"))
```

<a id="signature"></a>

## Syntax

```text
plot_ecdf(
    experiment,
    marker,
    x_attr,
    by="conditions",
    factor=None,
    line_width=2.0,
    alpha=1.0,
    stat="proportion",
    complementary=False,
    save=True,
    specificity=None,
    filter_by=None,
    roi=None,
    bottom_ticks=True,
    bottom_tick_labels=True,
    x_range=None,
    xmin=None,
    xmax=None,
    share_axes=True,
)
```

## Parameters

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `experiment` | `Batch` or `Experiment` | required | Data source containing marker tables. |
| `marker` | `str` or list-like | required | Marker table key. List-like values queue plots. |
| `x_attr` | `str` or list-like | required | Attribute to plot. May be a full marker-table column or marker suffix. List-like values queue plots. |
| `by` | `str` | `"conditions"` | Iteration level. |
| `factor` | `str` or `None` | `None` | Group by factor values instead of conditions. |
| `line_width` | number | `2.0` | Width of each ECDF line. |
| `alpha` | number | `1.0` | Line transparency, clamped between `0` and `1`. |
| `stat` | `str` | `"proportion"` | Y-axis scale. |
| `complementary` | `bool` | `False` | Plot the complementary ECDF, useful for upper-tail comparisons. |
| `save` | `bool` | `True` | Save SVG figures under the input object's figure folder. |
| `filter_by` | dict, tuple, queue, or `None` | `None` | Row filter applied before plotting. A queue returns a dictionary keyed by filter. Alias: `specificity`. |
| `roi` | `str`, list-like, or `None` | `None` | ROI-base selector. Multiple ROI bases run queue mode. |
| `bottom_ticks` | `bool` | `True` | Show bottom-axis tick marks. |
| `bottom_tick_labels` | `bool` | `True` | Show bottom-axis tick labels. |
| `x_range` | `(min, max)` or `None` | `None` | Explicit x-axis range. |
| `xmin`, `xmax` | number or `None` | `None` | Convenience aliases for lower/upper values in `x_range`. |
| `share_axes` | `bool` | `True` | Use registered axis limits when available and no explicit range is supplied. |

| Object type | Accepted? | Notes |
|---|---:|---|
| `Batch` | Yes | Main supported input when marker tables were imported. |
| `Experiment` | Yes | Must expose `data[marker].df`, `condition_list`, `summary`, and `fig_path`. |
| `MiniExperiment` | Only if marker tables exist | A summary-only mini experiment is not enough. |
| `pandas.DataFrame` | No direct raw table mode | Wrap raw tables with `from_dataframe(..., data=...)` first so the marker table exists. |

<a id="parameter-options"></a>

## Methods and presets

### `by` options

| Option | Behavior |
|---|---|
| `"conditions"` (default) | Iterate over resolved conditions/groups. |

### `stat` options

| Option | Behavior |
|---|---|
| `"proportion"` (default) | Plot cumulative proportions. |
| `"count"` | Plot cumulative counts. |

## Returns

| Return value | Type | Meaning |
|---|---|---|
| result | `dict` | Shared runner output. Keys commonly include `group` and `n` lists. |
| queued result | `dict` | When `marker`, `x_attr`, `filter_by`, or `roi` is queued, returns nested dictionaries keyed by the queued values. |

The return value records processed groups and row counts. It is not a persistent
figure handle.

## Accessing results

Assign the default single-call return value to `result` before running this block.

```python
print(list(result))
for key, value in result.items():
    print(key, type(value).__name__)
```

<a id="examples"></a>

## Worked examples

### Plot counts instead of proportions

```python
plot_ecdf(
    batch,
    marker="GFAP",
    x_attr="Volume",
    stat="count",
)
```

### Plot upper-tail behaviour

```python
plot_ecdf(
    batch,
    marker="GFAP",
    x_attr="Volume",
    complementary=True,
    x_range=(0, 500),
)
```

### Queue markers

```python
queued = plot_ecdf(
    batch,
    marker=["GFAP", "Iba1"],
    x_attr="Volume",
    save=False,
)

for key, value in queued.items():
    print(key, value.get("n"))
```

<a id="example-figure"></a>

## Visualisation

<!-- gallery-example-code:start -->
Gallery render call (after `ex = build_example_data(fig_path=TMP)`, `exp = ex.experiment`, and `P = PyFLASH.plotting`):

```python
P.plot_ecdf(exp, marker="Marker1", x_attr="Volume", save=True)
```
<!-- gallery-example-code:end -->

![plot_ecdf example figure](../gallery/images/plot_ecdf.svg)

*`Marker1` volume empirical CDF (group A). Rendered from the [synthetic example dataset](../examples/README.md).*

<a id="saved-outputs"></a>

## Exporting results

When `save=True`, figures are written below `experiment.fig_path` under
`<marker>/ECDFs/`, for example `GFAP/ECDFs`. Factor and row-filter contexts are
encoded into filename suffixes. When several ROI bases are queued, the ROI base
is prepended as a top-level folder.

Common filename:

```text
<x column> ECDF <group>.svg
```

<a id="notes"></a>

## Interpretation

- `stat` is validated and must be `"proportion"` or `"count"`.
- Empty groups draw a "No data available" placeholder for that group.
- `ecdf` is describe-layer exempt: it is a descriptive distribution plot and
  does not emit structured inferential report records.

<a id="see-also"></a>

## Related functions

- [Distribution plots](../plot-types/distribution-plots.md)
- [`plot_histograms`](plot_histograms.md)
- [`plot_ridgeline`](plot_ridgeline.md)
- [Filter By and row filters](../parameters/specificity.md)
- [Saving](../parameters/saving.md)

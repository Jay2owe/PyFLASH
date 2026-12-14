# plot_pie_charts


<a id="summary"></a>

## Overview

`plot_pie_charts` counts a marker-level attribute and displays the distribution
as pies or a combined stacked bar chart. It is useful for categorical marker
fields such as region, class, or manually binned numeric values.

Registry name: `pie_charts`.

## Quick example

Use a loaded [batch](../object-types/batch.md) for this example.

```python
from PyFLASH.plotting import plot_pie_charts

result = plot_pie_charts(
    batch,
    marker="GFAP",
    x_attr="Region",
    save=False,
)

print(result["pie_labels"])
print(result["pie_counts"])
```

<a id="signature"></a>

## Syntax

```text
plot_pie_charts(
    experiment,
    marker,
    x_attr,
    by="conditions",
    factor=None,
    threshold=None,
    start_angle=90,
    line_width=1.0,
    save=True,
    specificity=None,
    filter_by=None,
    roi=None,
    plot_format="pie",
    show_counts=None,
    show_pct=None,
    labels=None,
    order=None,
    include_N=False,
    as_counts=None,
    include_n=None,
    bottom_ticks=False,
    bottom_tick_labels=False,
    auto_style=None,
    style_cycle=None,
)
```

## Parameters

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `experiment` | PyFLASH-like object | required | Source object with marker data and figure paths. |
| `marker` | `str` or list-like | required | Marker table to count. List-like values queue all markers. |
| `x_attr` | `str` or list-like | required | Attribute suffix or column resolved in the marker table. List-like values queue all attributes. |
| `by` | `str` | `"conditions"` | Grouping mode when `factor` is not set. |
| `factor` | `str` or `None` | `None` | Factor column to group by instead of full condition. |
| `threshold` | number, list-like, or `None` | `None` | Bin numeric values into `<=t`, `(t1,t2]`, and `>t` categories. |
| `start_angle` | number | `90` | Pie starting angle. The first ordered category starts at the top and proceeds clockwise. |
| `line_width` | number | `1.0` | Wedge or stacked-bar edge width. Must be non-negative. |
| `save` | `bool` | `True` | Save figures under `experiment.fig_path`. |
| `filter_by` | dict, tuple, list, or `None` | `None` | Row filter. Lists run queue mode. Alias: `specificity`. |
| `roi` | `str`, list-like, or `None` | `None` | ROI-base selector. Multiple ROI bases run queue mode. |
| `plot_format` | `str` | `"pie"` | Plot layout. |
| `show_counts` | `bool` or `None` | `None` | Show raw counts in labels. Alias: `as_counts`. |
| `show_pct` | `bool` or `None` | `None` | Show percentages in labels. |
| `labels` | `dict` or `None` | `None` | Map raw category labels to display labels. |
| `order` | list-like or `None` | `None` | Category order for slices or stacks. |
| `include_N` | `bool` | `False` | Add unique `AnimalName` count to labels. Alias: `include_n`. |
| `bottom_ticks`, `bottom_tick_labels` | `bool` | `False` | Tick visibility in stacked-bar mode. |
| `auto_style`, `style_cycle` | style controls | `None`, `None` | Apply hatch/fill styles for groups sharing colours. `None` uses the active style default. |

| Object type | Accepted? | Notes |
|---|---:|---|
| `Batch` | Yes | Main supported input. Reads `experiment.data[marker].df`. |
| `Experiment` | Yes | Works when marker tables and conditions are present. |
| `MiniExperiment` | Sometimes | Works only if the processed object exposes a marker table under `data[marker]`. |
| `pandas.DataFrame` | No | This wrapper does not accept raw tables directly. |

<a id="parameter-options"></a>

## Methods and presets

### `plot_format` options

| Option | Behavior |
|---|---|
| `"pie"` (default) | Draw one pie chart per group. |
| `"bar"` | Draw one combined stacked bar chart across groups. |

## Returns

| Return value | Type | Meaning |
|---|---|---|
| `result` | `dict` | Standard PyFLASH iterator result. Includes `pie_labels`, `pie_raw_labels`, `pie_counts`, `pie_percentages`, `group`, and `n_animals`. |
| `result` | `dict` | Queue mode returns dictionaries keyed by ROI, row filter, or `(marker, x_attr)` tuple. |

## Accessing results

Assign the default single-call return value to `result` before running this block.

```python
print(list(result))
for key, value in result.items():
    print(key, type(value).__name__)
```

<a id="examples"></a>

## Worked examples

### Use stacked bars and show counts

```python
plot_pie_charts(
    batch,
    marker="GFAP",
    x_attr="Region",
    plot_format="bar",
    show_counts=True,
    include_N=True,
    save=True,
)
```

### Bin a numeric attribute

```python
plot_pie_charts(
    batch,
    marker="GFAP",
    x_attr="GFAP_IntDen",
    threshold=[1000, 5000],
    labels={"<= 1000": "Low", "> 5000": "High"},
    save=False,
)
```

<a id="example-figure"></a>

## Visualisation

<!-- gallery-example-code:start -->
Gallery render call (after `ex = build_example_data(fig_path=TMP)`, `exp = ex.experiment`, and `P = PyFLASH.plotting`):

```python
P.plot_pie_charts(
    exp,
    marker="Marker1",
    x_attr="Volume",
    threshold=12.0,
    save=True,
)
```
<!-- gallery-example-code:end -->

![plot_pie_charts example figure](../gallery/images/plot_pie_charts.svg)

*`Marker1` volume split at a threshold of 12 (group B). Rendered from the [synthetic example dataset](../examples/README.md).*

<a id="saved-outputs"></a>

## Exporting results

With `save=True`, pie figures are saved under a `PieCharts` plot folder using
names like:

```text
<resolved_column> Pie <group> <unit_tag>
```

Bar mode saves one combined stacked-bar figure:

```text
<resolved_column> Bar (Combined) <unit_tag>
```

The suffix includes row-filter and ROI context when relevant.

<a id="notes"></a>

## Interpretation

- The function resolves `x_attr` against the selected marker table. If the
  resolved column is missing, it raises `ValueError`.
- In pie mode, zero-count categories are dropped. In bar mode, zero categories
  are kept so the shared category order remains stable.
- `show_counts` alone makes stacked bars use raw counts. Otherwise bar mode uses
  percentages.
- The count of contributing subjects is based on unique `AnimalName` values in
  rows with valid plotted categories.
- The plot is describe-layer exempt because it reports descriptive
  proportions, not an inferential test.

<a id="see-also"></a>

## Related functions

- [Colocalisation and composition plots](../plot-types/colocalisation-plots.md)
- [Marker tables](../data-structures/marker-tables.md)
- [plot_combo_pies](plot_combo_pies.md)
- [plot_coloc_upset](plot_coloc_upset.md)

# plot_coloc_upset


<a id="summary"></a>

## Overview

`plot_coloc_upset` detects binary colocalisation indicator columns for a marker
and plots their intersections as an UpSet plot. Use it when several
colocalisation flags can overlap and a pie chart would hide the intersection
structure.

Registry name: `coloc_upset`.

## Quick example

Use a loaded [batch](../object-types/batch.md) for this example.

```python
from PyFLASH.plotting import plot_coloc_upset

fig = plot_coloc_upset(
    batch,
    marker="GFAP",
    include_neither=False,
    save=False,
)
```

<a id="signature"></a>

## Syntax

```text
plot_coloc_upset(
    source,
    marker,
    *,
    specificity=None,
    filter_by=None,
    roi=None,
    by=None,
    remove_closest=False,
    include_neither=False,
    min_count=1,
    normalize=False,
    sort_by="cardinality",
    title=None,
    save=True,
    df=None,
    experiment=None,
    dpi=110,
)
```

## Parameters

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `source` | PyFLASH-like object or `DataFrame` | required | Marker data source. |
| `marker` | `str` or list-like | required | Base marker. A list queues one UpSet plot per marker. |
| `filter_by` | dict, tuple, list, or `None` | `None` | Row filter. Lists run queue mode. Alias: `specificity`. |
| `roi` | `str`, list-like, or `None` | `None` | ROI-base selector. Multiple ROI bases run queue mode. |
| `by` | `str` or `None` | `None` | Group panels. `None` auto-groups by condition only when multiple conditions remain. |
| `remove_closest` | `bool` | `False` | Exclude `<marker>_ClosestTo_<other>` columns. |
| `include_neither` | `bool` | `False` | Include the all-false intersection. |
| `min_count` | `int` | `1` | Hide intersections with fewer rows. |
| `normalize` | `bool` | `False` | Plot percent of panel rows instead of raw counts. |
| `sort_by` | `str` | `"cardinality"` | UpSet sorting mode. |
| `title` | `str` or `None` | `None` | Base plot title. |
| `save` | `bool` | `True` | Save figures when an experiment context is available. |
| `df` | `pandas.DataFrame` or `None` | `None` | Optional pre-filtered marker table override for one marker. |
| `experiment` | PyFLASH-like object or `None` | `None` | Legacy/context object for DataFrame input and saving. |
| `dpi` | `int` | `110` | Figure DPI. |

| Object type | Accepted? | Notes |
|---|---:|---|
| `Batch` | Yes | Main supported input. Reads `source.data[marker].df` and uses summary metadata for grouping. |
| `Experiment` | Yes | Works with marker data and condition metadata. |
| `MiniExperiment` | Sometimes | Works only if the marker table has colocalisation indicator columns. |
| `pandas.DataFrame` | Yes | Used directly as the marker table. Pass `experiment` for save-path and grouping context when needed. |

<a id="parameter-options"></a>

## Methods and presets

### `sort_by` options

| Option | Behavior |
|---|---|
| `"cardinality"` (default) | Sort intersections by size. |
| `"degree"` | Sort intersections by number of participating sets. |

## Returns

| Return value | Type | Meaning |
|---|---|---|
| `fig` | `matplotlib.figure.Figure` | Returned for one combined panel. |
| `outputs` | `dict` | Returned when grouped, queued, or run over several markers. Values are Matplotlib figures or nested dictionaries. |

## Accessing results

Assign the default single-call return value to `result` before running this block.

```python
if isinstance(result, dict):
    print(list(result))
else:
    print(result.axes)
```

<a id="examples"></a>

## Worked examples

### Group by condition and normalize to percent

```python
figures = plot_coloc_upset(
    batch,
    marker="GFAP",
    by="conditions",
    normalize=True,
    remove_closest=True,
    save=True,
)

print(figures.keys())
```

### Use a pre-filtered DataFrame

```python
marker_df = batch.data["GFAP"].df

fig = plot_coloc_upset(
    marker_df,
    marker="GFAP",
    experiment=batch,
    by="Diagnosis",
    save=False,
)
```

<a id="example-figure"></a>

## Visualisation

<!-- gallery-example-code:start -->
Gallery render call (after `ex = build_example_data(fig_path=TMP)`, `exp = ex.experiment`, and `P = PyFLASH.plotting`):

```python
P.plot_coloc_upset(exp, "Marker1", save=True)
```
<!-- gallery-example-code:end -->

![plot_coloc_upset example figure](../gallery/images/plot_coloc_upset.svg)

*UpSet plot of `Marker1`–`Marker2` colocalisation sets (group C). Rendered from the [synthetic example dataset](../examples/README.md).*

<a id="saved-outputs"></a>

## Exporting results

With `save=True` and an experiment context, figures are saved under an `UpSet`
plot folder below `exp_obj.fig_path`. Saved names include:

- `rawcounts` or `normalized`;
- `withClosest` or `noClosest`;
- condition or factor tags when grouped;
- row-filter and ROI suffixes when relevant.

The function requires the optional `upsetplot` package.

<a id="notes"></a>

## Interpretation

- Detected indicator columns follow these patterns:
  `<marker>_ColocCount<other>`, `<marker>_ClosestTo_<other>`, and
  `<marker>_Contains_<other>`.
- Numeric, boolean, and common text encodings are coerced to true/false.
  Missing values are treated as false.
- In raw-count mode, the function prepends a synthetic `Total` intersection.
- If no detected colocalisation columns exist, the function raises `ValueError`
  and reports the expected patterns.
- The plot is describe-layer exempt because it is a descriptive
  colocalisation-count view.

<a id="see-also"></a>

## Related functions

- [Colocalisation and composition plots](../plot-types/colocalisation-plots.md)
- [Marker tables](../data-structures/marker-tables.md)
- [plot_coloc_sankey](plot_coloc_sankey.md)
- [plot_combo_pies](plot_combo_pies.md)

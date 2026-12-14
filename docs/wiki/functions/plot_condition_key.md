# plot_condition_key


<a id="summary"></a>

## Overview

`plot_condition_key` creates a standalone legend for PyFLASH condition colours
and styles. Use it when figures are assembled outside PyFLASH but still need a
key that matches PyFLASH bar, pie, radar, and regression styling.

Registry name: `condition_key`.

## Quick example

Use a loaded [batch](../object-types/batch.md) for this example.

```python
from PyFLASH.plotting import plot_condition_key

path = plot_condition_key(batch)
print(path)
```

<a id="signature"></a>

## Syntax

```text
plot_condition_key(
    experiment,
    save=True,
    save_path=None,
    filename="condition_key",
    auto_style=None,
    style_cycle=None,
    ncol=1,
    title=None,
    dpi=200,
)
```

## Parameters

| Parameter | Type | Default | Meaning |
|---|---|---:|---|
| `experiment` | PyFLASH-like object | required | Object with a `condition_list`. |
| `save` | `bool` | `True` | Save the key to disk. When `False`, return the figure. |
| `save_path` | Path-like or `None` | `None` | Exact output path. Overrides `fig_path/filename.png`. |
| `filename` | `str` | `"condition_key"` | Base file name used when `save_path` is omitted. |
| `auto_style` | `bool` or `None` | `None` | Apply PyFLASH's style-collision rules for crossed designs. `None` uses the active style default. |
| `style_cycle` | list-like or `None` | `None` | Custom style cycle for groups sharing colours. |
| `ncol` | `int` | `1` | Number of legend columns. |
| `title` | `str` or `None` | `None` | Optional legend title. |
| `dpi` | `int` | `200` | DPI for saved PNG output. |

| Object type | Accepted? | Notes |
|---|---:|---|
| `Batch` | Yes | Uses `condition_list` and `fig_path`. |
| `Experiment` | Yes | Works when a group list is present. |
| `MiniExperiment` | Yes | Works when loaded into a PyFLASH-like object with conditions. |
| `DataFrameExperiment` | Yes | Uses the conditions supplied with the table-backed experiment. |
| `pandas.DataFrame` | No | Raw tables do not carry condition style metadata. |

## Returns

| Return value | Type | Meaning |
|---|---|---|
| `path` | Path-like | Returned when `save=True`. The existing saved carrier path. |
| `fig` | `matplotlib.figure.Figure` | Returned when `save=False`. |

## Accessing results

Assign the default single-call return value to `result` before running this block.

```python
print(result)
if hasattr(result, "axes"):
    print(result.axes)
```

<a id="examples"></a>

## Worked examples

### Return a figure for manual composition

```python
fig = plot_condition_key(
    batch,
    save=False,
    ncol=2,
    title="Groups",
)
```

### Save to a custom path

```python
plot_condition_key(
    batch,
    save=True,
    save_path="outputs/condition_key.png",
    dpi=300,
)
```

<a id="example-figure"></a>

## Visualisation

<!-- gallery-example-code:start -->
Gallery render call (after `ex = build_example_data(fig_path=TMP)`, `exp = ex.experiment`, and `P = PyFLASH.plotting`):

```python
P.plot_condition_key(exp, save=False)
```
<!-- gallery-example-code:end -->

![plot_condition_key example figure](../gallery/images/plot_condition_key.svg)

*Standalone colour/style key for groups A/B/C. Rendered from the [synthetic example dataset](../examples/README.md).*

<a id="saved-outputs"></a>

## Exporting results

With `save=True`, the default format is PNG. By default the path is:

```text
<experiment.fig_path>/condition_key.png
```

When `save_path` is provided, its extension selects SVG, PDF, PNG, JPEG, TIFF,
WebP, AVIF or HEIF. Extensionless paths receive `.png`. Hyphens and underscores
in the requested name are retained. Saving closes the allocated figure even
when writing fails; `save=False` returns a figure that the caller must close.

Long labels enlarge the canvas instead of being shortened or clipped. Legend
text inherits the shared PyFLASH font settings. Proof-enabled exports also
capture the legend labels and swatches so changes can be checked independently.

<a id="notes"></a>

## Interpretation

- The function raises `ValueError` when no condition handles can be built.
- `auto_style=None` uses the active style default and is useful for crossed
  designs where two groups share a colour but differ by hatch or fill style.
- Saved formats use `PyFLASH.utils.save_fig`, including embedded figure evidence.

<a id="see-also"></a>

## Related functions

- [Groups and factors](../parameters/conditions-and-factors.md)
- [plot_radar](plot_radar.md)
- [plot_pie_charts](plot_pie_charts.md)
- [plot_mean_bars](plot_mean_bars.md)

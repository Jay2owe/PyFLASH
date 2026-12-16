# Build and replay an image recipe

## Quick example

Run the following in a Python file or notebook cell. A recipe records operations in order. Each call returns a new recipe. Keep a reference to the earlier one to reuse it.

```python
from PyFLASH import imaging
field = imaging.demo_data()[0]
raw = field.channels["Nuclei"]
smooth = imaging.Macro().gaussian(sigma=0.6)
recipe = smooth.threshold(value=100)
preview = recipe.run(raw, until=1)
mask = recipe.run(raw)
print(mask.shape, mask.dtype)  # (5, 80, 96), bool
print(recipe.steps[0].name, dict(recipe.steps[0].params))
print(recipe.to_dict(resolved=True))
```

![Macro Builder showing a Gaussian step and the processed plane](imaging-assets/recipe.png)

The preview shows the central slice after smoothing in XY. Increase sigma for wider smoothing. With `gaussian_3d(x=2, y=2, z=1)` the Z axis is filtered too. Distances here use pixels or voxels. The status line gives the array type.

## Use MacroBuilder independently

Use the [standalone editor](install-imaging.md#macro-builder-alone) for interactive work. For automation use the same recipe object directly.

```python
import MacroBuilder as mb

stack = mb.demo_data()
recipe = mb.Macro().gaussian(sigma=1).threshold(value=65).fill_holes()
preview = recipe.run(stack, until=1)
masks = mb.run_pipeline({"first": stack}, recipe, output="example-masks")
print(masks["first"].shape, masks["first"].dtype)
print(recipe.steps[0].name, dict(recipe.steps[0].params))
```

A single array or TIFF path returns an array. A dictionary keyed by sample name returns a dictionary of arrays. Supply a new output folder to save one TIFF per sample, a JSON recipe and Python defining the recipe. The standalone writer records axes. Use the PyFLASH field export below to preserve field identities and physical spacing. Intermediate preview and full export are separate operations. Existing files are protected.

### Recipe object

| Member | Use |
|---|---|
| `steps` | Immutable sequence in execution order. Each step exposes `name`, `params`, `channel` and optional nested `branch`. |
| `then(name, **parameters)` | Append an operation by its catalogue key. Named methods accept the same parameters. |
| `without(index)` | Remove a zero-based step. Builder calls return a new recipe. |
| `combine(channel, operation=..., branch=...)` | Merge another processed channel or the original input. Use `@input` for the original. |
| `run(image, channels=..., until=...)` | Return a new array after a given number of steps. The default runs every step. |
| `run_batch(fields, output, channel=...)` | Return the processed image manifest as a DataFrame. |
| `to_dict(resolved=True)`, `from_dict` | Inspect defaults or restore a full recipe tree. |
| `save(path)`, `load(path)`, `to_python()` | Save a new JSON file, reopen it or obtain executable recipe construction code. |
| `from_imagej(text)` | Translate supported literal filter calls. Unsupported lines raise an error. |
| `changes_geometry` | True when a step moves pixels. PyFLASH requires joint orientation of all channels before measurement. |

## Commands and presets

```python
from PyFLASH.imaging import Macro
print(Macro.discover()["gaussian"])
print(Macro.presets())
print(Macro.preset("Intensity").to_python())
```

| Category | Python operations |
|---|---|
| Smoothing | `gaussian`, `median`, `minimum`, `maximum`, `variance`, `mean`, `smooth`, `despeckle`, `diffusion`, `remove_bright`, `remove_dark` |
| 3D | `gaussian_3d`, `median_3d`, `minimum_3d`, `maximum_3d`, `mean_3d`, `variance_3d`, `dilate_3d`, `erode_3d`, `open_3d`, `close_3d`, `fill_holes_3d`, `skeletonize_3d`, `watershed_3d`, `distance_map_3d`, `outline_3d`, `invert_mask_3d` |
| Background | `subtract_background` |
| Morphology | `dilate`, `erode`, `open`, `close`, `fill_holes`, `skeletonize`, `unsharp_mask`, `watershed`, `distance_map`, `outline`, `invert_mask`, `remove_small` |
| Thresholding | `auto_local_threshold`, `threshold`, `threshold_otsu`, `threshold_yen`, `threshold_li`, `threshold_triangle`, `threshold_isodata`, `threshold_mean`, `sauvola`, `niblack`, `threshold_range`, `hysteresis` |
| Math | `invert`, `add`, `subtract`, `multiply`, `divide`, `abs`, `square`, `sqrt`, `log`, `exp`, `reciprocal`, `round`, `floor`, `ceil`, `sin`, `cos`, `power`, `clip`, `lower_bound`, `upper_bound` |
| Bit depth | `to_8bit`, `to_16bit`, `to_32bit` |
| Enhance | `enhance_contrast`, `sharpen`, `clahe`, `equalize`, `gamma` |
| Grayscale morphology | `white_tophat`, `black_tophat`, `grey_opening`, `grey_closing`, `grey_dilation`, `grey_erosion`, `gradient` |
| Edges and ridges | `sobel`, `scharr`, `prewitt`, `roberts`, `laplace`, `farid`, `sato`, `frangi`, `meijering`, `dog`, `log_blobs` |
| Geometry | `flip_horizontal`, `flip_vertical`, `rotate_180`, `translate` |

Use `Macro.discover()` for current parameter names, defaults and help. Arithmetic retains floating-point intermediates. Explicit integer casts round and clip. Contrast enhancement scales to 0–1. Binary morphology needs a binary input. Bernsen local thresholding uses a local intensity range and midpoint. For global automatic methods select the detector in [run_pipeline](native-imaging.md).

Default and High signal-to-noise use Gaussian sigma 2, background radius 20 and median radius 2. Clustered large particles uses 3, 40 and 3. Clustered small particles uses 1, 10 and 1. Intensity applies a median then background subtraction. Microglia uses a mean then background subtraction. Overlapping cellular marker adds sharpening to Default. Diffuse objects (3D) subtracts two differently blurred copies. Puncta resolve (3D) combines density and edge branches. Inspect settings with `to_dict(resolved=True)`. Native presets use Python filters. Validate an existing Fiji protocol against its reference images.

## Branch and replay

```python
from PyFLASH import imaging
field = imaging.demo_data()[0]
branch = imaging.Macro().threshold(value=32)
recipe = imaging.Macro().combine("Signal", operation="mask", branch=branch)
data = recipe.run(field.channels["Nuclei"], channels=field.channels)
recipe.save("branch.json")
reloaded = imaging.Macro.load("branch.json")
print(reloaded.to_python())
run = imaging.run_pipeline([field], macro=reloaded, threshold=100)
print(run.fields.Count.item())  # 1
```

Choose add, subtract, multiply, minimum, maximum or mask. A branch starts at an original channel. Use `"@input"` to start from the original input again. Every branch must share the image shape. Supply multiple fields to apply the same recipe to every image.

## Save filtered images without measuring objects

```python
from PyFLASH import imaging
fields = imaging.demo_data()
recipe = imaging.Macro().gaussian(sigma=0.6)
index = recipe.run_batch(fields, "filtered-images", channel="Nuclei")
print(index[["AnimalName", "Image", "Processed"]])
```

This creates six calibrated OME-TIFF files, a sample table and a JSON recipe in a new folder. Each output covers the full channel. Regions are applied during measurement. Use a new folder on each run.

## Translate a simple ImageJ filter

```python
from PyFLASH.imaging import Macro
recipe = Macro.from_imagej('run("Gaussian Blur...", "sigma=2 stack");')
print(recipe.to_python())
```

The reader accepts literal supported run statements, one per line. It applies operations to the complete input stack. A line-numbered error identifies unsupported options, variables, loops and window commands. Rebuild branching operations with combine. Imported recipes never execute ImageJ text.

## Compare settings before batch processing

```python
import ObjectSegmentation as seg
from PyFLASH import imaging
field = imaging.demo_data()[0]
a = field.channels["Nuclei"]
sweep = seg.sweep(a, [50, 100, 200, 250])
print(sweep.table.Count.tolist())  # [2, 2, 2, 0]
print(sweep.knee, sweep.stable, sweep.reason)
print(sweep.apply(a, criterion="stable").count)
```

Stability averages the foreground intersection divided by union with adjacent thresholds. Empty pairs score zero. A knee marks a bend in the object count curve. A flat curve may have no knee. Inspect the actual masks because two different object assignments can have identical foreground.

[Read object results](image-results.md) · [Use the desktop](imaging-desktop.md)

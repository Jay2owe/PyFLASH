# run_pipeline

[Install the imaging tools](install-imaging.md)

## Overview

Count labelled objects, measure their raw fluorescence and compare subjects across fields. Each field contains channels from a single image and frame. Use [the guided desktop](imaging-desktop.md) for interactive review or [napari](napari.md) to paint corrections. For raw intensity alone use `imaging.intensity_only(fields, "Signal")`.

## Quick example

Run this in a Python file or notebook cell with the imaging packages installed.

```python
from PyFLASH import imaging

fields = imaging.demo_data()
run = imaging.run_pipeline(fields, threshold=100)
print(run.fields.Count.tolist())  # [2, 3, 4, 2, 3, 3]
print(run.summary[["AnimalName", "MeanCount"]])
```

## Syntax

```python
def run_pipeline(fields, *, detection="Nuclei", signal="Signal", threshold=None,
                     macro=None, method="3d_objects_counter_plus", min_size=1,
                     max_size=None, exclude_xy_edges=False, connectivity=None,
                     output=None, measurements=None, model_options=None): ...
```

## Parameters

| Argument | How to choose |
|---|---|
| `fields` | One `Field` or a sequence with distinct condition, subject, image and region keys. [Count regions separately](image-results.md#compare-regions-on-the-same-image) by giving each outline its own name. |
| `detection`, `signal` | Channel names. Detection uses the processed first channel. Intensity comes from unfiltered samples in the selected signal channel. |
| `threshold` | Required finite value in processed image units for the counter and watershed. Includes equality and excludes zeros. Leave unset for automatic methods. |
| `macro` | Optional [Macro](image-recipes.md) applied to the detection channel before clipping to the region. |
| `model_options` | Optional [trained model settings](trained-models.md) for `stardist_2d`, `stardist_trackmate`, `stardist_3d` or `cellpose`. |
| `method` | String selecting the method below. Saved labels bypass detection. |
| `min_size`, `max_size` | Inclusive integer pixel or voxel limits. Default 1 with no upper limit. |
| `exclude_xy_edges` | Set to True to discard objects touching lateral image edges. Z faces are retained. |
| `connectivity` | 4 or 8 for YX. 6, 18 or 26 for ZYX. The default includes diagonal neighbours. |
| `output` | Optional new folder for tables, settings and labels. None keeps results in memory. |
| `measurements` | Optional dictionary of additional [profile, line and spatial measurements](image-measurements.md). |

## Methods and presets

Use `3d_objects_counter_plus` for connected components above a fixed cutoff or `watershed` to split touching objects at valleys in the distance from background. For automatic thresholds choose `otsu`, `li`, `triangle`, `yen` or `isodata`. These use pixels strictly above the calculated cutoff. Inspect each field's effective settings.

```python
automatic = imaging.run_pipeline(fields, method="otsu")
print(automatic.segmentation[fields[0].key].settings)
supplied = imaging.run_pipeline(imaging.demo_data(labelled=True), method="labels")
print(supplied.fields.Count.sum())  # 17
```

Use either raw channels throughout or saved integer maps throughout. A region clips objects before measurement. In label mode fragments retain their original ID. Remove thresholds, macros and size or edge filters in label mode.

## Returns

An [ImagingResult](image-results.md) contains pandas tables and a segmentation result keyed by field. Incorrect axes, duplicate field keys or incompatible detector options raise an error before export.

## Accessing results

```python
first = fields[0]
objects = run.segmentation[first.key]
print(first.key, objects.count, objects.labels.shape)  # 2 objects, (5, 80, 96)
print(objects.centroids)
print(run.objects[["AnimalName", "Image", "Label", "Voxels", "Mean"]])
print(run.group_summary("MeanCount").to_dataframe())
```

## Worked examples

### Measure object shape and branching

```python
from PyFLASH import imaging

run = imaging.run_pipeline(
    imaging.demo_data(), threshold=100,
    measurements={"extended": {
        "features": ["fractal", "composite", "arborization"],
        "limits": {"skeleton_voxels": [1, None]},
    }},
)
print(run.objects[["Label", "skeleton_branches", "skeleton_endpoints",
                   "sholl_critical_radius_um", "fractal_dim_xy"]])
```

Each row describes one retained object. Omit `limits` to keep objects whose measurements are unavailable. The lower and upper limits are inclusive. Use `None` for an open end.

| Group | Columns |
| --- | --- |
| `fractal` | `fractal_dim_xy` and `fractal_r2_xy` describe the box-counting fit. `lacunarity_mean_xy` and `lacunarity_spread_xy` describe gaps across scales in the XY projection. |
| `composite` | `ri` (ramification), `sri` (surface roughness), `pb` (process burden), `mp` (polarity), `vsd` (volume–span discrepancy). |
| `arborization` | `skeleton_branches`, `skeleton_junctions`, `skeleton_endpoints`, `skeleton_voxels`, `sholl_critical_radius_um`, `sholl_critical_intersections`, `sholl_primary_branches` and `sholl_schoenen_index`. Sholl measurements require a calibrated stack and use 5 µm steps. |

For a label map alone, call `ObjectSegmentation.measure_objects(labels, spacing_um=(2, 1, 1), extended=True)` with your own Z, Y and X spacing. Read the columns from `result.measurements`. Pass individual column names in a list to request fewer measurements.

### Check an empty result

The synthetic objects have value 200. Raising the threshold to 201 removes all objects. The fields remain in the summary.

```python
empty = imaging.run_pipeline(fields, threshold=201)
print(empty.summary.MeanCount.tolist())  # [0, 0, 0, 0]
```

Replace practice images with a calibrated TIFF or a sample sheet. Provide the channel names in file order. A stack with time requires a one-based frame. Missing calibration uses pixel units. Supply a known `spacing_um=(z, y, x)` to set micrometres for a stack.

```python
field = imaging.read_tiff("field.tif", subject="01", condition="A",
                          channels=["Nuclei", "Signal"])
samples = imaging.read_manifest("samples.csv", channels=["Nuclei", "Signal"])
measured = imaging.run_pipeline(samples, method="otsu")
```

Include `path,subject,condition` in the CSV. Optional columns are `image,region,axes,frame,roi,labels`. Relative paths start at the CSV folder. Use TIFF masks for roi and integer TIFFs for labels. Zero is background.

## Visualisation

Display both raw channels with shared intensity limits across the first two practice fields. The horizontal scale represents 10 micrometres. Use a new output folder.

```python
panel = imaging.build_panels(fields[:2], "practice-panels",
                             channels=["Nuclei", "Signal"], scale_bar_um=10)
print(panel.ranges, panel.selected)
```

![Two synthetic fields with nuclei, signal and merged images](imaging-assets/panel.png)

The second row contains three objects. Use the measured table for intensities because a rendered merge can saturate. Panels show whole fields. Change the channel list to show a single signal.

## Exporting results

```python
subjects = run.to_dataframe()
run.to_csv("subjects.csv")
run.to_csv("objects.csv", table="objects")
run.export("all-measurements", excel=True)
```

Choose unused destinations. The workbook has a sheet for each table. Match each label map to the LabelFile column in the fields table.

## Interpretation

Subject means give each field equal weight. An empty field contributes zero to the mean count. Object intensity is undefined for empty fields. Check FieldsWithObjects to see how many contributed. Distinct text identifiers such as 01 and 1 remain distinct. The two subjects per group in this example illustrate the workflow only.

## Common problems

If a TIFF has ambiguous axes, provide `axes="ZCYX"` only when that matches the stored dimensions. Split multiple series and packed colour channels before import. Confirm channel order, foreground and units before transferring a threshold from Fiji. If a subject occurs in both conditions, use a paired design.

## Related functions

[Build a macro](image-recipes.md) · [Read and edit results](image-results.md) · [Add measurements](image-measurements.md) · [Analyse existing tables](api-reference.md)

## References

[FLASH object measurement guide](https://github.com/Jay2owe/FLASH/blob/main/docs/Objects-API.md) · [3D Objects Counter Plus](https://github.com/Jay2owe/3DObjectsCounterPlus)

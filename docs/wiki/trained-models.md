# Segment with StarDist or Cellpose

Install the [model dependencies](install-imaging.md#trained-models) first. Choose a method matching the detection image. All methods measure intensity on the original signal channel. Omit `threshold` and `connectivity`. Use `model_options` to override the settings below.

| Method | Input and model | Settings |
|---|---|---|
| `stardist_2d` | One plane. Default `2D_versatile_fluo` or `2D_paper_dsb2018` | `probability=0.5`, `nms=0.4`, `low=1`, `high=99.8` |
| `stardist_trackmate` | A depth stack. Same 2D models, then TrackMate Sparse LAP | Same StarDist settings plus `distance=5`, `gap_distance=5`, `gap=1` |
| `stardist_3d` | A volume. The `3D_demo` network predicts in three dimensions | Same probability, suppression and percentile settings. Evaluate its suitability on your own images. |
| `cellpose` | Plane or volume. Cellpose 3 offers `cyto3` (default), `cyto2` and `nuclei`. Cellpose 4 offers `cpsam`. | `diameter=30` in pixels, `cellprob_threshold=0`, `flow_threshold=0.4`. For a stack the default anisotropy is Z spacing divided by X spacing. The flow filter is a 2D setting. |

StarDist normalizes between the chosen percentiles on each plane for 2D or on the whole volume for 3D. Increasing probability generally rejects weaker candidates. A smaller non-maximum suppression limit rejects more overlaps. Use `gpu=True` to request GPU execution in a compatible environment. CPU is the default.

## Link 2D detections through depth

The following example uses the [Allen Institute cells3d sample](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.cells3d). Install pooch for this download. Use a script or notebook with the optional model environment configured.

```python
from PyFLASH import imaging
from skimage.data import cells3d

data = cells3d()
sample = imaging.Field("six-planes", "01", "practice",
                       {"Nuclei": data[25:31, 1], "Signal": data[25:31, 0]},
                       spacing_um=(0.29, 0.26, 0.26))
run = imaging.run_pipeline(sample, method="stardist_trackmate",
                           model_options={"model": "2D_versatile_fluo",
                                          "distance": 5, "gap_distance": 5, "gap": 1})
seg = run.segmentation[sample.key]
print(seg.count, seg.labels.shape, seg.settings["linking"])
print(run.objects[["Label", "Voxels", "Mean", "IntDen"]])
print(run.fields[["Image", "Count"]])
print(run.summary[["AnimalName", "MeanCount"]])
```

The sample produced 124 detections, 103 links and 21 objects in the test run. [Inspect the linked overlay](imaging-desktop.md#review-the-linked-objects).

Each Z plane becomes a tracking frame. TrackMate pairs XY centroids within the link distance in micrometres when calibrated, pixels otherwise. Gap distance limits the separate gap-closing step. On TrackMate 7.14, use 0 to disable gap closing or 2 to bridge one missing plane. The FLASH default is 1. Original masks remain intact, including isolated detections. No missing pixels are interpolated. Links cannot split or merge. Choose only one acquisition time per stack.

`seg.settings["linking"]` records the tracker, units, settings, detections, links and object count before size or edge exclusion. `seg.count` counts retained IDs. Use `seg.labels` for the mask with one integer per object or `seg.to_dataframe()` for measurements. `run.objects` adds field and subject identifiers. For precomputed 2D label stacks use `ObjectSegmentation.link_slices(labels, return_info=True)` directly.

## Give Cellpose a second channel

For `cyto3` or `cyto2`, set `companion_channel` to another aligned image in each field. Put the cell-body stain first and the nuclear stain second. The separate `signal` argument still selects the channel to measure.

```python
from PyFLASH import imaging

paired = imaging.run_pipeline(
    imaging.demo_data(), detection="Signal", signal="Signal", method="cellpose",
    model_options={"model": "cyto3", "companion_channel": "Nuclei",
                   "companion_filter": "Raw"},
)
print(paired.fields[["Image", "Count"]])
```

Use `"Raw"` for unchanged pixels or a Macro Builder preset such as `"Default"` to filter just the companion. Omitting the filter in Python uses raw pixels. Omitting the companion runs single-channel detection.

## Switch to Cellpose or volumetric StarDist

```python
cells = imaging.run_pipeline(sample, method="cellpose",
                             model_options={"model": "nuclei", "diameter": 30})
print(cells.segmentation[sample.key].settings)
volume = imaging.run_pipeline(sample, method="stardist_3d")
print(volume.fields[["Image", "Count"]])
```

Confirm the detected boundaries against your images before comparing counts. Different models are expected to produce different IDs and boundaries. Store reviewed labels to preserve a result independently of future model downloads.

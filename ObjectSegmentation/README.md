# ObjectSegmentation

The [PyFLASH editor](https://pyflash.readthedocs.io/en/latest/imaging-desktop/#choose-a-trained-detector-in-pyflash) can check model weights and hardware before inference and stop an active inference run.

Development package for measuring connected components and existing labels in grayscale images. It runs independently of PyFLASH and Fiji.

```python
import numpy as np
import ObjectSegmentation as seg

volume = np.zeros((5, 32, 32), dtype=np.uint16)
volume[1:4, 10:20, 12:22] = 100
objects = seg.objects_counter_3d_plus(volume, threshold=100, spacing_um=(2, .5, .5))
print(objects.count, objects.measurements["Volume (micron^3)"].tolist())
```

Expect one object of 150 cubic micrometres. For pre-labelled integer data call `measure_objects(labels, intensity)`. Input axes are ZYX or YX. Use `objects.labels`, `objects.centroids` and `objects.to_dataframe()` for measurements and `objects.save_labels("labels.tif")` for a new file. To measure a second channel, pass its aligned pixel array as `intensity`. The counter uses the detection image when you omit it.

## Inspect object shape and intensity

Using the practice volume above, request the morphology group and read one row per object.

```python
objects = seg.objects_counter_3d_plus(
    volume, threshold=100, spacing_um=(2, .5, .5), extended="morphology"
)
table = objects.to_dataframe()
print(table[["Label", "Voxels", "Min", "Max", "StdDev", "surface_voxels"]])
print(table[["sphericity", "compactness", "elongation", "feret_diameter_max"]])
```

The 300 voxels all have intensity 100, so the population standard deviation is zero. Shape measurements use the Counter+ weighted voxel surface for sphericity and compactness. Elongation uses calibrated principal axes and is undefined for flat objects. The maximum Feret estimate uses 13 directions through voxel centres and is in micrometres with calibration or pixels without it. For label maps use `seg.measure_objects(labels, intensity, extended="morphology")`.

## Segment using trained models

Install the optional dependencies in a separate Python 3.12 environment. For the tested CPU stack use `python -m pip install "ObjectSegmentation[stardist,cellpose,trackmate]==0.1.1"`. For TrackMate set `FIJI_HOME` to a Fiji.app with TrackMate installed and configure Java. Only the linked method needs Fiji. Weights download from the model provider on first use. Check the provider's licence for your application.

```python
import ObjectSegmentation as seg
from skimage.data import cells3d

data = cells3d()
nuclei, membrane = data[25:31, 1], data[25:31, 0]
linked = seg.segment(nuclei, method="stardist_trackmate", intensity=membrane,
                     spacing_um=(0.29, 0.26, 0.26), probability=0.5, nms=0.4,
                     distance=5, gap_distance=5, gap=1)
print(linked.count, linked.labels.shape, linked.settings["linking"])
print(linked.to_dataframe()[["Label", "Voxels", "Mean", "IntDen"]])
```

Choose `stardist_2d` for a plane, `stardist_3d` for volume inference or `cellpose` for either. In the linked mode each Z plane gets independent instances. TrackMate Sparse LAP connects calibrated XY centroids, retains the original masks and keeps isolated detections. Missing planes stay empty. `gap` is the maximum frame difference for gap closing in TrackMate 7.14. Use 0 to disable it or 2 to bridge one empty plane. `link_slices(labels, return_info=True)` returns the linked labels and diagnostics directly. Label IDs are local to each plane on input.

Load another model environment via `PYFLASH_MODEL_PYTHON` or set `PYFLASH_CELLPOSE_PYTHON` and `PYFLASH_STARDIST_PYTHON` separately. Set `PYFLASH_SAM_PYTHON` for Cellpose 4. The values must be paths to Python executables you trust. A separate Cellpose 4 environment is required for `cpsam`. To use a custom predictor already in memory call `predict` with the predictor and a model identifier.

## Run without a viewer

Install with `python -m pip install ObjectSegmentation`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m ObjectSegmentation.agent_cli describe
python -m ObjectSegmentation.agent_cli run demo --output practice
python -m ObjectSegmentation.agent_cli replay practice/run.json --output repeated
```

Use `python -m ObjectSegmentation.agent_cli inspect demo` to check arguments and `python -m ObjectSegmentation.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

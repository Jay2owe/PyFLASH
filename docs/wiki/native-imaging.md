# PyFLASH native imaging

Start with the two synthetic channels. Each field has a known number of foreground objects. The second channel supplies fluorescence intensity.

```python
from PyFLASH import imaging

fields = imaging.demo_data()
recipe = imaging.Macro().gaussian(sigma=0.6)
run = imaging.run_pipeline(fields, threshold=100, macro=recipe)
print(run.objects, run.fields, run.summary)
```

The detection recipe applies to the first channel only. Measurements use the original second channel. No files or figures are created by this example.

## Load a TIFF or a group of images

```python
from PyFLASH import imaging

field = imaging.read_tiff("field.tif", subject="01", condition="A",
                          channels=["Nuclei", "Signal"])
result = imaging.run_pipeline(field, threshold=100)
print(result.objects[["Label", "Voxels", "Mean", "IntDen"]])
```

Use grayscale channels with a shared pixel grid. Confirm the TIFF dimension order before specifying `axes` (for example `"ZCYX"`). Select a single time point with `frame=1` for the first frame. Supply `spacing_um` in array order (Z, Y, X or Y, X) when physical calibration is known. The reader recognises ImageJ micrometre metadata with resolution and depth spacing. Check `field.spacing_um` before measuring volume.

For batches call `imaging.read_manifest("samples.csv", channels=["Nuclei","Signal"])`. Use columns `path`, `subject` and `condition`. Paths are relative to the manifest. Optional columns are `image`, `region`, `axes`, `frame`, `roi` (a region mask TIFF) and `labels` (an integer TIFF). Set a distinct image identifier for each field of a subject. Each run measures one named region.

## Choose the detection method

The counter uses 8 neighbours in a plane or 26 in a stack, includes nonzero pixels equal to the cutoff and keeps objects touching boundaries by default. Change `connectivity`, `min_size`, `max_size` or `exclude_xy_edges` explicitly. Sizes are pixel or voxel counts. A region clips foreground before counting. Use `method="otsu"`, `"li"`, `"yen"`, `"triangle"` or `"isodata"` without a fixed cutoff for strict above-threshold detection.

To bring existing label maps, provide one per field and omit the cutoff and detection options. Zero is background and each positive integer identifies one object, even if disconnected. Use a binary mask with the connected components method when separate foreground islands should receive separate identifiers.

## Read your results

- `run.objects` has one row per object. Match by Condition, AnimalName, Image, Region and Label. Mean and IntDen are the average and sum of raw signal inside the object. X, Y and Z are zero-based geometric centres. XM, YM and ZM are intensity-weighted centres, falling back to geometric centres for zero total weight.
- `run.fields` contains every field, including those with no objects. Count, MeanIntensity, IntDen, ObjectMean and ForegroundFraction describe the count, whole-region signal, raw signal sum, average of object means and share of the region occupied.
- `run.summary` weights fields equally within each subject and condition. MeanCount includes empty fields. MeanObjectIntensity excludes empty fields. Check Fields and FieldsWithObjects before comparing subjects.
- `run.segmentation[field.key]` returns label pixels, the foreground mask, count, measurements, calibration and settings for one field.
- `run.settings` records the resolved recipe, versions and field settings. Use `run.to_experiment()` to pass subject means to PyFLASH. Keep the original condition and subject identifiers.
- `run.to_dataframe("fields")` gives a copy. `run.to_csv("subjects.csv")` saves the summary. `run.export("new-results", excel=True)` saves three tables, the workbook, label TIFFs and settings in a new folder.

## Save and repeat a workflow

```python
from PyFLASH import imaging

recipe = imaging.Macro().gaussian(sigma=0.6).median(radius=1)
project = imaging.Project(imaging.demo_data(), {"threshold": 100, "macro": recipe})
path = project.save("practice.pyflash")
restored = imaging.Project.load(path)
result = restored.run()
print(result.group_summary("MeanCount").to_dataframe())
print(recipe.to_python())
```

Use new destinations for saved projects and exports. The project contains the images themselves. Keep the project private if its inputs are private. A saved recipe contains commands alone.

Use `imaging.Macro.discover()` for supported operations, parameters and defaults. Start with a single channel and optionally apply a branch. For example, `imaging.Macro().combine("Signal", operation="mask", branch=imaging.Macro().threshold(value=30))` keeps pixels where the second channel passes the cutoff. Floating-point intermediate values are retained until explicit conversion. Check filters against your reference images before transferring settings from Fiji.

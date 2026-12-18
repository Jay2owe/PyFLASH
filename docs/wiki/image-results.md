# Read, edit and save image measurements

## Find the right result

```python
from PyFLASH import imaging

fields = imaging.demo_data()
project = imaging.Project(fields, {"threshold": 100})
run = project.run()
print(run.table_names)  # ('summary', 'fields', 'objects')
key = fields[0].key
print(key)  # ('A', '01', 'F1', 'Tissue')
seg = run.segmentation[key]
print(seg.measurements[["Label", "Mean"]])  # labels 1 and 2, means 31 and 32
```

A field is one image, subject, condition and region. Use the complete key because image and region names can repeat. A label only identifies an object within its field.

## Compare regions on the same image

Outline the two objects in the first practice image. Keep this result in `regions` so you can still edit the original six fields in `run` below. The points use horizontal and vertical pixel coordinates. With `centroid_roi=True`, a region includes a whole object when its rounded centre lies inside the outline.

```python
from PyFLASH import imaging

field = imaging.demo_data()[0]
left = imaging.select_region(field, "Left", [(5, 5), (40, 5), (40, 38), (5, 38)])
right = imaging.select_region(field, "Right", [(50, 5), (85, 5), (85, 38), (50, 38)])
regions = imaging.run_pipeline([left, right], threshold=100, centroid_roi=True)
print(regions.fields[["Image", "Region", "Count"]])
print(regions.subject_data("Left")[["AnimalName", "MeanCount"]])
```

Expect one object on each side. Both rows refer to image `F1`. Access the left label map with `regions.segmentation[left.key].labels`. For overlapping outlines, each region can contain the same object. Keep the region column when joining tables.

Use `regions.subject_data("Left")` for a copy of that region’s subject table. With multiple regions, pass `region="Left"` to `regions.group_summary`, `regions.to_experiment` or `regions.compare_groups`. The single animal here illustrates counting only.

## ImagingResult

| Access | What it contains |
|---|---|
| `run.summary` | One row per Condition and AnimalName within each measured region. Fields counts images. FieldsWithObjects counts images with detected objects. MeanCount, MeanIntensity, MeanObjectIntensity and MeanForegroundFraction average the corresponding field values. |
| `run.fields` | One row per field. Frame is one-based. Count is the number of retained IDs. MeanIntensity and IntDen cover the selected region including background. ObjectMean gives every object equal weight. ForegroundFraction is the share of selected voxels covered by labels. LabelFile is the exported TIFF name. |
| `run.objects` | One row per object with Condition, AnimalName, Image, Region and the measurements below. Empty fields contribute no rows. |
| `run.segmentation[key]` | Primary labels and measurements for one field. Empty dictionary for intensity-only runs. |
| `run.partners[key]` | Second-channel segmentation for a spatial comparison. Empty otherwise. |
| `run.tables` | Additional tables requested in [measurement settings](image-measurements.md). |
| `run.settings` | Effective settings, field details and aggregation. Reviewed projects include the earlier detection record under before_review. |
| `run.table_names` | Table names accepted by to_dataframe and to_csv. |

For an intensity-only run, fields give Pixels, RawSum, Integrated and MeanIntensity. The summary gives Fields, FieldsMeasured and MeanIntensity. The planes table distinguishes raw sums and calibrated integrated intensities.

## SegmentationResult

| Access | Meaning |
|---|---|
| `seg.labels`, `seg.mask` | Integer ID image and boolean foreground in input axis order. Background ID is zero. |
| `seg.count`, `seg.centroids` | Number of objects and a table with Label, X, Y and Z. |
| `seg.measurements`, `seg.to_dataframe()` | Full measurement table and a copy. |
| `seg.method`, `seg.threshold`, `seg.calibration`, `seg.settings` | Detector, cutoff when applicable, spacing in array order and full effective settings. |
| `seg.save_labels("map.tif")` | Write the label image to a new TIFF. |

Label is the positive integer ID. Voxels is sample count, Mean is raw mean and IntDen is raw sum. Area or Volume uses the pixel or micrometre units in the heading. Perimeter or Surface sums exposed pixel edges or voxel faces. X, Y and Z are zero-based geometric centres in pixels. XM, YM and ZM weight coordinates by signal, falling back to geometric centres for zero total signal. BX, BY and BZ locate the start of the bounding box. B-width, B-height and B-depth give lengths in samples. B-volume gives box size, including gaps. A 2D plane uses Z zero and depth one.

## Remove one object and rerun

```python
edited = seg.labels.copy()
edited[edited == 1] = 0
reviewed = project.review(run, {key: edited})
updated = reviewed.run()
print(updated.fields.Count.tolist())  # [1, 3, 4, 2, 3, 3]
print(updated.objects.query("AnimalName == '01'")[["Label", "Mean"]])
path = reviewed.save("reviewed.pyflash")
reopened = imaging.Project.load(path)
print(reopened.run().summary)
print(reopened.replay_script(path))
```

Review freezes all label IDs. Keep the original project to change detection. A saved project contains image data, regions, settings and any reviewed maps. Treat it as private when its source images are private. A recipe alone contains no image data.

## Compare and export

```python
print(run.group_summary("MeanCount").to_dataframe())
comparison = run.compare_groups("MeanObjectIntensity", min_n=2)
print(comparison["groups"], comparison["comparisons"])
experiment = run.to_experiment()
print(experiment.summary)
subjects = run.to_dataframe()
run.to_csv("subjects.csv")
run.export("measurements", excel=True)
```

The practice design has only two subjects in each independent group. Use it to check group membership. Set sample requirements for your own study. Use a new output folder on each run.

[Measure images](native-imaging.md) · [Build a recipe](image-recipes.md)

# Choose an image measurement

## Measure raw intensity without detecting objects

Run each example in a notebook or Python file. The sample has six fields, each with five depth planes.

```python
from PyFLASH import imaging
fields = imaging.demo_data()
planes = imaging.measure_intensity(fields, channels="Signal", z_range=(1, 3))
print(planes[["Image", "Frame", "z", "RawSum", "IntDen_Unfiltered"]].head())
print(len(planes))  # 18
result = imaging.intensity_only(fields, "Signal")
print(result.summary)
```

Frame, z and Channel start at one. The Z range includes both endpoints. Pixels counts selected samples. Area multiplies that count by the lateral pixel area. RawSum adds pixel values. IntDen_Unfiltered multiplies RawSum by the lateral pixel area. In these images this factor is 0.25 square micrometres. An empty slice has zero sum and missing Mean.

## Select a region or rotate a field

```python
from PyFLASH import imaging
f = imaging.demo_data()[0]
xy = [(0, 0), (45, 0), (45, 79), (0, 79)]
part = imaging.select_region(f, "Left", xy)
print(imaging.run_pipeline(part, threshold=100).fields.Count.item())  # 1
imaging.save_region("left.roi", "Left", xy)
again = imaging.read_regions(f, "left.roi")["Left"]
rotated = imaging.orient(again, turns=1, flip_x=True)
print(rotated.spacing_um)
```

Coordinates are zero-based X, Y pixel centres. The polygon applies to every slice. The reader accepts simple ImageJ polygons and rectangles and returns a dictionary by region name. Rotate in quarter turns counterclockwise before mirroring. All channels, masks, labels and spacing move together.

## Add profiles and reference-line distances

```python
from PyFLASH import imaging
f = imaging.demo_data()[0]
options = {"profiles": {"bins": 10}, "lines": [[(0, 0), (95, 0)]]}
run = imaging.run_pipeline(f, threshold=100, measurements=options)
print(run.tables["line_distance"][["Label", "Distance", "Unit"]])  # 11 µm each
bins = run.to_dataframe("profiles")
print(bins.query("Label == 1 and Axis == 'radial'")[["Bin", "Samples", "Mean"]])
run.to_csv("radial-and-axial.csv", table="profiles")
```

Provide one polyline per field in field order. Distance is the shortest XY distance from the geometric centroid to the finite line. AlongLine starts at the first vertex. NearestX and NearestY are pixel coordinates.

Profiles report Samples and Mean by object, channel, axis and bin. Position is the fractional bin centre. Radial positions span centre to furthest sampled voxel. Angular bins run clockwise from positive X. Empty bins have missing means. The profile_metrics table gives mean signal, radial extent, inner to outer third ratio, peak position, angular coverage and texture measurements. The profile_means table averages objects within each field.

```python
import ObjectIntensityProfiling as oip
labels, raw = oip.demo_data()
profiles = oip.profile(labels, raw, bins=20)
print(profiles.values(3))  # 150 in every occupied bin
print(profiles.aggregate)
```

### Compare signals inside each object

```python
import numpy as np
import ObjectIntensityProfiling as oip

labels, raw = oip.demo_data()
x = np.indices(raw.shape)[-1]
fit = oip.profile(labels, {"A": raw + x, "B": raw - x},
                  reference="A", partner_threshold=140, curve_bins=50)
print(fit.objects.query("Label == 3 and Channel == 'B'")[
    ["Reference", "Pearson", "Overlap", "MandersM1", "MandersM2"]
])
print(fit.values(3, "B", "X"))
```

The two gradients run in opposite directions, so Pearson is −1. Overlap compares uncentred intensity vectors. Manders M1 is the fraction of positive A intensity where B exceeds 140. M2 is the fraction of positive B intensity where A exceeds `reference_threshold` (zero by default). A zero denominator gives a missing value.

Use `curve_bins` for marginal and principal-axis curves. It defaults to `bins` in Python. Set any of `radial_profile`, `marginal`, `principal`, `angular`, `concentric` or `correlation` to `False` to omit that output.

Choose `normalization="minmax"`, `"mean"` or `"zscore"` to compare shapes across objects. `fit.profiles.Normalized` holds each transformed bin. `fit.aggregate.Normalized` averages these values across objects. `NormalizedObjects` counts objects with a defined result in each bin. `Mean` stays in raw units.

## Compare two channels

```python
from PyFLASH import imaging
f = imaging.demo_data()[0]
spatial = {"primary": "Nuclei", "channel": "Signal",
           "segmentation": {"threshold": 10}, "radii": [1, 2, 5]}
run = imaging.run_pipeline(f, threshold=100, measurements={"spatial": spatial})
print(run.tables["spatial"][["Direction", "Label", "Partner", "Jaccard"]])
print(run.tables["pairs"], run.tables["whole"], run.tables["curves"])
print(run.partners[f.key].labels.shape)
```

The two practice masks coincide, giving Jaccard 1. The partner channel defaults to Otsu if segmentation is omitted. Use a threshold appropriate to the second channel. For two existing label maps call the independent package directly.

```python
import ObjectColocalizationSuite as ocs
a, b = ocs.demo_data()
comparison = ocs.compare(a, b, spacing_um=(0.5, 0.5), radii=[1, 2, 4])
print(comparison.objects.iloc[0].VolumeOverlap)  # 87.5
print(comparison.pairs, comparison.skipped)
print(comparison.threshold_sweep("Distance", [0.5, 2]))
```

| Question | Result and how to read it |
|---|---|
| Which centroid lands in a target? | CentroidPartner gives the ID under the rounded centre. Coincident flags a positive ID. |
| How near is the closest target? | Nearest and Distance use geometric centres in all dimensions. Near uses tolerance 5 by default. Missing targets have missing distance. |
| How much of this object overlaps? | VolumeOverlap is a percentage across all partners. OverlapPass defaults to 30%. The pairs table lists every nonzero intersection. |
| Which partner shares the most voxels? | Partner and Shared give the ID and intersection size. Jaccard divides by the union. Dice divides twice the intersection by total size. JaccardPass defaults to 0.5. |
| Is one inside the other? | Containment uses 98% by default. BoxPartner and BoxOverlap compare enclosing boxes. |
| How many target centres fall in a territory? | Targets counts assigned centres. Expected uses territory size under uniform density. Occupancy divides Targets by Expected. TerritoryPartner gives the closest assigned ID. |
| Do intensities vary together? | Supply signals for Pearson and thresholded Pearson, M1 and M2 Manders fractions, ThresholdA, ThresholdB and CostesFitted. Read whole for the field and objects for each mask. False indicates fallback to minimum intensity. Constant signals give undefined correlation. Negative signals invalidate Manders. |
| How does spacing change with radius? | CrossG gives the nearest-neighbour cumulative fraction. CrossK gives density-adjusted neighbour counts. CrossL gives the square root of K divided by π inside the root. PairCorrelation measures successive rings. Curves use XY centroids, including for stacks. The rectangular window uses translation correction for K by default. |

For a seeded within-field enrichment check, use `ocs.randomize(a, b, roi=region_mask, iterations=99, seed=0)` with a boolean sampling region. The result dictionary includes observed and expected mean source overlap, the null samples and the upper-tail p value. Rigidly relocated targets cannot overlap each other. Use `mode="shift"` to preserve their relative positions. A placement failure stops the check. Treat subjects as the experimental units for comparisons across conditions.

## Restore a channel or inspect spectral correction

```python
from PyFLASH import imaging
field = imaging.demo_data()[0]
psf = imaging.gaussian_psf((2, 1, 1), field.spacing_um)
restored = imaging.deconvolve(field, "Nuclei", psf, iterations=10)
print(restored.channels.keys())
corrected = imaging.unmix(field, ["Nuclei", "Signal"], [[1, .1], [.05, 1]])
print(corrected.channels["Signal unmixed"].min())
```

The Gaussian point spread function here uses illustrative Z, Y, X standard deviations in micrometres. Use measured optics for your data. Richardson–Lucy restoration adds a separate channel. Experimental linear unmixing uses detector rows and source columns. Supply a measured response matrix. Check negative estimates before using corrected channels. Neither operation changes the original field.

[Run detection](native-imaging.md) · [Read results](image-results.md)

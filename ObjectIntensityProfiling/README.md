# ObjectIntensityProfiling

Measure signal in each labelled cell or object. Use YX or ZYX arrays in the same grid. One positive integer identifies each object. Zero marks background.

```python
import ObjectIntensityProfiling as oip

labels, raw = oip.demo_data()
result = oip.profile(labels, raw, spacing_um=(2, .5, .5))
print(result.values(3))
print(result.objects, result.aggregate)
result.to_csv("bins.csv")
```

For label 3, occupied bins have mean intensity 150. Empty bins have no measurement. The `profiles` table gives counts and means by object, channel, axis and bin. Radius runs from centroid to furthest sampled voxel. Angular positions run clockwise from positive X on a displayed image. Principal-axis signs use the largest coordinate component. Directions can be unstable in round objects.

Use `region="box", margin=2` to include surrounding pixels. Supply a dictionary of aligned signals for several channels. Texture uses symmetric co-occurrence counts of directly adjacent samples along the image axes and a shared range per channel. The aggregate weights each contributing object equally.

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

### Compare shapes across objects

Each row of `fit.profiles` contains the raw bin `Mean` and a separate `Normalized` value. Use `normalization="minmax"` for the position between the object's minimum and maximum, `"mean"` to divide by its mean, or `"zscore"` for distance from the mean in population standard deviations. Each channel uses the sampled pixels of each object. Constant objects give zero for min/max and z-score. Division by a near-zero mean leaves missing values. Empty bins stay missing.

```python
curves = oip.profile(labels, raw, region="box", padding_percent=25, normalization="zscore")
print(curves.aggregate.query("Axis == 'radial'")[["Bin", "Normalized", "NormalizedObjects"]])
```

Percentage padding adds a fraction of the box extent on each side of each axis, rounded to the nearest pixel and clipped to the image. Choose either `margin` or `padding_percent`.

## Run without a viewer

Install with `python -m pip install ObjectIntensityProfiling`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m ObjectIntensityProfiling.agent_cli describe
python -m ObjectIntensityProfiling.agent_cli run demo --output practice
python -m ObjectIntensityProfiling.agent_cli replay practice/run.json --output repeated
```

Use `python -m ObjectIntensityProfiling.agent_cli inspect demo` to check arguments and `python -m ObjectIntensityProfiling.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

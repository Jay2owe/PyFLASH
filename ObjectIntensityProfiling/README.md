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

With `concentric=True`, `result.shell_overlap` reports the overlap coefficient per object, channel and shell against `Reference`. Use `result.to_csv("shells.csv", table="shell_overlap")` to save it separately. A zero-length intensity vector gives an undefined coefficient.

For label 3, occupied bins have mean intensity 150. Empty bins have no measurement. The `profiles` table gives counts and means by object, channel, axis and bin. Radius runs from centroid to furthest sampled voxel. Angular positions run clockwise from positive X on a displayed image. Principal-axis curves use the same physical extent on either side of the centroid. When the reference channel has more intensity-weighted displacement on the negative side, all channels reverse together. The reference still sets direction with correlation switched off. Single planes retain a third principal axis with all samples in the centre bin. Directions can be unstable in round objects or with a flat reference.

Use `region="box", margin=2` to include surrounding pixels. Supply a dictionary of aligned signals for several channels. For compatibility, calls that omit `glcm` retain the original adjacent-voxel texture measurements. The aggregate weights each contributing object equally.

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

### Classify profiles and measure texture

In PyFLASH select **Object Intensity Profiling** and open **Settings**. Choose **Profile-shape classes**, the curve to compare and the number of classes. Keep the corresponding profile enabled. PyFLASH pools objects across fields separately for each channel. Within each field, objects enter classification in the order their first voxel appears, scanning across each row and then through the stack. The **Profile_metrics** table gives one-based class numbers and distances. A missing bin excludes the object from that curve's classification. **Profile_classes** lists assignments and distances together. **Profile_class_means** gives the mean normalized curve per class.

```python
fit = oip.profile(labels, raw, profile_classes=True, profile_class_type="shell",
                  glcm=True, texture_levels=32, texture_classes=True, zernike=True)
print(fit.objects[["Label", "ProfileClass", "Contrast", "FeatureReliable", "TextureClass"]])
```

The six curves are `radial`, `shell`, `angular`, `pc_major`, `marginal_x` and `marginal_y`. Set `profile_classes_k` and `texture_classes_k` independently. Both default to four. The desktop starts with classification and texture off.

- **GLCM texture** measures grey-level co-occurrence in four directions per slice. Each valid slice contributes equally. Set the pixel offset with `glcm_distance`. The desktop starts with 32 grey levels and an offset of one pixel. Leave Min and Max blank to share an automatic range per raw channel across fields. Supply both to fix a range, or pass `quantization_ranges={"Signal": [0, 255]}` in Python.
- **Texture classes** use four Gabor orientations and four wavelet scales on the labelled maximum-intensity projection. The projected object must span at least 13 pixels in each dimension and contain at least 16 pixels to qualify for classification. **Save texture class maps** includes indexed TIFFs in the exported overlays. Zero marks background and unassigned objects.
- **Minimum texture voxels** defaults to 64. Smaller objects retain missing texture and class measurements. **Zernike moments** still measure their projected intensity patterns. Each moment has a magnitude and a phase in radians. Degree 9 is the default.
- These measurements always use the object label, including when the profile sampling area includes the surrounding box. Set `glcm=False` to omit co-occurrence measurements.

## Run without a viewer

Install with `python -m pip install ObjectIntensityProfiling`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m ObjectIntensityProfiling.agent_cli describe
python -m ObjectIntensityProfiling.agent_cli run demo --output practice
python -m ObjectIntensityProfiling.agent_cli replay practice/run.json --output repeated
```

Use `python -m ObjectIntensityProfiling.agent_cli inspect demo` to check arguments and `python -m ObjectIntensityProfiling.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

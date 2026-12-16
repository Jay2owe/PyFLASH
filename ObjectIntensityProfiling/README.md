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

## Run without a viewer

Install with `python -m pip install ObjectIntensityProfiling`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m ObjectIntensityProfiling.agent_cli describe
python -m ObjectIntensityProfiling.agent_cli run demo --output practice
python -m ObjectIntensityProfiling.agent_cli replay practice/run.json --output repeated
```

Use `python -m ObjectIntensityProfiling.agent_cli inspect demo` to check arguments and `python -m ObjectIntensityProfiling.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

# ObjectColocalizationSuite

Measure aligned label maps from Fiji, Python or a third-party segmenter. Use one positive integer per object and zero for background. Pass arrays, single-series labelled TIFF paths or ObjectSegmentation results.

```python
import ObjectColocalizationSuite as ocs

a, b = ocs.demo_data()
result = ocs.compare(a, b, spacing_um=(0.5, 0.5), radii=[1, 2, 4])
print(result.objects[["Direction", "Label", "VolumeOverlap", "Jaccard"]])
print(result.pairs, result.curves)
result.to_csv("objects.csv")
```

The first object has 87.5% overlap and Jaccard 7/9. Overlap counts all partners. Jaccard, Dice and containment use the partner with most shared voxels, breaking ties by smallest ID. Distances and territories use calibrated coordinates. The four spatial curves project centroids to XY. Supply two aligned raw channels as `signals=(raw_a, raw_b)` to add Pearson and Manders measurements. Inspect `result.skipped` for omissions and `result.settings` for the chosen limits.

Use `ocs.randomize(a, b, roi=mask, iterations=99, seed=0)` to compare mean A overlap with randomly translated target objects. Use a boolean mask spanning the sampling region. This tests enrichment within one field. Compare subjects separately.

## Run without a viewer

Install with `python -m pip install ObjectColocalizationSuite`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m ObjectColocalizationSuite.agent_cli describe
python -m ObjectColocalizationSuite.agent_cli run demo --output practice
python -m ObjectColocalizationSuite.agent_cli replay practice/run.json --output repeated
```

Use `python -m ObjectColocalizationSuite.agent_cli inspect demo` to check arguments and `python -m ObjectColocalizationSuite.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

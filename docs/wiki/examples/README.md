# Example Dataset

`example_data.py` builds one small, **seeded, domain-neutral** synthetic study
used to render the gallery example graphs. The [image example](https://github.com/Jay2owe/PyFLASH/blob/master/docs/wiki/examples/image_examples.py) generates two artificial microscopy fields. The [model examples](https://github.com/Jay2owe/PyFLASH/blob/master/docs/wiki/examples/model_examples.py) reuse the synthetic study for coefficient and correlation plots. Download the [source archive](https://github.com/Jay2owe/PyFLASH/archive/refs/heads/master.zip), extract it and start Python in the `docs/wiki/examples` folder.

## Build it

```python
from example_data import build_example_data

ex = build_example_data()          # or build_example_data(fig_path="out") to save figures
exp = ex.experiment                # DataFrameExperiment (summary + .data["Marker1"])
```

## What it contains

| Layer | Shape | Drives |
|---|---|---|
| `ex.summary` | 42 subjects × (group, cohort, 6 marker metrics, `x1`/`x2`/`Signal`, `Acrophase (h)`, `Amplitude`) | bars, matrices, regression, volcano, radar, PCA, forest, group-matrix, 3D scatter, acrophase clock |
| `ex.markers` (`exp.data["Marker1"]`) | 336 objects × (volume, intensity, `XM`/`YM`, coloc + combo flags) | histograms, ridgeline, ECDF, pies, combo pies, superplot, locations, coloc UpSet/Sankey |
| `ex.timecourse` | long: `Response` vs `Timepoint` per group | timecourse |
| `ex.cosinor` | long: `Response` vs `ZT` per group | cosinor |

## Design (structure is baked in, not noise)

- **Groups** `A` (control), `B`, `C` with real, differentiated group means.
- **Group-varying correlation** between `Marker1_Count` and `Marker2_Count`
  (r ≈ +0.86 / +0.19 / −0.86 across A/B/C) so matrix-difference plots have
  signal.
- **Linear predictors** `x1`, `x2` jointly explain `Signal` (r ≈ 0.65–0.68).
- **24 h circadian rhythm** with group-shifted acrophase (peaks ≈ ZT 6 / 10 / 15)
  and amplitude.
- **Longitudinal growth curve** with group-specific slopes.
- **Colocalisation / combo** rates that rise across groups (0.28 → 0.55 → 0.80).

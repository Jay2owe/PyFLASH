# ObjectIntensityProfiling agent guide

Package version: `0.1.0`

Read-only usage guide generated from the package's public context module.

Structured companion: `ObjectIntensityProfiling_context.json`.

## Reader

```python
from ObjectIntensityProfiling import context; context.read(format='json')
```

## Start (`start`)

```markdown
Measure signal by position in labelled objects. Give profile matching labels and intensity images. Read profiles for individual bins, objects for individual measurements and aggregate for bin means.
```

## Practice (`practice`)

```markdown
Run python -m ObjectIntensityProfiling.agent_cli run demo --output practice in a terminal. Use a fresh folder. Inspect run.json for settings and results. Run python -m ObjectIntensityProfiling.agent_cli replay practice/run.json --output repeated with the same version and unchanged inputs.
```

## Inputs (`inputs`)

```markdown
Use python -m ObjectIntensityProfiling.agent_cli describe to inspect arguments. Use run ACTION --params @settings.json with a JSON object of named arguments. Use grayscale TIFF paths or numeric arrays in YX or ZYX order. Keep input files and receipts private. Preserve calibration and alignment.
```

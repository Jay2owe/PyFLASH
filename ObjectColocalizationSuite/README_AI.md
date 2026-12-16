# ObjectColocalizationSuite agent guide

Package version: `0.1.0`

Read-only usage guide generated from the package's public context module.

Structured companion: `ObjectColocalizationSuite_context.json`.

## Reader

```python
from ObjectColocalizationSuite import context; context.read(format='json')
```

## Start (`start`)

```markdown
Compare two aligned label maps. Give compare images a and b. Read objects for directional results, pairs for associations, curves for spatial summaries and whole for image statistics. Inspect skipped before interpreting missing values.
```

## Practice (`practice`)

```markdown
Run python -m ObjectColocalizationSuite.agent_cli run demo --output practice in a terminal. Use a fresh folder. Inspect run.json for settings and results. Run python -m ObjectColocalizationSuite.agent_cli replay practice/run.json --output repeated with the same version and unchanged inputs.
```

## Inputs (`inputs`)

```markdown
Use python -m ObjectColocalizationSuite.agent_cli describe to inspect arguments. Use run ACTION --params @settings.json with a JSON object of named arguments. Use grayscale TIFF paths or numeric arrays in YX or ZYX order. Keep input files and receipts private. Preserve calibration and alignment.
```

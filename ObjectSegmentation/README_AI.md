# ObjectSegmentation agent guide

Package version: `0.1.2rc1`

Read-only usage guide generated from the package's public context module.

Structured companion: `ObjectSegmentation_context.json`.

## Reader

```python
from ObjectSegmentation import context; context.read(format='json')
```

## Start (`start`)

```markdown
Detect and measure objects or link labels along depth. Use methods to list detectors. Supply image and threshold to segment, or use method otsu. For existing labels use method labels. TrackMate requires Fiji and Java.
```

## Practice (`practice`)

```markdown
Run python -m ObjectSegmentation.agent_cli run demo --output practice in a terminal. Use a fresh folder. Inspect run.json for settings and results. Run python -m ObjectSegmentation.agent_cli replay practice/run.json --output repeated with the same version and unchanged inputs.
```

## Inputs (`inputs`)

```markdown
Use python -m ObjectSegmentation.agent_cli describe to inspect arguments. Use run ACTION --params @settings.json with a JSON object of named arguments. Use grayscale TIFF paths or numeric arrays in YX or ZYX order. Keep input files and receipts private. Preserve calibration and alignment.
```

# MacroBuilder agent guide

Package version: `0.1.2rc1`

Read-only usage guide generated from the package's public context module.

Structured companion: `MacroBuilder_context.json`.

## Reader

```python
from MacroBuilder import context; context.read(format='json')
```

## Start (`start`)

```markdown
Build, translate and replay image recipes. Use commands for preset names and command defaults. Supply image and recipe to apply. The output image preserves the processing dtype.
```

## Practice (`practice`)

```markdown
Run python -m MacroBuilder.agent_cli run demo --output practice in a terminal. Use a fresh folder. Inspect run.json for settings and results. Run python -m MacroBuilder.agent_cli replay practice/run.json --output repeated with the same version and unchanged inputs.
```

## Inputs (`inputs`)

```markdown
Use python -m MacroBuilder.agent_cli describe to inspect arguments. Use run ACTION --params @settings.json with a JSON object of named arguments. Use grayscale TIFF paths or numeric arrays in YX or ZYX order. Keep input files and receipts private. Preserve calibration and alignment.
```

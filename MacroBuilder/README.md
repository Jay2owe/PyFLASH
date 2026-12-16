# MacroBuilder

Build a recipe once and replay it on a plane, a stack or multiple TIFFs. The Python package runs independently of PyFLASH, Fiji and Qt. The optional desktop adds a visual editor.

## Start with a practice stack

Install the editor with `python -m pip install "MacroBuilder-imaging[desktop]==0.1.0"`. Start the editor with `python -m MacroBuilder`. Select a filter and **Add step**. Double-click a step to edit its values and choose **Replace selected**. **Preview to selected point** previews an intermediate output. **Preview full filter** restores the final image. Drag a step to reorder it, or use **Up** and **Down**. Use **+ Add parallel branch** to edit another channel independently. Select a branch and choose **+ Add parallel branch** again for a nested merge. To share a result, select a branch and choose **Reuse an earlier output...**. The source step gets a numbered output. Editing that step changes every branch that uses it. Choose an original channel to disconnect the branch before deleting its source. **Apply branches** checks the links and commits the graph. Consecutive **avg** merges have equal input weights. As in the Java plugin, **and** uses the minimum and **or** uses the maximum. Export always runs the entire recipe. Compare original and processed ranges before interpreting contrast.

When an existing ImageJ window shares the Python process through JPype, **Fiji commands...** lists the current menu. Search for a filter and choose **Select filter** to edit its native settings. Fiji-only commands remain visible for reference. The editor reads the menu without starting Java, opening Fiji or running third-party plugins. A separate Fiji process has its own menu and cannot be inspected by this route.

## Python

```python
from MacroBuilder import Macro, demo_data, run_pipeline

image = demo_data()
recipe = Macro().gaussian(sigma=1).threshold(value=65).fill_holes()
smooth = recipe.run(image, until=1)
mask = recipe.run(image)
print(mask.shape, mask.dtype, mask.sum())
print(recipe.steps[0].name, dict(recipe.steps[0].params))
print(recipe.to_python())
recipe.save("particles.json")
processed = run_pipeline({"sample": image}, "particles.json", output="processed")
print(processed["sample"].shape)
```

The input uses YX or ZYX axes. `Macro.discover()` lists parameters and defaults, `Macro.presets()` lists recipes. Builder calls return new recipes. A step exposes its command name, parameters, channel and optional nested recipe. `recipe.combine("marker", operation="mask", branch=Macro().threshold(value=5))` reads the original marker supplied via `channels={"marker": marker}`. For a batch, pass a channel dictionary per sample key. Use `@input` to branch from the original image. Merge with add, subtract, multiply, minimum, maximum or mask. Keep images on the same grid.

## Process files without a window

```bash
macro-run --list
macro-run --preset "Intensity" --output filtered a.tif b.tif
macro-run --recipe particles.json --output masks a.tif b.tif
```

Each new folder contains processed TIFFs, a JSON recipe and Python code defining the recipe. Preserve the source images for raw intensity measurement and calibration. Standalone TIFF export records axes. PyFLASH field batch export also records physical spacing. Existing outputs are protected.

## ImageJ import

Use **Load** for a JSON recipe or a text file ending in .ijm. `Macro.from_imagej(text)` translates literal supported filter calls, one per line, and explicit threshold-to-mask sequences. Imported operations apply to the whole stack. No external scripts run. ImageJ display scaling, active windows, arbitrary loops, user functions, third-party plugins and all ImageJ-specific rounding rules are outside this translator. Compare masks and intensities on known images before changing an established analysis.

## Run without a viewer

Install with `python -m pip install MacroBuilder-imaging`. From a terminal, try the synthetic example, then repeat it in a new folder.

```bash
python -m MacroBuilder.agent_cli describe
python -m MacroBuilder.agent_cli run demo --output practice
python -m MacroBuilder.agent_cli replay practice/run.json --output repeated
```

Use `python -m MacroBuilder.agent_cli inspect demo` to check arguments and `python -m MacroBuilder.agent_cli script demo` to preview the Python call without writing anything. Read `run.json` for results and settings. Keep the original inputs unchanged for replay. Use `--params @settings.json` to pass named arguments. Existing directories are refused.

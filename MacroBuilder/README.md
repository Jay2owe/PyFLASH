# MacroBuilder

Try a filter before adding it, save a range of steps in Groups and reuse it on a selected branch. Exports use the committed recipe.

Build a recipe once and replay it on a plane, a stack or multiple TIFFs. The Python package runs independently of PyFLASH, Fiji and Qt. The optional desktop adds a visual editor.

## Start with a practice stack

Install the editor with `python -m pip install "MacroBuilder-imaging[desktop]==0.1.1"`. Start the editor with `python -m MacroBuilder`. The home screen opens with a practice stack. Choose **Build Macro**.

Select a filter and choose **Add step**. Double-click a step, change its values in **Filters** and choose **Replace selected**. Drag a step onto a card, between cards or below the last step. The blue line shows where it will land. Press **Esc** before releasing to cancel. Drop it in another branch to move it there. **Up** and **Down** move the selected step within its branch. Use **Ctrl+Z** to undo and **Ctrl+Shift+Z** to redo.

**+ Add parallel branch** creates a second line beside the selected branch. Choose **+ Add step** at the end of a branch to apply the selected filter there. Double-click its title to rename it, or double-click the merge card to change the channel or operation. Choose **Edit graph...** to reuse a numbered output from an earlier step. A source edit updates every linked branch. Select an original channel to disconnect a branch before deleting its source. **Apply branches** checks the links and commits the graph. Consecutive **avg** merges give equal weight to each input. **and** uses the minimum and **or** uses the maximum.

Select a step in any branch and choose **Create Variations** to compare settings on the entire filter. Right-click a step or merge and choose **Preview to here** or **Preview to merge**. **Preview full filter** returns to the final output. **Large view** shows the original and processed images side by side on the same slice. **Brightness/Contrast** adjusts the two views independently. **Auto** sets limits from the visible slice. Move through the stack to compare slices at those limits. **Reset** restores the full range of the visible slice. **Grey LUT** switches a TIFF with a colour lookup table to grey and **User LUT** restores the original colours. These display choices leave pixel measurements unchanged. Export always runs the entire recipe.

Choose **Save Macro** to bring the chain back to the home screen. **Save Macro...** there saves it to a new JSON file. **Test Counts** compares thresholds on the processed image. **Apply to macro** adds the selected threshold. **Run as batch...** opens the batch input table, while **Save as batch macro...** creates a reusable Python script taking an input directory and a new output directory.

### Run as batch

1. Select **Folder of loose images**, choose a folder and click **Preview**. **Include subfolders** starts on. The filename regular expression matches the entire filename. Alternatively, select **Container file** and click **List series**. TIFF series open directly. Other microscope containers use the optional Bio-Formats reader.
2. Check the rows to process. **Select none** clears all rows. Changing the source or filter clears the preview. The recipe uses the session's primary channel (C1 by default) and can reference other channels by number. Each time point is filtered separately. Use grayscale images or separate grayscale channels.
3. Choose a parent folder and edit the proposed new output folder if needed. Click **Run**. The new folder contains processed TIFFs, the recipe and `Macro_Builder_Batch_Run.csv`. Subfolders are preserved. Listed series start at 1 in the table and at 0 in the CSV.
4. **Cancel batch** stops after the current operation. Completed images and their log entries stay available. A failed image is logged and the remaining rows continue. Choose a fresh output folder for another run.


Select **Macro Recorder**, search for Gaussian Blur and click **Apply and record**. **Open sample** changes only the preview image. **Start over** restores the starting filter. **Clear all** gives you an empty draft. **Use this filter** accepts the recording. **Cancel** leaves the previous macro intact.

For live Fiji commands, open the Fiji Recorder in Macro mode and choose **Connect Fiji** in Python. Copy the temporary script path, open it in Fiji and click **Run**. Apply filters in Fiji, then choose **Stop Fiji** in Python. Only new, supported commands are translated. The connection uses local temporary files and ends when you disconnect or close the recorder. To import an existing recording, use **Load saved macro...**.

**Open Image/Container** reads grayscale TIFFs and channel stacks. For other microscopy formats install `python -m pip install "MacroBuilder-imaging[desktop,bioformats]"` and set `FIJI_HOME` to the Fiji.app directory or `BIOFORMATS_JAR` to bioformats_package.jar. Select a series and time point when prompted. Choose **Primary channel** in the builder to change the channel used for filtering.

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

Double-click a merge. Under **Inputs**, untick a branch to leave it out while keeping its filters. Tick it again to put it at the end of **Input order**. Select any input, including **Primary result**, and use **Move up** or **Move down**. Keep at least two inputs selected. Read the calculation before choosing **Apply merge**. **Undo** restores the previous selection and order.

For example, put **First** above **Primary result** and untick **Second**. With **subtract**, a First pixel of 12 and a primary pixel of 5 give 7. Reverse the order to get −7. The excluded branch stays visible without a line to the merge.

In Python, `primary_position` on the first included branch counts from 1. Use 0 to leave the primary out. Set `included=False` on a branch to preserve its settings without reading its channel. This example subtracts the primary result from the smoothed reference.

```python
from MacroBuilder import Macro

recipe = (
    Macro().gaussian(sigma=1)
    .combine("C2", operation="subtract", branch=Macro().mean(radius=2),
             branch_name="Reference", primary_position=2)
    .combine("C3", operation="subtract", branch_name="Spare", included=False)
)
recipe.save("ordered.ijm")
```

## Edit a filter in Fiji and Python

Choose **Save Macro...** on the home screen or **Save** in the filter editor. Select **Fiji Macro Builder (*.ijm)**. In Fiji Macro Builder, load the saved macro and choose **Edit Macro**. In Python, **Load** reads the embedded filter lines, channel numbers and merge order. Edits made only to the executable text below the embedded description do not change that description.

```python
from MacroBuilder import Macro

recipe = Macro.preset("Default").combine(
    "C2", operation="subtract", branch=Macro().mean(radius=2), branch_name="Background"
)
recipe.save("background.ijm")
restored = Macro.load("background.ijm")
print(restored.steps[-1].branch_name)  # Background
```

Use channel 1 as the primary image and C2, C3 and higher for additional channels. The example subtracts the smoothed second channel from the filtered first channel. Run the macro on a copy. A single filter line changes the active image directly. A branched macro creates new windows.

The practice filter ends with a cutoff of 65. Save it as **Fiji Macro Builder (*.ijm)** to edit the blur and cutoff in Fiji. A fixed threshold includes both endpoints. Fiji stores foreground as 255 and Python returns a Boolean mask. Use **JSON recipe** if further steps depend on the mask values.

This exchange supports Gaussian blur, rolling background, rank filters, unsharp mask, constant arithmetic, bit-depth conversion, 3D Gaussian blur, 3D median, 3D minimum and ordered Add, Subtract, Difference, Average, Min, Max, AND and OR combinations. AND takes the pixel minimum and OR takes the maximum. Use **JSON recipe** for custom channel names, filters after a merge, nested selections and other commands. Unsupported exports stop before creating a file. Fiji and Python can round or scale pixels differently.

When a branch uses an intermediate result, Fiji receives a copy of the filters up to that point. For example, multiply by 2, then add 7 on the main line and 4 on the branch. Adding both lines gives 51 for a starting pixel of 10. In Fiji the two copies of Multiply can be edited independently. Python reconnects them when their channel, shared steps and link identifiers still match. Keep a **JSON recipe** if you want edits to stay linked.

In **Create Macro Variations**, **Copy IJM** copies the displayed variants in order. Paste into the ImageJ macro editor and run one labelled block at a time on fresh copies of the same input. **Save preset** saves only the selected variant.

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

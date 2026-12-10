# Process experiments

**Process** turns the chosen experiment folders and groups into one analysis. It runs in the
background, so you can keep exploring while it works.

- The top line says whether folders and groups are ready, or what is missing.
- **Processing inputs** shows the project name, the root folder, the groups and the settings.
- **Advanced**: **Reprocess cached analysis** ignores a cached copy and reads the experiment files
  again; **Reload microscopy images** reloads images while reprocessing.
- **Process experiments** starts the run.

## While it runs

The sidebar shows the run's progress. **Live processing log** shows what it is doing. A comparison
of analysis choices can be stopped with **Cancel after this cell**; finished cells are kept.

## When it finishes

- **Open completed analysis** opens the result in [Explore](explore.md).
- **Download run script** saves a Python script that repeats the run from the same inputs.
- If it fails, the error is shown and **Download failed run script** keeps the settings that were used.

Save the processed analysis from [Export](export.md) so you can open it again without processing.

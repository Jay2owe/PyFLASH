# Images and locations

The **Images & locations** card on [Plots & pipelines](plots-and-pipelines.md) works only for an
analysis processed with **Import microscopy images** turned on. The simulated example has no images.

- **Browse microscopy images** lays out the imported images by marker, subject and region.
- **View representative images** shows the images chosen to represent each group.
- **Map object locations** plots where each detected object sits; choose the **Experiment** first.

## Choosing representative images

Open **Imported images and representative selections** under the form. It lists the imported images
and a table of the current representative choices. Edit the table, then press
**Apply representative selections**. The choices are saved with the analysis when you save it on
[Export](export.md).

## Measure raw fields in the terminal

Install the imaging tools before running these commands. Open a terminal in an empty working folder. The first command lists the available image commands and recipes. The second measures synthetic fields without an open browser session.

```bash
python -m pip install "PyFLASH-analysis[imaging]"
pyflash-run run PyFLASH.image_actions.commands --output recipes
pyflash-run run PyFLASH.image_actions.measure --output practice
```

Read the settings and numerical tables in `practice/run.json`. Check the exported label images against the original fields. Use a new output directory for each run. To repeat your own measurements, put the path of a saved project in `settings.json` as `{"project_file":"sample.pyflash"}` and pass `--params @settings.json` to the measurement command. A project contains the image data. Keep it private.

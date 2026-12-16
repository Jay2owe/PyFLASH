# Install the imaging preview

The imaging desktop and Python tools use the same image packages. Use the five matching preview wheels in a fresh Python 3.12 environment. Choose a single installation below. Enter commands in a terminal opened in the folder containing the wheels.

## Desktop and Python

```bash
python -m pip install --find-links . "PyFLASH-analysis[desktop]==0.5.0.dev0" MacroBuilder-imaging==0.1.0.dev0 ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
python -m pip check
python -m PyFLASH.imaging
```

The [desktop](imaging-desktop.md) opens with a practice image already loaded. This installation includes FigurePanelBuilder.

## Python without a viewer

```bash
python -m pip install --find-links . "PyFLASH-analysis[imaging]==0.5.0.dev0" MacroBuilder-imaging==0.1.0.dev0 ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
python -m pip check
```

Start with [run_pipeline](native-imaging.md). To build image panels as well, use the panels extra in place of imaging.

## napari

```bash
python -m pip install --find-links . "PyFLASH-analysis[napari]==0.5.0.dev0" MacroBuilder-imaging==0.1.0.dev0 ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
python -m pip check
napari
```

Follow [Review labels](napari.md). The preview uses PySide6. Keep a separate environment if other plugins require a different Qt backend.

## Command-line automation

After installing one of the options above, try the headless practice analysis. It reads the two built-in synthetic channels and saves the results in a new folder.

```bash
pyflash-run describe PyFLASH.image_actions.measure
pyflash-run run PyFLASH.image_actions.measure --output practice-job
```

Open the images subfolder of practice-job for a portable project, six maps, tables and settings. For custom inputs, use a JSON parameter file with the following structure.

```json
{
  "manifest": "samples.csv",
  "channels": ["Nuclei", "Signal"],
  "settings": {"threshold": 100, "measurements": {"profiles": {"bins": 10}}}
}
```

Save this as request.json beside your sample table. Use channel names and a threshold appropriate for your data. The table requires path, subject and condition. Run the command from that folder.

```bash
pyflash-run run PyFLASH.image_actions.measure --params "@request.json" --output measured-job
```

To rerun a saved project, supply only the project_file parameter with its path. Keep the original and choose a new output directory.

## Macro Builder alone

```bash
python -m pip install --find-links . "MacroBuilder-imaging[desktop]==0.1.0.dev0"
python -m MacroBuilder
```

Omit `[desktop]` for scripts. Run `macro-run --list` to inspect the installed operations. See [build a recipe](image-recipes.md).

## Trained models

Use Python 3.12 for the tested preview. Start from an empty environment and use the matching wheels.

```bash
python -m pip install --find-links . "PyFLASH-analysis[desktop,models]==0.5.0.dev0"
python -m pip check
```

This includes StarDist and Cellpose 3. For linked detection install [Fiji with TrackMate](https://imagej.net/plugins/trackmate/) and a matching Java runtime. Set the environment variable `FIJI_HOME` to the Fiji.app directory containing jars and `JAVA_HOME` to the Java installation. No open Fiji window is needed. For example in Windows Command Prompt, adjust these paths to match your installation.

```bat
set "FIJI_HOME=C:\Fiji.app"
set "JAVA_HOME=C:\Java\jdk-21"
python -m PyFLASH.imaging
```

For an existing viewer environment, keep model dependencies separate. Install `ObjectSegmentation[stardist,cellpose]` from the preview wheels in a separate Python 3.12 environment. Set `PYFLASH_MODEL_PYTHON` in the viewer's environment to the absolute path to that environment's Python executable. Install JPype1 in the viewer environment for linked detection. You can also override each family independently with `PYFLASH_STARDIST_PYTHON` or `PYFLASH_CELLPOSE_PYTHON`.

For Cellpose-SAM use a separate environment. The example below runs from the wheel folder on Windows.

```bat
python -m venv sam
sam\Scripts\python -m pip install --find-links . "ObjectSegmentation[sam]==0.1.0.dev0"
set "PYFLASH_SAM_PYTHON=%CD%\sam\Scripts\python.exe"
python -m PyFLASH.imaging
```

Use trusted environments only. First use needs internet access for the selected network. The SAM weights alone are about 1.15 GB. Subsequent runs use the provider cache. Models run on your machine. See [model choices, code and outputs](trained-models.md).

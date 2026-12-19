# Install the imaging tools

The imaging desktop and Python tools use the same image packages. Choose one installation below. Run the commands in a terminal in a fresh Python 3.12 environment.

## Desktop and Python

```bash
python -m pip install "PyFLASH-analysis[desktop]==0.6.1"
python -m pip check
python -m PyFLASH.imaging
```

The [desktop](imaging-desktop.md) opens at FLASH Home. Choose **Use practice images** to load the synthetic dataset. This installation includes FigurePanelBuilder.

## Python without a viewer

```bash
python -m pip install "PyFLASH-analysis[imaging]==0.6.1"
python -m pip check
```

Start with [run_pipeline](native-imaging.md). To build image panels as well, use the panels extra in place of imaging.

## napari

```bash
python -m pip install "PyFLASH-analysis[napari]==0.6.1"
python -m pip check
napari
```

Follow [Review labels](napari.md). The viewer uses PySide6. Keep a separate environment if other plugins require a different Qt backend.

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
python -m pip install "MacroBuilder-imaging[desktop]==0.1.2"
python -m MacroBuilder
```

**Build Macro** opens the visual editor. **Macro Recorder** records native filters on a copy of the selected image. [Follow the practice workflow](imaging-desktop.md#use-the-standalone-macrobuilder).

For microscopy containers such as CZI, LIF and ND2, add the optional Bio-Formats reader. Set `FIJI_HOME` to your Fiji.app directory or `BIOFORMATS_JAR` to bioformats_package.jar. For grayscale TIFFs you can skip this installation.

```bash
python -m pip install "MacroBuilder-imaging[desktop,bioformats]"
```

Omit `[desktop]` for scripts. Run `macro-run --list` to inspect the installed operations. See [build a recipe](image-recipes.md).

## Trained models

Use a clean Python 3.12 environment.

```bash
python -m pip install "PyFLASH-analysis[desktop,models]==0.6.1"
python -m pip check
```

For Java agreement, threshold sensitivity, chance tests and Discovery, install JPype1 with a matching Java runtime. Set `FIJI_HOME` to the Fiji application directory and `PYFLASH_OCS_JAR` to the trusted Object Colocalization Suite plugin file. You can instead use **Methods...** and **Locate plugin...** to select the file for this session. The path is optional when one matching plugin is in the Fiji plugins folder. The checks run on each field in a private Java process. They use the measurement labels, raw channels, current object thresholds and the same drawn region throughout the stack. They leave Fiji unchanged. Native measurements and **Quick look** run independently.

The models extra includes StarDist and Cellpose 3. For linked detection install [Fiji with TrackMate](https://imagej.net/plugins/trackmate/) and a matching Java runtime. Set the environment variable `FIJI_HOME` to the Fiji.app directory containing jars and `JAVA_HOME` to the Java installation. No open Fiji window is needed. For example in Windows Command Prompt, adjust these paths to match your installation.

```bat
set "FIJI_HOME=C:\Fiji.app"
set "JAVA_HOME=C:\Java\jdk-21"
python -m PyFLASH.imaging
```

For an existing viewer environment, keep model dependencies separate. Install `ObjectSegmentation[stardist,cellpose]` in a separate Python 3.12 environment. Set `PYFLASH_MODEL_PYTHON` in the viewer's environment to the absolute path to that environment's Python executable. Install JPype1 in the viewer environment for linked detection. You can also override each family independently with `PYFLASH_STARDIST_PYTHON` or `PYFLASH_CELLPOSE_PYTHON`.

For Cellpose-SAM use a separate environment. The example below runs on Windows.

```bat
python -m venv sam
sam\Scripts\python -m pip install "ObjectSegmentation[sam]==0.1.2"
set "PYFLASH_SAM_PYTHON=%CD%\sam\Scripts\python.exe"
python -m PyFLASH.imaging
```

Use trusted environments only. First use needs internet access for the selected network. The SAM weights alone are about 1.15 GB. Subsequent runs use the provider cache. Models run on your machine. See [model choices, code and outputs](trained-models.md).

## StarDist3D training

The training dialog uses the StarDist3D workflow supplied with the Fiji 3D Objects Counter StarDist plugin. Install that plugin and initialise its CPU training environment first. The desktop looks for its JAR in the configured Fiji plugins directory and for the Appose environment named `oc3d-stardist3d-cpu`. You can instead set `PYFLASH_STARDIST3D_HOME` to a trusted plugin JAR or the directory containing `oc3d_stardist3d`. The path can also be registered in `stardist3d-home.txt` beside the existing Fiji path in the Python installation. Set `PYFLASH_STARDIST3D_PYTHON` to the workflow's Python interpreter when the environment is in another location. Training and custom-model inference run in that environment as separate processes. The standard pretrained model remains available independently.

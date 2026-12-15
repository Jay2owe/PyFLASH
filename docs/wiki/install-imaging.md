# Install the imaging preview

The imaging desktop and Python tools use the same image packages. Use the four matching preview wheels in a fresh Python 3.12 environment. Choose a single installation below. Enter commands in a terminal opened in the folder containing the wheels.

## Desktop and Python

```bash
python -m pip install --find-links . "PyFLASH-analysis[desktop]==0.5.0.dev0" ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
python -m pip check
python -m PyFLASH.imaging
```

The [desktop](imaging-desktop.md) opens with a practice image already loaded. This installation includes FigurePanelBuilder.

## Python without a viewer

```bash
python -m pip install --find-links . "PyFLASH-analysis[imaging]==0.5.0.dev0" ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
python -m pip check
```

Start with [run_pipeline](native-imaging.md). To build image panels as well, use the panels extra in place of imaging.

## napari

```bash
python -m pip install --find-links . "PyFLASH-analysis[napari]==0.5.0.dev0" ObjectSegmentation==0.1.0.dev0 ObjectIntensityProfiling==0.1.0.dev0 ObjectColocalizationSuite==0.1.0.dev0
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

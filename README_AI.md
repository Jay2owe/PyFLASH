# PyFLASH agent context

This is the portable, read-only orientation guide for the PyFLASH Python package.

Package version: `0.6.1rc1`

Use this file when an agent cannot import the package or run its local command-line interface (CLI). The structured companion is [`pyflash_context.json`](pyflash_context.json).

## Public context interface

```python
from PyFLASH import context
context.read(format='json')
context.read('plotting', format='json')
context.search('missing column')
```

Non-CLI clients should read the relevant topic below or the structured JSON bundle. These artifacts explain usage; they do not execute plots or expose user data.

## Topic index

- `overview` - Choose a PyFLASH workflow
- `data` - Load and describe experiment data
- `plotting` - Choose a registered plot
- `analysis` - Run a statistical or pipeline analysis
- `outputs` - Read and preserve outputs
- `control` - Use the shared API, command line and browser controls
- `troubleshooting` - Diagnose a rejected or unexpected call
- `imaging` - Measure raw images or reviewed label maps

## Topics

### Choose a PyFLASH workflow

Topic key: `overview`

````text
PyFLASH 0.6.1rc1 - Choose a PyFLASH workflow

PyFLASH is a Python package for turning microscopy experiment data into analysed tables and figures. Its public plotting and analysis functions are the callable surface. The package's live plot registry is `PyFLASH.spec.PLOT_REGISTRY`; the agent runner resolves those names and returns JSON plus an equivalent script. Start by identifying the batch, the question, and the output folder.

## Summarise a measurement by group

Run this in a Python script or notebook. Omit `output_csv` to work in memory. Choose a new filename for each run.

```python
import PyFLASH as flash

result = flash.run_group_summary_pipeline(
    flash.demo_data(), measurement="Signal_MeanIntensity",
    group_col="Condition", subject_col="AnimalName",
    output_csv="groups.csv",
)
df = result.to_dataframe()
print(df)
```

Each animal contributes one mean per condition, even if you measured it repeatedly. Expect six animals per group and means near 40.9 and 51.9. The columns n, mean and sd give the subject count, mean and sample standard deviation. This is a descriptive summary. Use group_comparison for statistical testing.

## Practice with synthetic data

Compare two groups in a Python script or a notebook code cell. This example runs offline and leaves your files unchanged.

```python
import PyFLASH as flash

samples = flash.demo_data()
experiment = flash.from_dataframe(
    samples, group_col="Condition", subject_col="AnimalName",
    comparisons=[("A", "B")],
)
df = experiment.to_dataframe()
means = df.groupby("Condition")["Signal_MeanIntensity"].mean()
print(means)
```

The table has 12 synthetic subjects, six each in groups A and B. Each value is a subject's mean signal intensity. The group B mean is about 11 units higher. Replace the practice table with your own DataFrame using the same column names.

````

### Load and describe experiment data

Topic key: `data`

```text
PyFLASH 0.6.1rc1 - Load and describe experiment data

A normal workflow starts from a `Batch` created with `PyFLASH.create_batch(...)` or loaded with `PyFLASH.load_state(...)`. Keep the input state unchanged while exploring a plot. For a new request, identify the batch path, its conditions and the grouping or filtering needed; do not guess column names when `data_overview` or the runner's live descriptions can establish them.
```

### Choose a registered plot

Topic key: `plotting`

```text
PyFLASH 0.6.1rc1 - Choose a registered plot

Use the `/pyflash` control skill or its runner to discover registered aliases and inspect their live signatures. The runner accepts an action name plus JSON parameters; it can produce SVG outputs and PNG previews. Prefer a registered plot whose name and reference entry match the question. Shared parameters such as filters, markers, grouping and output location retain the same meaning across plots.
```

### Run a statistical or pipeline analysis

Topic key: `analysis`

```text
PyFLASH 0.6.1rc1 - Run a statistical or pipeline analysis

PyFLASH exposes pipeline and modelling callables such as `data_overview`, `correlation`, `adjusted_correlation`, `linear_model`, and `rhythm`. Choose the analysis from the scientific question, preserve the returned evidence and inspect missing or unsupported estimates. The action layer is the stable boundary for agent calls; it does not replace the package's statistical definitions.
```

### Read and preserve outputs

Topic key: `outputs`

````text
PyFLASH 0.6.1rc1 - Read and preserve outputs

Write outputs under the request's explicit result root. A successful runner response includes structured results, output paths when applicable, provenance or run metadata, and an `equivalent_script`. Treat the script and recorded inputs as part of the result so another agent can reproduce the call. A preview is for inspection; the SVG or data artifact is the durable output.

## Export subject measurements

After creating or loading a batch, run this in the same Python session.

```python
df = batch.to_dataframe()
print(df.head())
batch.to_csv("subjects.csv")
print(list(batch.summaries))
```

Each row is one subject in one region. Match subjects using `AnimalName` and check `region` before combining rows. Measurements from multiple regions of one animal belong to the same animal. To keep just one region, use its exact name, for example `batch.to_dataframe(region="SCN")`. A marker table also supports `table.to_dataframe()` and `table.to_csv("marker.csv")`.
````

### Use the shared API, command line and browser controls

Topic key: `control`

```text
PyFLASH 0.6.1rc1 - Use the shared API, command line and browser controls

`pyflash-control describe <action>` reads the same parameter keys, labels, help, units and choices as the browser workbench. `pyflash-control run <action> --input <csv-or-pickle> --params <JSON> --output <new-folder>` retains input/output hashes, software versions, configuration, code identity and an equivalent standalone script. Source-free helpers omit --input. Plot appearance is a separate --style JSON object; its `presentation` mapping edits ranges, legends, series colours, stroke widths and fonts without changing measurements. Each function's browser appearance and comparison choices are saved with the workspace. `PyFLASH.queue.run_action_grid` streams bounded comparison cells, verifies content before reuse and keeps immutable failed/retried attempt records. `pyflash-control queue --input <data> --spec <recipe> --progress <progress.json>` resumes verified completed calls and records a new receipt/script for each invocation. Browser failures also retain a replay script and their original error; old completed exports retain their own scripts regardless of the newest job. Use `pyflash-control doctor` or the point-of-use browser repair control to inspect declared optional dependencies.
```

### Diagnose a rejected or unexpected call

Topic key: `troubleshooting`

```text
PyFLASH 0.6.1rc1 - Diagnose a rejected or unexpected call

For an unknown action, run live `discover` and then `describe` the exact alias. For a parameter error, use the live signature and the package reference rather than inventing a spelling. If a figure has the wrong appearance, check the active PyFLASH style, filters, grouping and output metadata before rerunning. A failed call may have created files; inspect the result root before repeating a write.
```

### Measure raw images or reviewed label maps

Topic key: `imaging`

````text
PyFLASH 0.6.1rc1 - Measure raw images or reviewed label maps

Use the optional PyFLASH imaging packages. In Python, run the following offline example.

```python
from PyFLASH import imaging
fields = imaging.demo_data()
result = imaging.run_pipeline(fields, threshold=100)
print(result.objects, result.fields, result.summary)
```

Expect 17 objects across six fields and four subjects. Read result.table_names and call result.to_dataframe(name) to inspect a table. The summary gives each field equal weight within a subject and condition. Preserve text identifiers.

For agent control call PyFLASH.image_actions.commands for recipes and PyFLASH.image_actions.measure for the practice run. Supply a saved project_file alone, or manifest, channels and settings together for external images. In settings, choose detection and signal by name, and specify a threshold or an automatic method. For linked StarDist detections inspect the selected model options and configure Fiji for TrackMate. For independent JSON actions use python -m followed by MacroBuilder.agent_cli, ObjectSegmentation.agent_cli, ObjectIntensityProfiling.agent_cli or ObjectColocalizationSuite.agent_cli and describe. Use a new destination. Project files contain raw data. Keep them private.

For an intensity-only analysis use imaging.intensity_only(fields, "Signal"). Use imaging.launch() only when a graphical session is requested. Keep measurements independent of plot rendering.
````

## Machine-readable metadata

The JSON companion contains the package version, reader contract and every public topic. It is read-only orientation data.

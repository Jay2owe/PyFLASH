"""Small offline public usage guide for PyFLASH."""

from __future__ import annotations

import difflib
import re


from . import __version__

_TOPICS = {
    "overview": {
        "title": "Choose a PyFLASH workflow",
        "description": "Orient around the data model, registered plots and reproducible outputs.",
        "keywords": "help start guide plot analysis batch registry runner",
        "content": """PyFLASH is a Python package for turning microscopy experiment data into analysed tables and figures. Its public plotting and analysis functions are the callable surface. The package's live plot registry is `PyFLASH.spec.PLOT_REGISTRY`; the agent runner resolves those names and returns JSON plus an equivalent script. Start by identifying the batch, the question, and the output folder.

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
""",
        "related": ["data", "imaging", "plotting", "analysis", "outputs", "troubleshooting"],
    },
    "data": {
        "title": "Load and describe experiment data",
        "description": "Use the Batch and Experiment objects or a saved state as the input boundary.",
        "keywords": "batch pickle load_state create_batch conditions markers dataframe input",
        "content": """A normal workflow starts from a `Batch` created with `PyFLASH.create_batch(...)` or loaded with `PyFLASH.load_state(...)`. Keep the input state unchanged while exploring a plot. For a new request, identify the batch path, its conditions and the grouping or filtering needed; do not guess column names when `data_overview` or the runner's live descriptions can establish them.""",
        "related": ["overview", "plotting", "analysis"],
    },
    "plotting": {
        "title": "Choose a registered plot",
        "description": "Map the biological comparison to a registered plotting action and its arguments.",
        "keywords": "bar scatter violin box superplot heatmap regression rhythm group comparison filter",
        "content": """Use the `/pyflash` control skill or its runner to discover registered aliases and inspect their live signatures. The runner accepts an action name plus JSON parameters; it can produce SVG outputs and PNG previews. Prefer a registered plot whose name and reference entry match the question. Shared parameters such as filters, markers, grouping and output location retain the same meaning across plots.""",
        "related": ["data", "outputs", "troubleshooting"],
    },
    "analysis": {
        "title": "Run a statistical or pipeline analysis",
        "description": "Use the pipeline and modelling functions when the request is more than a figure.",
        "keywords": "pipeline modelling correlation adjusted linear model rhythm statistics fit",
        "content": """PyFLASH exposes pipeline and modelling callables such as `data_overview`, `correlation`, `adjusted_correlation`, `linear_model`, and `rhythm`. Choose the analysis from the scientific question, preserve the returned evidence and inspect missing or unsupported estimates. The action layer is the stable boundary for agent calls; it does not replace the package's statistical definitions.""",
        "related": ["overview", "data", "outputs"],
    },
    "outputs": {
        "title": "Read and preserve outputs",
        "description": "Keep figure files, provenance and result metadata together.",
        "keywords": "SVG PNG preview result provenance artifact publication save Results equivalent script",
        "content": """Write outputs under the request's explicit result root. A successful runner response includes structured results, output paths when applicable, provenance or run metadata, and an `equivalent_script`. Treat the script and recorded inputs as part of the result so another agent can reproduce the call. A preview is for inspection; the SVG or data artifact is the durable output.

## Export subject measurements

After creating or loading a batch, run this in the same Python session.

```python
df = batch.to_dataframe()
print(df.head())
batch.to_csv("subjects.csv")
print(list(batch.summaries))
```

Each row is one subject in one region. Match subjects using `AnimalName` and check `region` before combining rows. Measurements from multiple regions of one animal belong to the same animal. To keep just one region, use its exact name, for example `batch.to_dataframe(region="SCN")`. A marker table also supports `table.to_dataframe()` and `table.to_csv("marker.csv")`.""",
        "related": ["plotting", "analysis", "troubleshooting"],
    },
    "control": {
        "title": "Use the shared API, command line and browser controls",
        "description": "Inspect exact controls, compare parameter choices, and replay retained run receipts.",
        "keywords": "CLI pyflash-control describe run queue grid sweep resume style appearance dependencies receipt replay failed",
        "content": """`pyflash-control describe <action>` reads the same parameter keys, labels, help, units and choices as the browser workbench. `pyflash-control run <action> --input <csv-or-pickle> --params <JSON> --output <new-folder>` retains input/output hashes, software versions, configuration, code identity and an equivalent standalone script. Source-free helpers omit --input. Plot appearance is a separate --style JSON object; its `presentation` mapping edits ranges, legends, series colours, stroke widths and fonts without changing measurements. Each function's browser appearance and comparison choices are saved with the workspace. `PyFLASH.queue.run_action_grid` streams bounded comparison cells, verifies content before reuse and keeps immutable failed/retried attempt records. `pyflash-control queue --input <data> --spec <recipe> --progress <progress.json>` resumes verified completed calls and records a new receipt/script for each invocation. Browser failures also retain a replay script and their original error; old completed exports retain their own scripts regardless of the newest job. Use `pyflash-control doctor` or the point-of-use browser repair control to inspect declared optional dependencies.""",
        "related": ["data", "plotting", "outputs", "troubleshooting"],
    },
    "troubleshooting": {
        "title": "Diagnose a rejected or unexpected call",
        "description": "Use live discovery, descriptions and returned errors before retrying.",
        "keywords": "error unknown action bad parameters missing column style dependency failed retry",
        "content": """For an unknown action, run live `discover` and then `describe` the exact alias. For a parameter error, use the live signature and the package reference rather than inventing a spelling. If a figure has the wrong appearance, check the active PyFLASH style, filters, grouping and output metadata before rerunning. A failed call may have created files; inspect the result root before repeating a write.""",
        "related": ["plotting", "analysis", "outputs"],
    },
    "imaging": {
        "related": ["data", "analysis", "outputs"],
        "title": "Measure raw images or reviewed label maps",
        "description": "Count objects, measure intensity, compare spatial patterns and replay projects.",
        "keywords": "microscopy image TIFF labels imaging macro napari segmentation profile",
        "content": """Use the optional PyFLASH imaging packages. In Python, run the following offline example.

```python
from PyFLASH import imaging
fields = imaging.demo_data()
result = imaging.run_pipeline(fields, threshold=100)
print(result.objects, result.fields, result.summary)
```

Expect 17 objects across six fields and four subjects. Read result.table_names and call result.to_dataframe(name) to inspect a table. The summary gives each field equal weight within a subject and condition. Preserve text identifiers.

For agent control call PyFLASH.image_actions.commands for recipes and PyFLASH.image_actions.measure for the practice run. Supply a saved project_file alone, or manifest, channels and settings together for external images. In settings, choose detection and signal by name, and specify a threshold or an automatic method. For linked StarDist detections inspect the selected model options and configure Fiji for TrackMate. For independent JSON actions use python -m followed by MacroBuilder.agent_cli, ObjectSegmentation.agent_cli, ObjectIntensityProfiling.agent_cli or ObjectColocalizationSuite.agent_cli and describe. Use a new destination. Project files contain raw data. Keep them private.

For an intensity-only analysis use imaging.intensity_only(fields, "Signal"). Use imaging.launch() only when a graphical session is requested. Keep measurements independent of plot rendering.""",
    },

}


def topics() -> tuple[str, ...]:
    """Return the public topic keys in their documented order."""
    return tuple(_TOPICS)


def _error(message: str, topic=None, suggestions=()) -> dict:
    return {"ok": False, "version": __version__, "topic": topic if isinstance(topic, str) else None,
            "error": message, "suggestions": list(suggestions), "available": list(_TOPICS)}


def read(topic: str = "overview", *, format: str = "text") -> str | dict:
    """Read a public usage topic as text or a JSON-clean record."""
    if format not in ("text", "json"):
        result = _error("format must be 'text' or 'json'.", topic)
    elif not isinstance(topic, str) or topic.casefold() not in _TOPICS:
        key = topic.casefold() if isinstance(topic, str) else topic
        result = _error(f"Unknown topic {key!r}.", key,
                        difflib.get_close_matches(key, _TOPICS, n=3) if isinstance(key, str) else ())
    else:
        key = topic.casefold()
        item = _TOPICS[key]
        result = {"ok": True, "version": __version__, "topic": key,
                  "title": item["title"], "description": item["description"],
                  "content": f"PyFLASH {__version__} - {item['title']}\n\n{item['content']}",
                  "prerequisites": [], "related": list(item["related"])}
        if key == "overview":
            result["topics"] = [{"topic": name, "title": value["title"],
                                 "description": value["description"]}
                                for name, value in _TOPICS.items()]
    return result if format == "json" else (result["content"] if result["ok"]
                                             else result["error"] + " Available: " + ", ".join(result["available"]))


def search(query: str, *, limit: int = 5) -> dict:
    """Find topics by task, argument, output or error wording."""
    if not isinstance(query, str) or not query.strip() or isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return {**_error("query must be non-empty and limit must be a positive integer."), "results": []}
    words = set(re.findall(r"[\w]+", query.casefold()))
    ranked = []
    for key, item in _TOPICS.items():
        terms = set(re.findall(r"[\w]+", (key + " " + item["title"] + " " + item["description"] + " " + item["keywords"] + " " + item["content"]).casefold()))
        matches = sorted(words & terms)
        if matches:
            ranked.append((len(matches), key, {"topic": key, "title": item["title"],
                                               "description": item["description"],
                                               "relevance": "Matches: " + ", ".join(matches)}))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    return {"ok": True, "version": __version__, "query": query,
            "results": [row[2] for row in ranked[:limit]], "total": len(ranked),
            "truncated": len(ranked) > limit}

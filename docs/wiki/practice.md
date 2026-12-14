# run_group_summary_pipeline() - Summarise a measurement by group

<!-- function: run_group_summary_pipeline -->

## Overview

Calculate a mean for each subject within each condition, then summarise those means across subjects.

## Quick example

```python
import PyFLASH as flash

samples = flash.demo_data()
result = flash.run_group_summary_pipeline(samples, measurement="Signal_MeanIntensity")
print(result.to_dataframe())
```

Expect six subjects per group and means near 40.90 and 51.89.

## Syntax

```text
flash.run_group_summary_pipeline(samples, *, measurement, group_col="Condition",
                                 subject_col="AnimalName", output_csv=None)
```

## Parameters

`samples` is the observation table. `measurement` names a finite numeric column. `group_col` identifies the condition and `subject_col` identifies the independent subject. `output_csv` takes a new file path or `None` for memory only.

## Returns

`DataFrameTable` holds the measurement name in `result.name` and a pandas DataFrame in `result.df`. Each row contains the group label, number of subjects (`n`), average (`mean`) and sample standard deviation (`sd`). Use `to_dataframe()` for a working copy and `to_csv()` for a file.

## Accessing results

```python
print(result.name)
df = result.to_dataframe()
print(df.loc[df["Condition"] == "B", ["n", "mean", "sd"]])
print(df.set_index("Condition").at["B", "mean"])
```

## Worked examples

Calculate the difference between group means. The expected difference is about 11 intensity units.

```python
means = df.set_index("Condition")["mean"]
print(means["B"] - means["A"])
```

## Visualisation

```python
import PyFLASH.plotting as plots

experiment = flash.from_dataframe(samples, group_col="Condition",
    subject_col="AnimalName", comparisons=[("A", "B")])
plots.plot_mean_bars(experiment, filtered_columns=["Signal_MeanIntensity"], save=True)
```

![Mean signal and subjects in groups A and B](gallery/images/practice-means.svg)

[Open the full-size figure](gallery/images/practice-means.svg)

The demo has one row per subject. Use the original measurements for the points. Use `points=False` to hide them. [Bar chart settings](functions/plot_mean_bars.md).

## Exporting results

```python
result.to_csv("groups.csv")
```

## Interpretation

The average describes subjects. A difference between averages alone does not establish statistical significance.

## Common problems

Check the three column names, missing identifiers and nonfinite measurements. A group with only one subject has no sample standard deviation.

## Related functions

[Experiment objects](object-model.md) / [Compare groups](functions/group_comparison.md)

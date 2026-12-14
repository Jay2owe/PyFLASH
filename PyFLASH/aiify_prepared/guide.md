# Verified workspace shortcut

Use `workspace.overview` to read PyFLASH's real native state. It is read-only. Existing action registries and the shared browser bridge perform the actual work; this shortcut does not replace scientific methods, confirmations or task ownership. Inspect existing jobs before starting another.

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

## Export subject measurements

After creating or loading a batch, run this in the same Python session.

```python
df = batch.to_dataframe()
print(df.head())
batch.to_csv("subjects.csv")
print(list(batch.summaries))
```

Each row is one subject in one region. Match subjects using `AnimalName` and check `region` before combining rows. Measurements from multiple regions of one animal belong to the same animal. To keep just one region, use its exact name, for example `batch.to_dataframe(region="SCN")`. A marker table also supports `table.to_dataframe()` and `table.to_csv("marker.csv")`.

Use the completed Python result when available. Check the installed version supports these methods before suggesting them. For a runner response use the documented action fields. Do not repeat a completed analysis just to export it.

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

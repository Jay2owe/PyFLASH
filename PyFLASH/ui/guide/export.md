# Export results

**Export** saves what you have, in three forms. Each one runs in the background.

## Measurements (CSV)

**Prepare region summary** builds a CSV of every subject's measurements for the chosen region. When it
is ready, **Download region summary** saves it and **Download result script** saves the Python script
that builds the same table.

## Excel workbooks

Available for analyses processed from FLASH folders (a subject table gives CSV only).

- Tick the workbooks to make: **Summary**, **Per-object data**, **Behaviour**.
- **Workbook filters and names**: for each workbook, **Include matching columns** and **Exclude
  matching columns** take comma-separated patterns, and **File name** sets the name.
- **Workbook destination**: the folder to write to; blank uses the analysis's export folder.
- **Export selected workbooks** writes them. **Workbook export log** shows what was written.

## Save the analysis

**Analysis file** is where to save, as a `.pkl` file; **Save analysis** writes it, including the
representative image choices. Open it again from [Workspace](open-data.md) without processing.

**Export package reference** lists the package's export functions with their help.

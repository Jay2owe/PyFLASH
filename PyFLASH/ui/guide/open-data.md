# Open your data

Everything starts on **Workspace**. Paste one location into the box at the top, or press **Browse** to
choose a folder. PyFLASH reads it and shows only the controls that location needs.

| You give it | PyFLASH shows |
|---|---|
| A folder of FLASH experiments, or one experiment folder | A table of experiments to tick, a table of group codes to name, and **Process** |
| A saved analysis (`.pkl`) | **Open analysis** |
| A subject table (`.csv`, one row per subject) | **Group column**, **Subject column** and **Open table** |
| A saved project setup (`.json`) | **Load setup**, which restores folders and groups without processing |

## Starting from experiment folders

- **Process** column: tick the experiments to include. Folders that are not ready say why in **Status**.
- **Groups** table: the letters in the animal names (for example `WT` in `WT1`, `WT2`) are the codes.
  Give each code a group name; leave a name empty to leave that code out.
- **Options**: the analysis name, the object threshold, whether to import microscopy images, where to
  keep a cached copy, and whether to process again even when a cached copy exists.
- **Process N experiments** starts processing in the background. Progress shows in the sidebar; when it
  finishes, **Open completed analysis** opens it in Explore. See [Process experiments](process.md).

## Other ways to open data

The **Other ways to open data** section keeps the older controls:

- **Input**: choose Saved analysis or Subject table, give the **File path** (or **Browse**) and press
  **Open data**. A subject table also needs its **Group column** and **Subject column**.
- **Use simulated example** opens the small example that ships with PyFLASH.
- **Project setup**: name the project, link to [Folders](folders-and-groups.md), load a saved setup
  (**Load project setup**, then **Restore setup**) or **Save project setup** to a `.json` file.

## Also on Workspace

- **Loaded data and provenance**: what is open and where it came from.
- **House aesthetic**: the look of every new figure. See [Figure style and package tools](house-style.md).
- **Installation and optional features**: which optional parts are installed.
- **Other package functions**: the rest of the package's functions, with their help.

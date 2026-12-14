# Create a figure in the app

[Open the app](getting-started/launch-the-ui.md). Go from opening PyFLASH to a saved figure, using the simulated example that ships with it
(12 subjects in two groups, no microscopy images).

1. **Open the example.** On Workspace, open **Other ways to open data** and press
   **Use simulated example**. PyFLASH opens it and moves to Explore.
2. **Look at the measurements.** On Explore, pick a measurement in **Distribution measurement** and two
   in the relationship view. Choose a subject in **Highlight subject** to find it in both views.
3. **Make a figure.** Open **Plots & pipelines**, choose **Bars & subject points**, pick the
   measurements under **Data** and press **Create plot**. The figure appears on the right when the
   background run finishes.
4. **Keep the recipe.** Under the result, **Download equivalent Python script** saves a script that
   makes the same figure again from the same input.
5. **Export.** On Export, press **Prepare region summary**, then **Download region summary** for a CSV
   table of the measurements.

To start from your own experiments instead, open **Workspace** and select your own data. The **Tutorials**
button beside **Help** walks through each of these steps with the controls outlined.

## Example to inspect

![Superplot with synthetic data](gallery/images/plot_superplot.svg){ loading=lazy }

**Superplot.** Compare the individual measurements with the sample summaries. [See the example and settings](functions/plot_superplot.md).

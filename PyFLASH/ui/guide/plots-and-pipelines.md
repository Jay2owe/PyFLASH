# Make plots and run pipelines

**Plots & pipelines** holds every figure and analysis pipeline. The list on the left shows one card per
kind of picture; the right side is the form for the one you chose. (**Figures** and **Images** in the
sidebar open this same page.) The kinds of picture are listed in [Picture types](picture-types.md).

## Make a figure

1. **Choose a picture.** Type in **Find a plot or pipeline**, or pick a **Task**, then press a card.
2. **Plot type.** Some cards hold several related plots; pick one here.
3. **Fill the inputs.** The form asks only for what this picture needs: usually the measurements
   under **Data** and the test or comparison. **Groups** limits it to some groups. The line under the
   form counts the subjects that will be used.
4. **Create plot** (or **Run pipeline**) starts it in the background. You can keep editing; changes
   apply to the next run.
5. **Read the result.** The figure and its tables appear on the right. **Download equivalent Python
   script** saves the exact recipe; **Download complete result table** saves the numbers.

**Reset inputs** returns the form to the package defaults. Completed results stay available.

## More control

- **Advanced**: **Additional settings** adds any other option the function has. **Exact empty
  values** (choose an **Input to clear**, then **Use** and **Apply empty value**) records an
  explicit empty value for saved recipes.
- **Edit appearance** shows the look of this figure; **Additional appearance options** adds more.
  The house look for all figures is on Workspace ([Figure style and package tools](house-style.md)).
- **Inputs and transformations for this run** shows the exact values the next run will use.
- **Function reference** shows the function's own help; **Download call template** gives a Python call
  with the inputs to fill in.

## Compare analysis choices

Under **Advanced**, **Compare analysis choices** runs the same picture several times with different
settings. Choose **Settings to compare**, type the values for each, and press **Compare these
choices**. The grid of results lets you pick an **Outcome to compare**, then a **Choice to use** and
**Use these settings** to copy that choice into the form. **Download complete grid script** saves the
whole comparison.

## Repeat earlier work

- **Saved runs**: pick a **Completed run** and **Reopen this run** to see it again with its exact inputs.
  **Restore this run's inputs** puts a result's inputs back into the form.
- **Run a saved figure specification**: give a **Saved specification file** (or choose one) and
  **Validate and run specification** to make every figure it lists.

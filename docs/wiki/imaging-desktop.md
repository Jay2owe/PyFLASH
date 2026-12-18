# Measure images in the PyFLASH desktop

[Install the imaging tools](install-imaging.md)

## Start with practice data

Read the line below the steps to check which fields, filters, detector and signal you are using. Hover over a step to see its status. After changing settings, choose **Measure all fields** to update the tables. PyFLASH can reuse unchanged filters and labels while measuring a new signal.

Press **F1** for the current step. **Edit → Undo** and **Redo** move between settings. After an interruption, use **Edit → Recover project** to open a recovery copy in another window. Save a named project before closing normally.

Open **PyFLASH Imaging** using the desktop installation's **pyflash-imaging** launcher. Select **Use practice images** in FLASH Home. **Continue** marks the most recent entry. Check the filename and last-opened time to distinguish similar projects. Older entries show **unknown** until you open them again. To reopen a saved analysis, double-click its entry in **Recent projects**, drop a project folder onto the window or select **Open project...**. Right-click an entry to [edit the project](#edit-a-saved-project), rename its label, locate its file or remove it from the list. Removing an entry keeps its file. Choose **+ New project** to review a folder of images, add individual files or open a CSV sample sheet.

![FLASH Home with a saved practice project](imaging-assets/flash-home.png)

Keep the synthetic images selected for this tutorial. In **Images**, choose **Count and measure objects**. Use **Nuclei** to detect objects and **Signal** for fluorescence.

![Select images, task and channels](imaging-assets/inputs.png)

For real measurements choose **Open TIFF** or **Open CSV**. A sample sheet needs path, subject and condition columns. Select each field above the preview and check its channels, depth and spacing. Use **Orient, calibrate or prepare images** for a whole batch. To turn one field, use the orientation buttons while drawing.

## Create a project from folders

1. In **FLASH Home** choose **+ New project → Add folder...**. Nested folders are included. For a file with multiple scenes, check the **Series** number and name, then enter the **Frame** number starting at 1. Hover over a row for dimensions and the available frames. Use **Add files...** for individual images or **Open sample sheet...** if you already have a CSV with path, subject and condition columns.
2. Check the table. For a folder organised as condition, animal and then image, the two enclosing folder names suggest **Condition** and **Animal**. [Select scenes by file or range](#choose-scenes-from-one-file). **Frame** starts at 1. Untick unwanted rows. Use matching channels across the selected images. Region names can differ.
3. Check the animal identifiers, especially leading zeros. **Review next** jumps to a missing animal or condition. Double-click a cell to edit it. To copy a value, select rows, right-click the column and choose **Fill down** or **Fill blanks (from above)**.
4. Set **Output root** to an existing writable folder. Give the project a new name and choose **Save & Open**. The project contains the selected image data. The original files stay in place.

![Six fields from four animals with an extra Treatment column](imaging-assets/project-builder.png)

### Choose scenes from one file

Click the arrow beside the filename to hide or show its scenes. The count beside the file shows how many scenes you selected. A tick on the file means at least one scene is selected.

- Untick the file to clear every scene. Tick it again to include them all.
- Click one scene’s checkbox, then Shift-click another in the same file to change the whole range to the second checkbox’s new state.
- **Review next** opens the file if a selected scene needs an animal or condition. Collapsing a file keeps the current selection.

![One scene selected in the expanded file and three selected in the collapsed file](imaging-assets/series-selection.png)

**Save & Open** stores pixels for the ticked scenes and frames. Unticked rows keep their filenames, identifiers, group labels and notes in the project. Choose **Remove selected** before saving if you also want to leave those details out.

### Bring back an excluded scene

1. In **Recent projects**, right-click the project and choose **Edit project**. In this example, animal `002` is still listed. Only `001` and `003` are included in the analysis.
2. Tick **Position 2**, give the copy a new name and choose **Save & Open**. Select the original `Sections.ome.tif` when prompted. For a row from an older project, the builder may ask for the original project file instead.
3. Confirm the new image selection to start a fresh analysis. The original project still contains two images. The copy includes all three.

![Three named scenes restored in file order with animal 002 unticked and its treatment and notes intact](imaging-assets/restored-scenes.png)

If you no longer have the source, leave the row unticked. You can still work with the images already saved in the project. Older projects cannot recover rows that were never saved.

### Correct group names

Right-click a value in **Condition** or an extra grouping column such as **Treatment**. Changes apply to that column across the draft, including unticked rows and collapsed files.

- **Rename condition value...** replaces every exact match. For example, rename `Control` to `Vehicle`.
- **Merge similar values...** suggests spellings within two letter edits, ignoring case. Choose the spelling to keep or select **Cancel** to skip that group. Short labels such as `A` and `B` may be distinct groups even when the editor suggests combining them.

### Switch projects inside the builder

Choose **Open project...** or drop one `.pyflash` file onto the builder. For a project you have used before, choose **Open recent...**, select its name and press **Open**. Hover over a shortened path to see the full filename.

If the entry says **Missing**, select it and choose **Open**. From Home you can also double-click the entry. PyFLASH checks the same relative path under your current Windows profile, Dropbox and OneDrive folders. If it finds one match, check the full path before choosing **Open**. If several copies match or none is found, choose the file yourself. **Locate...** on Home opens the file picker directly. The recent list updates only after the project opens successfully.

If you have a draft open, choose **No** to keep editing it. **Yes** discards unsaved edits and opens the selected project. Check the project name and rows before saving a new copy.

![A moved project reopened in the builder with the two saved identifiers 01 and 1](imaging-assets/switched-project.png)

### Edit a saved project

1. In **Recent projects**, right-click the project and choose **Edit project**. **Edit name** only changes the label in this list. If the file moved, use **Locate...** to find it.
2. Change the animal, hemisphere, group or notes. **Saved** means the frame comes from the project. To choose another frame, add the original image file.
3. Check **Output root**, give the copy a new name and choose **Save & Open**. Double-click the copy in **Recent projects** to reopen it later.

![Editing the hemisphere and treatment of a saved field alongside five other fields](imaging-assets/edit-project.png)

With the same images, the copy keeps the saved masks, object labels and analysis settings. If you add or remove images, the builder asks before creating a fresh project. **No** returns to editing. **Yes** keeps the selected image data and metadata and leaves out masks, reviewed labels, region sets, landmarks and analysis settings. The original project stays unchanged.

![The edited copy and original project each contain six images, configuration, regions and object labels](imaging-assets/recent-projects.png)

### Read identifiers from filenames

For a filename such as `Control_02_LH.tif`, choose **Infer... → Nth filename token → field**. Set **Field** to **Animal** and **Token** to **2**. Check that **Suggested** shows `02`. Only rows marked **Update** change when you choose **Apply**. **Confirmed** keeps a manual edit or roster value. Use token 1 for Condition or token 3 for Hemisphere. **Save as grammar rule...** saves the current rule for reuse with **Open rule...**.

![Filename preview preserving a corrected identifier and proposing two changes](imaging-assets/project-inference.png)

### Apply several filename rules together

Choose **Edit grammar...** in **New project**. A grammar is a named set of rules. For example, with `M01_Left_Ctrl.tif` and `M02_Right_Drug.tif`, set **Condition** to your main grouping and add these rules to read a separate Treatment column.

| Field | Axis label | Mode | Pattern / Values |
|---|---|---|---|
| Animal | | capture | `(M\d+)` |
| Hemisphere | | alias | `LH=Left; RH=Right` |
| Condition | Treatment | alias | `Control=Ctrl; Drug=Drug` |

1. Enter the Animal rule. **capture** takes the text inside the first pair of parentheses, such as `M02`.
2. Choose **Add rule** for Hemisphere. **alias** replaces a match with the label before the equals sign.
3. Choose **+ add condition axis** and enter `Treatment`. Leave the axis blank instead if the rule should fill the main Condition column.
4. Check the preview. The second filename gives `M02`, `RH` and `Drug`. A confirmed animal name stays as entered. Unticked images stay unchanged. If the preview reports an ambiguous match, narrow the pattern before applying.
5. Choose **OK** to update the table or **Cancel** to discard the suggestions. **Save...** writes a new FLASH grammar file. **Load...** previews a saved grammar before applying it. Use simple capture and alias patterns when moving between Fiji and Python, as the two pattern languages differ.

![Three filename rules and the preview for two checked images](imaging-assets/project-grammar.png)

### Compare the same animals by another grouping

A roster is a spreadsheet with one row per animal. **Export roster...** makes a template. Add a column for each grouping you need, then use **Import roster...** to read a comma-separated or tab-separated file. Here is the roster used for the six fields above.

```csv
Animal,Condition,Treatment
01,A,Drug
1,A,Vehicle
02,B,Drug
2,B,Vehicle
```

Keep the Animal column as text when editing it. Import matches exact identifiers. Duplicate rows stop the import. Check any conflicting cells before replacing them. You can also choose **Add condition axis...** and fill in a grouping in the table.

After measurement, choose **Pipeline → Statistical Analysis**. Set **Condition axis** to **Treatment**, select **MeanIntensity** and choose **Run**. Check for two subjects in each group. This comparison and the following Excel summary use Drug and Vehicle. The original project still groups animals by A and B. Choose **Condition** and run again to switch back.

![Treatment comparison with two animals per group](imaging-assets/project-treatment.png)

## Configure channels and slices

Choose **Pipeline → Set Up Configuration**. Both **Edit setup...** and **Set Up Configuration** open the same screens. Try these settings on the practice images.

1. In **Channel Identity**, give each channel a unique name and choose its colour. Renaming a channel also changes its name in the results.
2. In **Analysis Scope**, tick **Restrict analysis to selected z-slices** to measure part of each stack. Leave it clear for the whole stack.
3. In **Settings Mode**, choose which controls to adjust. Select images manually, sample at random or inspect the brightest and dimmest examples overall or per condition. This choice only limits the previews. **Run** measures every field.
4. In **Z-slice QC**, set **First** to 2 and **Last** to 3. Select **Apply to all** to use both slices across the practice images. For different ranges, choose each image separately. This step only appears when restricting slices.

![Two included slices in the practice stack](imaging-assets/setup-stack.png)

5. In **Quality Check**, switch between channels and move the slice slider. Display limits change the colours only. With **3D Objects Counter+** or **Watershed**, set the detection threshold to 105. Red marks candidate pixels before the minimum size filter. If you deselect all adjustments, this step is skipped.

![Threshold preview on the practice detection channel](imaging-assets/setup-qc.png)

6. In **Review Configuration**, check the ranges and choose **Apply**. Choose **Save project** to keep the applied settings and the original stacks together.

#### Pause setup and come back later

Choose **Cancel** or close the setup window. **Keep Working** returns to this step. **Save & Exit** saves a draft without applying your edits. **Discard Draft & Exit** removes the draft and leaves the applied configuration alone.

![Leave setup with the current quality check still pending](imaging-assets/setup-leave.png)

Open the same unchanged project on this computer and choose **Set Up Configuration** again. Choose **Resume** to return to the saved step. For example, a draft saved during **Quality Check** restores the sampled images, channel, slice and display limits. **Start Over** asks for confirmation before removing the draft.

![Resume the unfinished quality check or start over](imaging-assets/setup-resume.png)

![Resumed practice field on slice 4 with the Signal channel selected](imaging-assets/setup-restored.png)

Practice data and other inputs without a source file keep drafts in the current workspace only. Save the project before starting setup if you need to close the workspace and return later.

The selected slices intersect any region you drew. Image preparation still uses the full stack. Reopen setup and clear the slice restriction to measure every slice again.

## Draw a region on each image

In **Pipeline**, choose **Draw ROIs**. A region of interest (ROI) limits which pixels contribute to measurements.

1. Choose **Create new**, name the set **Left** and select the detection channel. Under **Image Adjustment**, choose **Automatic** to use ImageJ’s 1% contrast stretch, **None** to keep the default range, or **Manual** to enter display limits. These settings leave measured intensities unchanged. If you restricted slices, choose **Selected z-slices** to draw on those planes. **Max projection** shows the brightest value at each pixel over that range. Clear it to inspect one plane. **Grey LUT** switches a coloured channel to grey. **Adjust Brightness/Contrast** changes only the preview.
2. To measure distances as well, select **Draw Line Set** and name your reference line. Choose **Next**. With multiple images, choose **Select all** and **Draw** for this example.
3. Click around the top left object in each practice image. **Undo point** removes the last vertex. **Add region** lets you outline a second area. The yellow areas count as a single combined region for that image. If you enabled a line set, switch to **Reference line** and click at least two points.

![A yellow polygon encloses one object and the blue line marks the reference](imaging-assets/regions-drawn.png)

4. Choose **Next** for each image and **Apply** on the last. With the default counter settings, expect one object per image if you enclosed only the top left object. Select **Line Distance Analysis** to include distances. **Save project** keeps the named sets.

### Rotate or flip a field while drawing

Choose **Rotate left**, **Rotate right**, **Flip horizontal** or **Flip vertical**. Each rotation is 90 degrees. Flips are applied after rotation. Existing outlines and reference lines move with the pixels. **Reset** restores the orientation at the start of this drawing session.

![A quarter turn with a yellow outline and blue line on the green channel, projected over slices 2 to 4](imaging-assets/region-orientation.png)

- **Repeat last** copies the last correction onto this field. **+ Save...** names a correction. Choose its name and **Use preset** to apply it again.
- **All images** applies the current orientation to fields as you first open them. **All LH images** or **All RH images** limits it to the current hemisphere. LH means left hemisphere and RH means right hemisphere.
- **All, mirror L↔R** adds a horizontal flip for the opposite hemisphere. For example, after rotating a left field clockwise, the next right field rotates clockwise and then flips horizontally. Fields with no known side get the rotation without the additional flip. Hemisphere controls require a known side on the current field.
- **This image** ends the rule. Previously visited fields retain their corrections. Return with **Back** to adjust them individually.

Choose **Apply** on the last field, then **Save project** to keep the corrected images and presets. **Cancel** discards this drawing session. The original source files stay unchanged.

### Draw different regions on different channels

On the setup screen enter **Left** with **Nuclei**. Click **Add region** and enter **Right** with **Signal**. Blank rows are skipped. If a name appears twice, only the first row is used, even when the capitalisation differs.

![Two regions with separate drawing channels](imaging-assets/region-channels.png)

Leave **Choose images for each region** checked and choose **Next**. Edit **Region** to record each image’s anatomical label. **Reset to matches** ticks names that match those labels, ignoring capitalisation. Tick other boxes to include an image in more than one region. Choose **Draw**.

![Three images with Left and Right selected for the first, Right for the second and neither for the third](imaging-assets/region-images.png)

In this example, draw Left on the first image, then Right on the first and second images. **Back** revisits a drawing. **Cancel** discards the session. **Apply** keeps both sets. When counting named regions, the third image contributes no rows because it has no drawing in either set.

Intensity measurements for a named set include only images with a drawing in that set. In **Fluorescence Intensity Analysis**, check the region list separately. Both sets are selected by default on a new analysis. A drawing channel controls what you see while outlining the region. Your detection and intensity settings still choose what gets measured.

![The second region drawn on the Signal channel](imaging-assets/region-right.png)

Choose **Append to existing** to add areas or to reactivate a saved set. The picker starts with the images already in that set. Tick a new image to add it. Existing drawings on unticked images stay intact. **Import ROI zip** accepts one unpositioned ImageJ polygon, freehand region or rectangle per image in field order. Keep **Preview ROIs before saving** selected to check the alignment.

### Count and review objects by region

In **Pipeline → 3D Object Analysis → Settings...**, scroll to **Regions**. New sets start selected. Choose **Select all** to measure both sets, or switch off **Right** to count just **Left** as shown here. Choose **Apply** and then **Run**.

![Only Left is selected for object counts](imaging-assets/object-regions.png)

With both sets selected, **Results → Fields** gives one row for each image and region with a drawing. **Summary** averages fields separately for each animal and region. An object in overlapping regions can appear once in each. Adding those counts can therefore count the same object twice.

In **Review**, choose the image and then **Measured region**. In this example the same object lies in two regions named Left and Overlap. Clicking the object in Overlap excludes it there and leaves the Left count unchanged. Save the project to keep the edits.

![Reviewing just the Overlap region of one image](imaging-assets/review-region.png)

In **Statistical Analysis**, choose the object region under **Region and channel** before running a comparison. The Excel summary separates regions within each condition.

### Count objects that touch the boundary

In **Pipeline → 3D Object Analysis → Settings...**, scroll to **Use Centroid ROI Filtering (Classical)**. New desktop analyses keep the whole object when its centre falls inside the region. The centre is the average horizontal and vertical position across the included slices, rounded to the nearest pixel. An object with its centre outside is excluded even when part of it crosses the boundary.

Turn the option off to cut the image at the boundary before detecting objects. Older saved projects keep this behaviour. With either setting, slices outside the selected range are excluded. Whole-region intensity and foreground fraction use only pixels inside the drawn region.

## Run a recipe

Choose **Pipeline** and select a recipe. Each tick includes a stage in **Run**. Click a stage name to open it immediately. Results buttons become available once you have measurements.

| Recipe | Included steps |
|---|---|
| Quick cell count | Draw regions, count objects and combine by subject. |
| Standard 3D + Intensity | Draw regions, make presentation images, measure objects and fluorescence, combine and export to Excel. |
| Full pipeline | Configure, draw regions, make presentation images, measure objects, fluorescence, spatial relationships and line distances, combine, compare groups and export to Excel. |
| Presentation | Make presentation images and open FigurePanelBuilder. |
| Fast Presentable Results | Make presentation images, measure fluorescence, combine, compare groups, export to Excel and open FigurePanelBuilder. |

![Standard 3D and intensity stages ticked in the Pipeline](imaging-assets/pipeline-recipe.png)

1. On the practice data choose **Quick cell count**. Click **Check my data**. A **Review** row flags something to check, such as whole images before drawing. A **Fix** row blocks the run.
2. Close the check, choose **Run** and name the region. Draw a polygon on each field. Choose **Next** between fields and **Apply** on the last.
3. Check the subject assignments and choose **Combine**. Read **Count** in the **Combined** table. Cancelling a step stops subsequent stages. It keeps changes and files already saved.
4. Choose **Last run** to restore the completed selection for these images. **Save selection...** writes the ticked stages to a new JSON file. Use **Open recipe...** to reuse it on another project. Each project keeps its own thresholds and channel settings.

![Data checks for Standard 3D and intensity before regions are drawn](imaging-assets/preflight.png)

### Run the full pipeline with a reference line

Choose **Full pipeline** and click **Run**. Finish **Set Up Configuration** first. Draw a region on each field, then save the presentation images. When the line editor opens, choose **Draw New Line Set**, add at least two points on each image and choose **Apply**. Each detected object gets a distance to its field's line.

Choose **Combine**, run the statistical comparison, close its results and export the workbook. In **Results**, select **Combined** for one row per subject. In this practice run the six fields belong to four subjects. The identifiers `01` and `1` represent different subjects.

![Four rows in the combined results after the full practice workflow](imaging-assets/full-recipe.png)

## Run a selection

![Choose individual measurement stages](imaging-assets/pipeline.png)

The **Pipeline** lists setup, preparation, display, image analysis and results. Tick multiple analyses and choose **Run** to use the same fields and object identifiers. Object analysis is required for profiles, spatial measurements and line distances. With default settings, adding intensity analysis records raw planes for all channels. Selecting intensity alone measures the selected signal channel.

Use **Settings...** beside an analysis to change its controls. The profile and spatial dialogs apply edits on **OK**. **Cancel** leaves their controls unchanged. Spatial settings include translation edge correction and either automatic Costes or manual reference and partner thresholds for the intensity comparison. **View image** returns to the field preview. The task dropdown selects a single workflow and resets the pipeline selection. Save the project to keep its measurement settings. Save the recipe separately to keep all the selected stages.

## Choose what to measure

- **Intensity only** goes straight to measurement. Use the Signal preview to check the raw channel. The planes table gives each slice's sum and mean.
- **Object intensity profiles** uses the measurement channel as **Raw 1**. Choose up to three more distinct raw channels, then choose the object mask or a bounding box. **Box margin** uses pixels on each axis and includes neighbouring signal. Set the radial and angular bins, shells, ring threshold and texture levels. With small objects more bins can be empty.

  ![Profile choices with Nuclei as Raw 2 and the correlation reference](imaging-assets/profile-settings.png)

  To compare signals inside each object, select **Pearson, overlap and Manders**. Choose **Raw 2** as the reference for the example above. In **profile_metrics**, read the Signal row. **MandersM1** gives the fraction of positive Nuclei intensity where Signal exceeds the partner threshold. **MandersM2** gives the fraction of positive Signal intensity where Nuclei exceeds 7. **Curve bins** controls marginal and principal-axis profiles. **Box padding (%)** adds a percentage of the object’s width, height and depth on each side. Entering pixel margins clears percentage padding and vice versa. **Profile normalisation** sets the **Normalized** column. Raw **Mean** stays available. Clear any profile checkbox to leave out that output.

- **Compare two object channels** detects the second channel using its own threshold. For the practice fields enter 10. In **Settings...**, open **Methods...** to select a preset or individual result columns. **Quick look** keeps centroid coincidence and volume overlap. Choose **Object colocalization** or **Intensity colocalization** for agreement and threshold sensitivity. **Spatial arrangement** uses agreement and needs explicit XY radii for the native curves. These three presets and **Discovery - everything** enable the chance test when every field has a drawn region. Discovery classifies methods only with all thirteen methods and all three checks enabled. **Quick look** turns off all checks. Adjust **Shuffles** and **Seed** for the chance test. The volumetric block permutation count is separate. For nonrectangular regions the Java checks use the plugin's own curve summary and radii. The native XY curves are available for complete rectangular images. The checks use the optional Java plugin described in the [installation guide](install-imaging.md). Set distance tolerance, volume overlap, Jaccard index and containment for the pair. Choose whether to include territories. Optional XY radii request planar distance curves over the complete rectangular image. For volumetric comparisons, a positive permutation count enables a block test with the specified seed. In Review the partner outlines are pink and shared outlines are white.
- **Distance to a line** requires a line in each field. Select **Draw line**, click points along the reference and press **Finish**. Change field and repeat.

To restrict measurement, select **Draw region**, click the polygon vertices and press **Finish**. A gold outline marks the boundary. Use **Undo point** to correct it. With drawing mode selected, **Clear** removes the current selection. **Open ROI** reads an ImageJ region. **Save ROI** writes a newly drawn polygon.

## Profile objects from an ImageJ selection or label image

[Download the practice images and outlines](imaging-assets/profile-regions.zip). Extract the outer archive and keep `Cells.zip` intact. In **FLASH Home**, choose **Profile individual images...**.

1. Set **Objects from** to **ROI set file**. Select `Cells.zip` for **Object ROI set**. Each region of interest (ROI) defines one object. The first outline becomes label 1. Later outlines take precedence wherever two overlap.
2. Choose `Right.roi` for **Region ROI set (optional)**. This small rectangle surrounds the centre of the second cell on slice 3. It selects the whole cell for measurement. Leave this field blank to measure both cells.
3. Select `Signal.tif` for **Raw 1** and `Nuclei.tif` for **Raw 2**. To write the tables immediately, tick **Auto-save** and choose a new output directory. If you leave it blank, **Profile settings...** asks you to choose a parent folder.

![ImageJ object and region inputs with two raw channels](imaging-assets/profile-rois.png)

4. Choose **Profile settings...**, keep the defaults and select **Measure**. In **Profiles**, check **Region** and **Label**. Only object 2 should appear. The first radial bin for Signal has a mean intensity of 32.

![The selected object and its radial intensity measurements](imaging-assets/profile-selected.png)

**Aggregate figures** opens after measurement. Switch from **Radial** to **Shell overlap** to compare Nuclei with Signal. This example has one object, so there are no error bars. To reopen the viewer choose **Results → Aggregate figures**.

![Radial curves for object 2](imaging-assets/profile-figure-radial.png)

![Comparing the two channels across three shells](imaging-assets/profile-figure-overlap.png)

[Explore all ten figures with the practice data and plotted values](profile-figures.md).

### Measure without opening tables or figures

Select **Hide result tables** on the image input screen, then choose **Profile settings... → Measure**. The summary shows how many objects were measured. With **Auto-save** on, it also shows where the files were saved.

Choose **View results** to inspect or export the measurements without repeating the run. **Back to inputs** keeps your file selections. If you did not save, **Back to inputs** and **Close** discard the measurements.

![One selected object measured without saving or opening tables](imaging-assets/profile-hidden.png)

### Use an existing segmentation

Repeat the exercise with **Objects from → Label image** and `Labels.tif`. Positive integers identify objects and zero marks the background. The same region selects object 2. Its profile changes because the label image follows the cell through depth, while each oval in `Cells.zip` extends through every slice.

![A label image with the same region and channels](imaging-assets/profile-labels.png)

Use matching single-channel TIFFs and rectangular, oval, polygon, freehand or composite selections. Composite selections can contain curved edges, separate islands and holes. Pixels inside a hole stay unselected. Load spline-fitted polygons, freehand outlines and traced areas directly from ImageJ. The fitted curve determines which pixels belong to the selection. A numbered selection applies to its slice only. With multiple regions an object qualifies if its centre lies inside any one of them. **Save project** retains the selected labels. To change which objects qualify, reopen the original inputs.

### Profile objects from Fiji's ROI Manager

In Fiji, add each object's outline to the ROI Manager. Draw an optional region on the active image. In **Profile individual images...**, choose **ROI set file** under **Objects from**, then **From Fiji...**. [Connect the picker to Fiji](#use-images-already-open-in-fiji).

Choose **ROI Manager** for **Object ROI set** and the image to measure for **Raw 1**. For a subset of objects, choose **Active selection** for the region. Choose **Use selected → Profile settings... → Measure**.

![Two object outlines from the ROI Manager, a separate active selection and one signal image](imaging-assets/profile-live.png)

Each outline becomes one object in manager order. To use a numbered image instead, choose **Label image** before opening the picker.

## Profile a folder of labelled images

[Download two synthetic samples](imaging-assets/profile-practice.zip) and extract all six TIFFs into one folder. Each sample has a label image defining the objects, a measurement image and a second channel called Blue.

1. In **FLASH Home**, choose **Profile a folder batch...**. Beside **Objects**, choose **Browse...** and select the extracted folder. The default patterns pair `A_labels.tif` with `A_raw1.tif` and do the same for B.
2. In **Raw 2**, enter `Blue` and the filename pattern `(.*)_blue\.tif`. The part in parentheses captures the sample name. Leave the raw folders blank to use the labels folder. Choose a new output directory. The example uses the current folder (`.`) and saves to `Results`.

![Label and channel patterns for two raw images per sample](imaging-assets/folder-settings.png)

3. Choose **Preview pairing**. Check that each row belongs to one sample. Hover over a filename for its full path. Choose **Back** to change a pattern. Each selected channel needs exactly one matching image per sample.

![Sample A and B with their label images and two raw channels](imaging-assets/folder-pairs.png)

4. Choose **Profile settings...**. Use **Raw 2** as the correlation reference. Keep 20 radial bins and 50 curve bins. Clear **Save aggregate figures** for tables alone or leave it selected to export the curves too. Choose **Run batch**.

![Saved labels and Blue selected as the reference](imaging-assets/folder-analysis.png)

5. Check the sample count, object count and output folder in **Batch complete**. Choose **View results** to read **Profiles**, or open `profiles.csv` in the results folder. For sample A, object 1, Raw1, the first radial bin has a mean of 31. The next bin contains no samples, so its mean is undefined (`nan`).

![Radial intensity measurements for the first practice object](imaging-assets/folder-results.png)

This shortcut uses each sample name as both image and subject, with one condition called **Folder batch**. For repeated fields from one animal or comparisons between groups, use a sample table with the correct subject and condition for each image.

## Classify objects by intensity profile and texture

1. Open **Settings** for object intensity profiles. With existing label images, check that **Objects from** shows **Saved labels**. Choose the fluorescence image as **Raw 1** and a second channel as **Raw 2**.
2. For the example below, choose **Bounding box**, set **Box padding** to 15% and **Curve bins** to 11. Enable **Principal axis** and **Profile-shape classes**. Choose **Principal major** and three classes to compare how intensity varies along the longest axis.
3. For texture, select **GLCM texture** to measure how often grey levels occur together. This example uses 32 levels and a distance of two pixels. Leave the channel limits blank to use a common range across fields for each channel. Select **Texture classes** and **Save texture class maps** to export an image of the assignments.

![Settings for two channels with saved labels, profile classification and texture enabled](imaging-assets/profile-class-settings.png)

4. Choose **OK**, then **Measure all fields**. Open **Profile_classes** in Results. Read the **Label** and **Channel** together. In this example, label 1 in Signal belongs to profile class 1 and texture class 3. **ProfileDistance** and **TextureDistance** describe how far each measurement lies from its assigned class centre. Class numbers identify groups within a channel and do not rank them.

![Class numbers and distances shown separately for Signal and Marker](imaging-assets/profile-assignments.png)

A missing value (`nan`) means no assignment. Check **Profiles** for empty bins and check **Minimum texture voxels** for small objects. On a single plane the third principal axis has no depth variation, so only its central bin contains samples. Use **Profile_class_means** to compare the normalized curves of assigned objects.

## Compare existing label maps

[Download the five-channel practice set](imaging-assets/colocalization-practice.zip). Extract the outer archive. Each **Cells** image contains four numbered objects. The matching **Signal** image holds the raw intensities.

1. Choose **FLASH Home → Object Colocalization Suite...**. Under **Labels**, choose `Cells-1.tif`, `Cells-2.tif` and `Cells-3.tif`, in that order. Leave **Intensity** blank. Each object keeps its original positive integer identifier. Zero is background.
2. Keep **Python** selected and **Volume overlap** at 30%. Choose **Run**.

![Three labelled images ready for comparison](imaging-assets/suite-input.png)

3. In **spatial**, read **Source Channel**, **Target Channel** and **Label** together. Object 1 in Cells-1 shares 56 of its 64 pixels with object 11 in Cells-2. **VolumeOverlap** is 87.5%, so **OverlapPass** is true. The **pairs** table lists each overlapping pair separately.

![Object identifiers and shared pixels in the spatial table](imaging-assets/suite-objects.png)

4. Switch to **summary**. Each row describes one direction. The centroid coincidence column (`cpc % Coincident`) shows the percentage of source centres inside a target object. All four Cells-1 centres lie inside Cells-2 objects. Only three of the four Cells-2 centres lie inside Cells-1 objects. The reverse direction therefore reads 75%.

![Six directed comparisons for three channels](imaging-assets/suite-summary.png)

### Check the distance units

Read **Channel 1** beside **Show result tables** before setting **Distance tolerance** or **XY radii**. The practice maps use pixels (px). A calibrated image shows the width (X), height (Y) and, for a stack, slice spacing (Z) in micrometres (µm).

In this example, one pixel spans 0.25 µm along X and 0.5 µm along Y. Enter **5** for a distance of 5 µm. If you see **No calibration**, the same value means five pixels. If the calibration changes before **Run**, check the new units and adjust your distances before running again.

![A stack with 0.25 µm X spacing, 0.5 µm Y spacing and 2 µm between slices](imaging-assets/suite-spacing.png)

### Change methods or add channels

Choose **Back** to keep your inputs. Add `Cells-4.tif` and `Cells-5.tif` to compare all five channels. Choose **Methods... → Object colocalization → OK** to add distance, bounding box, containment and Jaccard/Dice measurements. Adjust the enabled thresholds and run again. The five practice channels produce 20 directions and 80 object rows.

![Object colocalization preset and selected methods](imaging-assets/suite-methods.png)

For intensity comparisons, use the first three label images again and supply `Signal-1.tif`, `Signal-2.tif` and `Signal-3.tif` in the matching rows. Choose **Methods... → Intensity colocalization → OK** and **Run**. Read **whole** for the whole-image comparison and **spatial** for individual objects. Pearson correlation for the first pair is approximately 0.7693.

![Whole-image intensity measurements](imaging-assets/suite-whole.png)

### Use images already open in Fiji

1. Open the first two **Cells** and **Signal** images from the [practice set](imaging-assets/colocalization-practice.zip) in Fiji. To reproduce the example below, draw a rectangle at x = 6, y = 3, width = 13, height = 30 on the active image.
2. In **Object Colocalization Suite**, choose **From Fiji... → Copy path**. In Fiji choose **File → Open**, paste the path and open the script. Choose **Run** in the Script Editor. Leave the images open.
3. Match each **Cells** image to its **Signal** image. Check the labels before running. The picker initially suggests the first two open images or the previously used label titles. Choose **Active selection** under **Region**. **ROI Manager** uses all the listed outlines together.

![Two Fiji label windows, their matching intensity windows and the active selection](imaging-assets/suite-live.png)

4. Choose **Use selected**. Follow the method choices in [Measure a selected region](#measure-a-selected-region). The rectangle gives the same 390 pixels as `Left.zip`.

The picker copies single-channel images and depth stacks. Split multi-channel images and select one time point first. Selections come from the moment you run the script. Reconnect to pick up edits or new windows. The copies expire when you close the input dialog. Keep the original data for repeat runs.

### Reconnect after closing Fiji

Run **From Fiji...** again. If all the previous label images are open, the picker matches their titles. If a label is missing and no local label files are selected, it suggests the first two open images. Check their order before continuing. A missing intensity image or region appears as **None**. If the number of outlines has changed, **ROI Manager** shows the current count.

![Keep the first label file, reconnect the second and use the two current outlines](imaging-assets/suite-reconnect.png)

Choose **Keep current** to retain an existing file or **None** to clear that input. Choose **Use selected** to apply the changes. **Cancel** leaves the previous inputs in place.

### Measure a selected region

1. Use the first two **Cells** images and their matching **Signal** images. Clear any other channels. Choose **Left.zip** under **Region**. Leave this inner archive zipped.
2. Select **Python**. Open **Methods...** and select only **Volume Overlap**, **Territory Occupancy**, **Whole Image Intensity** and **Per Object Intensity**. Choose **OK** and **Run**.

![Two matched channels with the left region and four methods selected](imaging-assets/suite-region.png)

3. Select **whole**. The rectangle covers 390 pixels. Read `VoxelsAnalyzed` for the sample count and `Pearson` for the correlation between the two signals. Here it is approximately 0.7631. Reversing the channels keeps the correlation unchanged.

![Whole-image correlation for 390 selected pixels in both directions](imaging-assets/suite-region-results.png)

4. Switch to **spatial**. All four source objects remain in each direction. Overlap and per-object correlation use complete objects, including pixels outside the rectangle. Only the two source centres inside the rectangle have territories. Each has a `TerritorySize` of 195 square pixels. `Targets` counts target centres assigned to that territory. `Expected` gives the count expected from its share of the total area. `Occupancy` divides the observed count by the expected count.

For a stack, whole-image intensity respects ordinary ImageJ slice positions. Territories extend the combined outlines through the stack. Spatial curves use the bounding rectangle of the outlines and the centres projected onto the image plane. For an irregular outline, that rectangle can include centres outside the outline.

Choose an ImageJ `.roi` file or a `.zip` collection. For ovals, territories follow the edges of the selected pixels. Composite selections preserve curved edges, holes and separate islands. Each island gets its own territories, so a cell across a gap cannot claim part of another island. You can also load spline-fitted polygons, freehand outlines and traced areas directly.

Reopening the window restores the last successful run's inputs and methods. Replace or clear missing paths. Choose a fresh output folder for each export. Closing without running leaves your previous choices intact.

### Use the installed Fiji plugin

Choose **Fiji plugin** for the plugin's own tables and optional checks. With the three label images and the **Object colocalization** preset, **per-object** shows the same source and target identifiers. To restrict whole-image intensity measurements to the practice region, supply the three matching intensity images and choose the intact `Tissue.zip` under **Region**. Select **Intensity colocalization** and run again.

![The Fiji plugin's per-object table](imaging-assets/suite-fiji.png)

Scroll through all measured rows. Hover over a rounded number to see its full value. Select a block of cells and press **Ctrl+C** to copy the original values into a spreadsheet.

Use **Save tables...** to save all rows and settings to a new folder. For an unattended export, enter a new **Output** folder and clear **Show result tables** before running. Existing folders are protected.

## Measure overlap between objects

Click **Try** beside a method. Drag **Move target** to change the overlap in a practice image and watch the measurement change. The example leaves your project untouched. In this example Jaccard is the shared area divided by the union. Dice is twice the shared area divided by the sum of both areas.

![Moving the orange target to compare Jaccard and Dice](imaging-assets/try-method.png)

In **Pipeline → 3D Object Analysis → Settings...**, leave **Nuclei** as the primary channel and select **Signal** as a partner. Use **10** for the Signal detection threshold. Choose **Loose (10%)**, **Standard (30%)** or **Strict (60%)** to set **Coloc %** for all channels together. Editing one row lets you use different thresholds per channel. Start with **Standard** for this example. Select the three bounding-box options and set **BB Coloc %** to **65** for Signal. Choose **Apply**, then **Run**.

![Object and bounding-box cutoffs for two practice channels](imaging-assets/object-settings.png)

**Results → Colocalization_1** has one row for each primary object, 17 with the full practice fields. **Colocalization_2** reverses the comparison. Read **Channel** to identify the source. Match **Label** within the same condition, animal, field, region and channel.

| Column in the primary table | Meaning |
| --- | --- |
| `Colocalisation with Signal` | Percentage of this object's voxels shared with its best overlapping Signal object |
| `Nuclei_CPCColoc_Signal` | 1 if the centre of this object lies in a Signal object |
| `Nuclei_BBColoc_Signal` | Largest share of the enclosing box occupied by a single partner box |
| `Nuclei_BBCPCContains_Signal` | Number of Signal object centres inside this box |
| `Nuclei_BBVolColoc_Signal` | Percentage of the box filled by voxels from the best single Signal object |
| `Nuclei_BBVolColocTotal_Signal` | Percentage filled by all Signal objects together |

Columns such as `Signal_BBColoc65_Nuclei` in the reverse table are 1 when overlap reaches the chosen cutoff and 0 otherwise. Bounding boxes include empty space, so overlapping boxes can contain objects that never touch.

### Identify fused objects and measure processes

Choose **Nuclei** as the **Marker channel** and tick **Signal** as a target. In the Signal table, `Signal_OverlapCount_Nuclei` counts nuclear centres inside each object. `Signal_HasMarker_Nuclei` flags at least one centre and `Signal_IsCluster_Nuclei` flags two or more. These flags leave the object intact.

To estimate process length, select **Extract Process Length** and choose **Apply**. In **Process Analysis**, choose **Nuclei** as the nuclear marker and tick **Signal**. Choose **Apply** and **Run**.

![Selecting the marker to subtract from the Signal skeleton](imaging-assets/process.png)

`SkeletonVoxels` counts pixels remaining after thinning each plane and subtracting the nuclear skeleton. `Length` estimates micrometres by multiplying this count by the geometric mean of the three voxel spacings. It is blank without three-dimensional calibration. The estimate treats diagonal and straight steps equally.

## Measure distances to landmarks

In **Pipeline**, open **Settings...** beside **Line Distance Analysis**. Choose a landmark or **Custom**, then name your line. If you already drew a line while selecting a region, tick its name to reuse it. You can also tick **Draw New Line Set** to compare several landmarks.

![Choosing a second landmark in addition to a saved line](imaging-assets/line-settings.png)

Select the drawing channel. **Full image** projects the maximum intensity across all slices. **Selected z-slices** limits the projection to the range chosen in setup. Choose **Next** and click at least two distinct points along the boundary on each image. **Back** preserves the points while you check a previous field.

![A reference line between two practice objects](imaging-assets/line-trace.png)

Choose **Apply** and then **Run**. In **Results → Line_distance**, each object has one row per selected landmark. With the full practice images and two line sets you should see 34 rows for 17 objects. **Distance** is the shortest distance in the image plane from the object centre to the line. **AlongLine** measures from the first point to the nearest point on the line. **Unit** indicates micrometres or pixels. **NearestX** and **NearestY** give pixel coordinates.

### Reuse lines saved in Fiji

In **Line Distance Analysis**, choose **Match by** before selecting **Import FLASH lines...**. Open a ZIP of straight, segmented or freehand ImageJ lines. The ZIP filename becomes the landmark name.

- **Region number** reads the final digits of the region name. For example, both `Region 02` and `SCN2` use the second line in the archive, even if the images have been reordered. The slice number does not affect the assignment.
- **Image order** uses one line per image, in archive order. Use this for names without numbers, such as the practice region `Tissue`, only if the lines were saved in the same order as the images.

Choose **Next** and check each assignment. To correct a match, choose **Back**, change **Match by** and import the same ZIP again before applying. Choose **Apply**, then **Run**. **Save project** keeps the lines with the images.

![Checking six image and region assignments for an imported Cortex line set](imaging-assets/line-import.png)

## Measure fluorescence inside a channel mask

Start with the practice images and [draw a region on each image](#draw-a-region-on-each-image). Save sets called **Left** and **Right** to compare two areas. To measure whole images instead, turn off **ROI Analysis** and skip the shared mask.

1. Open **Pipeline → Fluorescence Intensity Analysis → Settings...**. Leave **No filter** selected and tick **Binarise** for **Nuclei**. Choose **Next**.

![Thresholding the nuclear channel](imaging-assets/intensity-filter.png)

2. Set **Nuclei** to **105**. Select **Signal** for the preview and **Nuclei** for **Channel ROI**. Red pixels show the mask before clipping to each region. Select the regions and choose **Apply**.
3. Select **Run**. Keep **3D Object Analysis** selected to include object counts. The intensity settings leave the object detector unchanged.

![Nuclear mask over the signal channel](imaging-assets/intensity-threshold.png)

In **Results**, select **Planes**. Each row identifies a field, region, channel and source slice. Integrated density is the sum of intensities multiplied by one pixel's area.

| Column | What it measures |
| --- | --- |
| `IntDen_Unfiltered` | Integrated density across the whole region before filtering or applying a channel mask |
| `IntDen` | Integrated density after filtering and applying any shared channel mask |
| `IntDen_binarized` | Original signal inside the channel's threshold mask and any shared mask |
| `%Area` and `%Area_binarized` | Percentage of the region with nonzero values in the corresponding image |
| `ForegroundMean` | Mean original signal inside the threshold mask, blank for an empty mask |

Choose **Intensity_fields** for totals across slices or **Intensity_subjects** for equal-weight field averages by subject, region and channel. **Statistical Analysis → Region and channel** selects the measurements to compare. The main **Summary** retains the object results for a combined run. In intensity-only mode it shows the selected signal in the first included region.

**Load filter...** accepts a MacroBuilder recipe or supported ImageJ commands. **Basic background and noise removal** applies a median filter of radius 2 pixels and subtracts a rolling background of radius 50 pixels. **Use deconvolved stacks if available** uses the restored channel from image preparation as the input. Turn it off to use the original. **Save as preset...** lets you reuse settings. **Save project** also keeps the images and regions.

### Inspect how signal varies across space

Enable **Intensity-spatial analysis** before choosing **Next**. Select measurements independently for individual slices, the maximum intensity projection (MIP) or the full 3D volume. Projections need two or more slices and the volume tab needs five. Cross-channel comparisons need two channels. Distance shells also need a binarised partner.

![Choosing spatial measurements for the practice fields](imaging-assets/intensity-spatial.png)

Choose **Apply**, then **Run**. Select **Intensity_spatial**. The `Mode` column distinguishes slices from projections and volumes. A slice number of zero marks an aggregate. With **Write verification overlays** selected, exported results include an **overlays** folder grouped by field and region.

## Make presentation images

In **Pipeline → Make Presentation Images**, select a field at the bottom and choose **Preview**. Each pixel shows the brightest plane at that location. For the practice fields, set **Nuclei** to **Custom**, enter **90** and **160** and choose **Magenta**. Choose **Preview** again. Each channel has its own colour and display limits. **Automatic** clips the specified percentage across the two ends of the intensity range.

![Practice field with custom nuclear display limits](imaging-assets/presentation.png)

**Make images...** creates a new folder with a subfolder per field. Each contains separate colour images and, by default, a merge. **Save OME-TIFF composites** also keeps the projected channels separately in one file. These display changes leave the original measurements untouched.

Under **Advanced**, enter channel numbers such as `1-2 1-3` for two extra merges of a three-channel image. Background subtraction operates on corresponding planes before projection. For an overview, tick **Create overview tile**, drag channels into order and group by animal or condition. Choose a scale bar shorter than the field width, or turn it off for uncalibrated images.

## Correct channel bleed-through

Choose **Orient, calibrate or prepare images** → **Spectral Decontamination (Experimental)**. This tool estimates how much of the target signal can be explained by other channels. A real structure visible in both channels can also be removed. Check the corrected images against independent controls before interpreting a change in signal.

1. On the practice images choose **Cleaned image**, set **Target channel** to **Signal** and tick **Nuclei** under **Bleed-through**. The practice images illustrate the controls. They contain overlapping objects by design.
2. Use the workspace conditions, with A as control and B as experimental for this exercise. The assignments here describe the spectral analysis. The original project labels are preserved.
3. Choose **Basic** under **Correction stack**. It estimates a linear correction using quiet pixels, thresholds the corrected signal and filters objects by size. For this example set **Subtraction strength** to **0.25** and **Mask threshold percentile** to **98**. At full strength the overlapping practice signals cancel out. Choose **Next**.

![Selecting the target and bleed-through channels](imaging-assets/spectral-setup.png)

![The ordered steps and settings for the Basic preset](imaging-assets/spectral-stack.png)

4. Clear **Open the parameter sweep grid** for a single run. To compare settings instead, leave the grid enabled and click a corrected image to take its settings forward. Choose **Next**. Compare the target, contaminant and corrected previews across conditions. If the correction removes structures you expected to retain, use **Back** to revisit the settings.
5. Choose **Run spectral batch** to review measurements. Enter a new run folder to write separate results or leave it blank to keep them in the project. **Apply** adds **Signal cleaned** beside the raw channels. Choose this new channel for subsequent measurements.

![Comparing raw and corrected channels before applying](imaging-assets/spectral-preview.png)

![Reviewing per-field measurements before applying](imaging-assets/spectral-results.png)

**Cleaned mask** adds a binary channel. **Measure only** keeps the field measurements without adding an image. **Score objects** needs existing labels and produces one score per object.

After **Measure all fields**, select **Spectral_fields** in Results. Compare `raw_mean` and `corrected_mean` for the same field. With object scoring, open **Spectral_objects** for `Score`, `Keep` and `Reasons`. These tables describe the latest preparation, before subsequent region or slice restrictions. Saving the project preserves them.

For field F1 of subject 01, the mean falls from 5.67 to 4.06. The green overlay marks the voxels that passed the mask. The fraction marked positive is about 0.0255 (2.55%). A zero threshold with 100% positive voxels can indicate an empty corrected image. Inspect the corrected intensities before using the mask.

![Reading the spectral measurements in Results](imaging-assets/spectral-table.png)

## Compare deconvolution settings

Deconvolution uses a model of how a point of light spreads across pixels to estimate a restored image. The default method is Richardson–Lucy with reflected edges. The following example uses synthetic data to show how the settings affect the result. For real images use your acquisition metadata.

1. Load the practice images. Choose **Orient, calibrate or prepare images** → **Set pixel spacing**. Enter `0.25 0.08 0.08` for this exercise only, in Z, Y, X order in micrometres.
2. Open the same menu and select **Restore detection channel**. Choose **Signal**, two iterations, **Gibson & Lanni** and **Confocal**. Set the emission wavelength to 525 nm, numerical aperture to 1.2, immersion index to 1.515 and sample index to 1.33. Set **Pinhole (Airy units)** to 1.25. The confocal model records this setting per channel. Like FLASH, it uses a fixed approximation of one Airy unit, so changing the recorded value leaves the preview unchanged.

Leave **Match FLASH to image** selected and choose **Preview channel**. The point spread function (PSF) measures 95 × 79 × 5 here (X, Y, Z). For each image the software takes the largest odd size that fits each axis, up to 257 pixels in X and Y and 127 slices in Z. It centres the brightest voxel.

![Image-sized optical model with the raw and restored Signal channel on slice three](imaging-assets/flash-kernel.png)

To reproduce the smaller model used in the comparison below, clear **Match FLASH to image**. Set **XY size (pixels)** to 13 and **Z size (slices)** to 7.

![Optical model settings for the practice field](imaging-assets/restoration-settings.png)

3. Choose **Create variations...**. Enter `2, 5` under **Iterations**. Tick **PSF model**, **Born & Wolf** and **Gibson & Lanni**. Choose **Generate grid**. The grid uses a central crop of up to 9 slices and 96 × 96 pixels. Move the slider to inspect the same slice across all tiles. In this example, bright rings appear with more iterations. They are absent from the raw input.

![Shared second slice with two models and two iteration counts](imaging-assets/restoration-grid.png)

4. Click a tile to copy its settings. Choose **Preview** to compare the full field with the raw image. **Large view** shares the Z slider. **Adjust Brightness/Contrast** affects only the display. Use **Back to settings** to revise the model.

![Raw and deconvolved Signal channel for the third slice](imaging-assets/restoration-preview.png)

5. To restore both channels, continue to the next section before running the batch. For Signal alone, choose **Use settings & run batch** to add **Signal restored** to every field. The original channel stays available. **Cancel** during processing discards the partial batch after the current field finishes. Save the project to retain the restored channels and settings.

**Born & Wolf** models matched optics. **Gibson & Lanni** includes refractive-index mismatch at a fixed 2 µm sample depth. **Dougherty's Theoretical** uses a Gaussian approximation. All three require square XY pixels. **Gaussian (manual sigma)** accepts separate blur widths per axis in micrometres.

### Restore several channels together

1. With the **Signal** settings above, use **Back to settings**, then **Select all** and **Copy to selected**. This copies the optical settings too. Check the wavelength for each channel.
2. Choose **Nuclei** under **Configure channel**. Change **Emission** to 460 nm. Choose **Native · Fourier**, **Richardson-Lucy + TV** and regularization strength **0.002**. Leave the other settings unchanged. Choose **Preview channel** to see that channel alone.

![Configuring the second wavelength and checking the restored nuclei](imaging-assets/restoration-channel.png)

3. Choose **Preview** to see all checked channels. **Previous channel** and **Next channel** change the channel used for the large view and brightness controls. The depth slider moves all pairs together. The two channels retain their own settings.
4. Choose **Use settings & run batch**. Each field now contains **Signal restored** and **Nuclei restored** alongside its original images. In fluorescence intensity analysis you can use the restored versions for measurement. Save the project to keep the settings.

![Original and restored channels at the same depth](imaging-assets/restoration-pairs.png)

### Choose the restoration method

- **Native · reflected edges** runs Richardson–Lucy on data mirrored at the boundary.
- **Native · Fourier** treats opposite edges as neighbours. Check structures near the edges carefully. Choose **Richardson-Lucy** for iterative restoration, **Richardson-Lucy + TV** for total variation regularization, or **Landweber** for iterative least squares. Compare iterations and regularization in **Create variations...**.
- **Wiener** and **Tikhonov-Miller** apply regularized inverse filters directly. They can produce negative values. Choose **FLASH 5.4.0 replay** below to compare an earlier result.
- **Strict Nyquist** blocks restoration if the image is under-sampled for the optical settings. Use measured spacing and a physical optical model. **Reuse matching cached outputs** reuses a matching preview while this dialog stays open.

### Compare an earlier FLASH restoration

Use **FLASH 5.4.0 replay** only to check previous results from FLASH 5.4.0 with DeconvolutionLab2 2.1.2. Use **Native · Fourier** for a new Wiener or Tikhonov-Miller restoration.

1. Choose **Nuclei**, set **Engine** to **FLASH 5.4.0 replay** and choose **Wiener**. Click **Preview channel**. **Input copy** reproduces the unchanged input returned by that command.
2. Click **Select all**, switch **Configure channel** to **Signal** and choose **FLASH 5.4.0 replay** and **Tikhonov-Miller**. Set the same blur model and spacing used for the original analysis. Click **Preview**. **Initial estimate** shows the first backprojection before any solver iterations. It may look blurrier than the raw image.

![The Nuclei copy and the Signal initial estimate beside their original images](imaging-assets/restoration-replay.png)

3. To compare Wiener results, click **Back to settings**, switch **Configure channel** to **Nuclei** and click **Create variations...**. Tick **Engine**, select **Native · Fourier** and **FLASH 5.4.0 replay**, tick **Regularization** and click **Generate grid**. Only the native filter changes with regularization. The grid shows the input copy once.

![Three native Wiener strengths and a single comparison copy from FLASH replay](imaging-assets/restoration-replay-grid.png)

Running a batch adds separate channels labelled **FLASH 5.4.0 input copy** or **FLASH 5.4.0 initial estimate**. PyFLASH keeps your original channels and excludes the comparison copies from automatic substitution in intensity analysis. Avoid pooling measurements across the two engines.

## Prepare and count

On **Objects**, hold **Shift** and drag a box around one object. The yellow rectangle marks the preview area across the stack. Change the threshold and pause for the box to update. Press **Preview** after changing other settings. A cropped object can touch the new border, so check the full image before accepting the result.

![The practice image with one object inside the yellow preview rectangle](imaging-assets/preview-area.png)

Choose **Clear preview area** for the whole image or **Measure all fields** to process the complete configured sources and regions. On the unchanged practice data at threshold 100 the example box contains one object. The complete measurement gives 17 objects in six fields. **Stop** interrupts the measurement at a safe point and discards incomplete results.

1. Select **Next · Macro Builder**. **Open Filter Builder...** opens the full editor. **Save Macro** returns its recipe to this field workflow. **Cancel** discards the draft. For the worked example select **Smoothing**, **Gaussian Blur**, set sigma to 0.6 and choose **Add step**. Compare Original with Processed. Double-click a step, edit its values and choose **Replace selected**. **Undo** restores the previous recipe. **Export processed TIFFs** applies the recipe to the complete selected channel in every field without object detection. **Save** records commands without images. **Load** accepts saved recipes and simple ImageJ filters.
![Preview a recorded filter](imaging-assets/recipe.png)

2. Select **Next · Objects**. Choose **3D Objects Counter+**. Set **Threshold** to 100, minimum size to 1 and maximum to **Infinity**. For touching objects try **Watershed**.
3. Select **Overlay**. Enter **3** in **Slice** and press Enter. Red marks nonzero pixels at or above the threshold before size filtering. Click the threshold slider and use the arrow keys to step one intensity level at a time on 8-bit or 16-bit images.

![Slice 3 of the unfiltered practice stack with two red areas at threshold 100](imaging-assets/counter-threshold.png)

4. Choose **Preview**. The first practice field contains two objects. Select **Surfaces** to see their outlines. **Objects** colours each object separately. **Centroids** and **Centers of mass** mark the geometric and intensity-weighted centres. Changing slices keeps the count for the entire field. Changing the threshold clears it. Choose **Preview** again to recalculate.
5. Choose **Measure all fields** to review all 17 objects across the six practice fields.

![Objects 1 and 2 outlined on slice 3 of the first practice field](imaging-assets/detection.png)

## Measure the shape and branches of each object

Under **Objects**, choose **Extended measurements…** and tick the groups you need. Leave both limits blank to add columns without excluding objects.

![Four groups of optional object measurements](imaging-assets/extended.png)

- **Object shape, size and intensity** adds shape measurements and a field summary. Filter on size, surface, shape or signal. Choose the measurement channel under **Images → Measure intensity in**.
- **Fractal complexity** measures how the object's footprint fills space and how unevenly it is distributed. It combines all slices into one XY projection.
- **Composite shape indices** describe ramification, surface roughness, process burden, polarity and the relationship between span and volume. Objects smaller than eight voxels have missing indices.
- **Arborization and Sholl measurements** count skeleton branches, junctions, endpoints and voxels. Sholl analysis counts crossings of shells spaced 5 µm apart around the object's centre. It needs a calibrated stack.

To keep only objects with a measurable skeleton, scroll to **Skeleton voxels**, enter **1** under **Minimum** and select **Use Settings**. Check **Preview** before choosing **Measure all fields**. Limits include both endpoints. A missing measurement fails an active limit, so leave Sholl limits blank for uncalibrated images.

![Skeleton voxel minimum of one and no upper limit](imaging-assets/extended-limits.png)

### Read the object statistics and field means

With the practice images, choose **Object shape, size and intensity** and leave its limits blank. Choose **Use Settings → Measure all fields**, then open **Results**.

- **Objects** gives one row per retained object. **Min**, **Max** and **StdDev** are the minimum, maximum and population standard deviation of the raw measurement channel within that object.
- **Morphology** gives one row per field and region. The first field has two objects with mean intensities of 31 and 32. Their **MeanObjectIntensity** is 31.5. **MeanMaxIntensity** averages the individual peaks. A field with no retained objects has count zero and undefined means. Scroll right for units, channels and detection settings. **Export results** saves the table as `morphology.csv`.
- **Summary** groups fields by subject. Use it when each subject should count once.

![The six practice fields with counts, mean shape measurements and intensities](imaging-assets/morphology-table.png)

To try an inclusive filter, return to **Objects → Extended measurements**. Set both **Max intensity** limits to **31**. Choose **Use Settings → Preview** on the first field. Only the object whose peak equals 31 remains. Clear both limits to keep all objects again.

**Sphericity** uses the weighted surface of the voxel grid. **Compactness** is its cube. **Elongation** compares the longest and shortest principal axes and is undefined for flat objects. **Max Feret diameter** estimates the longest span between voxel centres along 13 directions. Its unit is micrometres with calibration and pixels otherwise. **Surface voxels** counts voxels with an exposed face.

## Compare settings on one field

**Object Segmentation Sweep...** compares the current field across thresholds, size limits and parameters exposed by the selected model. **Also sweep** adds a second parameter. Each grid tile reports its two settings in axis order. The stability score compares adjacent foreground masks within the same second-axis value. Enter a start, end and step or type comma-separated values. Choose **Run**. Up to 100 combinations can be displayed at once. The grid shows the current slice, while the table reports complete field counts. Select a tile or a result row and choose **Use selected value** to apply both coordinates. Cancel leaves the current setting unchanged.

## Correct a label

Select **Review**, the first field and slice **3**. In **Overlay**, red numbers match the `Label` column in the **Objects** table for that field and region. Each number appears on the slice containing the object's centre. Clear **Label numbers** to hide the text without changing the measurements.

Click inside object **1** on the left. Its outline turns amber and the count changes to **1 kept · 1 excluded**. Click again to restore it. For this example leave it excluded. In **Results**, object **2** keeps its number even though it is now the first row for that field. The saved label image also uses **2** for that object and **0** for background.

![Review one excluded and one retained object](imaging-assets/review.png)

## Read and save results

For a repeatable analysis, choose **Edit → Save snapshot and view Python code**. Give the snapshot a new name, copy the code and run it in Python with PyFLASH installed. Keep the snapshot with the code. It includes the images and reviewed labels and can be large.

### Find an object in a profile or spatial result

Choose the **Profiles** table and click **Explore profiles**. Set the image, channel and profile direction. Click a curve, a labelled object or a table row to follow the same object across views. Switch between **Mean** and **Normalized**. Click overlapping curves again to cycle through them.

![The selected object, its radial intensity curve and measurements by bin](imaging-assets/linked-profiles.png)

Choose the **Spatial** table and click **Inspect objects**. Check the image and direction before comparing label numbers. Select a row to locate its source and partner, or click a source object to find the row. Orange marks the partner boundary and white marks shared pixels.

![A selected source object and the matching partner in the spatial table](imaging-assets/linked-spatial.png)

Choose **Results**. The practice data use four distinct subject names, `01`, `1`, `02` and `2`, to show that leading zeros are preserved. Subject `01` now has one object. Subject `1` has two fields and a mean count of 3.5. Each subject appears once per condition. Use the table selector to switch between subject, field, object and additional measurements.

![Subject summary after excluding one object](imaging-assets/results.png)

**Export results** creates a new directory with spreadsheets, CSV tables, maps where applicable and settings. **Save project** stores images and current settings. **Open project** restores them. Reviewed projects use saved maps. Keep an earlier copy if you plan to repeat detection. **Build image panels** uses whole fields. **Compare groups** uses the subject table and requires independent subjects.

[Read the field definitions](image-results.md) · [Edit labels in napari](napari.md)

## Combine results per condition or animal

Measure the practice images. Return to **Pipeline** and click **Combine results per condition / animal**. Edit the condition beside an animal to update all its images. **Apply conditions without re-running** changes the current tables while keeping your measured objects.

Select **Per-animal average** to summarise six fields as four animals. Choose **Per-animal per-hemisphere** to keep sides separate. Specify **LH** (left hemisphere) or **RH** (right hemisphere) for every field. The example below assigns sides for practice. Use **Per-animal per-region** for region labels or **Per-section raw** to retain individual images.

![Assigning a hemisphere to each practice image](imaging-assets/combine.png)

Choose **Combine**. In **Combined**, `Count` is the total number of objects. `MeanCount` is the mean per field. `Count_permm3` divides the total count by the total calibrated volume of the measured regions in cubic millimetres. Without calibrated 3D object measurements the dialog offers **Raw only**. Re-run statistics after editing assignments or grouping.

## Compare subject means

After measuring the images, return to **Pipeline → Statistical Analysis**. On the unmodified practice images choose **2-group automatic**, **MeanIntensity** and **Run**. Each condition has two subjects. The automatic setting uses the Mann–Whitney U test and the mean difference is about 0.653 intensity units.

![Comparison of practice subject means](imaging-assets/statistics.png)

If the groups are wrong, choose **Assign conditions...**. Edit the condition beside each animal and choose **Save conditions**. The practice identifiers **01** and **1** refer to different animals. Changing a group updates the measured tables and clears the previous comparison. Choose **Run** again and check the numbers in parentheses below the table. Save the project to keep the assignments.

![Review four animal assignments before comparing groups](imaging-assets/stat-groups.png)

**Save preset...** writes the condition axis, pairing, distribution and post-hoc settings to a new JSON file. Choose **Open preset...** to reuse them. Select the measurement and check the groups separately.

- **Unpaired** requires distinct subject identifiers across conditions. **Within animal** matches the same identifier in every condition. Missing pairs stop the comparison.
- **Auto** uses rank tests if any condition has fewer than eight subjects or fails the normality check. **Parametric** and **Non-parametric** override this choice.
- With three or more groups, the first row compares all conditions. **Bonferroni** adjusts for the number of pairs. Independent groups also support **Tukey HSD** and **Dunn's**. **None** leaves pairwise probabilities unadjusted.
- **Mean difference** subtracts the first group's mean from the second. **Save CSV** also records group means, the 95% confidence limits for each difference and the test settings. Choose a new filename to keep earlier results.

## Export a workbook

After measuring, choose **Excel Summary Export**. Select **Exploratory** for individual values and a data summary. Use **Review conditions** to check the group for each animal. If you change a group, run **Statistical Analysis** again before exporting to include the updated comparisons.

![Excel export options and preview of the sheets for the practice measurements](imaging-assets/excel.png)

Use **Project folder...** to read the Excel presets from an existing FLASH project. Choose **Save in project...** to add your own preset for use in Fiji or Python.

Open **Advanced** to change the sheets, summary columns or significance highlighting. Check the preview and choose **Export workbook...** with a new filename.

## Use the standalone MacroBuilder

Press **Ctrl+F** and search for **Gaussian Blur**. Change sigma to see a trial. Choose **Add step** or **Replace selected** to commit the setting. The filter chain shows the saved value until you do. **Python** and exports use the committed recipe.

![Trial blur with the original image, filtered image and saved chain](imaging-assets/macro-trial.png)

Use **Groups → Save steps as group** to name a range of steps. Select a branch, check its path above the graph and choose **Groups → Insert** followed by the group name. Use **Go to parent branch** to move up. **Groups → Recover recipe** opens an interrupted recipe. Reopen the source image separately.

### Edit a filter in Fiji and Python

Choose **Save Macro...** on the home screen or **Save** in the filter editor. Select **Fiji Macro Builder (*.ijm)**. In Fiji Macro Builder, load the saved macro and choose **Edit Macro**. In Python, **Load** reads the embedded filter lines, channel numbers and merge order. Edits made only to the executable text below the embedded description do not change that description.

```python
from MacroBuilder import Macro

recipe = Macro.preset("Default").combine(
    "C2", operation="subtract", branch=Macro().mean(radius=2), branch_name="Background"
)
recipe.save("background.ijm")
restored = Macro.load("background.ijm")
print(restored.steps[-1].branch_name)  # Background
```

Use channel 1 as the primary image and C2, C3 and higher for additional channels. The example subtracts the smoothed second channel from the filtered first channel. Run the macro on a copy. A single filter line changes the active image directly. A branched macro creates new windows.

The practice filter ends with a cutoff of 65. Save it as **Fiji Macro Builder (*.ijm)** to edit the blur and cutoff in Fiji. A fixed threshold includes both endpoints. Fiji stores foreground as 255 and Python returns a Boolean mask. Use **JSON recipe** if further steps depend on the mask values.

This exchange supports Gaussian blur, rolling background, rank filters, unsharp mask, constant arithmetic, bit-depth conversion, 3D Gaussian blur, 3D median, 3D minimum and ordered Add, Subtract, Difference, Average, Min, Max, AND and OR combinations. AND takes the pixel minimum and OR takes the maximum. A completed filter line can feed more than one combination. Use **JSON recipe** for custom channel names, filters after a merge, nested selections and other commands. Unsupported exports stop before creating a file. Fiji and Python can round or scale pixels differently.

In this example, **Multiply** produces **Shared output 1**. The final addition uses it twice, alongside the original image plus 12. Double-click **Multiply**, change the value to 2 and choose **Replace selected**. A pixel that started at 10 now gives 20 + 22 + 20 = 62. Save as **.ijm** to carry that link into Fiji.

![The three branches share a multiplication result and update the preview after an edit](imaging-assets/filter-shared.png)

When a branch uses an intermediate result, Fiji receives a copy of the filters up to that point. For example, multiply by 2, then add 7 on the main line and 4 on the branch. Adding both lines gives 51 for a starting pixel of 10. In Fiji the two copies of Multiply can be edited independently. Python reconnects them when their channel, shared steps and link identifiers still match. Keep a **JSON recipe** if you want edits to stay linked.

![Two branches use Multiply before adding different offsets](imaging-assets/filtered-shared.png)

In **Create Macro Variations**, **Copy IJM** copies the displayed variants in order. Paste into the ImageJ macro editor and run one labelled block at a time on fresh copies of the same input. **Save preset** saves only the selected variant.

![The reopened Fiji filter shows two 3D blur branches feeding a subtraction and the calculated preview](imaging-assets/macro-reopened.png)

Double-click a merge. Under **Inputs**, untick a branch to leave it out while keeping its filters. Tick it again to put it at the end of **Input order**. Select any input, including **Primary result**, and use **Move up** or **Move down**. Keep at least two inputs selected. Read the calculation before choosing **Apply merge**. **Undo** restores the previous selection and order.

For example, put **First** above **Primary result** and untick **Second**. With **subtract**, a First pixel of 12 and a primary pixel of 5 give 7. Reverse the order to get −7. The excluded branch stays visible without a line to the merge.

![First minus Primary result with the Second branch unticked](imaging-assets/macro-order.png)

![Three editable branches with only two connected to the subtraction](imaging-assets/macro-inputs.png)

In Python, `primary_position` on the first included branch counts from 1. Use 0 to leave the primary out. Set `included=False` on a branch to preserve its settings without reading its channel. This example subtracts the primary result from the smoothed reference.

```python
from MacroBuilder import Macro

recipe = (
    Macro().gaussian(sigma=1)
    .combine("C2", operation="subtract", branch=Macro().mean(radius=2),
             branch_name="Reference", primary_position=2)
    .combine("C3", operation="subtract", branch_name="Spare", included=False)
)
recipe.save("ordered.ijm")
```

### Build a filter

Open the [standalone desktop](install-imaging.md#macro-builder-alone). It starts with a seven-plane practice stack. **Use current image** returns to the image supplied at launch, or that practice stack. **Open Image/Container** chooses a file. **Open folder...** lets you pick an image from a directory. **Open Last Image/Container** reopens the last location.

![Macro Builder with the practice filter loaded and all six macro actions enabled](imaging-assets/macro-home.png)

### Choose an image and add an aligned channel

In the filter editor, choose **Open image**. Select a grayscale PNG, JPEG, BMP, single-frame GIF or TIFF. For a microscopy file with multiple series or time points, choose the series by name and number, then select a frame. For example, to filter the second channel at the second time point, select frame **2**, then choose **C2** under **Primary channel**. Check the units on the filter before entering its width. Proprietary formats need the optional Bio-Formats reader. Use **Primary channel** to switch between available channels.

To bring in a second aligned image, choose **Add channel**, choose the channel from the file if prompted and give it a unique name such as **Partner**. Its width, height and depth must match the current input. Check alignment yourself before combining the channels. Selecting **Partner** changes both the original image above and the processed preview below.

![Partner selected as the primary channel with a Gaussian blur preview](imaging-assets/macro-partner.png)

### Enter a filter width in micrometres

Open a calibrated image and choose **Gaussian Blur**. Check the unit beside **sigma**. For pixels 0.5 µm wide and high, enter **2** in the µm field and click **Add step**. The selected step shows 2 µm. The saved recipe applies a four-pixel blur.

![Calibrated Gaussian Blur with the input above the two-step preview](imaging-assets/filter-width.png)

Double-click the step to edit its width and choose **Replace selected**. A whole-pixel radius must be a multiple of the pixel size. When X and Y spacing differ or calibration is missing, a single width uses pixels. **Gaussian Blur 3D** uses each axis's own calibration.

Batch runs repeat the saved pixel widths. Check the calibration before reusing a recipe on images with different pixel sizes.

### Choose a local threshold

Use **Auto Local Threshold** to compare each pixel with its neighbourhood when the background varies across an image. Each slice is processed separately.

1. Open **Practice** and start with an empty chain. Add **8-bit**.
2. Add **Auto Local Threshold** with **Phansalkar**, radius **5 pixels**, **k** set to **0.35** and **R** set to **0.6**. Clear **White objects on black** to reproduce the black objects below.
3. Inspect the lower preview. The small black specks are also foreground. Change the radius or method and choose **Replace selected** to compare the result on the same slice.

![Phansalkar threshold on the practice image with black objects selected](imaging-assets/filter-method.png)

| Method | Controls besides radius and foreground colour |
| --- | --- |
| Bernsen | Contrast sets the minimum local intensity range. |
| Contrast, Otsu | No additional parameters. |
| Mean, Median, MidGrey | Offset is subtracted from the local threshold. |
| Niblack | k weights local variation. Offset shifts the cutoff. |
| Phansalkar, Sauvola | k weights local variation. R sets the reference range for the standard deviation. |

Zero selects the method default for each optional parameter. Save as **.ijm** to edit the filter in Fiji Macro Builder or **.json** to keep the Python recipe.

### Record a filter

1. Select **Macro Recorder**. Use **Open sample** to try a different preview image without changing the home image. **Start over** restores your starting filter. **Clear all** creates an empty draft.
2. Search for **Gaussian Blur**, choose the smoothing filter and set sigma to 2 pixels. Select **Apply and record**. Compare the original above with the smoothed plane below. Move the depth slider to inspect other planes.
3. **Undo** removes the last change. **Preview** replays all recorded steps on a copy. **Use this filter** returns the recipe to the home screen. **Cancel** leaves the loaded recipe unchanged.

![Gaussian blur on the practice stack with the recorded command underneath](imaging-assets/macro-record.png)

### Record filters from Fiji

1. Open a copy of the same sample in Fiji. Choose **Plugins → Macros → Record...** and select **Macro**. Finish opening images before you connect.
2. In Python, select **Macro Recorder → Connect Fiji → Copy path**. In Fiji, use **File → Open**, paste the path to the temporary Groovy script and click **Run** in the script editor.
3. Wait for **Connected** in Python. Run a filter such as **Process → Math → Add...** in Fiji. Enter 3 and apply it to the stack. New commands appear on the right. Python replays the supported steps on its own sample. Apply stack filters to every slice because Python processes the whole stack.
4. Choose **Stop Fiji** in Python to finish receiving commands. This leaves Fiji open. Review the result and choose **Use this filter** or **Cancel**.

![The new Fiji Add command and Python preview with a starting filter](imaging-assets/macro-fiji.png)

Only commands recorded after connecting are read. If Fiji records the connector’s own launch, Macro Builder skips that line automatically. Fiji records across its windows, so avoid unrelated actions while connected. The example keeps an existing multiplication step and adds 3. The lower code box shows only the new steps. The preview includes both.

The connection uses local temporary files on the same computer. Closing the Python recorder ends the connection. Python translates supported filter statements without running the incoming text. If a command cannot be translated, the preview stays at the last supported recording. Disconnect and review it before saving. To import an existing recording, use **Load saved macro...** on the home screen.

### Build and edit a filter

Select **Build Macro** or **Edit Macro...**. The first practice recipe smooths the image and selects pixels above a threshold. Drag the depth slider to inspect matching planes. The source and preview use independent display ranges.

![Two Gaussian blur branches on the practice stack, with the second branch selected](imaging-assets/studio.png)

1. Search by name or category, or browse **All filters**. The plus button adds a filter directly. Adjust the parameters and choose **Add step**.
2. Double-click a recorded step to load its values, edit and choose **Replace selected**. Reorder, remove, undo or redo as needed.
3. Select **Preview to selected point** to inspect the intermediate image. **Preview full filter** returns to the end. Drag a step between cards or below the last card. The blue line shows where it will land. Press **Esc** to cancel the move. Use **Up** and **Down** to move past a merge without separating its inputs. **Large view** shows the same slice in the source and preview. **Brightness/Contrast** adjusts each display independently. Use **Add channel** for a second aligned input and **Combine a channel** for an optional branch recipe.
   ![The same slice before and after smoothing in Large view](imaging-assets/paired-preview.png)

   Choose **Auto** under **Preview** to set the display limits from the visible slice. Move the Z slider to compare other slices at the same limits. Choose **Reset** to show the full range of the current slice. These settings leave exported pixel values unchanged. **Grey LUT** shows intensities in grey. **User LUT** restores the colour lookup table saved in the TIFF.

   ![Separate source and preview histograms with contrast controls](imaging-assets/brightness-pair.png)

4. To compare two levels of smoothing, start with **Gaussian Blur** at sigma 1. Choose **+ Add parallel branch**. Set sigma to 3 and choose **+ Add step** under the new branch. Double-click its title to rename it. Select the new blur to preview that branch. Double-click the merge to change how the results combine. **Edit graph...** lets you reuse an earlier step as the input to another branch.
5. **Create Variations** compares a numeric setting from one step. Enter values, select **Generate** and inspect the output tiles. **Apply selected** updates the recipe and **Undo** restores the previous one.
6. **Save** writes the recipe. **Load** reads JSON or supported ImageJ filter statements. **Python** generates equivalent calls. **Export processed TIFF** runs the full recipe. **Batch TIFF files** applies a single-input recipe to multiple files.

7. Choose **Save Macro** to return to the home screen. **Save Macro...** there writes a new JSON recipe. The app remembers the last loaded recipe and recent files.

### Compare filter settings before applying them

1. Start with an empty recipe on the practice stack. Add **Gaussian Blur**, then choose **Create Variations**. Under **Sweep parameter**, choose **sigma**. Use **Log** with Min 1, Max 8 and Steps 4 to compare 1, 2, 4 and 8 pixels. **Linear** spaces the values evenly. **Values** accepts a comma-separated list.
2. Choose **Generate**. The **RAW** tile shows the input. Each other tile runs the whole recipe with one setting changed. Tiles share the original image’s display range and colour lookup table. Clear **Shared display range** to adjust contrast independently. Move **Z** to change every tile together or select **MIP** to show the brightest pixel across all slices at each position.

![Four Gaussian blur settings on a maximum projection of the practice stack](imaging-assets/variation-sweep.png)

3. Click one tile, hold **Ctrl** and click a second, then choose **Compare**. Drag the slider to inspect the same slice in both images. Press **Space** or choose **Flicker** to alternate the two images in place. Set the rate from 0.5 to 5 Hz. At the default 2 Hz, the image changes every quarter second. Press **Space** again to return to the pair. **Promote** applies that tile’s recipe to the editor while keeping Compare open. **Save** writes that recipe to a new file. With one processed tile selected, **Compare** pairs it with **RAW**.

![Paired comparison of sigma 1 and 4 on the same slice](imaging-assets/variation-compare.png)

4. To compare different filters, select **Swap filter**, tick **Median** and choose **Generate**. The first processed tile keeps your original filter. Each alternative uses its default settings. Only the selected step changes.

![Original Gaussian blur and a median filter replacement](imaging-assets/variation-swap.png)

5. Click **×** on a candidate to remove it from the grid. When one remains, Compare opens it alongside **RAW**. **Generate** restores the complete set. **Copy IJM** copies only the remaining recipes.

![The last remaining blur setting beside the original image](imaging-assets/variation-survivor.png)

6. **Save montage** writes a labelled PNG of the displayed previews, including **RAW**. Use a new filename. **Save preset** keeps one recipe. **Apply selected** updates the editor and **Undo** restores your previous recipe. Use **Export processed TIFF** in the editor for full-resolution data.

![Montage of the original and four processed images before removing any candidates](imaging-assets/variation-montage.png)

### Run a macro on several images

Choose **Run as batch...** on the MacroBuilder home screen. Select **Folder of loose images** and choose **Preview** to check the file list. Clear **Include subfolders** to limit the search to one folder. For a multi-series TIFF, select **Container file** and choose **List series**. Tick the rows to process and choose a new output folder. **Cancel batch** keeps files that finished before cancellation.

### Compare object counts

Choose **Test Counts** on the home screen. Try **3D stack objects** and **Auto grid (recommended)** on the original practice image or after smoothing. Start before applying a binary threshold so that the sweep can compare intensity levels. Select **Run**. Inspect the counts across thresholds and open the mask preview for a row before using **Apply to macro**. Reopen **Edit Macro...** to see the threshold at the end of the chain.

![Test Counts on the original practice stack with five objects at the selected threshold](imaging-assets/macro-counts.png)

If Fiji shares the Python process, Test Counts offers to use regions already in its ROI Manager. For a separate Fiji window, save the regions as a ZIP file and select **Load reference...**. You can also use a labelled TIFF, a CSV of object centres or Cell Counter XML.

The highlighted row gives five objects at about 119 intensity units on the unfiltered practice stack. The same count persists over neighbouring thresholds. Use **Scrub...** to inspect the mask as you adjust the threshold. **Export CSV...** saves the comparison and a JSON file beside it. **Load sidecar...** restores the saved rows and settings. A Python export also restores the filter chain. A Java export identifies the macro by its hash, so load the matching macro before opening the saved results. Reload any reference labels and choose **Run** to measure the current image before previewing or applying a threshold.

For several images choose **Run batch...** in Test Counts. Choose **Run folder...** to process a directory. The picker reads available channels from the images. The primary channel starts selected. Check any others to compare and save a new CSV. **Open batch heatmap...** shows each file, series and channel separately. Automatic grid columns compare the same step within each channel’s range. Hover over a cell for its intensity threshold. The CSV numbers series from zero and channels from one. Click a heatmap cell to inspect its mask. For a time series, the counter processes the slices of each frame consecutively as one stack. Use separate images for independent counts per frame.

![Two series and two channels with ten threshold steps in the batch heatmap](imaging-assets/macro-batch.png)

### Process a folder

**Run as batch...** takes multiple grayscale TIFFs and a new output folder. **Save as batch macro...** creates a Python script for repeating the loaded single-input recipe. For a script saved as `batch.py`, run the following from the folder containing the script. The first argument names your TIFF folder. The second names a new output folder.

```bash
python batch.py input_images processed_images
```

Each output folder contains the processed TIFFs, a JSON recipe and equivalent Python code. Existing folders are protected.

## Choose a trained detector in PyFLASH

Select a detector and model to see whether weights are available locally. Click **Check hardware** to see what the model environment detects. The memory estimate includes the input and labels. Allow additional memory for the model and intermediate calculations.

![StarDist with locally available weights and a CPU-only runtime](imaging-assets/detector-device.png)

After [installing the optional models](install-imaging.md#trained-models), open **Objects**. Select **StarDist · 2D** for a single plane, **StarDist · 3D** for a network that sees the volume, or **Cellpose** for a plane or stack. The default model depends on the method.

#### Give Cellpose a second image

Choose **Cellpose · 2D or 3D** and **cyto3** or **cyto2**. Use the cell-body image for detection and an aligned nuclear image as **Companion channel**. Leave **None** selected for single-channel detection. The companion controls are disabled for **nuclei** and **cpsam**.

**Default** processes the companion with the default Macro Builder filter. Choose **Raw** to pass it through unchanged. To use your own filter, click **Load filter...** and choose a supported Fiji macro (.ijm) or Macro Builder recipe (.json). **Custom** appears when the file loads. Filters that move or flip the companion image would break alignment and are rejected. If loading fails, the previous selection stays active.

**Save project** stores the custom steps with the selected companion. You can reopen the project without the filter file. The measurement channel stays independent.

![Companion channel and filter controls on the practice stack before measurement](imaging-assets/cellpose-companion.png)

![StarDist with TrackMate distances and maximum frame gap](imaging-assets/controls.png)

For slice-by-slice detection select **StarDist · 2D + TrackMate**. Confirm the horizontal calibration. **Linking max distance** limits motion between adjacent planes. **Gap closing max distance** limits connections across missing detections. The example uses a maximum frame gap of 2 to allow one empty plane. The default is 1. Increase **Probability** to retain fewer candidates. **Min. slices per object** counts planes with detections, excluding empty gaps. Lower **Overlap (NMS)** to suppress more overlapping detections. Scroll to set size and edge exclusions, then select **Measure and review**. Inspect the boundaries at several depths.

## Train a StarDist3D model

Choose **StarDist · 3D**, then **StarDist Options...**. This optional workflow calls the separately installed [StarDist3D training runtime](install-imaging.md#stardist3d-training). If detection fails, use **Locate plugin...** and select the trusted Fiji plugin JAR or its Python settings registry.

Use **Create example** in an empty output folder for six synthetic annotated stacks. To use your own data, load a settings file and select an annotated pairs CSV with image, labels, specimen_id and split columns. Keep specimens separate across train, validation and test. Choose **Validate data** before **Train** and select a new output folder. **Resume** reuses the training folder and matching checkpoints. Increase the total epoch count first. For example, change one epoch to two to run one additional epoch. **Fine-tune** starts in a new output folder from the selected model.

For **Evaluate test**, choose the trained model and a separate empty output folder. **Review TIFFs** compares raw, labelled and predicted volumes at a shared slice. **Use model** applies the selected model path and its recorded thresholds. Keep this model available for replay. Sample training verifies the workflow and does not establish biological accuracy.

## Review the linked objects

In the [guided desktop](imaging-desktop.md#choose-a-trained-detector-in-pyflash), open a two-channel TIFF containing planes 26 through 31 of the sample and choose **StarDist · 2D + TrackMate**. Confirm Z, Y and X spacing of 0.29, 0.26 and 0.26 µm as in the [Python example](trained-models.md#link-2d-detections-through-depth). Choose **Measure and review** and drag the depth slider. Select an outlined object to exclude its whole linked ID, then select it again to restore it.

![StarDist detections linked across six depth planes and shown over the raw channels](imaging-assets/linked.png)

The [Allen Institute for Cell Science sample supplied through scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.cells3d) is shown with the PyFLASH display colours and outlines. In this six-plane example 124 detections formed 21 linked objects. The count covers the entire stack, including objects outside the displayed plane. No reference annotation is supplied for this comparison.

## Arrange panels in FigurePanelBuilder

In **Results**, choose **Open FigurePanelBuilder editor**. Choose how to select representative images.

- **Quick** ranks fields using the brightest 1% of pixels in each channel.
- **Existing result** uses a measured column with one finite value for every image. On the practice images choose **Count** and enter **Cell counts** as the save name. In **Choose images**, you can rank either animals or individual fields.
- **None** starts a manual selection with no suggested images.

![Choosing Count as the guiding statistic](imaging-assets/figure-statistic.png)

Choose **Assign conditions**. The separate window receives whole fields, detection and signal channels, group, subject and horizontal pixel size. The **Section** column shows the field identifier, so fields F1 and F2 remain distinct for a single subject. It starts with a maximum projection. Check **Channels**, choose the images, set the layout and export. **Build image panels** remains available for immediate export without opening the editor. Object exclusions affect measurements and leave the source pixels unchanged.

![Six fields with subject names and field identifiers in the Section column](imaging-assets/handoff.png)

In **Choose images**, select the **B** tab to see the fields from the second group. A point in the Count plot represents one field. Select a different section to override the suggestion. Display limits affect the preview without changing measured counts.

![Group B and the two current picks ranked by Count](imaging-assets/figure-group-b.png)

New figures start with **Rank fields**, matching Java FLASH. Choose **Use suggestions** to restore the recommendations after a manual pick. Every field counts equally, so animals with more fields contribute more to the group mean. The practice picks are subject **1**, field **F1** in A and subject **02**, field **F2** in B. Ties use the first field in the list.

![Field ranking with three cells in each selected image](imaging-assets/figure-fields.png)

Choose **Rank subjects** to give each animal equal weight. The editor averages its fields before ranking and suggests the first section of the winning animal. On the same data this gives **01 F1** and **02 F1**. Changing the ranking resets earlier overrides. Reopened projects keep their saved ranking. Standalone FigurePanelBuilder starts with subject ranking. The example below uses **Rank fields**.

In **Export**, choose an existing parent folder. Leave **PNG**, **Individual panels** and **Quantification, manifest and methods** selected. Choose **Build figure**. For this example, open `Figure Panels/Cell_counts` and look for these files.

- `figure.png` shows both groups with their nuclei, signal and merged images.
- `Individual Images/A` and `Individual Images/B` contain the separate channels and merges.
- `Supporting files/group_quantification.csv` records the count for each field. Filter **Chosen** to see the fields in the figure.
- `figure.fpb.json` stores the measurement, picks, layout and contrast limits.

![Rebuilt practice figure with one field each for groups A and B](imaging-assets/figure-rebuilt.png)

To resume, send the same fields from PyFLASH, choose **Open project...** in FigurePanelBuilder and select `figure.fpb.json`. The saved figure opens in a second window. Keep the PyFLASH project because the figure settings contain no image pixels. Use **Save project...** to keep an unfinished draft before export.

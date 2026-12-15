# Measure images in the PyFLASH desktop

[Install the imaging tools](install-imaging.md)

## Start with practice data

Open **PyFLASH Imaging** using the desktop installation's **pyflash-imaging** launcher. Keep the synthetic images selected. In **Images**, choose **Count and measure objects**. Use **Nuclei** to detect objects and **Signal** for fluorescence.

![Select images, task and channels](imaging-assets/inputs.png)

For real measurements choose **Open TIFF** or **Open CSV**. A sample sheet needs path, subject and condition columns. Select each field above the preview and check its channels, depth and spacing. Use **Orient, calibrate or prepare images** before drawing.

## Choose what to measure

- **Intensity only** goes straight to measurement. Use the Signal preview to check the raw channel. The planes table gives each slice's sum and mean.
- **Object intensity profiles** adds radial and directional tables. Increase radial bins for finer partitions. With small objects more bins can be empty.
- **Compare two object channels** detects the second channel using its own threshold. For the practice fields enter 10. Optional XY radii request planar distance curves over the complete rectangular image.
- **Distance to a line** requires a line in each field. Select **Draw line**, click points along the reference and press **Finish**. Change field and repeat.

To restrict measurement, select **Draw region**, click the polygon vertices and press **Finish**. A gold outline marks the boundary. Use **Undo point** to correct it. With drawing mode selected, **Clear** removes the current selection. **Open ROI** reads an ImageJ region. **Save ROI** writes a newly drawn polygon.

## Prepare and count

1. Select **Next · Macro Builder**. For the worked example select **Smoothing**, **Gaussian Blur**, set sigma to 0.6 and choose **Add step**. Compare Original with Processed. Double-click a step, edit its values and choose **Replace selected**. **Undo** restores the previous recipe. **Export processed TIFFs** applies the recipe to the complete selected channel in every field without object detection. **Save** records commands without images. **Load** accepts saved recipes and simple ImageJ filters.
2. Select **Next · Objects**. Use **3D Objects Counter+**, threshold 100, minimum size 1 and no maximum. The threshold includes equality. For touching objects try **Watershed**.
3. Select **Measure all fields**. Expect 17 objects across six fields. For an unfamiliar input choose **Compare thresholds on this field** before measuring the batch.

![Preview a recorded filter](imaging-assets/recipe.png)

![Two objects outlined after detection](imaging-assets/detection.png)

## Correct a label

Select **Review** and the first field. Click the left object once. Amber indicates an excluded object. Click it again to restore it. Leave it excluded for this example.

![Review one excluded and one retained object](imaging-assets/review.png)

## Read and save results

Choose **Results**. The first subject now has one object. The subject named 1 has two fields and a mean count of 3.5. Each subject appears once per condition. Use the table selector to switch between subject, field, object and additional measurements.

![Subject summary after excluding one object](imaging-assets/results.png)

**Export results** creates a new directory with spreadsheets, CSV tables, maps where applicable and settings. **Save project** stores images and current settings. **Open project** restores them. Reviewed projects use saved maps. Keep an earlier copy if you plan to repeat detection. **Build image panels** uses whole fields. **Compare groups** uses the subject table and requires independent subjects.

[Read the field definitions](image-results.md) · [Edit labels in napari](napari.md)

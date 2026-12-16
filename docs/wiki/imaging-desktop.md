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

## Use the standalone MacroBuilder

Open the [standalone desktop](install-imaging.md#macro-builder-alone). Select **Practice** or **Open TIFF**. Drag the depth slider to inspect matching planes. The display contrast is independent on each side.

![Original synthetic plane and processed mask](imaging-assets/studio.png)

1. Search by name or select a category and command. Adjust the parameters and choose **Add step**.
2. Double-click a recorded step to load its values, edit and choose **Replace selected**. Reorder, remove, undo or redo as needed.
3. Select **Stop at selected step** to inspect the intermediate image. Use **Add channel** for a second aligned input and **Combine a channel** for an optional branch recipe.
4. **Save** writes the recipe. **Load** reads JSON or supported ImageJ filter statements. **Python** generates equivalent calls. **Export processed TIFF** runs the full recipe. **Batch TIFF files** applies a single-input recipe to multiple files.

## Choose a trained detector in PyFLASH

After [installing the optional models](install-imaging.md#trained-models), open **Objects**. Select **StarDist · 2D** for a single plane, **StarDist · 3D** for a network that sees the volume, or **Cellpose** for a plane or stack. The default model depends on the method.

![StarDist with TrackMate distances and maximum frame gap](imaging-assets/controls.png)

For slice-by-slice detection select **StarDist · 2D + TrackMate**. Confirm the horizontal calibration. **Link distance** limits motion between adjacent planes. **Gap distance** limits connections across missing detections. The example uses a maximum frame gap of 2 to allow one empty plane. The default is 1. Increase **Probability** to retain fewer candidates. Lower **Overlap limit** to suppress more overlapping detections. Scroll to set size and edge exclusions, then select **Measure and review**. Inspect the boundaries at several depths.

## Review the linked objects

In the [guided desktop](imaging-desktop.md#choose-a-trained-detector-in-pyflash), open a two-channel TIFF containing planes 26 through 31 of the sample and choose **StarDist · 2D + TrackMate**. Confirm Z, Y and X spacing of 0.29, 0.26 and 0.26 µm as in the [Python example](trained-models.md#link-2d-detections-through-depth). Choose **Measure and review** and drag the depth slider. Select an outlined object to exclude its whole linked ID, then select it again to restore it.

![StarDist detections linked across six depth planes and shown over the raw channels](imaging-assets/linked.png)

The [Allen Institute for Cell Science sample supplied through scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.cells3d) is shown with the PyFLASH display colours and outlines. In this six-plane example 124 detections formed 21 linked objects. The count covers the entire stack, including objects outside the displayed plane. No reference annotation is supplied for this comparison.

## Arrange panels in FigurePanelBuilder

In **Results**, choose **Open FigurePanelBuilder editor**. The separate window receives whole fields, detection and signal channels, group, subject and horizontal pixel size. It starts with a maximum projection. Check **Channels**, choose the images, set the layout and export. **Build image panels** remains available for immediate export without opening the editor. Object exclusions affect measurements and leave the source pixels unchanged.

![FigurePanelBuilder with six fields and two channels plus a merge](imaging-assets/handoff.png)

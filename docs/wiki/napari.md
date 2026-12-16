# Review object labels in napari

[Install the imaging tools](install-imaging.md)

## Prepare layers

Use a napari environment with the PyFLASH imaging packages and a compatible Qt backend. Open matching grayscale image layers. Use a single plane or a Z, Y, X stack with identical shape, position, scale and units. Split colour, time series and multiscale data first.

## Detect and edit

1. In **Plugins** open **PyFLASH imaging**. Select **Refresh layers** after adding or renaming layers.
2. In **Images**, choose the detection and raw intensity layers. Enter a subject ID and condition. Select **Layer scale is in µm** only when the layer scale is calibrated in micrometres.
3. In **Macro Builder**, optionally choose a filter and **Preview as new layer**. Keep the original detection layer selected to avoid applying the filter twice.
4. In **Objects**, choose size limits in voxels and whether to exclude objects on the image edges in XY. Set the threshold for the counter, or select a [trained detector](install-imaging.md#trained-models). For 2D detections linked through depth, select **StarDist · 2D + TrackMate**, confirm the distance units and set the maximum frame gap. Choose **Count into new labels**. The dock switches to **Review**. The label layer contains one positive integer for each object. Zero is background.

![Two separately coloured object IDs over the central practice plane](imaging-assets/napari.png)

This example uses the first practice field at threshold 100. The two coloured regions are distinct IDs. Their colours do not represent signal strength.

## Save corrections

Use napari's label eraser to remove one ID across all depth planes. Choose **Measure labels** again. Expect one remaining object in this example. A single surviving voxel still counts. To add an object paint a new positive ID.

Use **Export tables** for a new PyFLASH results directory or **Save project** for a portable project with the edited labels. Reopen the project in the [desktop](imaging-desktop.md). The original image layers remain unchanged.

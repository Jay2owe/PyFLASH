# Inspect and save intensity profile figures

[Return to the desktop walkthrough](imaging-desktop.md#profile-objects-from-an-imagej-selection-or-label-image)

## Reproduce these figures

1. [Download the sample and plotted values](imaging-assets/profile-curves.zip). Extract the outer archive. Leave the two ImageJ selection archives intact.
2. In **FLASH Home → Profile individual images...**, set **Objects from** to **ROI set file**. Choose `cells.zip` as the object set and `Selected.zip` as the optional region set. This selects objects 1 and 5.
3. Choose `Signal.tif` for **Raw 1** and `Marker.tif` for **Raw 2**. In **Profile settings...**, keep **Raw 1** as the reference, **Object mask** as the sampling area and **Per-object min/max** as the normalisation. Choose **Measure**.
4. Use **Profile** or **Next** to switch curves. For a batch, **Image or classes** switches images. Reopen this window from **Results → Aggregate figures**.

## Read a point or save its values

Each point averages the objects that have a measurement in that bin. Each object contributes equally. The error bars show one standard error of the mean across objects. A single object has no error bar. A bin with no measurements leaves a gap. These bars describe variation within the image and cannot establish a difference between animals.

Tick **Save aggregate figures** in profile settings and use **Auto-save** or **Export results**. The **Figures** folder contains a PNG and a matching CSV for each curve type. Read **Series** for the channel or class, **Position** for the horizontal coordinate, **Value** for the plotted mean, **Count** for the number of contributing objects and **SEM** for its standard error. Clear **Save aggregate figures** for tables alone. You can still view the plots.

## Compare the centre and edge

**Radial** uses **Radial bins** (20 here). Zero is the object centre. One is the furthest sampled point. With small objects, reduce the bin count to decrease gaps.

![Signal and Marker against normalised radius](imaging-assets/profile-radial.png)

**Concentric shells** divides the radius into broader bands. **Shells** is 3 here. **Shell intensity** averages the normalised signal in each band.

![Mean intensity in three shells](imaging-assets/profile-shellintensity.png)

**Shell overlap** compares each channel with the **Correlation reference** inside each band. It divides the sum of paired intensity products by the product of the two intensity vector lengths. The reference compared with itself gives 1 wherever its length is nonzero. The **Shell_overlap** table contains the coefficient for each object and shell.

![Overlap with Signal in each shell](imaging-assets/profile-shelloverlap.png)

## Compare directions around the centre

**Angular / ring completeness** uses **Angular bins** (12 here). Each point represents a 30-degree sector, clockwise from the positive X direction. **Ring threshold** affects the completeness measurement.

![Normalised intensity around the object](imaging-assets/profile-angular.png)

## Follow the image axes

**Marginal X/Y/Z** averages intensity across the other coordinates. **Curve bins** is 50 here. Zero marks the centre. The practice image has only three slices, so only three depth positions have measurements.

![Marginal X, left to right](imaging-assets/profile-marginalx.png)

![Marginal Y, top to bottom](imaging-assets/profile-marginaly.png)

![Marginal Z, through the stack](imaging-assets/profile-marginalz.png)

## Follow the object's axes

**Principal axis** uses **Curve bins** (50 here) along three perpendicular directions defined by the object's shape. The reference channel sets the direction shared by the channels. Near-symmetric objects can give unstable directions.

![Major axis along the largest spatial spread](imaging-assets/profile-principalmajor.png)

![Minor axis along the second direction](imaging-assets/profile-principalminor.png)

![Third axis along the smallest spatial spread](imaging-assets/profile-principalthird.png)

## Compare shape classes

After [classifying objects](imaging-desktop.md#classify-objects-by-intensity-profile-and-texture), select **Shape classes** for the channel in **Image or classes**. Each line averages assigned objects across the analysed images for the selected **Profile class curve**. Read the object counts before interpreting a small class.

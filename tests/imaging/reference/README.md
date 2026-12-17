# FLASH object reference

[Desktop workflow comparison and acceptance checks](desktop-workflows.md) tracks the open differences between the Java plugins and Python applications.

The two-channel synthetic TIFF comes from [FLASH 5.4.0 demo data](https://github.com/Jay2owe/FLASH/tree/main/demo/data) under the [original licence](LICENSE). The Java capture calls the released FLASH interface at cutoff 100, measuring the unmodified second channel. Run capture.py with the TIFF, a system-separated Java classpath containing the three JARs in the hash manifest and a new empty destination path. Compare labels exactly and all table columns by integer object label to absolute tolerance 1e-9. This reference covers the native counter on one fixture only.


## Fiji Script Editor

On Windows with pywin32, set `FIJI_EDITOR_TEST=1` and `FIJI_HOME` to the Fiji.app directory. Run [the editor checks](../test_fiji_editor.py) through the imaging test runner with a capture directory. The runner opens the installed Script Editor on an isolated desktop, loads each generated script and presses Run. Its [Groovy fixture](EditorReference.groovy) is for this private test process only. Never run the fixture inside a working Fiji session because it terminates its own Java process.

## Zeiss importer comparison

Use the [public aicspylibczi test resources](https://github.com/bioio-devs/aicspylibczi/tree/418b4ff0a83c615e11acb80179906fd6b73493e3/c_tests/resources). Put `s_3_t_1_c_3_z_5.czi` and `CD_s_1_t_3_c_2_z_5.czi` outside the repository and set `CZI_TEST_ROOT` to that directory. Set `FIJI_HOME` to Fiji.app. Run [the vendor test](../test_vendor.py) in a separate pytest process so its Java classpath includes the Bio-Formats importer. It checks the file hashes, series, frames, pixel spacing, channel arrays and calibrated filter preview.

## Spatial and filter references

Compile SpatialReference.java with Object_Colocalization_Suite-0.1.1.jar and ij-1.54p.jar. Run SpatialReference with those same dependencies in a new directory using a headless JVM. The resulting spatial.csv contains primary values, partner and classification for seven methods on paired squares and extruded stacks in both directions. The metrics.csv file covers intensities on a fixed 40 by 40 field, plus four observed planar curves. The filters.csv file captures six float-image filters on 121 pixels. The test checks these fixtures in test_java_comparison.py. Scope is limited to these settings, including 100 intensity permutations and five-pixel blocks. Random generators differ across runtimes.

## Optional real-image check

The integration test uses the Allen Institute cells3d sample via scikit-image and pooch when PYFLASH_CELLS3D is 1. The input remains in scikit-image's cache. It checks total raw signal against array indexing and round-trip labels. The sample contains no reference segmentation. Set IMAGING_CAPTURE to an existing, private scratch directory for offscreen desktop captures.

## Installation check

Run clean_install.py with an archive of the candidate including all five source trees, the root project metadata, licence and readme. The check builds five wheels, tests the four independent imports, installs the matching PyFLASH imaging extra and checks that the headless measurement loads no user interface.

The ProfileReference.java fixture uses Object_Intensity_Profiling-0.3.1.jar with ij-1.54p.jar. It records the default 20 radial bins, 12 angular bins and three shells on an anisotropic, nonuniform stack. Compare all 140 rows in profiles.csv including empty bins.

## Optional model checks

Use a dedicated Python 3.12 workspace with uv. The reference runner model_check.py accepts a trusted local models.zip containing the ObjectSegmentation Python sources, tests/imaging/reference/infer.py and an installed Fiji TrackMate jar set under jars. It creates .models, resolves the pinned CPU stack, unpacks into model-source and measures the Allen Institute cells3d sample. Keep this archive private. No Fiji jars or model weights ship in these wheels. The separate sam_check.py uses the same model-source folder with a Cellpose 4 environment.

For installation checks, add tests/imaging/reference/check_models.py and docs/wiki/trained-models.md to the candidate source archive. From the prepared workspace run `python clean_install.py candidate.zip --models --runtime-root .`. This executes the local, trusted worked examples and compares every linked label with the installed offscreen desktop. Use FIJI_HOME for the gated tests in test_trackmate.py. A passing example checks execution, label identity and raw sums. It does not establish biological accuracy.

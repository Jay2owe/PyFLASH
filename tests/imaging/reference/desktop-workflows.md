# Java and Python desktop workflow comparison

Working checklist for the Python ports. The first review compared PyFLASH at `910068d` and FigurePanelBuilder at `436e9a0` with FLASH at `45ad871`, Macro Builder at `145d6e8` and the Java sources in the FigurePanelBuilder checkout. Look for the named classes and methods when line numbers move.

Four reviewers traced the workflows in source. **Open** means a difference needs a fix or a narrower comparison. **Checked** requires exercising the action and inspecting its outcome. For visible changes inspect a populated window after the action, including compact width where it matters. Keep original files untouched and compare measured values with a Java fixture before claiming numerical agreement.

## First fixes

| State | User action and consequence | Reference to compare | Acceptance check |
|---|---|---|---|
| Checked | Export a second figure to the same parent. Existing figures are preserved in the desktop build at `2545e3b`. | FigurePanelBuilder Java `Step5Export`, `OutputTree.nextFigureDirectory` and Python `desktop.browse`, `export_page.begin_export` | Export twice. Declining leaves the first export intact. Accepting creates a distinct numbered folder and Open folder points to it. |
| Checked in Python projects | Save a folder project before picking a section or finishing the scale bar. Desktop build `2545e3b` restores these drafts in JSON. The Fiji exchange format still requires compatible settings. | `FPBWizard.saveProject`, `FigureProjectIO.capture` and `project_page.Projects.save_project` | Deselect all manual picks, save, reopen, recover the empty selection and select a section. Preserve source hashes. Keep export disabled until valid. |
| Checked selections and Quick cell count | All five stage lists match FLASH 5.4.0. The other four complete runs still need exercising. | FLASH `FLASH_Pipeline.applyRecipe`, `PipelineRecipe.fromSelections`, five bundled JSON files and `imaging/pipeline_panel.Pipeline` | Compare all five selections to the bundled files, plus clear, last run and custom save/load. A cancelled stage must stop later exports. |
| Checked | Check inputs before starting. Truncated TIFF data stops import. Disk and permission failures are simulated in tests. The export destination is checked again at save time. | `FLASH_Pipeline.runPreFlightGuards`, `PreFlightChecks` and `Pipeline.run` | Exercise a truncated file, duplicate identity, absent calibration, low space and unwritable output. Block writes to unsuitable targets and preserve valid in-memory work. |
| Checked on TIFF and OME-TIFF | Create a project from a raw folder. Verified series selection, frame calibration, roster conflicts, filename preview and reopening. Vendor formats, the full Java grammar editor and multi-region projects need separate comparison. | `ProjectBuilderDialog` and `imaging/home.Home.create`, `fields.read_manifest` | Scan a nested folder, review inferred subject and condition labels, correct ambiguous matches, import a roster and reopen the project. Preserve multiple condition axes. |

The regression test `test_draft_and_repeat_export` in FigurePanelBuilder exercises both paths, including cancellation and a recursive rescan after export.

## Analysis and results

| State | User action and consequence | Reference to compare | Acceptance check |
|---|---|---|---|
| Checked | Assign different drawing channels to named regions in one session. The first set is active for measurement. | `RegionSetupPanel.toSpecs` and `imaging/region_dialog.Regions.start` | Draw two sets against different channels, cancel once and then save. Check both channels and masks on reopen. |
| Checked on cyto3 | Companion choice, preset filter, project replay and napari layer refresh. Direct Cellpose 3 matched labels for a 2D pair. The 3D array order and masking use a test model. Custom companion macro files remain outside the preset selector. | `ThreeDObjectAnalysis` companion channel handling and `ObjectSegmentation/models.segment_model` | For a supported model check channel order, alignment, saved choices and label output against the same paired data. Reject unsupported model versions explicitly. |
| Open | Select extended measurements for branched objects. The standalone Python counter lacks the full optional catalog. | 3D Objects Counter Plus `ExtendedFeatureCatalog` and `ObjectSegmentation.measure_objects` | Cross-check existing profile outputs first, then compare fractal, lacunarity, Sholl and skeleton columns on calibrated objects. |
| Checked | Correct condition assignments directly from statistics. The four practice identifiers remain distinct across save and reopen. | `StatisticalAnalysis.showConditionDialog`, `imaging/statistics_dialog.Statistics.run`, `aggregation_dialog.AggregationDialog` | Start with one condition, correct it in context, rerun and check the subject counts and saved assignments. |
| Checked | A named preset restores the selected grouping. Verified Treatment in the statistics table and workbook while preserving the original Condition values. | `StatisticalAnalysis.buildStatTestControls`, `showConditionDialog` and `imaging/subject_tests.PRESETS` | Choose one of two axes, save custom pairing, distribution and post-hoc choices and recover the same groups after reopening. |
| Checked on Count | Carry a measured field statistic into a named representative figure. Checked same-process and separate editor transfer plus saved measurement, selections and display limits. | `RepresentativeFigureAnalysis.showStatisticChooser`, `imaging/panel_handoff.open_editor`, FigurePanelBuilder `channel_page` | Choose a measured column in the workspace, review ranked candidates, save under a name and rebuild with unchanged ranges and picks. |

## Macro Builder

| State | User action and consequence | Reference to compare | Acceptance check |
|---|---|---|---|
| Checked on PNG and OME-TIFF | Shared series, time and channel choices for the launcher and filter editor. The Bio-Formats check uses OME-TIFF. Vendor-specific formats remain untested. | Java `SessionDialog`, Python `MacroBuilder/desktop.open_file`, `add_channel`, `containers` | Open a grayscale PNG and a microscopy container, select series and channel, reject shape mismatches without replacing the current input. |
| Checked on OME-TIFF | Enter, edit, record and replay calibrated filter widths. Tested with the TIFF and Bio-Formats readers. Vendor files remain untested. | `ArgsEditorModel` and `MacroBuilder/editor.MacroEditor` | With 0.5 µm pixels, 2 µm must store 4 pixels. Include unequal spacing and an uncalibrated image. Verify recipe replay and editing. |
| Checked on test images | All nine methods with both polarities matched Fiji 1.11.0 in 108 cases. Phansalkar settings and mask survived JSON and IJM round trips. | `FilterCatalog`, `FilterExecutor`, `MacroBuilder/commands._bernsen` and `extended` | Compare method list, foreground polarity, radius and optional parameters with Fiji. Round-trip a Phansalkar step and compare pixels. |
| Checked on shared lines | Fiji ran and re-exported a reused line. Editing updates both uses. Unknown plugin calls report the line and preserve the active recipe. Filters on a shared reference still need JSON. | `FilterMacroParser`, `IjmToDagLoader`, `MacroBuilder/presets` and `imagej` | Import, edit and re-export a shared-output graph. Identify unsupported lines and preserve the existing recipe on failure. Never execute arbitrary imported text. |
| Host difference | Record actions from an external Fiji window. The standalone recorder captures its own actions. | `RecorderDialog` and `MacroBuilder/recorder.Recorder` | Distinguish application-local recording from Fiji-wide capture. Validate any optional Fiji bridge separately. Keep standalone recording independent of Java. |

## Findings that should not trigger a rewrite

- **Line distances.** `LineDistanceAnalysis.resolveSectionIndex` reads the trailing number of Region, SCN or ROI. It does not select by the object's Z coordinate. Compare region ordering with Python's per-field lines before changing any distance calculation.
- **Representative picks and contrast.** Both chooser implementations provide display ranges, cohort histograms, statistic-guided suggestions and group picks. The Python editor also opens individual files and distinguishes mixed channel counts. Keep those conveniences.
- **Other existing workflows.** Branch editing, basic parameter sweeps, workbook previews, radial profile extent and spatial method selection were present on both sides. Presence alone does not establish identical outputs.
- **Restoration.** The Java Wiener and Tikhonov commands behaved differently from the direct Python inverse filters on the synthetic reference. See [the comparison test](../test_restoration.py) and [the user guide](../../../docs/wiki/imaging-desktop.md). Do not claim interchangeability.

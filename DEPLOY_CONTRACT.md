# PyFLASH deploy contract

## Scope and baseline

The distribution is `PyFLASH-analysis` and the import package is `PyFLASH`.
## Artifacts and destinations

- Build and Twine-check one wheel and one source distribution.
- Commit/push `Jay2owe/PyFLASH` and create the exact version tag.
- Publish to PyPI as `PyFLASH-analysis` using the existing release workflow.
- Publish the matching documentation through Read the Docs at
  `https://pyflash.readthedocs.io/` and verify the versioned docs links.
- Verify the exact PyPI version and clean wheel import.

One combined test run must cover the analysis API, CLI/figure commands,
publication artifact generation, and the documented notebook-style install.
Do not publish notebooks, private paths, credentials, or raw lab data.

## Imaging packages

Each companion has its own DEPLOY_CONTRACT.md and a manual GitHub workflow bound to its PyPI project. Verify the published wheel and source archive against the exact build hashes before continuing. Claude and Codex share the same headless actions. Require fresh output folders and exercise the editor with mouse and keyboard input through export.

Build MacroBuilder-imaging and ObjectSegmentation first, then ObjectIntensityProfiling and ObjectColocalizationSuite, then PyFLASH-analysis. Check each candidate wheel and its licence. Verify that MacroBuilder works before installing PyFLASH. Exercise the optional model environments independently with the trained-model guide and TrackMate gap fixtures. Confirm the FigurePanelBuilder editor receives the correct fields, channel labels and calibration. Keep third-party weights, Fiji jars and runtime paths out of every distribution. Pin the intended PyFLASH version for the desktop, imaging and napari extras. Install the selected candidate wheels together in isolation before publication. Confirm numerical imports leave Qt unloaded, test the guided workflow and the installed napari manifest, run the practice recipes, and compare against the frozen ImageJ outputs. Check the image actions through the installed control command and repeat a saved project after correcting labels. Publish each dependency and verify its availability before the consuming distribution. The Fiji release has a separate lifecycle.

Use the candidate environment’s Python to run [the installed launcher check](tests/imaging/installed_launchers.py) with `-I` after installing the desktop wheels together. Review the populated screenshots in the check output. Check that switching FigurePanelBuilder groups replaces the images, selecting a channel changes both picks, Macro Recorder returns its recipe to Test Counts, and FLASH Home opens a populated workspace. Compare the shortcut targets with the environment containing those wheels.

## Documentation surfaces

Every release reviews and updates the documents listed under `update` below;
`ignore` lists records that are not release documentation (development logs,
plans, frozen reproduction sources, tests and generated sites).

<!-- deploy-doc-surfaces: {"update": ["MacroBuilder/DEPLOY_CONTRACT.md", "MacroBuilder/README_AI.md", "MacroBuilder/MacroBuilder_context.json", "MacroBuilder_context.json", "ObjectSegmentation/DEPLOY_CONTRACT.md", "ObjectSegmentation/README_AI.md", "ObjectSegmentation/ObjectSegmentation_context.json", "ObjectSegmentation_context.json", "ObjectIntensityProfiling/DEPLOY_CONTRACT.md", "ObjectIntensityProfiling/README_AI.md", "ObjectIntensityProfiling/ObjectIntensityProfiling_context.json", "ObjectIntensityProfiling_context.json", "ObjectColocalizationSuite/DEPLOY_CONTRACT.md", "ObjectColocalizationSuite/README_AI.md", "ObjectColocalizationSuite/ObjectColocalizationSuite_context.json", "ObjectColocalizationSuite_context.json", "MacroBuilder/README.md", "ObjectSegmentation/README.md", "ObjectIntensityProfiling/README.md", "ObjectColocalizationSuite/README.md", "README.md", "PyFLASH/README.md", "CHANGELOG.md", "CITATION.cff", "README_AI.md", "pyflash_context.json", "PyFLASH/README_AI.md", "PyFLASH/pyflash_context.json", "PyFLASH/aiify_map.md", "PyFLASH/aiify_prepared/*", "PyFLASH/ui/guide/*.md", "PyFLASH/ui/static/manual-pages.js", "PyFLASH/ui/static/tutorial-lessons.js", "mkdocs.yml", "docs/wiki/**", "docs/ui-workflow.md", "demo/README.md"], "ignore": ["docs/project-contracts.md", "docs/reproducibility-run.md", "docs/software-development-alignment.md", "docs/ui-function-usability-plan.md", "docs/ui-performance.md", "demo/ui-rework/**", "reproduce/**", "reproducibility/**", "tests/**", "site/**"]} -->

Gates before tagging:

- `python <deploy skill>/scripts/doc_surfaces.py check --root .` passes, and
  `doc_surfaces.py changed --since <previous tag>` shows each changed
  user-visible behaviour has its document reviewed.
- The in-app Help manual matches the guide: rebuild
  `PyFLASH/ui/static/manual-pages.js` with the ui-design tutorial kit's
  `build-manual` from `PyFLASH/ui/guide/`, and the file does not change.
- `pytest tests/test_tutorials_browser.py` passes: every tutorial walks with no
  problems at 1366x768 and 1920x1080, every app action is covered, the Help
  manual opens and matches the guide pages, and a tutorial leaves the person's
  own session and saved workspace unchanged.
- `python scripts/generate_agent_context.py --check` passes.

## Scientific verification and publication

GitHub runs the architecture checks and the portable regression and browser
tests. The full release contracts and frozen scientific regressions run in
a separate clean verification checkout with access to the lab inputs.
See [Executable development checks](docs/project-contracts.md) for the
commands that produce the passing commit receipt.

Only after those checks pass, set the `pypi` environment variable
`PYFLASH_SCIENTIFIC_VERIFIED_COMMIT` to the exact verified commit. The
publish job requires an exact match with the tag's commit and the build job
requires the tag to match the package version. Keep the receipt private.
Build and publish from the public checkout, which has no lab input folders.

The existing PyPI workflow uses its environment's API-token secret. Verify
the resulting version and artifact hashes independently on PyPI after upload.

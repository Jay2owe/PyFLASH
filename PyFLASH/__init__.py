"""
PyFLASH — ImageJ confocal microscopy data processing pipeline.

Usage:
    from PyFLASH import create_batch, load_state, save_state
    from PyFLASH.conditions import *

    batch = create_batch("My Batch", my_conditions, "/path/to/experiments")
    save_state(batch, "my_batch.pkl")
    # ...later...
    batch = load_state("my_batch.pkl")
"""

__version__ = "0.5.0.dev0"

def demo_data():
    """Return the twelve synthetic subjects used in the two-group tutorial."""
    from io import StringIO
    import pandas as pd
    return pd.read_csv(StringIO("AnimalName,Condition,DAPI_MeanIntensity,Signal_MeanIntensity\nA01,A,49.991748046875,39.545849609375\nA02,A,49.96357421875,40.08095703125\nA03,A,49.931103515625,40.6083984375\nA04,A,49.95693359375,41.164794921875\nA05,A,49.98017578125,41.719970703125\nA06,A,49.951611328125,42.2642578125\nB01,B,49.95458984375,50.51416015625\nB02,B,49.9728515625,51.06630859375\nB03,B,49.986328125,51.615087890625\nB04,B,49.954541015625,52.157470703125\nB05,B,49.971142578125,52.72939453125\nB06,B,49.972998046875,53.239013671875\n"))


__all__ = [
    "demo_data",
    "run_group_summary_pipeline",
    # Core classes
    "Attribute", "Antibody", "cellMarker", "objectMarker",
    "Experiment", "MiniExperiment", "Batch",
    # Conditions
    "condition", "multiCondition", "conditionList",
    "zipConditions", "zipConditionLists", "ConditionBuilder",
    "group", "multiGroup", "groupList",
    "zipGroups", "zipGroupLists", "GroupBuilder",
    # Factory & IO
    "create_batch", "DataFrameExperiment", "from_dataframe",
    "save_state", "load_state", "normalize_paths",
    # Modelling
    "iterative_best_fit", "iterative_model_sweep",
    "run_linear_model_pipeline", "correlation", "adjusted_correlation",
    "data_overview", "group_comparison", "linear_model", "rhythm",
    # Outlier exclusion / marking
    "exclude_outliers", "mark_outliers", "apply_exclusions", "mark_exclusions",
    "exclude_animals", "mark_animals", "exclude_subjects", "mark_subjects",
    # Config & output control
    "Config", "stainColors",
    "get_pyflash_style", "set_pyflash_style", "reset_pyflash_style",
    "pyflash_style_context",
    "set_verbosity", "silent", "verbose", "Verbosity",
    # Spec DSL
    "run_spec",
    "run_spec_queue", "call_action",
    # Reference
    "cheat_sheet",
    "set_axis_limits", "clear_axis_limits", "lock_axis_limits",
    "format_summary_for_display",
    "publish_figures", "publish_artifacts", "embed_file", "formats",
    "extract_figure", "extract_artifact", "inspect_figure",
    "inspect_artifact", "scan_figures", "scan_artifacts",
    # Heavy submodules (lazily imported on first access)
    "plotting", "pipeline", "modelling", "stats",
]


# ── Lazy heavy imports (PEP 562) ──────────────────────────────────────
# A bare ``import PyFLASH`` (e.g. from a UI or a script that only builds or
# loads batches) should not pull in matplotlib, seaborn, scipy, statsmodels,
# scikit-posthocs, or the large plotting module.  The names below are imported
# on first attribute access instead, so all of these work without an explicit
# ``import PyFLASH.plotting`` first::
#
#     import PyFLASH
#     PyFLASH.plotting.plot_mean_bars(batch, ...)   # lazy submodule
#     PyFLASH.cheat_sheet()                         # lazy function
#     PyFLASH.stats.runOWA(...)                     # lazy submodule
#
# ``from PyFLASH import *`` still binds them (it triggers ``__getattr__`` for
# each ``__all__`` entry).
_LAZY_ATTRS = {
    "Attribute": ("PyFLASH.markers", "Attribute"),
    "Antibody": ("PyFLASH.markers", "Antibody"),
    "cellMarker": ("PyFLASH.markers", "cellMarker"),
    "objectMarker": ("PyFLASH.markers", "objectMarker"),
    "stainColors": ("PyFLASH.markers", "stainColors"),
    "Experiment": ("PyFLASH.experiment", "Experiment"),
    "MiniExperiment": ("PyFLASH.experiment", "MiniExperiment"),
    "Batch": ("PyFLASH.batch", "Batch"),
    "condition": ("PyFLASH.conditions", "condition"),
    "multiCondition": ("PyFLASH.conditions", "multiCondition"),
    "conditionList": ("PyFLASH.conditions", "conditionList"),
    "zipConditions": ("PyFLASH.conditions", "zipConditions"),
    "zipConditionLists": ("PyFLASH.conditions", "zipConditionLists"),
    "ConditionBuilder": ("PyFLASH.conditions", "ConditionBuilder"),
    "group": ("PyFLASH.conditions", "group"),
    "multiGroup": ("PyFLASH.conditions", "multiGroup"),
    "groupList": ("PyFLASH.conditions", "groupList"),
    "zipGroups": ("PyFLASH.conditions", "zipGroups"),
    "zipGroupLists": ("PyFLASH.conditions", "zipGroupLists"),
    "GroupBuilder": ("PyFLASH.conditions", "GroupBuilder"),
    "create_batch": ("PyFLASH.factory", "create_batch"),
    "DataFrameExperiment": ("PyFLASH.dataframe", "DataFrameExperiment"),
    "run_group_summary_pipeline": ("PyFLASH.dataframe", "run_group_summary_pipeline"),
    "from_dataframe": ("PyFLASH.dataframe", "from_dataframe"),
    "save_state": ("PyFLASH.serialization", "save_state"),
    "load_state": ("PyFLASH.serialization", "load_state"),
    "normalize_paths": ("PyFLASH.serialization", "normalize_paths"),
    "Config": ("PyFLASH.config", "Config"),
    "get_pyflash_style": ("PyFLASH.aesthetics", "get_pyflash_style"),
    "set_pyflash_style": ("PyFLASH.aesthetics", "set_pyflash_style"),
    "reset_pyflash_style": ("PyFLASH.aesthetics", "reset_pyflash_style"),
    "pyflash_style_context": ("PyFLASH.aesthetics", "pyflash_style_context"),
    "run_spec": ("PyFLASH.spec", "run_spec"),
    "format_summary_for_display": ("PyFLASH.export", "format_summary_for_display"),
    "set_verbosity": ("PyFLASH._logging", "set_verbosity"),
    "silent": ("PyFLASH._logging", "silent"),
    "verbose": ("PyFLASH._logging", "verbose"),
    "Verbosity": ("PyFLASH._logging", "Verbosity"),
    "call_action": ("PyFLASH.actions", "call_action"),
    "run_spec_queue": ("PyFLASH.queue", "run_spec_queue"),
    "iterative_best_fit": ("PyFLASH.modelling", "iterative_best_fit"),
    "iterative_model_sweep": ("PyFLASH.modelling", "iterative_model_sweep"),
    "run_linear_model_pipeline": ("PyFLASH.modelling", "run_linear_model_pipeline"),
    "correlation": ("PyFLASH.pipeline", "correlation"),
    "linear_model": ("PyFLASH.pipeline", "linear_model"),
    "adjusted_correlation": ("PyFLASH.pipeline", "adjusted_correlation"),
    "data_overview": ("PyFLASH.pipeline", "data_overview"),
    "group_comparison": ("PyFLASH.pipeline", "group_comparison"),
    "rhythm": ("PyFLASH.pipeline", "rhythm"),
    "exclude_outliers": ("PyFLASH.exclusions", "exclude_outliers"),
    "mark_outliers": ("PyFLASH.exclusions", "mark_outliers"),
    "apply_exclusions": ("PyFLASH.exclusions", "apply_exclusions"),
    "mark_exclusions": ("PyFLASH.exclusions", "mark_exclusions"),
    "exclude_animals": ("PyFLASH.exclusions", "exclude_animals"),
    "mark_animals": ("PyFLASH.exclusions", "mark_animals"),
    "exclude_subjects": ("PyFLASH.exclusions", "exclude_subjects"),
    "mark_subjects": ("PyFLASH.exclusions", "mark_subjects"),
    "cheat_sheet": ("PyFLASH.plotting", "cheat_sheet"),
    "set_axis_limits": ("PyFLASH.plotting", "set_axis_limits"),
    "clear_axis_limits": ("PyFLASH.plotting", "clear_axis_limits"),
    "lock_axis_limits": ("PyFLASH.plotting", "lock_axis_limits"),
    "publish_figures": ("PyFLASH.publication", "publish_figures"),
    "publish_artifacts": ("PyFLASH.publication", "publish_artifacts"),
    "embed_file": ("PyFLASH.publication", "embed_file"),
    "formats": ("PyFLASH.publication", "formats"),
    "extract_figure": ("PyFLASH.publication", "extract_figure"),
    "extract_artifact": ("PyFLASH.publication", "extract_artifact"),
    "inspect_figure": ("PyFLASH.publication", "inspect_figure"),
    "inspect_artifact": ("PyFLASH.publication", "inspect_artifact"),
    "scan_figures": ("PyFLASH.publication", "scan_figures"),
    "scan_artifacts": ("PyFLASH.publication", "scan_artifacts"),
}

# Heavy submodules exposed as lazy attributes of the package.  Accessing
# ``PyFLASH.plotting`` (etc.) imports the submodule on first use and caches it.
_LAZY_SUBMODULES = ("plotting", "pipeline", "modelling", "stats", "imaging")


def __getattr__(name):
    """Lazily import heavy public attributes/submodules on first access (PEP 562).

    Resolution order:
      1. A known lazy function/attribute in ``_LAZY_ATTRS``.
      2. A known heavy submodule in ``_LAZY_SUBMODULES``.
      3. Any importable ``PyFLASH.<name>`` submodule (best-effort fallback) —
         this makes ``PyFLASH.<submodule>`` work uniformly and forgivingly.
    Anything else raises ``AttributeError`` as usual.
    """
    import importlib

    target = _LAZY_ATTRS.get(name)
    if target is not None:
        module_name, attr = target
        module = importlib.import_module(module_name)
        value = module if attr is None else getattr(module, attr)
        globals()[name] = value  # cache so the import only happens once
        return value

    if name in _LAZY_SUBMODULES or (not name.startswith("_")):
        try:
            module = importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError as exc:
            # Only swallow "this submodule does not exist"; surface real import
            # errors inside an existing submodule so they are not masked.
            if exc.name in (f"{__name__}.{name}", name):
                raise AttributeError(
                    f"module {__name__!r} has no attribute {name!r}"
                ) from None
            raise
        globals()[name] = module  # cache
        return module

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS) | set(_LAZY_SUBMODULES))


# Resident callers must identify the sources present when this package loaded,
# even if a later edit preserves file timestamps or changes a lazy submodule.
from PyFLASH._persistence import code_identity as _source_identity
_LOADED_SOURCE_IDENTITY = _source_identity()
del _source_identity

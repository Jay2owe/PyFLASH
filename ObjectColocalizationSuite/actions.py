"""Tabular measurements without plotting."""
import inspect
import json
from . import compare, demo_data


def measure(*args, **kwargs):
    """Return named tables and measurement settings."""
    result = compare(*args, **kwargs)
    names = ("objects", "pairs", "curves", "whole")
    return {"tables": {name: json.loads(result.to_dataframe(name).to_json(
                orient="records", double_precision=15)) for name in names},
            "settings": result.settings, "skipped": result.skipped}


measure.__signature__ = inspect.signature(compare)


def demo():
    """Measure the built-in pair of synthetic images."""
    return measure(*demo_data())


ACTION_REGISTRY = {"compare": measure, "demo": demo}

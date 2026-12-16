"""Tabular measurements without plotting."""
import inspect
import json
from . import profile, demo_data


def measure(*args, **kwargs):
    """Return named tables and measurement settings."""
    result = profile(*args, **kwargs)
    names = ("profiles", "objects", "aggregate")
    return {"tables": {name: json.loads(result.to_dataframe(name).to_json(
                orient="records", double_precision=15)) for name in names},
            "settings": result.settings}


measure.__signature__ = inspect.signature(profile)


def demo():
    """Measure the built-in pair of synthetic images."""
    return measure(*demo_data())


ACTION_REGISTRY = {"profile": measure, "demo": demo}

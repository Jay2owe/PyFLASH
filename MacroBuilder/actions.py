"""Replay immutable image recipes."""
from . import Macro, demo_data, read_image


def commands():
    """List command arguments, defaults and named presets."""
    return {"commands": Macro.discover(), "presets": Macro.presets()}


def apply(image, recipe, channels=None, until=None):
    """Use a TIFF or array and a preset name or saved recipe dictionary."""
    macro = Macro.preset(recipe) if isinstance(recipe, str) else Macro.from_dict(recipe)
    sources = {key: read_image(value) for key, value in (channels or {}).items()}
    return {"_image": macro.run(read_image(image), channels=sources, until=until),
            "recipe": macro.to_dict(resolved=True)}


def translate(text):
    """Translate a supported ImageJ statement to native recipe steps."""
    return {"recipe": Macro.from_imagej(text).to_dict()}


def demo():
    """Process the synthetic stack with the first built-in preset."""
    return apply(demo_data(), Macro.presets()[0])


ACTION_REGISTRY = {"commands": commands, "apply": apply, "translate": translate, "demo": demo}

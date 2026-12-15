"""Build, inspect and replay native image-processing recipes without executing input text."""
from dataclasses import dataclass
import json
import inspect
from pathlib import Path
from types import MappingProxyType

import numpy as np

from .commands import COMMANDS

MERGES = {"add": np.add, "subtract": np.subtract, "multiply": np.multiply,
          "minimum": np.minimum, "maximum": np.maximum,
          "mask": lambda a, b: np.where(b != 0, a, 0)}
SCHEMA = "pyflash-macro/1"


def _array(value):
    data = np.asarray(value)
    if data.ndim not in (2,3) or data.dtype.kind not in "buif" or not data.size or not np.isfinite(data).all():
        raise ValueError("Each channel must be a nonempty finite YX or ZYX array")
    return data


@dataclass(frozen=True)
class Step:
    name: str
    params: object
    channel: str = ""
    branch: object = None


class Macro:
    """An immutable sequence. Each builder call returns an extended recipe."""
    def __init__(self):
        self._steps = ()

    @property
    def steps(self):
        return self._steps

    @staticmethod
    def discover():
        return {key: dict(title=cmd.title, category=cmd.category, help=cmd.help,
                          defaults=cmd.defaults()) for key,cmd in COMMANDS.items()}

    def _append(self, step):
        out = Macro()
        out._steps = self.steps + (step,)
        return out

    def then(self, operation, **parameters):
        if not isinstance(operation, str) or operation not in COMMANDS:
            raise ValueError(f"Unknown command {operation!r}")
        COMMANDS[operation].validate(parameters)
        return self._append(Step(operation, MappingProxyType(parameters.copy())))

    def combine(self, channel, *, operation, branch=None):
        """Process another original channel independently, then merge with the current result."""
        if not isinstance(channel,str) or not channel.strip() or operation not in MERGES:
            raise ValueError("Use a channel name and a supported merge operation")
        if branch is None:
            branch = Macro()
        if not isinstance(branch, Macro):
            raise TypeError("Expected a Macro branch")
        return self._append(Step(operation, MappingProxyType({}), channel, branch))

    def without(self, index):
        out = Macro()
        steps = list(self.steps)
        del steps[index]
        out._steps = tuple(steps)
        return out

    def run(self, image, *, channels=None, until=None):
        result = _array(image).copy()
        if until is not None and (type(until) is not int or not 0 <= until <= len(self.steps)):
            raise ValueError("until must specify a number of steps")
        for i, step in enumerate(self.steps[:until],1):
            try:
                data = result.astype(np.float64,copy=False)
                if step.branch is None:
                    result = COMMANDS[step.name].function(data, **step.params)
                else:
                    if step.channel=="@input":
                        source=image
                    elif channels is None or step.channel not in channels:
                        raise ValueError(f"Missing branch channel {step.channel!r}")
                    else:
                        source=channels[step.channel]
                    other = step.branch.run(source,channels=channels)
                    if other.shape != data.shape:
                        raise ValueError("Cannot combine unaligned channel shapes")
                    result = MERGES[step.name](data,other)
                _array(result)
            except (ValueError, TypeError, FloatingPointError) as exc:
                raise ValueError(f"Step {i} ({step.name}): {exc}") from exc
        return result

    def to_dict(self, *, resolved=False):
        steps = []
        for s in self.steps:
            if s.branch is None:
                defaults = COMMANDS[s.name].defaults() if resolved else {}
                steps.append(dict(command=s.name, parameters={**defaults, **s.params}))
            else:
                steps.append(dict(merge=s.name, channel=s.channel, branch=s.branch.to_dict(resolved=resolved)))
        return dict(schema=SCHEMA, steps=steps)

    @classmethod
    def from_dict(cls, recipe):
        if (not isinstance(recipe,dict) or set(recipe)!={"schema","steps"}
                or recipe["schema"] != SCHEMA or not isinstance(recipe["steps"],list)):
            raise ValueError("Expected a pyflash-macro/1 recipe")
        macro = cls()
        for step in recipe["steps"]:
            if isinstance(step,dict) and set(step)=={"merge","channel","branch"}:
                macro = macro.combine(step["channel"], operation=step["merge"],
                                      branch=cls.from_dict(step["branch"]))
            elif isinstance(step,dict) and set(step)=={"command","parameters"} and isinstance(step["parameters"],dict):
                macro = macro.then(step["command"], **step["parameters"])
            else:
                raise ValueError("Malformed macro step")
        return macro

    def save(self, path):
        text = json.dumps(self.to_dict(resolved=True), indent=2, allow_nan=False)
        with Path(path).open("x",encoding="utf8") as stream:
            stream.write(text+"\n")

    @classmethod
    def load(cls, path):
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf8")))

    @staticmethod
    def from_imagej(text):
        """Read the supported subset as native steps with whole-stack processing."""
        from .presets import from_imagej
        return from_imagej(text)

    @staticmethod
    def preset(name):
        from .presets import PRESETS
        return PRESETS[name]

    @staticmethod
    def presets():
        from .presets import PRESETS
        return tuple(PRESETS)

    def _expression(self):
        code = "Macro()"
        for s in self.steps:
            if s.branch is not None:
                code += f".combine({s.channel!r}, operation={s.name!r}, branch={s.branch._expression()})"
            else:
                args = ", ".join(f"{k}={v!r}" for k,v in s.params.items())
                code += f".{s.name}({args})"
        return code

    def to_python(self):
        """Return Python defining recipe. No image data is embedded."""
        return "from PyFLASH.imaging import Macro\n\nrecipe = "+self._expression()+"\n"


def _builder(command):
    def builder(self, **parameters):
        return self.then(command.name, **parameters)
    builder.__name__ = command.name
    builder.__doc__ = command.help
    sig=inspect.signature(command.function)
    builder.__signature__=sig.replace(parameters=[inspect.Parameter("self",inspect.Parameter.POSITIONAL_OR_KEYWORD),*list(sig.parameters.values())[1:]])
    return builder


for _command in COMMANDS.values():
    setattr(Macro, _command.name, _builder(_command))

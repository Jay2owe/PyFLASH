"""Build, inspect and replay native image-processing recipes without executing input text."""
from dataclasses import dataclass, replace
import json
import inspect
from pathlib import Path
from types import MappingProxyType

import numpy as np

from .commands import COMMANDS

MERGES = {"add": np.add, "subtract": np.subtract, "multiply": np.multiply,
          "minimum": np.minimum, "maximum": np.maximum,
          "and": np.minimum, "or": np.maximum, "difference": lambda a,b:np.abs(a-b),
          "avg": lambda a,b:(a+b)/2,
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
    node: int = 0
    branch_name: str = ""
    included: bool = True
    primary_position: int = 1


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
        if operation=="auto_local_threshold" and {"contrast","midpoint"}.intersection(parameters):
            operation="bernsen_legacy"
        COMMANDS[operation].validate(parameters)
        return self._append(Step(operation, MappingProxyType(parameters.copy())))

    def combine(self, channel, *, operation, branch=None, branch_name="", included=True, primary_position=1):
        """Process another original channel independently, then merge with the current result."""
        if not isinstance(channel,str) or not channel.strip() or operation not in MERGES:
            raise ValueError("Use a channel name and a supported merge operation")
        if branch is None:
            branch = Macro()
        if not isinstance(branch, Macro):
            raise TypeError("Expected a Macro branch")
        if not isinstance(branch_name,str):
            raise ValueError("Use text for the branch name")
        if type(included) is not bool or type(primary_position) is not int or primary_position < 0:
            raise ValueError("Expected a checkbox and a non-negative primary input position")
        if not included and primary_position != 1:
            raise ValueError("Set the primary position on the first included branch")
        return self._append(Step(operation, MappingProxyType({}), channel, branch,
                                 branch_name=branch_name.strip(), included=included, primary_position=primary_position))

    def share(self, node):
        """Name the most recent output for subsequent branches in the same recipe."""
        if type(node) is not int or node<=0 or not self.steps:
            raise ValueError("Share a step with a positive integer ID")
        out=Macro()
        out._steps=self.steps[:-1]+(replace(self.steps[-1],node=node),)
        return out

    def validate_graph(self,available=None):
        if available is None:
            available=set()
        pending = 0
        operation = None
        for step in self.steps:
            if not step.included:
                if step.node:
                    raise ValueError("A shared output cannot be excluded")
                continue
            if pending:
                if step.branch is None or step.name != operation or step.primary_position != 1:
                    raise ValueError("Restore the missing merge inputs or edit their order")
                pending -= 1
            elif step.primary_position != 1:
                operation = step.name
                pending = 1 if step.primary_position == 0 else step.primary_position - 2
            if step.branch is not None:
                if step.channel.startswith("@node:") and step.channel not in available:
                    raise ValueError(f"Link {step.channel} needs an earlier shared output")
                step.branch.validate_graph(available)
            if step.node:
                key=f"@node:{step.node}"
                if key in available:
                    raise ValueError(f"Duplicate shared output {key}")
                available.add(key)
        if pending:
            raise ValueError("Select at least two inputs and a valid primary position")

    def without(self, index):
        out = Macro()
        steps = list(self.steps)
        del steps[index]
        out._steps = tuple(steps)
        return out

    @property
    def changes_geometry(self):
        return any(s.branch.changes_geometry if s.branch is not None else
                   COMMANDS[s.name].category=="Geometry" for s in self.steps if s.included)

    def run(self, image, *, channels=None, until=None):
        self.validate_graph()
        return self._run(image,channels,until,{})

    @staticmethod
    def _source(step, image, channels, shared):
        if step.channel=="@input":
            return image
        if step.channel.startswith("@node:"):
            return shared[step.channel]
        if channels is None or step.channel not in channels:
            raise ValueError(f"Missing branch channel {step.channel!r}")
        return channels[step.channel]

    def preview(self, image, path, *, channels=None):
        """Evaluate a nested step. Each preceding index identifies a branch. -1 means its input."""
        self.validate_graph()
        chain, shared = self, {}
        if not path or any(type(i) is not int for i in path):
            raise ValueError("Select a step to preview")
        for index in path[:-1]:
            if not 0 <= index < len(chain.steps) or chain.steps[index].branch is None:
                raise ValueError("Select a valid branch")
            step = chain.steps[index]
            # Earlier nodes may feed this branch through a named output.
            chain._run(image, channels, index, shared)
            image = self._source(step, image, channels, shared)
            chain = step.branch
        if not -1 <= path[-1] < len(chain.steps):
            raise ValueError("Select a valid step")
        return chain._run(image, channels, path[-1]+1, shared)

    def __deepcopy__(self,memo):
        # A recipe is immutable and its parameter maps are read-only.
        return self

    def _run(self,image,channels,until,shared):
        result = _array(image).copy()
        if until is not None and (type(until) is not int or not 0 <= until <= len(self.steps)):
            raise ValueError("until must specify a number of steps")
        average_count=1
        deferred = None
        remaining = 0
        from .progress import report
        for i, step in enumerate(self.steps[:until],1):
            report(step.name,i-1,len(self.steps[:until]))
            if not step.included:
                continue
            if step.branch is None or step.name!="avg":
                average_count=1
            try:
                data = result.astype(np.float64,copy=False)
                if step.branch is None:
                    with np.errstate(divide="raise",over="raise",invalid="raise"):
                        result = COMMANDS[step.name].function(data, **step.params)
                else:
                    source=self._source(step,image,channels,shared)
                    other = step.branch._run(source,channels,None,shared)
                    if other.shape != data.shape:
                        raise ValueError("Cannot combine unaligned channel shapes")
                    if step.primary_position != 1:
                        # Begin with this branch. Zero leaves the primary out altogether.
                        remaining = max(0, step.primary_position-1)
                        deferred = data if remaining else None
                        result = other
                        average_count = 1
                    else:
                        result = MERGES[step.name](data,other) if step.name!="avg" else (
                            data*average_count+other)/(average_count+1)
                        average_count += 1
                    if remaining:
                        remaining -= 1
                        if not remaining:
                            data = result.astype(np.float64,copy=False)
                            result = MERGES[step.name](data,deferred) if step.name!="avg" else (
                                data*average_count+deferred)/(average_count+1)
                            average_count += 1
                            deferred = None
                _array(result)
                if step.node:
                    shared[f"@node:{step.node}"]=result.copy()
            except (ValueError, TypeError, FloatingPointError) as exc:
                raise ValueError(f"Step {i} ({step.name}): {exc}") from exc
        return result

    def run_batch(self, fields, output, *, channel="Nuclei"):
        """Write processed whole-channel TIFFs without counting, preserving field identity."""
        import tempfile
        import pandas as pd
        import tifffile
        IDENTITY = ("Condition","AnimalName","Image","Region")
        out=Path(output)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(exist_ok=True,parents=True)
        rows=[]
        seen=set()
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            root=Path(tmp)/"batch"
            root.mkdir()
            for f in fields:
                if f.key in seen:
                    raise ValueError("Repeated image field")
                seen.add(f.key)
                data=self.run(f.channels[channel],channels=f.channels)
                name=f"processed-{len(rows)+1:04}.tif"
                meta={"axes":"ZYX"[-data.ndim:]}
                if f.spacing_um is not None:
                    for axis,value in zip(meta["axes"],f.spacing_um):
                        meta["PhysicalSize"+axis]=value
                        meta["PhysicalSize"+axis+"Unit"]="µm"
                if data.dtype.kind=="b":
                    data=data.astype(np.uint8)
                tifffile.imwrite(root/name,data,photometric="minisblack",metadata=meta,ome=True)
                rows.append(dict(**dict(zip(IDENTITY,f.key)),Frame=f.frame,Channel=channel,
                                 Processed=name,Spacing_um=f.spacing_um))
            if not rows:
                raise ValueError("Supply at least one field")
            table=pd.DataFrame(rows)
            table.to_csv(root/"fields.csv",index=False)
            self.save(root/"recipe.json")
            root.rename(out)
        return table

    def to_dict(self, *, resolved=False):
        steps = []
        for s in self.steps:
            if s.branch is None:
                defaults = COMMANDS[s.name].defaults() if resolved else {}
                steps.append(dict(command=s.name, parameters={**defaults, **s.params}))
            else:
                steps.append(dict(merge=s.name, channel=s.channel, branch=s.branch.to_dict(resolved=resolved)))
                if not s.included:
                    steps[-1]["included"]=False
                if s.primary_position != 1:
                    steps[-1]["primary_position"]=s.primary_position
                if s.branch_name:
                    steps[-1]["branch_name"]=s.branch_name
            if s.node:
                steps[-1]["node"]=s.node
        return dict(schema=SCHEMA, steps=steps)

    @classmethod
    def from_dict(cls, recipe):
        if (not isinstance(recipe,dict) or set(recipe)!={"schema","steps"}
                or recipe["schema"] != SCHEMA or not isinstance(recipe["steps"],list)):
            raise ValueError("Expected a pyflash-macro/1 recipe")
        macro = cls()
        for step in recipe["steps"]:
            node=None
            if isinstance(step,dict) and "node" in step:
                step=step.copy()
                node=step.pop("node")
                if type(node) is not int or node<=0:
                    raise ValueError("Expected a positive node ID")
            if isinstance(step,dict) and set(step)-{"branch_name","included","primary_position"}=={"merge","channel","branch"}:
                macro = macro.combine(step["channel"], operation=step["merge"],
                                      branch=cls.from_dict(step["branch"]),branch_name=step.get("branch_name",""),
                                      included=step.get("included",True),primary_position=step.get("primary_position",1))
            elif isinstance(step,dict) and set(step)=={"command","parameters"} and isinstance(step["parameters"],dict):
                macro = macro.then(step["command"], **step["parameters"])
            else:
                raise ValueError("Malformed macro step")
            if node:
                macro=macro.share(node)
        return macro

    def to_imagej(self):
        """Generate a Fiji macro with editable Macro Builder filter lines."""
        from .imagej import to_imagej
        return to_imagej(self)

    def save(self, path):
        self.validate_graph()
        if Path(path).suffix.lower() == ".ijm":
            text = self.to_imagej().rstrip()
        else:
            text = json.dumps(self.to_dict(resolved=True), indent=2, allow_nan=False)
        with Path(path).open("x",encoding="utf8") as stream:
            stream.write(text+"\n")

    @classmethod
    def load(cls, path):
        text = Path(path).read_text(encoding="utf-8-sig")
        return cls.from_imagej(text) if Path(path).suffix.lower() == ".ijm" else cls.from_dict(json.loads(text))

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
                title=f", branch_name={s.branch_name!r}" if s.branch_name else ""
                if not s.included:
                    title += ", included=False"
                if s.primary_position != 1:
                    title += f", primary_position={s.primary_position}"
                code += f".combine({s.channel!r}, operation={s.name!r}, branch={s.branch._expression()}{title})"
            else:
                args = ", ".join(f"{k}={v!r}" for k,v in s.params.items())
                code += f".{s.name}({args})"
            if s.node:
                code += f".share({s.node})"
        return code

    def to_python(self):
        """Return Python defining recipe. No image data is embedded."""
        return "from MacroBuilder import Macro\n\nrecipe = "+self._expression()+"\n"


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

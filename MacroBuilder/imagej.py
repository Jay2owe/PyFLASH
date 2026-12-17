"""Exchange editable filter lines and ordered combinations with Fiji Macro Builder."""
import json
from pathlib import Path
import re

from .commands import COMMANDS
from .macro import Macro

_TYPES = {name.upper(): name for name in (
    "subtract_background", "median", "mean", "minimum", "maximum", "variance",
    "unsharp_mask", "add", "subtract", "multiply", "divide", "median_3d", "minimum_3d")}
_TYPES.update(GAUSSIAN_BLUR="gaussian", GAUSSIAN_BLUR_3D="gaussian_3d",
              CONVERT_8BIT="to_8bit", CONVERT_16BIT="to_16bit", CONVERT_32BIT="to_32bit")
_OPS = {"ADD":"add", "SUBTRACT":"subtract", "DIFFERENCE":"difference",
        "AVG":"avg", "MIN":"minimum", "MAX":"maximum"}
_KIND = {value:key for key,value in _TYPES.items()}
_MERGE = {value:key for key,value in _OPS.items()}


def _literal(node):
    kind = node["type"]
    if kind not in _TYPES:
        raise ValueError(f"Unsupported Fiji filter {kind}")
    title = COMMANDS[_TYPES[kind]].title
    args = node.get("args", "")
    if not isinstance(args, str) or not re.fullmatch(r"[a-zA-Z0-9=. +\-]*", args):
        raise ValueError(f"Invalid arguments for {title}")
    return f'run("{title}...", "{args}");' if args else f'run("{title}");'


def read_graph(text):
    """Only interpret structured metadata, never execute the macro body."""
    from .presets import from_imagej
    header = re.search(r"(?m)^[ \t]*// @ihf-dag[^\n]*\n[ \t]*//[ \t]*(.*)$", text)
    if not header:
        raise ValueError("Missing Fiji Macro Builder graph")
    try:
        graph = json.loads(header[1])
        if graph["version"] != 1 or graph["primaryChannel"] != 1:
            raise ValueError("Expected a version 1 graph with C1 as the primary channel")
        known = {}
        used = set()
        for line in graph["lines"]:
            channel = line["sourceChannel"]
            if type(channel) is not int or channel < 1 or line["id"] in known:
                raise ValueError("Invalid channel or duplicate line")
            source = "@input" if channel == 1 else f"C{channel}"
            calls = "\n".join(_literal(node) for node in line["ops"])
            recipe = from_imagej(calls) if calls else Macro()
            known[line["id"]] = source, recipe, line.get("name", "")
        for merge in graph["combiners"]:
            inputs = merge["inputs"]
            if not isinstance(inputs, list) or len(inputs) < 2 or merge["id"] in known:
                raise ValueError("Invalid Fiji combination")
            source, recipe, name = known[inputs[0]]
            for key in inputs:
                if key in used:
                    raise ValueError("Reused lines require a shared output in a JSON recipe")
                used.add(key)
            for key in inputs[1:]:
                other, branch, label = known[key]
                if other == "@input" and source != "@input":
                    raise ValueError("A secondary channel cannot read the primary image as its input")
                recipe = recipe.combine(other, operation=_OPS[merge["op"]],
                                        branch=branch, branch_name=label)
            known[merge["id"]] = source, recipe, name
        source, recipe, _ = known[graph["output"]]
        if source != "@input" or set(known)-used != {graph["output"]}:
            raise ValueError("Expected one connected result starting with the primary channel")
        return recipe
    except (KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError(f"Unsupported or malformed Fiji graph: {exc}") from exc


def _node(step, node_id):
    if step.name not in _KIND:
        raise ValueError(f"Save as JSON to keep {step.name}. It has no portable Fiji mapping.")
    values = COMMANDS[step.name].defaults() | step.params
    if step.name == "subtract_background":
        values = {"rolling":values["radius"]}
    args = [f"{key}={value}" for key,value in values.items()]
    if args and not step.name.endswith("_3d"):
        args.append("stack")
    return dict(id=node_id, type=_KIND[step.name], args=" ".join(args))


def _graph(recipe):
    graph = dict(version=1, primaryChannel=1, executionTier="native", lines=[], combiners=[])

    def visit(chain, channel, label):
        line = f"mb_line_{len(graph['lines'])+1}"
        nodes = []
        graph["lines"].append(dict(id=line, name=label, sourceChannel=channel, ops=nodes))
        result = line
        for step in chain.steps:
            if step.node:
                raise ValueError("Save shared outputs as JSON")
            if step.branch is None:
                if result != line:
                    raise ValueError("Save filters after a combination as JSON")
                nodes.append(_node(step, f"{line}_op_{len(nodes)+1}"))
                continue
            if step.name not in _MERGE:
                raise ValueError(f"Save the {step.name} combination as JSON")
            if step.name == "avg" and result != line and graph["combiners"][-1]["op"] == "AVG":
                raise ValueError("Save consecutive averages as JSON to preserve equal weighting")
            other = channel
            if step.channel != "@input":
                if not re.fullmatch(r"C[2-9]|C[1-9][0-9]+", step.channel):
                    raise ValueError("Use C2, C3, etc. for additional channels or save as JSON")
                other = int(step.channel[1:])
            right = visit(step.branch, other, step.branch_name)
            key = f"mb_merge_{len(graph['combiners'])+1}"
            graph["combiners"].append(dict(id=key, op=_MERGE[step.name], inputs=[result, right]))
            result = key
        return result

    graph["output"] = visit(recipe, 1, "Input")
    return graph

def to_imagej(recipe):
    """Emit a runnable Fiji macro with the plugin's editable metadata."""
    recipe.validate_graph()
    if not recipe.steps:
        raise ValueError("Add a filter first")
    graph = _graph(recipe)
    body = ["// @ihf-dag v1 executionTier=native",
            "// " + json.dumps(graph, separators=(",", ":"), allow_nan=False)]
    if not graph["combiners"]:
        body.extend(_literal(op) for op in graph["lines"][0]["ops"])
    else:
        body += ["mb_source = getImageID();", "getDimensions(w, h, channels, slices, frames);"]
        for line in graph["lines"]:
            key, ch = line["id"], line["sourceChannel"]
            body += ["selectImage(mb_source);",
                     f'run("Duplicate...", "title={key} duplicate channels={ch}-{ch} slices=1-" + slices + " frames=1-" + frames);']
            body.extend(_literal(op) for op in line["ops"])
            body.append(f"{key} = getImageID();")
        for merge in graph["combiners"]:
            a, b = merge["inputs"]
            command = "Average" if merge["op"] == "AVG" else merge["op"].title()
            body += [f'imageCalculator("{command} create stack", {a}, {b});',
                     f'{merge["id"]} = getImageID();']
        body.append(f'selectImage({graph["output"]});')
    return "\n".join(body)+"\n"


def save_dialog(parent):
    from qtpy.QtWidgets import QFileDialog
    path, selected = QFileDialog.getSaveFileName(
        parent, "Save a new recipe", "recipe", "JSON recipe (*.json);;Fiji Macro Builder (*.ijm)")
    if not path:
        return None
    suffix = ".ijm" if "*.ijm" in selected else ".json"
    if Path(path).suffix.lower() not in {".ijm", ".json"}:
        path += suffix
    return path

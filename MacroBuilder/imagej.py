"""Exchange editable filter lines and ordered combinations with Fiji Macro Builder."""
from collections import Counter
import json
from pathlib import Path
import re

from .commands import COMMANDS
from .macro import Macro

_TYPES = {name.upper(): name for name in (
    "auto_local_threshold", "subtract_background", "median", "mean", "minimum", "maximum", "variance",
    "unsharp_mask", "add", "subtract", "multiply", "divide", "median_3d", "minimum_3d")}
_TYPES.update(GAUSSIAN_BLUR="gaussian", GAUSSIAN_BLUR_3D="gaussian_3d",
              CONVERT_8BIT="to_8bit", CONVERT_16BIT="to_16bit", CONVERT_32BIT="to_32bit")
_OPS = {"ADD":"add", "SUBTRACT":"subtract", "DIFFERENCE":"difference",
        "AVG":"avg", "MIN":"minimum", "MAX":"maximum", "AND":"and", "OR":"or"}
_KIND = {value:key for key,value in _TYPES.items()}
_MERGE = {value:key for key,value in _OPS.items()}


def _threshold_call(args):
    values = {}
    for token in args.split():
        key, sep, value = token.partition("=")
        if not sep or key in values or key not in {"mode","lower","upper"}:
            raise ValueError("Expected a fixed Fiji threshold with lower and upper bounds")
        values[key] = value
    if values.get("mode","fixed") != "fixed":
        raise ValueError("Use a fixed threshold for Fiji exchange")
    low, high = float(values.get("lower",0)), float(values.get("upper",255))
    COMMANDS["threshold_range"].validate(dict(low=low, high=high))
    return f'setThreshold({low}, {high});\nrun("Convert to Mask", "stack");'


def _literal(node):
    kind = node["type"]
    if kind=="THRESHOLD":
        return _threshold_call(node.get("args",""))
    if kind not in _TYPES:
        raise ValueError(f"Unsupported Fiji filter {kind}")
    title = COMMANDS[_TYPES[kind]].title
    args = node.get("args", "")
    if not isinstance(args, str) or not re.fullmatch(r"[a-zA-Z0-9_=. +\-]*", args):
        raise ValueError(f"Invalid arguments for {title}")
    if kind=="AUTO_LOCAL_THRESHOLD":
        return f'run("{title}", "{args}");'
    return f'run("{title}...", "{args}");' if args else f'run("{title}");'


def _check_masks(graph):
    for line in graph["lines"]:
        for index,node in enumerate(line["ops"]):
            if node["type"]=="THRESHOLD" and (graph["combiners"] or index+1!=len(line["ops"])):
                raise ValueError("Use JSON for operations after a binary mask to preserve foreground scaling")


def _copied_prefixes(lines):
    """Reconnect copies only while channel and every copied filter still agree."""
    by_number={}
    copies={}
    for key,(source,recipe,_) in lines.items():
        match=re.fullmatch(r"mb_line_([0-9]+)(?:_from_([0-9]+)_at_([0-9]+))?",key)
        if not match:
            continue
        number,parent,count=match.groups()
        if number in by_number:
            return {}
        by_number[number]=key
        if parent not in by_number or parent==number or len(count)>6:
            continue
        origin=by_number[parent]
        channel,upstream,_=lines[origin]
        n=int(count)
        if (source==channel and 0<n<=min(len(upstream.steps),len(recipe.steps))
                and n>copies.get(origin,("",0))[1] and upstream.steps[:n]==recipe.steps[:n]):
            copies[key]=(origin,n)
    return copies


def _read_shared(graph,lines,uses,copies):
    """Visit in evaluation order so a later reference reads a saved result."""
    merges={}
    for row in graph["combiners"]:
        key=row["id"]
        if key in lines or key in merges or not isinstance(row["inputs"],list) or len(row["inputs"])<2:
            raise ValueError("Invalid Fiji combination")
        merges[key]=row
    active=set()
    done=set()
    saved={}
    prefixes={}
    needed=set(copies.values())
    next_id=0

    def allocate():
        nonlocal next_id
        next_id+=1
        return next_id

    def visit(key):
        if key in active:
            raise ValueError("Circular Fiji combination")
        if key in saved:
            return f"@node:{saved[key]}",Macro(),""
        active.add(key)
        if key in lines:
            source,original,label=lines[key]
            offset=0
            if key in copies and copies[key] in prefixes:
                source=f"@node:{prefixes[copies[key]]}"
                offset=copies[key][1]
            recipe=Macro()
            for i,step in enumerate(original.steps[offset:],offset+1):
                recipe=recipe._append(step)
                if (key,i) in needed:
                    prefixes[key,i]=allocate()
                    recipe=recipe.share(prefixes[key,i])
        else:
            row=merges[key]
            first,*others=row["inputs"]
            source,recipe,label=visit(first)
            op=_OPS[row["op"]]
            if op=="avg" and recipe.steps and recipe.steps[-1].name=="avg":
                raise ValueError("Nested averages need separate weighting")
            for other in others:
                channel,branch,name=visit(other)
                if channel=="@input" and source!="@input":
                    raise ValueError("Cannot read the primary input inside a secondary channel")
                recipe=recipe.combine(channel,operation=op,branch=branch,branch_name=name)
        active.remove(key)
        done.add(key)
        if uses[key]>1 and recipe.steps:
            saved[key]=recipe.steps[-1].node or allocate()
            recipe=recipe.share(saved[key])
        return source,recipe,label

    source,recipe,_=visit(graph["output"])
    if source!="@input" or done!=set(lines)|set(merges):
        raise ValueError("Expected one connected result starting with the primary channel")
    recipe.validate_graph()
    return recipe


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
        _check_masks(graph)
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
        uses=Counter(key for row in graph["combiners"] for key in row["inputs"])
        copies=_copied_prefixes(known)
        if copies or any(n>1 for n in uses.values()):
            return _read_shared(graph,known,uses,copies)
        for merge in graph["combiners"]:
            inputs = merge["inputs"]
            if not isinstance(inputs, list) or len(inputs) < 2 or merge["id"] in known:
                raise ValueError("Invalid Fiji combination")
            if len(graph["combiners"]) == 1 and graph["output"] == merge["id"]:
                if len(set(inputs)) != len(inputs) or not set(inputs).issubset(known):
                    raise ValueError("Invalid Fiji merge inputs")
                primary = next((k for k,v in known.items() if v[0]=="@input"),None)
                if primary is None:
                    raise ValueError("Use C1 as the primary channel")
                recipe = known[primary][1]
                position = inputs.index(primary)+1 if primary in inputs else 0
                others = [key for key in inputs if key != primary]
                unused = [key for key in known if key != primary and key not in inputs]
                for i,key in enumerate(others+unused):
                    other,branch,label = known[key]
                    recipe = recipe.combine(other, operation=_OPS[merge["op"]],
                        branch=branch, branch_name=label, included=key in inputs,
                        primary_position=position if i==0 else 1)
                recipe.validate_graph()
                return recipe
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
    if step.name in {"threshold","threshold_range"}:
        params = COMMANDS[step.name].defaults() | step.params
        if step.name == "threshold":
            if params["value"] <= 0:
                raise ValueError("Save non-positive cutoffs as JSON to preserve zero exclusion")
            params = dict(low=params["value"], high=3.4028234663852886e38)
        return dict(id=node_id, type="THRESHOLD",
                    args=f"mode=fixed lower={params['low']} upper={params['high']}")
    if step.name not in _KIND:
        raise ValueError(f"Save as JSON to keep {step.name}. It has no portable Fiji mapping.")
    values = COMMANDS[step.name].defaults() | step.params
    if step.name == "subtract_background":
        values = {"rolling":values["radius"]}
    if step.name=="auto_local_threshold":
        white=values.pop("white")
        args=[f"{key}={value}" for key,value in values.items()]
        if white:
            args.append("white")
        return dict(id=node_id,type="AUTO_LOCAL_THRESHOLD",args=" ".join(args+["stack"]))
    args = [f"{key}={value}" for key,value in values.items()]
    if args and not step.name.endswith("_3d"):
        args.append("stack")
    return dict(id=node_id, type=_KIND[step.name], args=" ".join(args))


def _graph(recipe):
    graph = dict(version=1, primaryChannel=1, executionTier="native", lines=[], combiners=[])

    shared={}

    def visit(chain, channel, label, prefix=None):
        line = f"mb_line_{len(graph['lines'])+1}"
        nodes = []
        if prefix is not None:
            parent,count=prefix
            line+=f"_from_{parent['id'].split('_')[2]}_at_{count}"
            channel=parent["sourceChannel"]
            nodes=[dict(op,id=f"{line}_op_{i}") for i,op in enumerate(parent["ops"][:count],1)]
        current=dict(id=line, name=label, sourceChannel=channel, ops=nodes)
        graph["lines"].append(current)
        result = line
        for step in chain.steps:
            if not step.included or step.primary_position != 1:
                raise ValueError("Save this merge selection as JSON")
            if step.branch is None:
                if result != line:
                    raise ValueError("Save filters after a combination as JSON")
                nodes.append(_node(step, f"{line}_op_{len(nodes)+1}"))
                if step.node:
                    shared[f"@node:{step.node}"]=(current,len(nodes))
                continue
            if step.name not in _MERGE:
                raise ValueError(f"Save the {step.name} combination as JSON")
            if step.name == "avg" and result != line and graph["combiners"][-1]["op"] == "AVG":
                raise ValueError("Save consecutive averages as JSON to preserve equal weighting")
            if step.channel.startswith("@node:"):
                saved=shared[step.channel]
                if isinstance(saved,tuple):
                    parent,count=saved
                    if not step.branch.steps and count==len(parent["ops"]):
                        right=parent["id"]
                    else:
                        if any(s.branch is not None for s in step.branch.steps):
                            raise ValueError("Save nested merges on a shared reference as JSON")
                        right=visit(step.branch,channel,step.branch_name,saved)
                else:
                    if step.branch.steps:
                        raise ValueError("Save filters after a shared combination as JSON")
                    right=saved
            else:
                other=channel
                if step.channel!="@input":
                    if not re.fullmatch(r"C[2-9]|C[1-9][0-9]+", step.channel):
                        raise ValueError("Use C2, C3, etc. for additional channels or save as JSON")
                    other=int(step.channel[1:])
                right = visit(step.branch, other, step.branch_name)
            key = f"mb_merge_{len(graph['combiners'])+1}"
            graph["combiners"].append(dict(id=key, op=_MERGE[step.name], inputs=[result, right]))
            result = key
            if step.node:
                shared[f"@node:{step.node}"]=result
        return result

    branches = [s for s in recipe.steps if s.branch is not None]
    if (branches and not any(s.node or (s.channel or "").startswith("@node:") for s in recipe.steps)
            and len({s.name for s in branches})==1
            and all(s.branch is not None for s in recipe.steps[-len(branches):])
            and all(not s.node and all(t.branch is None for t in s.branch.steps) for s in branches)):
        operation = branches[0].name
        if operation not in _MERGE:
            raise ValueError(f"Save the {operation} combination as JSON")
        primary = Macro()
        for s in recipe.steps[:-len(branches)]:
            primary = primary._append(s)
        source = visit(primary,1,"Input")
        inputs = []
        position = 1
        for step in branches:
            if step.channel != "@input" and not re.fullmatch(r"C[2-9]|C[1-9][0-9]+", step.channel):
                raise ValueError("Use C2, C3, etc. for additional channels or save as JSON")
            channel = 1 if step.channel=="@input" else int(step.channel[1:])
            key = visit(step.branch,channel,step.branch_name)
            if step.included:
                if not inputs:
                    position = step.primary_position
                elif step.primary_position != 1:
                    raise ValueError("Save separate ordered combinations as JSON")
                inputs.append(key)
        if position:
            inputs.insert(position-1,source)
        if len(inputs)<2:
            raise ValueError("Select at least two inputs")
        graph["output"]="mb_merge_1"
        graph["combiners"].append(dict(id=graph["output"],op=_MERGE[operation],inputs=inputs))
    else:
        graph["output"] = visit(recipe, 1, "Input")
    return graph

def to_imagej(recipe):
    """Emit a runnable Fiji macro with the plugin's editable metadata."""
    recipe.validate_graph()
    if not recipe.steps:
        raise ValueError("Add a filter first")
    graph = _graph(recipe)
    _check_masks(graph)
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
            a, *others = merge["inputs"]
            command = {"AVG":"Add","AND":"Min","OR":"Max"}.get(merge["op"],merge["op"].title())
            for b in others:
                body += [f'imageCalculator("{command} create 32-bit stack", {a}, {b});',
                         f'{merge["id"]} = getImageID();']
                a = merge["id"]
            if merge["op"]=="AVG":
                body.append(f'run("Divide...", "value={len(merge["inputs"])} stack");')
        body.append(f'selectImage({graph["output"]});')
    return "\n".join(body)+"\n"


def save_with_status(recipe,path):
    """Save once and explain how Fiji represents a shared part of a filter line."""
    recipe.save(path)
    if Path(path).suffix.lower()==".ijm":
        if any("_from_" in line["id"] for line in _graph(recipe)["lines"]):
            return "Saved. Fiji edits repeated filters independently. Use JSON to keep live links."
    return "Saved "+Path(path).name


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

"""One-shot JSON controls. Shared verbatim by the four independent wheels."""
import argparse
import inspect
import json
import sys
from pathlib import Path

import numpy as np
import tifffile

from . import __version__, actions, context


def describe():
    return {key: {"access": "read-only", "signature": str(inspect.signature(fn)), "help": inspect.getdoc(fn)}
            for key, fn in actions.ACTION_REGISTRY.items()}


def run(action, params, output=None, *, preview=False):
    if action not in actions.ACTION_REGISTRY or not isinstance(params, dict):
        raise ValueError("Choose a named action and a JSON object of arguments")
    fn = actions.ACTION_REGISTRY[action]
    bound = inspect.signature(fn).bind(**params)
    bound.apply_defaults()
    json.dumps(params, allow_nan=False)
    script = (f"from {__package__} import actions, __version__\n"
              f"if __version__ != {__version__!r}: raise RuntimeError('Version mismatch')\n"
              f"result = actions.ACTION_REGISTRY[{action!r}](**{params!r})\n")
    if preview:
        return {"ok": True, "equivalent_script": script}
    destination = Path(output) if output is not None else None
    if destination is not None and destination.exists():
        raise FileExistsError(destination)
    result = fn(**params)
    image = result.pop("_image", None)
    if image is not None:
        result["image"] = {"shape": list(image.shape), "dtype": str(image.dtype)}
    receipt = {"ok": True, "package": __package__, "version": __version__,
               "action": action, "params": params, "resolved": dict(bound.arguments),
               "result": result, "equivalent_script": script}
    data = json.dumps(receipt, allow_nan=False, default=lambda x: x.item())
    if destination is not None:
        destination.mkdir(parents=True, exist_ok=False)
        if image is not None:
            with (destination / "image.tif").open("xb") as stream:
                tifffile.imwrite(stream, image, photometric="minisblack")
        for name, rows in result.get("tables", {}).items():
            import pandas as pd
            pd.DataFrame(rows).to_csv(destination / (name + ".csv"), mode="x", index=False)
        for name, content in (("equivalent.py", script), ("run.json", data)):
            with (destination / name).open("x", encoding="utf-8") as stream:
                stream.write(content)
    return json.loads(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("describe", "discover", "context", "inspect", "script", "run", "replay"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("--params", default="{}", help="JSON object or @file")
    parser.add_argument("--output", help="New folder only")
    args = parser.parse_args(argv)
    try:
        if args.command == "context":
            reply = context.read(args.name or "start", format="json")
        elif args.command == "replay":
            saved = json.loads(Path(args.name).read_text(encoding="utf-8"))
            if (saved["package"], saved["version"]) != (__package__, __version__):
                raise ValueError("Replay requires the original package and version")
            reply = run(saved["action"], saved["params"], args.output)
        elif args.command in ("run", "script"):
            source = args.params
            if source.startswith("@"):
                source = Path(source[1:]).read_text(encoding="utf-8")
            reply = run(args.name, json.loads(source), args.output, preview=args.command == "script")
        else:
            catalog = describe()
            reply = {"ok": True, "version": __version__,
                     "result": catalog[args.name] if args.name else catalog,
                     "context": context.topics(), "output": "New directory only with --output"}
        print(json.dumps(reply, allow_nan=False))
        return 0 if reply["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        return 1


if __name__ == "__main__":
    sys.exit(main())

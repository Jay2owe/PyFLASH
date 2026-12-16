"""Refresh the companion guides without replacing the main PyFLASH guide."""
import argparse
import importlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ["MacroBuilder","ObjectSegmentation","ObjectIntensityProfiling","ObjectColocalizationSuite"]


def outputs(name):
    package = importlib.import_module(name)
    context = importlib.import_module(name + ".context")
    topics = [context.read(k, format="json") for k in context.topics()]
    data = {
        "schema_version": 1, "package": name,
        "distribution": name + ("-imaging" if name == "MacroBuilder" else ""),
        "version": package.__version__,
        "reader": {"purpose": "read-only package usage orientation",
                   "python": f"from {name} import context; context.read(format='json')",
                   "topics": f"from {name} import context; context.topics()",
                   "search": f"from {name} import context; context.search('your task')"},
        "topics": topics,
    }
    lines = [f"# {name} agent guide", "", f"Package version: `{package.__version__}`", "",
             "Read-only usage guide generated from the package's public context module.", "",
             f"Structured companion: `{name}_context.json`.", "",
             "## Reader", "", f"```python\n{data['reader']['python']}\n```", ""]
    for item in topics:
        lines.extend([f"## {item['title']} (`{item['topic']}`)", "",
                      "```markdown", item["content"], "```", ""])
    yield ROOT / name / "README_AI.md", "\n".join(lines)
    for folder in (ROOT, ROOT / name):
        yield folder / f"{name}_context.json", json.dumps(data, indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    check = parser.parse_args().check
    for package in PACKAGES:
        for path, text in outputs(package):
            if check:
                if not path.exists() or path.read_text(encoding="utf-8") != text:
                    raise SystemExit(f"Stale guide: {path}")
            else:
                path.write_text(text, encoding="utf-8", newline="\n")

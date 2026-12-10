#!/usr/bin/env python3
"""Generate portable public context artifacts from ``PyFLASH.context``."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def build_bundle() -> dict[str, Any]:
    import PyFLASH
    from PyFLASH import context

    return {
        "schema_version": 1,
        "package": "PyFLASH",
        "distribution": "PyFLASH-analysis",
        "version": context.__version__,
        "reader": {
            "purpose": "read-only package usage orientation",
            "python": "from PyFLASH import context; context.read(format='json')",
            "topic": "context.read('plotting', format='json')",
            "search": "context.search('missing column')",
        },
        "topics": [context.read(topic, format="json") for topic in context.topics()],
    }


def _fence(content: str) -> str:
    runs = [len(run) for run in re.findall(r"`+", content)]
    return "`" * max(3, (max(runs) + 1) if runs else 3)


def render_markdown(bundle: dict[str, Any]) -> str:
    lines = [
        "# PyFLASH agent context", "",
        "This is the portable, read-only orientation guide for the PyFLASH Python package.",
        "", f"Package version: `{bundle['version']}`", "",
        "Use this file when an agent cannot import the package or run its local "
        "command-line interface (CLI). The structured companion is "
        "[`pyflash_context.json`](pyflash_context.json).", "",
        "## Public context interface", "", "```python",
        "from PyFLASH import context", "context.read(format='json')",
        "context.read('plotting', format='json')", "context.search('missing column')",
        "```", "",
        "Non-CLI clients should read the relevant topic below or the structured JSON "
        "bundle. These artifacts explain usage; they do not execute plots or expose "
        "user data.", "", "## Topic index", "",
    ]
    for item in bundle["topics"]:
        lines.append(f"- `{item['topic']}` - {item['title']}")
    lines.extend(["", "## Topics", ""])
    for item in bundle["topics"]:
        lines.extend([f"### {item['title']}", "", f"Topic key: `{item['topic']}`", ""])
        content = str(item["content"])
        fence = _fence(content)
        lines.extend([f"{fence}text", content, fence, ""])
    lines.extend(["## Machine-readable metadata", "",
                  "The JSON companion contains the package version, reader contract and "
                  "every public topic. It is read-only orientation data.", ""])
    return "\n".join(lines)


def expected_outputs() -> dict[Path, str]:
    bundle = build_bundle()
    encoded = json.dumps(bundle, indent=2, ensure_ascii=False) + "\n"
    markdown = render_markdown(bundle)
    return {
        ROOT / "README_AI.md": markdown,
        ROOT / "pyflash_context.json": encoded,
        ROOT / "PyFLASH" / "README_AI.md": markdown,
        ROOT / "PyFLASH" / "pyflash_context.json": encoded,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if artifacts are stale or missing")
    args = parser.parse_args(argv)
    outputs = expected_outputs()
    mismatches = [path for path, content in outputs.items()
                  if not path.is_file() or path.read_text(encoding="utf-8") != content]
    if args.check:
        for path in mismatches:
            print(f"stale or missing: {path.relative_to(ROOT)}", file=sys.stderr)
        if mismatches:
            return 1
        print("agent context artifacts are current")
        return 0
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"generated {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

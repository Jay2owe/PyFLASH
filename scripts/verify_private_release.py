
"""Run the full scientific release checks wherever the frozen inputs are available."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[1]
PRIVATE_INPUTS = ("evidence", "fixtures", "reference-sources")
ENVIRONMENT = {**os.environ, "MPLBACKEND": "Agg"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(*args):
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, creationflags=NO_WINDOW
    ).strip()


def clean_commit():
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("Verify a clean checkout of the release commit.")
    return git("rev-parse", "HEAD")


def checks():
    yield "Full project release contracts", ["scripts/verify.py", "--group", "release"]
    workflow = yaml.safe_load((ROOT / "scripts/scientific-verification.yml").read_text(encoding="utf-8"))
    for step in workflow["jobs"]["frozen-references-and-recovery"]["steps"]:
        if not step.get("name", "").startswith("Check "):
            continue
        interpreter, *arguments = shlex.split(step["run"])
        if interpreter != "python":
            raise ValueError(f"Expected Python check: {step['name']}")
        yield step["name"], arguments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    receipt = args.receipt.resolve()
    if receipt.is_relative_to(ROOT):
        parser.error("Put the receipt outside the verification checkout.")
    if receipt.exists():
        parser.error("Use a new receipt path for this run.")
    for name in PRIVATE_INPUTS:
        path = ROOT / "reproducibility" / name
        if not path.is_dir():
            parser.error(f"Missing frozen verification inputs: reproducibility/{name}")

    commit = clean_commit()
    completed = []
    for name, arguments in checks():
        print(name, flush=True)
        subprocess.run(
            [sys.executable, *arguments],
            cwd=ROOT,
            env=ENVIRONMENT,
            stdout=sys.stdout,
            stderr=sys.stderr,
            check=True,
            creationflags=NO_WINDOW,
        )
        completed.append(name)
    if clean_commit() != commit:
        raise RuntimeError("The checkout changed during verification.")
    receipt.write_text(
        json.dumps(
            {
                "commit": commit,
                "verified_at": datetime.now(timezone.utc).isoformat(),
                "passed": completed,
            },
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"Verified {commit}", flush=True)


if __name__ == "__main__":
    main()

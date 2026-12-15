"""Capture an independent numerical reference with the released FLASH plugin."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile


def capture(source, jars, output):
    source = Path(source).resolve(strict=True)
    root = Path(__file__).parent
    files = [source, *(Path(p).resolve(strict=True) for p in jars.split(os.pathsep))]
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        def run(*args):
            subprocess.run(args, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        run("javac", "-cp", jars, "-d", tmp, root / "FlashReference.java")
        run("java", "-Djava.awt.headless=true", "-cp", tmp + os.pathsep + jars,
            "FlashReference", source, output)
    files.extend((output / "labels.tif", output / "measurements.csv"))
    (output / "hashes.json").write_text(json.dumps(
        {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    capture(*sys.argv[1:])

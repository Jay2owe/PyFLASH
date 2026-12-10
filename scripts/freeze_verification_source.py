"""Freeze complete checked source and original evidence without changing a checkout."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys


def digest(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            result.update(block)
    return result.hexdigest()


def selected_sources(root, verification_paths, tracked_paths):
    root = Path(root).resolve()
    selected = set(map(Path, verification_paths))
    selected.update(root / name for name in tracked_paths)
    for folder in ('PyFLASH', 'tests', 'scripts', 'docs', 'demo', '.github', '.streamlit'):
        for directory, children, names in os.walk(root / folder):
            children[:] = [name for name in children if name != '__pycache__'
                           and not (folder == 'demo' and Path(directory) == root / folder and name == 'output')]
            selected.update(Path(directory) / name for name in names
                            if Path(name).suffix not in ('.pyc', '.pyo'))
    result = []
    for path in sorted(selected):
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError('Snapshot input escapes its source checkout: ' + str(path))
        # Original archived caches are declared evidence, not live import caches.
        if ('__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo')) and 'reference-sources' not in path.relative_to(root).parts:
            continue
        result.append(path)
    return result


def freeze(root, owner, *, reserve_bytes=10 * 1024**3):
    root, owner = Path(root).resolve(), Path(owner).resolve()
    if owner.exists() or owner.is_relative_to(root):
        raise ValueError('Use a new output owner outside the source checkout.')
    sys.path.insert(0, str(root))
    from reproducibility.run import verification_sources
    def selected():
        tracked = subprocess.run(['git', 'ls-files', '-z'], cwd=root, capture_output=True,
                                 check=True).stdout.decode('utf-8').split('\0')
        return selected_sources(root, verification_sources(root), filter(None, tracked))
    paths = selected()
    size = sum(path.stat().st_size for path in paths)
    existing = next(parent for parent in owner.parents if parent.exists())
    free = shutil.disk_usage(existing).free
    required = 2 * size + reserve_bytes
    if free < required:
        raise RuntimeError(f'Snapshot and complete workflow require {required} bytes; {free} available.')
    before = {path.relative_to(root).as_posix(): digest(path) for path in paths}
    commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True,
                            text=True, check=True).stdout.strip()
    git_dir = subprocess.run(['git', 'rev-parse', '--absolute-git-dir'], cwd=root,
                             capture_output=True, text=True, check=True).stdout.strip()
    source = owner / 'source'
    source.mkdir(parents=True)
    for name, expected in before.items():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, target)
        if digest(target) != expected:
            raise ValueError('Source changed during copying: ' + name)
    after = {path.relative_to(root).as_posix(): digest(path) for path in selected()}
    changes = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    record = dict(passed=not changes, origin=str(root), source=str(source), origin_commit=commit,
                  git_directory=git_dir, source_bytes=size, free_bytes_at_start=free,
                  estimated_peak_bytes=required, files=before, source_changes_during_copy=changes,
                  scope='Complete byte-verified checkout inputs, documentation assets and original manifest-declared evidence. No source changes, commit, push or publication.')
    (owner / 'run.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    record = freeze(args.root, args.output)
    print(json.dumps({key: record[key] for key in ('passed', 'source', 'source_bytes', 'source_changes_during_copy')}))
    raise SystemExit(0 if record['passed'] else 1)

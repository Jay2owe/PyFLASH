"""Read a dropped or pasted location for the one-screen start, without processing it.

Streamlit-free, read-only: lists folders and reads one small measurement table per
experiment with PyFLASH's own table reader, to show the animal names and the group
codes processing will derive from them (the letters of each animal name, the rule
`experiment._condition_from_animal_name` applies). It never decides which codes are
groups; the page asks.
"""
from __future__ import annotations

import os
from pathlib import Path

from PyFLASH.ui import services


def group_code(animal_name: str) -> str:
    """The condition code PyFLASH derives from an animal name: its letters only."""
    return "".join(filter(str.isalpha, str(animal_name)))


# Per-ROI tables list every imaged animal and are small; Objects tables are the
# fallback when an export has nothing else. Attribute tables (behaviour and the
# like) may list animals that were never imaged, so they are not read.
_NAME_TABLE_ROLES = (("ROI Intensities", "Intensity", "ROIs"), ("Objects", "Cells"))


def _animal_names(folder: Path) -> list[str]:
    """Animal names as processing will produce them, read from the smallest per-ROI
    table with PyFLASH's own table reader, renamed by 'Condition Labels.csv'."""
    from PyFLASH.experiment import _get_stain_name_and_df
    resolved = services.resolve_experiment_paths(str(folder))
    if resolved is None:
        return []
    data = Path(resolved["data_path"])
    names: set[str] = set()
    for roles in _NAME_TABLE_ROLES:
        for role in roles:
            tables = sorted((data / role).glob("*.csv"), key=lambda t: t.stat().st_size) if (data / role).is_dir() else []
            for table in tables:
                try:
                    _, frame = _get_stain_name_and_df(str(table), table_role=role)
                except Exception:
                    continue
                column = next((c for c in ("AnimalName", "Animal Name") if c in frame.columns), None)
                if column is not None:
                    names.update(v for v in frame[column].fillna("").astype(str).str.strip() if v)
                    break
        if names:
            break
    labels = data / "Condition Labels.csv"
    if names and labels.is_file():
        import pandas as pd
        try:
            frame = pd.read_csv(labels)
            rename = dict(zip(frame.iloc[:, 0].astype(str), frame.iloc[:, 1].astype(str)))
            names = {rename.get(n, n) for n in names}
        except (OSError, ValueError, IndexError):
            pass
    return sorted(names)


def _experiment_row(name: str, path: str) -> dict:
    check = services.validate_experiment_folder(path)
    animals = _animal_names(Path(check["path"])) if check["valid"] else []
    problem = "" if check["valid"] else {
        "not a folder": "Not a folder.",
        "missing 'Data Analysis/'": "No 'Data Analysis' or 'Results/Tables' folder.",
        "no legacy Data Analysis or Results/Tables import layout": "'Results/Tables' has no measurement tables.",
        "no Objects/Attributes/ROI Intensities or CSVs": "'Data Analysis' has no measurement tables.",
    }.get(check["reason"], "Not a FLASH experiment folder.")
    return {
        "name": name,
        "path": check["path"],
        "valid": bool(check["valid"]),
        "problem": problem,
        "has_images": bool(check["has_images"]),
        "animals": animals,
        "codes": sorted({group_code(a) for a in animals if group_code(a)}),
    }


def read_location(path: str) -> dict:
    """Classify a location and read what the start screen shows.

    Returns ``{"kind", "path", "name", "batch_root", "experiments", "codes", "message"}`` where kind is
    ``"analysis"`` (.pkl), ``"table"`` (.csv), ``"setup"`` (saved project setup .json),
    ``"experiments"`` (a folder of experiment folders), ``"experiment"`` (one experiment
    folder) or ``"nothing"``.
    """
    text = str(path or "").strip().strip('"')
    out = {"kind": "nothing", "path": text, "name": "", "batch_root": "", "experiments": [], "codes": [], "message": ""}
    if not text:
        return out
    location = Path(text).expanduser()
    if not location.exists():
        out["message"] = "This location does not exist on this computer."
        return out
    location = location.resolve()
    out["path"], out["name"] = str(location), location.stem if location.is_file() else location.name
    if location.is_file():
        suffix = location.suffix.lower()
        kind = {".pkl": "analysis", ".csv": "table", ".json": "setup"}.get(suffix)
        if kind is None:
            out["message"] = "Choose a folder of experiments, a saved analysis (.pkl), a subject table (.csv) or a saved project setup (.json)."
        else:
            out["kind"] = kind
        return out
    if services.resolve_experiment_paths(str(location)) is not None:
        out["kind"] = "experiment"
        out["batch_root"] = str(location.parent)
        out["experiments"] = [_experiment_row(location.name, str(location))]
    else:
        rows = [_experiment_row(entry.name, entry.path)
                for entry in sorted(os.scandir(location), key=lambda e: e.name)
                if entry.is_dir() and not entry.name.startswith(".")]
        rows = [row for row in rows if row["valid"] or Path(row["path"], "Data Analysis").is_dir()
                or Path(row["path"], "Results", "Tables").is_dir()]
        if not rows:
            out["message"] = "No FLASH experiment folders here."
            return out
        out["kind"] = "experiments"
        out["experiments"] = rows
    out["codes"] = sorted({code for row in out["experiments"] for code in row["codes"]})
    return out


def build_project(read: dict, *, chosen: list[str], groups: list[dict], name: str,
                  threshold: int, import_images: bool, cache: str = ""):
    """A Project for the processing job: the ticked experiments and the named groups.

    ``groups`` rows are ``{"code", "name"}``; only rows with both are used. The group
    code is the condition's short name (matched to animal names); the name is its label.
    """
    from PyFLASH.ui.project_io import Project
    rows = [row for row in read["experiments"] if row["valid"] and row["name"] in set(chosen)]
    # One experiment folder is processed from its parent, as the Folders page does.
    root = read.get("batch_root") or read["path"]
    # The same shape the Groups page saves by default: automatic colour, filled
    # style, no explicit comparison pairs.
    entries = [{"label": str(g["name"]).strip(), "short": str(g["code"]).strip(), "color": "", "style": "fill"}
               for g in groups if str(g.get("code") or "").strip() and str(g.get("name") or "").strip()]
    return Project(
        name=str(name).strip() or read["name"],
        batch_path=root,
        experiments={row["name"]: row["path"] for row in rows},
        experiment_paths=[row["path"] for row in rows],
        pickle_path=str(cache or ""),
        threshold=int(threshold),
        import_images=bool(import_images),
        conditions={"factor": "Condition", "entries": entries, "comparisons": {"mode": "pairs", "pairs": []}}
        if entries else {},
    )


def readiness(read: dict, *, chosen: list[str], groups: list[dict]) -> tuple[int, str]:
    """(number of experiments that will be processed, the line shown beside the button)."""
    ready = [row for row in read["experiments"] if row["valid"] and row["name"] in set(chosen)]
    named = [g for g in groups if str(g.get("code") or "").strip() and str(g.get("name") or "").strip()]
    if not ready:
        return 0, "Tick at least one ready experiment."
    if not named:
        return len(ready), "Name at least one group before processing."
    found = set(read.get("codes") or [])
    unnamed = sorted(found - {str(g["code"]).strip() for g in named})
    line = (f"Reads {len(ready)} experiment{'s' if len(ready) != 1 else ''} into one analysis "
            f"with {len(named)} group{'s' if len(named) != 1 else ''}.")
    if unnamed:
        line += " Animals coded " + ", ".join(unnamed) + " are not in any group."
    return len(ready), line

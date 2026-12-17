"""Resolve a recent project by its saved relative path, as in FLASH."""
import os
from pathlib import Path

from qtpy import QtWidgets as W


def candidates(stored):
    """Keep the exact tail after a Windows profile or known cloud folder."""
    parts = stored.parts
    home = Path.home()
    if ".." in parts:
        return
    for index, name in enumerate(parts[:-1]):
        key = name.casefold()
        if key == "users" and index == 1 and stored.is_absolute() and len(parts) > 3:
            yield home.joinpath(*parts[3:])
        if "dropbox" not in key and not key.startswith("onedrive"):
            continue
        tail = parts[index+1:]
        if not tail:
            continue
        yield home.joinpath(name, *tail)
        for variable in ("USERPROFILE", "DROPBOX", "OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
            value = os.environ.get(variable)
            if not value:
                continue
            root = Path(value)
            if not root.is_absolute():
                continue
            if root.name.casefold() == key:
                yield root.joinpath(*tail)
            else:
                yield root.joinpath(name, *tail)
        current = Path.cwd()
        for root in (current, *current.parents):
            if root.name.casefold() == key:
                yield root.joinpath(*tail)


def locate_project(parent, stored, *, manual=False):
    if not manual:
        if stored.is_file():
            return stored
        matches = [p for p in dict.fromkeys(candidates(stored)) if p != stored and p.is_file()]
        if len(matches) == 1:
            choice = W.QMessageBox.question(parent, "FLASH Project Reconnected",
                f"Found a matching project at\n{matches[0]}\n\nOpen this file?",
                W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No)
            return matches[0] if choice == W.QMessageBox.Yes else None
        reason = ("Several copies match the saved path." if matches else f"Could not find {stored}.")
        if W.QMessageBox.question(parent, "Recent project moved",
                f"{reason} Locate the moved project now?",
                W.QMessageBox.Yes | W.QMessageBox.No, W.QMessageBox.No) != W.QMessageBox.Yes:
            return None
    folder = next((p for p in stored.parents if p.is_dir()), Path.home())
    chosen = W.QFileDialog.getOpenFileName(parent, "Locate project", str(folder), "Project (*.pyflash)")[0]
    return Path(chosen) if chosen else None

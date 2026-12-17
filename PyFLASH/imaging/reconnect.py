"""Resolve a recent project by its saved relative path, as in FLASH."""
import os
from pathlib import Path

from qtpy import QtCore as Q, QtWidgets as W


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


def confirm_match(parent, path):
    """Show the proposed file before changing a recent entry."""
    dialog = W.QDialog(parent)
    dialog.setWindowTitle("FLASH Project Reconnected")
    box = W.QVBoxLayout(dialog)
    box.addWidget(W.QLabel("Found a matching project. Open this file?"))
    label = W.QLabel(str(path))
    label.setTextFormat(Q.Qt.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Q.Qt.TextSelectableByMouse | Q.Qt.TextSelectableByKeyboard)
    label.setMinimumWidth(380)
    label.setMaximumWidth(560)
    box.addWidget(label)
    actions = W.QDialogButtonBox(W.QDialogButtonBox.Open | W.QDialogButtonBox.Cancel)
    actions.accepted.connect(dialog.accept)
    actions.rejected.connect(dialog.reject)
    actions.button(W.QDialogButtonBox.Cancel).setDefault(True)
    box.addWidget(actions)
    try:
        return dialog.exec() == W.QDialog.Accepted
    finally:
        dialog.deleteLater()


def locate_project(parent, stored, *, manual=False):
    if not manual:
        if stored.is_file():
            return stored
        matches = [p for p in dict.fromkeys(candidates(stored)) if p != stored and p.is_file()]
        if len(matches) == 1:
            return matches[0] if confirm_match(parent, matches[0]) else None
        if matches:
            paths = [str(p) for p in matches]
            selected, ok = W.QInputDialog.getItem(parent, "Several matching projects",
                "Choose the project to open", paths, 0, False)
            return Path(selected) if ok and selected in paths else None
    folder = next((p for p in stored.parents if p.is_dir()), Path.home())
    chosen = W.QFileDialog.getOpenFileName(parent, "Locate project", str(folder), "Project (*.pyflash)")[0]
    return Path(chosen) if chosen else None

"""Reusable named chains and navigation for nested filter branches."""
from pathlib import Path
from qtpy import QtCore as C,QtWidgets as W

from .macro import Macro


def library():
    return Path(C.QStandardPaths.writableLocation(C.QStandardPaths.GenericDataLocation))/"MacroBuilder"/"Groups"


def branch_path(document,location):
    parts=["Main"]
    for i in location:
        step=document["steps"][i]
        parts.append(step.get("branch_name") or f"{i+1} · {step['channel']}")
        document=step["branch"]
    return "  /  ".join(parts)


class Groups:
    def setup_groups(self,layout):
        from .editor import button,row
        self.group_button=W.QPushButton("Groups")
        self.group_menu=W.QMenu(self)
        self.group_menu.aboutToShow.connect(self.list_groups)
        self.group_button.setMenu(self.group_menu)
        self.group_button.setToolTip("Save a range of steps or insert saved steps into the active branch.")
        layout.addWidget(row(button("Load",self.load),button("Save",self.save),self.group_button,button("Python",self.code)))
        if self.canvas is not None:
            self.branch_path=W.QLabel("Main")
            self.branch_path.setWordWrap(True)
            self.branch_path.setAccessibleName("Active filter branch")
            self.pipeline.layout().insertWidget(2,self.branch_path)
            self.canvas.pointChanged.connect(self.show_path)
        self.search.setToolTip("Search by name, category or description. Ctrl+F focuses search.")

    def show_path(self):
        key=self.canvas.key
        text=branch_path(self.recipe.to_dict(),key[:-1])
        end="Input" if key[-1]<0 else f"Step {key[-1]+1}"
        self.branch_path.setText(text+"  /  "+end)
        self.branch_path.setToolTip("New operations and groups are appended to this branch.")

    def group_location(self):
        return self.canvas.key[:-1] if self.canvas is not None else ()

    def save_group(self,name,first,last):
        from .canvas import _chain
        import re
        if not re.fullmatch(r"[\w -]{1,72}",name) or not name.strip():
            raise ValueError("Use a name of up to 72 letters, numbers, spaces, underscores or hyphens.")
        doc=self.recipe.to_dict()
        steps=_chain(doc,self.group_location())
        if not 1<=first<=last<=len(steps):
            raise ValueError("Choose a nonempty range in this branch.")
        doc["steps"]=steps[first-1:last]
        macro=Macro.from_dict(doc)
        macro.validate_graph()
        folder=library()
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/(name.strip()+".json")
        macro.save(path)
        self.saved.emit(f"Saved {path.stem} in Groups.")
        return path

    def ask_group(self):
        from .canvas import _chain
        n=len(_chain(self.recipe.to_dict(),self.group_location()))
        if not n:
            self.error.emit("Add steps to this branch before saving a group.")
            return
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Save a group of steps")
        layout=W.QFormLayout(dialog)
        name=W.QLineEdit()
        first,last=W.QSpinBox(),W.QSpinBox()
        for spin in (first,last):
            spin.setRange(1,n)
        last.setValue(n)
        layout.addRow("Name",name)
        layout.addRow("First step",first)
        layout.addRow("Last step",last)
        error=W.QLabel("")
        layout.addRow(error)
        save=W.QPushButton("Save group")
        def accept():
            try:
                self.save_group(name.text(),first.value(),last.value())
                dialog.accept()
            except (OSError,ValueError) as exc:
                error.setText(str(exc))
        save.clicked.connect(accept)
        layout.addRow(save)
        dialog.exec()

    def insert_group(self,path):
        from .canvas import _chain
        try:
            doc=self.recipe.to_dict()
            location=self.group_location()
            steps=_chain(doc,location)
            steps.extend(Macro.load(path).to_dict()["steps"])
            recipe=Macro.from_dict(doc)
            recipe.validate_graph()
            self.set_recipe(recipe)
            if self.canvas is not None:
                self.canvas.select(location+(len(steps)-1,))
        except (OSError,ValueError,KeyError,TypeError) as exc:
            self.error.emit(str(exc))

    def list_groups(self):
        menu=self.group_menu
        menu.clear()
        menu.addAction("Save steps as group…",self.ask_group)
        if self.canvas is not None and len(self.canvas.key)>1:
            menu.addAction("Go to parent branch",lambda:self.canvas.select(self.canvas.key[:-1]))
        menu.addSeparator()
        for path in sorted(library().glob("*.json")):
            action=menu.addAction("Insert "+path.stem)
            action.triggered.connect(lambda checked=False,p=path:self.insert_group(p))
        if hasattr(self,"recover_groups"):
            self.recover_groups(menu)

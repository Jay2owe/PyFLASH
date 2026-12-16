"""Reusable Qt command editor for the desktop and napari."""
from qtpy import QtCore, QtWidgets as W
from .commands import COMMANDS
from .macro import Macro, MERGES


def button(text, slot, primary=False):
    btn = W.QPushButton(text)
    if primary:
        btn.setProperty("primary",True)
    btn.clicked.connect(lambda checked=False:slot())
    return btn


def row(*widgets):
    container=W.QWidget()
    layout=W.QHBoxLayout(container)
    layout.setContentsMargins(0,0,0,0)
    for w in widgets:
        layout.addWidget(w)
    return container


def combo(items):
    widget=W.QComboBox()
    widget.addItems(list(items))
    widget.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(6)
    return widget


def note(text):
    label=W.QLabel(text)
    label.setWordWrap(True)
    label.setProperty("hint",True)
    return label


def heading(text):
    label=W.QLabel(text)
    label.setProperty("heading",True)
    return label


class MacroEditor(W.QWidget):
    changed=QtCore.Signal()
    error=QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.recipe=Macro()
        self.history=[]
        self.future=[]
        layout=W.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(heading("Macro Builder"))
        self.preset=combo(Macro.presets())
        layout.addWidget(row(self.preset,button("Use preset",lambda:self.set_recipe(Macro.preset(self.preset.currentText())))))
        self.steps=W.QListWidget()
        self.steps.setMinimumHeight(80)
        self.steps.setMaximumHeight(140)
        self.steps.setToolTip("Double-click an operation to edit its values")
        self.steps.itemDoubleClicked.connect(self.edit_step)
        layout.addWidget(self.steps)
        layout.addWidget(row(button("Up",lambda:self.move(-1)),button("Down",lambda:self.move(1)),
                             button("Remove",self.remove),button("Undo",self.undo),button("Redo",self.redo)))
        self.category=combo(dict.fromkeys(c.category for c in COMMANDS.values()))
        self.command=combo([])
        self.category.currentTextChanged.connect(self.list_commands)
        self.command.currentIndexChanged.connect(self.parameters)
        self.search=W.QLineEdit()
        self.search.setPlaceholderText("Search all commands")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.list_commands)
        layout.addWidget(self.search)
        layout.addWidget(self.category)
        layout.addWidget(self.command)
        self.description=note("")
        layout.addWidget(self.description)
        self.form=W.QFormLayout()
        layout.addLayout(self.form)
        self.list_commands()
        layout.addWidget(row(button("Add step",self.add,True),button("Replace selected",self.replace_step)))
        self.channel=combo([])
        self.merge=combo(MERGES)
        self.branch=Macro()
        self.branch_name=note("Use an original channel or load its recipe.")
        self.combine=W.QGroupBox("Combine a channel")
        self.combine.setCheckable(True)
        box=W.QVBoxLayout(self.combine)
        box.addWidget(row(self.channel,self.merge))
        box.addWidget(self.branch_name)
        box.addWidget(row(button("Branch recipe",self.load_branch),button("Combine",self.add_branch)))
        self.combine.toggled.connect(lambda visible:[box.itemAt(i).widget().setVisible(visible) for i in range(box.count())])
        self.combine.setChecked(False)
        layout.addWidget(self.combine)
        layout.addWidget(row(button("Load",self.load),button("Save",self.save),button("Python",self.code)))
        layout.addStretch()
        self.refresh()

    def set_channels(self,names):
        self.channel.clear()
        self.channel.addItems(["@input",*names])
        self.branch=Macro()
        self.branch_name.setText("Use an original channel or load its recipe.")

    def list_commands(self):
        term=self.search.text().strip().casefold()
        self.category.setEnabled(not term)
        self.command.clear()
        for cmd in COMMANDS.values():
            if (not term and cmd.category==self.category.currentText()) or (term and term in (cmd.title+" "+cmd.name).casefold()):
                self.command.addItem(cmd.title,cmd.name)

    def parameters(self):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.inputs={}
        cmd=COMMANDS.get(self.command.currentData())
        if not cmd:
            self.description.setText("No matching operation")
            return
        self.description.setText(cmd.help)
        for key,value in cmd.defaults().items():
            integer=key in ("dx","dy","size","iterations") or (key=="radius" and cmd.name!="unsharp_mask")
            w=W.QSpinBox() if integer else W.QDoubleSpinBox()
            if not integer:
                w.setDecimals(4)
                w.setSingleStep(.1)
            w.setRange(-100000 if key in ("dx","dy") else 1 if integer else -1e9,100000 if integer else 1e9)
            w.setValue(value)
            self.inputs[key]=w
            self.form.addRow(key,w)

    def refresh(self):
        self.steps.clear()
        for i,s in enumerate(self.recipe.steps,1):
            if s.branch is None:
                label=COMMANDS[s.name].title
                args=", ".join(f"{k}={v:g}" for k,v in s.params.items())
            else:
                label=s.name.title()
                args=f"{s.channel} ({len(s.branch.steps)} steps)"
            self.steps.addItem(f"{i}. {label}  {args}")
            self.steps.item(i-1).setToolTip(self.steps.item(i-1).text())
        if self.steps.count():
            self.steps.setCurrentRow(self.steps.count()-1)
        else:
            self.steps.addItem("Raw image · no steps applied")
            self.steps.item(0).setFlags(QtCore.Qt.NoItemFlags)

    def set_recipe(self,recipe,*,reset=False):
        self.future.clear()
        if reset:
            self.history.clear()
        else:
            self.history.append(self.recipe)
        self.recipe=recipe
        self.refresh()
        self.changed.emit()

    def edit_step(self,item):
        i=self.steps.row(item)
        if not 0<=i<len(self.recipe.steps):
            return
        step=self.recipe.steps[i]
        if step.branch is not None:
            self.channel.setCurrentText(step.channel)
            self.merge.setCurrentText(step.name)
            self.branch=step.branch
            self.combine.setChecked(True)
            self.branch_name.setText(f"{len(step.branch.steps)} steps on this branch")
            return
        self.search.clear()
        cmd=COMMANDS[step.name]
        self.category.setCurrentText(cmd.category)
        self.command.setCurrentIndex(self.command.findData(cmd.name))
        for key,value in {**cmd.defaults(),**step.params}.items():
            self.inputs[key].setValue(value)

    def replace_step(self):
        i=self.steps.currentRow()
        if not 0<=i<len(self.recipe.steps):
            return
        try:
            recipe=self.recipe.to_dict()
            if self.recipe.steps[i].branch is not None:
                step=Macro().combine(self.channel.currentText(),operation=self.merge.currentText(),branch=self.branch)
            else:
                step=Macro().then(self.command.currentData(),**{k:w.value() for k,w in self.inputs.items()})
            recipe["steps"][i]=step.to_dict()["steps"][0]
            self.set_recipe(Macro.from_dict(recipe))
            self.steps.setCurrentRow(i)
        except Exception as e:
            self.error.emit(str(e))

    def add(self):
        try:
            self.set_recipe(self.recipe.then(self.command.currentData(),
                                              **{k:w.value() for k,w in self.inputs.items()}))
        except (ValueError,TypeError) as exc:
            self.error.emit(str(exc))

    def add_branch(self):
        try:
            self.set_recipe(self.recipe.combine(self.channel.currentText(),operation=self.merge.currentText(),
                                                 branch=self.branch))
        except (TypeError,ValueError) as exc:
            self.error.emit(str(exc))

    def remove(self):
        if self.recipe.steps and self.steps.currentRow()>=0:
            self.set_recipe(self.recipe.without(self.steps.currentRow()))

    def move(self,delta):
        i=self.steps.currentRow()
        steps=self.recipe.to_dict()
        items=steps["steps"]
        if i>=0 and 0<=i+delta<len(items):
            items.insert(i+delta,items.pop(i))
            self.set_recipe(Macro.from_dict(steps))
            self.steps.setCurrentRow(i+delta)

    def undo(self):
        if self.history:
            self.future.append(self.recipe)
            self.recipe=self.history.pop()
            self.refresh()
            self.changed.emit()

    def redo(self):
        if self.future:
            self.history.append(self.recipe)
            self.recipe=self.future.pop()
            self.refresh()
            self.changed.emit()

    def load(self):
        path=W.QFileDialog.getOpenFileName(self,"Open recipe","","Recipe or ImageJ filters (*.json *.ijm)")[0]
        if path:
            try:
                if path.lower().endswith(".ijm"):
                    from pathlib import Path
                    self.set_recipe(Macro.from_imagej(Path(path).read_text(encoding="utf-8-sig")))
                    self.error.emit("Translated to native filters. Check the whole-stack output before measuring.")
                else:
                    self.set_recipe(Macro.load(path))
            except Exception as exc:
                self.error.emit(str(exc))

    def load_branch(self):
        path=W.QFileDialog.getOpenFileName(self,"Open branch recipe","","JSON recipe (*.json)")[0]
        if path:
            try:
                self.branch=Macro.load(path)
                self.branch_name.setText(f"{len(self.branch.steps)} steps on this branch")
            except Exception as exc:
                self.error.emit(str(exc))

    def save(self):
        path=W.QFileDialog.getSaveFileName(self,"Save a new recipe","recipe.json","JSON recipe (*.json)")[0]
        if path:
            try:
                self.recipe.save(path)
            except Exception as exc:
                self.error.emit(str(exc))

    def code(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Python recipe")
        layout=W.QVBoxLayout(dialog)
        text=W.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(self.recipe.to_python()+"\n# Supply a YX or ZYX array and a dictionary of channels.\nprocessed = recipe.run(image, channels=channels)")
        layout.addWidget(text)
        layout.addWidget(button("Copy Python",lambda:W.QApplication.clipboard().setText(text.toPlainText())))
        dialog.resize(580,290)
        dialog.exec()

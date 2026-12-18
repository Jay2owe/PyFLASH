"""Reusable Qt command editor for the desktop and napari."""
from qtpy import QtCore, QtWidgets as W
from .commands import COMMANDS
from .units import detail,scale
from .macro import Macro, MERGES


class DistanceSpin(W.QDoubleSpinBox):
    def textFromValue(self,value):
        text=super().textFromValue(value)
        return text.rstrip("0").removesuffix(self.locale().decimalPoint()) if self.decimals() else text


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


def source_label(channel):
    return "Shared output "+channel[6:] if channel.startswith("@node:") else channel


def fiji_commands():
    """Inspect an existing in-process ImageJ menu without starting Java or a window."""
    import sys
    bridge=sys.modules.get("jpype")
    if bridge is None or not bridge.isJVMStarted():
        return {}
    try:
        if bridge.JClass("ij.IJ").getInstance() is None:
            return {}
        registry=bridge.JClass("ij.Menus").getCommands()
        if registry is None:
            return {}
        from .presets import imagej_commands
        titles=imagej_commands()
        names=sorted((str(name) for name in registry.keySet().toArray()),key=str.casefold)
        return {name:titles.get(name.removesuffix("...").casefold()) for name in names}
    except Exception:
        # Other Java hosts can use JPype without loading ImageJ.
        return {}


from .groups import Groups


class MacroEditor(Groups,W.QWidget):
    changed=QtCore.Signal()
    draft_changed=QtCore.Signal()
    error=QtCore.Signal(str)
    saved=QtCore.Signal(str)

    def __init__(self, *, split=False):
        super().__init__()
        self.recipe=Macro()
        self.spacing=None
        self.history=[]
        self.future=[]
        layout=W.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        if split:
            self.pipeline=W.QWidget()
            layout=W.QVBoxLayout(self.pipeline)
            layout.setContentsMargins(0,0,0,0)
        layout.addWidget(heading("Filter chain" if split else "Macro Builder"))
        self.preset=combo(Macro.presets())
        layout.addWidget(row(self.preset,button("Use preset",lambda:self.set_recipe(Macro.preset(self.preset.currentText())))))
        self.steps=W.QListWidget()
        if split:
            self.steps.setStyleSheet("""
                QListWidget {background:#fafafa;border:1px solid #b4b4b4;}
                QListWidget::item {background:white;border:2px solid #cdcdcd;padding:7px;margin:3px;}
                QListWidget::item:selected {background:#e8f2ff;color:#212121;border:2px solid #4678c8;}
            """)
            self.steps.setWordWrap(True)
        self.steps.setMinimumHeight(80)
        self.steps.setMaximumHeight(16777215 if split else 140)
        self.steps.setDragDropMode(W.QAbstractItemView.InternalMove)
        self.steps.model().rowsMoved.connect(self.reordered)
        self.steps.setToolTip("Double-click an operation to edit its values")
        self.steps.itemDoubleClicked.connect(self.edit_step)
        self.canvas=None
        if split:
            from .canvas import ChainCanvas
            self.steps.setParent(self.pipeline)
            self.steps.hide()
            self.canvas=ChainCanvas(self)
            self.steps.currentRowChanged.connect(self.primary_selected)
            layout.addWidget(self.canvas,1)
        else:
            layout.addWidget(self.steps)
        layout.addWidget(row(button("Up",lambda:self.move(-1)),button("Down",lambda:self.move(1)),
                             button("Remove",self.remove),button("Undo",self.undo),button("Redo",self.redo)))
        chain=layout
        if split:
            layout=self.layout()
            layout.addWidget(heading("Filters"))
        self.category=combo(dict.fromkeys(c.category for c in COMMANDS.values()))
        self.command=combo([])
        self.category.currentTextChanged.connect(self.list_commands)
        self.command.currentIndexChanged.connect(self.parameters)
        self.search=W.QLineEdit()
        self.search.setPlaceholderText("Search all commands")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.list_commands)
        if fiji_commands():
            layout.addWidget(row(self.search,button("Fiji commands...",self.browse_fiji)))
        else:
            layout.addWidget(self.search)
        layout.addWidget(self.category)
        if split:
            self.category.blockSignals(True)
            self.category.insertItem(0,"All filters")
            self.category.setCurrentIndex(0)
            self.category.blockSignals(False)
            self.catalog=W.QListWidget()
            self.catalog.setMinimumHeight(100)
            self.catalog.currentRowChanged.connect(self.command.setCurrentIndex)
            self.catalog.itemDoubleClicked.connect(lambda *_:self.add())
            self.command.currentIndexChanged.connect(self.catalog.setCurrentRow)
            self.command.setParent(self)
            self.command.hide()
            layout.addWidget(self.catalog,1)
        else:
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
        box.addWidget(row(button("Load branch",self.load_branch),button("Edit branch",self.edit_branch),
                          button("Combine",self.add_branch)))
        self.combine.toggled.connect(lambda visible:[box.itemAt(i).widget().setVisible(visible) for i in range(box.count())])
        self.combine.setChecked(False)
        layout=chain
        if split:
            layout.addWidget(row(button("+ Add parallel branch",self.canvas.parallel),
                                 button("Edit graph...",self.graph)))
        layout.addWidget(self.combine)
        self.setup_groups(layout)
        from qtpy import QtGui
        shortcut=getattr(QtGui,"QShortcut",None) or W.QShortcut
        self.search_key=shortcut(QtGui.QKeySequence("Ctrl+F"),self)
        self.search_key.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
        self.search_key.activated.connect(self.search.setFocus)
        if not split:
            layout.addStretch()
        self.refresh()

    def primary_selected(self,index):
        if index>=0 and self.canvas.diagram is not None:
            self.canvas.select((index,))

    def set_channels(self,names):
        self.channel.clear()
        self.channel.addItems(["@input",*names])
        self.branch=Macro()
        self.branch_name.setText("Use an original channel or load its recipe.")

    def list_commands(self):
        term=self.search.text().strip().casefold()
        self.category.setEnabled(not term)
        if hasattr(self,"catalog"):
            self.catalog.clear()
        self.command.clear()
        commands=list(COMMANDS.values())
        if hasattr(self,"catalog"):
            commands.sort(key=lambda c:self.category.findText(c.category))
        if term:
            # Keep exact operation names ahead of incidental matches in descriptions.
            commands.sort(key=lambda c:(term not in (c.title.casefold(),c.name.casefold()),
                                        term not in (c.title+" "+c.name).casefold()))
        previous=None
        for cmd in commands:
            if (not term and self.category.currentText() in ("All filters",cmd.category)) or (term and all(word in (cmd.title+" "+cmd.name+" "+cmd.category+" "+cmd.help).casefold() for word in term.split())):
                self.command.addItem(cmd.title,cmd.name)
                if hasattr(self,"catalog"):
                    index=self.catalog.count()
                    item=W.QListWidgetItem()
                    item.setToolTip(cmd.help)
                    self.catalog.addItem(item)
                    group=cmd.category!=previous
                    label=W.QLabel(("<b>"+cmd.category+"</b><br>" if group else "")+cmd.title)
                    label.setWordWrap(True)
                    label.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
                    label.setStyleSheet("background:transparent")
                    plus=button("+",lambda i=index:self.append_catalogue(i))
                    plus.setAccessibleName("Add "+cmd.title)
                    plus.setFixedWidth(24)
                    widget=row(plus,label)
                    item.setSizeHint(QtCore.QSize(165,52 if group else 38))
                    self.catalog.setItemWidget(item,widget)
                    previous=cmd.category
        if hasattr(self,"catalog"):
            self.catalog.setCurrentRow(self.command.currentIndex())

    def browse_fiji(self):
        commands=fiji_commands()
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Fiji commands")
        dialog.resize(450,480)
        layout=W.QVBoxLayout(dialog)
        search=W.QLineEdit()
        search.setPlaceholderText("Search the current Fiji menu")
        layout.addWidget(search)
        names=W.QListWidget()
        layout.addWidget(names,1)
        status=note("")
        layout.addWidget(status)
        def select(name):
            key=commands.get(name)
            add.setEnabled(key in COMMANDS)
            status.setText("Uses "+COMMANDS[key].title+" on the whole stack." if key in COMMANDS
                           else "This command is available in Fiji only.")
        def use():
            key=commands.get(names.currentItem().text())
            if key in COMMANDS:
                self.search.clear()
                self.category.setCurrentText(COMMANDS[key].category)
                self.command.setCurrentIndex(self.command.findData(key))
                dialog.accept()
        add=button("Select filter",use,True)
        layout.addWidget(row(button("Cancel",dialog.reject),add))
        names.currentTextChanged.connect(select)
        def populate(term):
            names.clear()
            names.addItems([name for name in commands if term.casefold() in name.casefold()])
            names.setCurrentRow(0)
            if names.count()==0:
                add.setEnabled(False)
                status.setText("No matching commands.")
        search.textChanged.connect(populate)
        populate("")
        dialog.exec()

    def append_catalogue(self,index):
        self.catalog.setCurrentRow(index)
        self.add()

    def reordered(self,parent,first,last,target,destination):
        if first==last and 0<=first<len(self.recipe.steps):
            position=destination-int(destination>first)
            data=self.recipe.to_dict()
            steps=data["steps"]
            steps.insert(position,steps.pop(first))
            self.history.append(self.recipe)
            self.recipe=Macro.from_dict(data)
            self.future.clear()
            for i in range(self.steps.count()):
                item=self.steps.item(i)
                item.setText(f"{i+1}. "+item.text().split(". ",1)[-1])
                item.setToolTip(item.text())
            self.changed.emit()

    def set_spacing(self,spacing):
        self.spacing=tuple(spacing) if spacing else None
        self.parameters()
        self.refresh()

    def pixel_values(self):
        values={}
        for key,w in self.inputs.items():
            if key=="method":
                values[key]=w.currentText()
                continue
            if key=="white":
                values[key]=w.isChecked()
                continue
            value=w.value()
            factor=scale(key,self.spacing)
            if factor:
                value=round(value/factor,6)
                if key=="radius" and self.command.currentData()!="unsharp_mask":
                    if abs(value-round(value))>1e-6:
                        raise ValueError(f"Choose a radius in multiples of {factor:g} µm (one pixel).")
                    value=round(value)
            values[key]=value
        return values

    def parameters(self):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.inputs={}
        cmd=COMMANDS.get(self.command.currentData())
        if not cmd:
            self.description.setText("No matching operation")
            return
        calibrated=any(scale(k,self.spacing) for k in cmd.defaults())
        self.description.setText("Enter calibrated distances in µm. Recipes store pixels." if calibrated else cmd.help)
        for key,value in cmd.defaults().items():
            if key=="method":
                from .local_threshold import METHODS
                w=W.QComboBox()
                w.addItems(METHODS)
                self.inputs[key]=w
                self.form.addRow("Method",w)
                continue
            if key=="white":
                w=W.QCheckBox("White objects on black")
                w.setChecked(value)
                self.inputs[key]=w
                self.form.addRow(w)
                continue
            integer=key in ("dx","dy","size","iterations") or (key=="radius" and cmd.name!="unsharp_mask")
            factor=scale(key,self.spacing)
            integer=integer and not factor
            w=W.QSpinBox() if integer else DistanceSpin() if factor or key.startswith('parameter_') else W.QDoubleSpinBox()
            if not integer:
                w.setDecimals(9 if factor else 4)
                w.setSingleStep(factor or .1)
            w.setRange(-100000 if key in ("dx","dy") else 1 if integer else -1e9,100000 if integer else 1e9)
            w.setValue(value)
            self.inputs[key]=w
            spatial=key in ("x","y","z","sigma","radius","outer","rolling")
            unit=" (µm)" if factor else " (pixels)" if spatial else ""
            if factor:
                w.setToolTip(f"One pixel = {factor:g} µm. The recipe stores this distance in pixels.")
            elif spatial:
                w.setToolTip("No single calibrated pixel size is available for this parameter.")
            self.form.addRow(key.replace("_"," ")+unit,w)
        if cmd.name=="auto_local_threshold":
            self.inputs["method"].currentTextChanged.connect(self.local_parameters)
            self.local_parameters(self.inputs["method"].currentText())

        for field in self.inputs.values():
            signal=(field.currentTextChanged if isinstance(field,W.QComboBox) else
                    field.toggled if isinstance(field,W.QCheckBox) else field.valueChanged)
            signal.connect(lambda *_:self.draft_changed.emit())

    def draft_recipe(self):
        """Test the current controls at the selected step without changing history."""
        from .canvas import _chain
        doc=self.recipe.to_dict()
        key=self.canvas.key if self.canvas is not None else (self.steps.currentRow(),)
        steps=_chain(doc,key[:-1])
        step=Macro().then(self.command.currentData(),**self.pixel_values()).to_dict()["steps"][0]
        i=key[-1]
        if 0<=i<len(steps) and steps[i].get("command")==step["command"]:
            steps[i].update(step)
        else:
            steps.append(step)
        return Macro.from_dict(doc)

    def local_parameters(self,method):
        labels={"Bernsen":["Contrast"],"Mean":["Offset"],"Median":["Offset"],
                "MidGrey":["Offset"],"Niblack":["k","Offset"],
                "Sauvola":["k","R"],"Phansalkar":["k","R"]}.get(method,[])
        for i,key in enumerate(("parameter_1","parameter_2")):
            field=self.inputs[key]
            field.setEnabled(i<len(labels))
            self.form.labelForField(field).setText(labels[i] if i<len(labels) else "Unused")
            field.setValue(0)
        self.description.setText("8-bit input. Zero uses the method default.")

    def refresh(self):
        self.steps.clear()
        for i,s in enumerate(self.recipe.steps,1):
            if s.branch is None:
                label=COMMANDS[s.name].title
                args=detail(s.params,self.spacing)
            else:
                label=s.name.title() if s.included else "Excluded from merge"
                args=f"{source_label(s.channel)} ({len(s.branch.steps)} steps)"
            if s.node:
                label+=f" [output {s.node}]"
            separator="\n" if hasattr(self,"catalog") else "  "
            self.steps.addItem(f"{i}. {label}{separator}{args}")
            self.steps.item(i-1).setToolTip(self.steps.item(i-1).text())
        if self.steps.count():
            self.steps.setCurrentRow(self.steps.count()-1)
        else:
            self.steps.addItem("Raw image · no steps applied")
            self.steps.item(0).setFlags(QtCore.Qt.NoItemFlags)
        if self.canvas is not None:
            self.canvas.rebuild()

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
            text=source_label(step.channel)
            if step.channel.startswith("@node:") and self.channel.findText(text)<0:
                self.channel.addItem(text,step.channel)
            self.channel.setCurrentText(text)
            self.merge.setCurrentText(step.name)
            self.branch=step.branch
            self.combine.setChecked(True)
            self.branch_name.setText(f"{len(step.branch.steps)} steps on this branch")
            return
        self.show_parameters(step.name,step.params)

    def show_parameters(self,name,params):
        self.search.clear()
        cmd=COMMANDS[name]
        self.category.setCurrentText(cmd.category)
        self.command.setCurrentIndex(self.command.findData(cmd.name))
        for key,value in {**cmd.defaults(),**params}.items():
            if key=="method":
                self.inputs[key].setCurrentText(value)
            elif key=="white":
                self.inputs[key].setChecked(value)
            else:
                self.inputs[key].setValue(value*(scale(key,self.spacing) or 1))

    def replace_step(self):
        if self.canvas is not None:
            return self.canvas.replace()
        i=self.steps.currentRow()
        if not 0<=i<len(self.recipe.steps):
            return
        try:
            recipe=self.recipe.to_dict()
            if self.recipe.steps[i].branch is not None:
                old = self.recipe.steps[i]
                step=Macro().combine(self.channel.currentData() or self.channel.currentText(),
                    operation=self.merge.currentText(),branch=self.branch,branch_name=old.branch_name,
                    included=old.included,primary_position=old.primary_position)
            else:
                step=Macro().then(self.command.currentData(),**self.pixel_values())
            if self.recipe.steps[i].node:
                step=step.share(self.recipe.steps[i].node)
            recipe["steps"][i]=step.to_dict()["steps"][0]
            self.set_recipe(Macro.from_dict(recipe))
            self.steps.setCurrentRow(i)
        except Exception as e:
            self.error.emit(str(e))

    def add(self):
        if self.canvas is not None:
            return self.canvas.add()
        try:
            self.set_recipe(self.recipe.then(self.command.currentData(),
                                              **self.pixel_values()))
        except (ValueError,TypeError) as exc:
            self.error.emit(str(exc))

    def add_branch(self):
        try:
            self.set_recipe(self.recipe.combine(self.channel.currentData() or self.channel.currentText(),operation=self.merge.currentText(),
                                                 branch=self.branch))
        except (TypeError,ValueError) as exc:
            self.error.emit(str(exc))

    def remove(self):
        if self.canvas is not None:
            return self.canvas.remove()
        if self.recipe.steps and self.steps.currentRow()>=0:
            self.set_recipe(self.recipe.without(self.steps.currentRow()))

    def move(self,delta):
        if self.canvas is not None:
            return self.canvas.move(delta)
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
                    self.saved.emit("Translated to native filters. Check the whole-stack output before measuring.")
                else:
                    self.set_recipe(Macro.load(path))
            except Exception as exc:
                self.error.emit(str(exc))

    def graph(self,add=False):
        from .branches import BranchGraph
        BranchGraph(self,add=add).exec()

    def edit_branch(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Edit parallel branch")
        layout=W.QVBoxLayout(dialog)
        editor=MacroEditor()
        editor.set_spacing(self.spacing)
        editor.set_channels([self.channel.itemText(i) for i in range(1,self.channel.count())])
        editor.set_recipe(self.branch,reset=True)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(editor)
        layout.addWidget(scroll)
        status=note("")
        editor.error.connect(status.setText)
        editor.saved.connect(status.setText)
        layout.addWidget(status)
        layout.addWidget(row(button("OK",dialog.accept,True),button("Cancel",dialog.reject)))
        dialog.resize(400,630)
        if dialog.exec():
            self.branch=editor.recipe
            self.branch_name.setText(f"{len(self.branch.steps)} steps on this branch")

    def load_branch(self):
        path=W.QFileDialog.getOpenFileName(self,"Open branch recipe","","Recipe or ImageJ filters (*.json *.ijm)")[0]
        if path:
            try:
                self.branch=Macro.load(path)
                self.branch_name.setText(f"{len(self.branch.steps)} steps on this branch")
            except Exception as exc:
                self.error.emit(str(exc))

    def save(self):
        from .imagej import save_dialog,save_with_status
        path=save_dialog(self)
        if path:
            try:
                self.saved.emit(save_with_status(self.recipe,path))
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

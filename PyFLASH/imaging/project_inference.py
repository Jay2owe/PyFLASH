"""Preview folder and filename rules without changing confirmed project entries."""
import json
from pathlib import Path
import re
from qtpy import QtCore as Q, QtWidgets as W
from .editor import button,combo,note,row
from .project_inputs import condition_folder


def prefix(animal):
    for match in re.finditer(r"\d+",animal):
        a,b=animal[:match.start()],animal[match.end():]
        if not any(c.isalpha() for c in a):
            continue
        if not b:
            return a.rstrip("-_")
        if b.lstrip("-_")[:1].isalpha():
            sep=a[-1] if a[-1] in "-_" else b[0] if b[0] in "-_" else ""
            return a.rstrip("-_")+sep+b.lstrip("-_")
    return animal


def folders(paths,exclude):
    def label(path):
        value=condition_folder(path.name)
        return "" if value.casefold() in exclude else value
    parent=[label(p.parent) for p in paths]
    grand=[label(p.parent.parent) for p in paths]
    first=list(filter(None,parent))
    second=list(filter(None,grand))
    if len(first)>1 and len(first)==len(set(first)) and 2<=len(set(second))<=4 and len(second)>len(set(second)):
        return grand
    return parent


class Inference(W.QDialog):
    def __init__(self,builder):
        super().__init__(builder)
        self.setWindowTitle("Infer identities")
        self.resize(800,530)
        self.builder=builder
        self.rows=list(builder.rows())
        box=W.QVBoxLayout(self)
        form=W.QFormLayout()
        box.addLayout(form)
        self.method=combo(["Parent folder → condition","Animal-name prefix → condition",
                           "Nth filename token → field","Regex capture → field"])
        self.target=combo(["Condition","Animal","Hemisphere","Region",*builder.axes])
        self.token=W.QSpinBox()
        self.token.setRange(1,999)
        self.token.setValue(2)
        self.pattern=W.QLineEdit(r"(?<=_)M\d+")
        form.addRow("Preset",self.method)
        form.addRow("Field",self.target)
        form.addRow("Token (1 = first)",self.token)
        form.addRow("Capture regex",self.pattern)
        box.addWidget(note("Preview the suggested values. A blank suggestion leaves the current value unchanged. "
                           "Manual edits and imported roster values are protected."))
        self.grid=W.QTableWidget(len(self.rows),4)
        self.grid.setHorizontalHeaderLabels(["File","Current","Suggested","Action"])
        self.grid.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.grid.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        box.addWidget(self.grid)
        self.status=note("")
        self.status.setTextFormat(Q.Qt.PlainText)
        box.addWidget(self.status)
        self.apply=button("Apply",self.commit,True)
        box.addWidget(row(button("Cancel",self.reject),button("Open rule...",self.open_rule),
                          button("Save as grammar rule...",self.save_rule),button("Update preview",self.preview),self.apply))
        for signal in (self.method.currentIndexChanged,self.target.currentIndexChanged,
                       self.token.valueChanged,self.pattern.editingFinished):
            signal.connect(self.preview)
        self.preview()

    def preview(self,*_):
        b=self.builder
        mode=self.method.currentIndex()
        if mode<2:
            self.target.setCurrentText("Condition")
        self.target.setEnabled(mode>=2)
        self.token.setEnabled(mode==2)
        self.pattern.setEnabled(mode==3)
        self.grid.clearContents()
        self.changes=[]
        self.apply.setEnabled(False)
        target=self.target.currentText()
        paths=[s.path for _,s,_ in self.rows]
        labels=folders(paths,{b.name.text().casefold(),Path(b.root.text()).name.casefold()})
        try:
            pattern=re.compile(self.pattern.text()) if mode==3 else None
        except re.error as exc:
            self.status.setText(str(exc))
            return
        for r,(i,src,values) in enumerate(self.rows):
            core=src.path.stem.removesuffix(".ome").split(" - ")[-1]
            if mode==0:
                value=labels[r]
            elif mode==1:
                value=prefix(values["Animal"])
            elif mode==2:
                parts=core.split("_")
                value=parts[self.token.value()-1] if len(parts)>=self.token.value() else ""
            else:
                match=pattern.search(core)
                value=(match.group(1 if pattern.groups else 0) or "") if match else ""
            value=value.strip()
            cell=b.table.item(i,b.headers.index(target))
            if not value or value==cell.text():
                action="Keep"
            elif cell.data(Q.Qt.UserRole):
                action="Confirmed"
            else:
                action="Update"
                self.changes.append((cell,value))
            for j,text in enumerate((b.table.item(i,1).text(),values[target],value,action)):
                self.grid.setItem(r,j,W.QTableWidgetItem(text))
        self.status.setText(f"{len(self.changes)} changes to {target}.")
        self.apply.setEnabled(bool(self.changes))

    def commit(self):
        self.preview()
        with Q.QSignalBlocker(self.builder.table):
            for cell,value in self.changes:
                cell.setText(value)
        self.builder.refresh()
        self.accept()

    def save_rule(self):
        path=W.QFileDialog.getSaveFileName(self,"Save new rule","rule.json","JSON (*.json)")[0]
        if path:
            try:
                with Path(path).open("x",encoding="utf8") as stream:
                    json.dump(dict(method=self.method.currentText(),field=self.target.currentText(),
                                   token=self.token.value(),pattern=self.pattern.text()),stream,indent=2)
                self.status.setText(f"Saved {Path(path).name}.")
            except OSError as exc:
                self.status.setText(str(exc))

    def open_rule(self):
        path=W.QFileDialog.getOpenFileName(self,"Open rule","","JSON (*.json)")[0]
        if not path:
            return
        try:
            doc=json.loads(Path(path).read_text(encoding="utf8"))
            if (self.method.findText(doc["method"])<0 or self.target.findText(doc["field"])<0 or
                    type(doc["token"]) is not int or not 1<=doc["token"]<=999 or not isinstance(doc["pattern"],str)):
                raise ValueError("Check the rule and add its condition axis before opening.")
            self.method.setCurrentText(doc["method"])
            self.target.setCurrentText(doc["field"])
            self.token.setValue(doc["token"])
            self.pattern.setText(doc["pattern"])
            self.preview()
        except (KeyError,TypeError,OSError,ValueError) as exc:
            self.status.setText(str(exc))

"""Preview and apply a set of FLASH filename rules in the project builder."""
import json
from pathlib import Path
from qtpy import QtCore as Q, QtWidgets as W
from .editor import button,combo,note,row
from .project_inputs import normal,validate_axis
from .naming_grammar import FIELDS,resolve,validate


def aliases(spec):
    values=[]
    for part in spec.split(";"):
        if not part.strip():
            continue
        name,_,patterns=part.partition("=")
        name=name.strip()
        matches=[p.strip() for p in patterns.split("|") if p.strip()]
        values.append(dict(canonical=name,match=matches or [r"\Q"+name+r"\E"]))
    return values


class GrammarEditor(W.QDialog):
    def __init__(self,builder):
        super().__init__(builder)
        self.builder=builder
        self.setWindowTitle("Edit identity grammar")
        self.resize(930,610)
        self.name=W.QLineEdit("My grammar")
        box=W.QVBoxLayout(self)
        box.addWidget(row(W.QLabel("Grammar name"),self.name,button("Save...",self.save),
                          button("Load...",self.load)))
        box.addWidget(note(r"Capture a value with (M\d+). For aliases use Control=Ctrl|Vehicle; Treated=Drug. "
                           "Leave the axis blank for the main condition."))
        self.rules=W.QTableWidget(0,4)
        self.rules.setHorizontalHeaderLabels(["Field","Axis label","Mode","Pattern / Values"])
        self.rules.horizontalHeader().setStretchLastSection(True)
        for j,width in enumerate((150,145,112)):
            self.rules.setColumnWidth(j,width)
        box.addWidget(self.rules,2)
        box.addWidget(row(button("Add rule",lambda:self.add()),button("+ add condition axis",self.axis),
                          button("Remove rule",self.remove),button("Update preview",self.preview)))
        box.addWidget(note("Live preview    /    Confirmed values stay unchanged. Only checked images are included."))
        self.grid=W.QTableWidget()
        self.grid.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.grid.setAlternatingRowColors(True)
        self.grid.horizontalHeader().setStretchLastSection(True)
        box.addWidget(self.grid,3)
        self.status=note("")
        self.status.setTextFormat(Q.Qt.PlainText)
        box.addWidget(self.status)
        self.ok=button("OK",self.commit,True)
        box.addWidget(row(button("Cancel",self.reject),self.ok))
        self.timer=Q.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        self.name.textChanged.connect(self.changed)
        self.add()
        self.preview()

    def changed(self,*_):
        self.ok.setEnabled(False)
        self.timer.start(180)

    def add(self,field=None):
        field=field or dict(type="ANIMAL",mode="capture",pattern="")
        r=self.rules.rowCount()
        self.rules.insertRow(r)
        kind=combo(list(FIELDS))
        kind.setCurrentText(field["type"].title())
        axis=W.QLineEdit(field.get("axisLabel") or "")
        axis.setEnabled(kind.currentText()=="Condition")
        kind.currentTextChanged.connect(lambda k: axis.setEnabled(k=="Condition"))
        mode=combo(["capture","alias"])
        mode.setCurrentText(field["mode"])
        spec=field.get("pattern") if field["mode"]=="capture" else "; ".join(
            v["canonical"]+"="+"|".join(v["match"]) for v in field["values"])
        pattern=W.QLineEdit(spec)
        pattern.original=(spec,field.get("values"))
        for j,control in enumerate((kind,axis,mode,pattern)):
            self.rules.setCellWidget(r,j,control)
            signal=control.textChanged if isinstance(control,W.QLineEdit) else control.currentTextChanged
            signal.connect(self.changed)
            control.installEventFilter(self)
        self.rules.setCurrentCell(r,0)
        self.rules.scrollToBottom()
        self.changed()

    def eventFilter(self,obj,event):
        if event.type()==Q.QEvent.FocusIn:
            for i in range(self.rules.rowCount()):
                if any(self.rules.cellWidget(i,j) is obj for j in range(4)):
                    self.rules.setCurrentCell(i,0)
                    break
        return super().eventFilter(obj,event)

    def axis(self):
        name,ok=W.QInputDialog.getText(self,"Add condition axis","Axis name")
        if ok and name.strip():
            self.add(dict(type="CONDITION",axisLabel=name.strip(),mode="alias",values=[]))

    def remove(self):
        self.rules.removeRow(self.rules.currentRow())
        self.changed()

    def document(self):
        fields=[]
        for r in range(self.rules.rowCount()):
            kind,axis,mode,pattern=(self.rules.cellWidget(r,j) for j in range(4))
            field=dict(type=kind.currentText().upper(),mode=mode.currentText())
            if field["type"]=="CONDITION":
                field["axisLabel"]=axis.text().strip() or "Condition"
            if field["mode"]=="capture":
                field["pattern"]=pattern.text()
            else:
                spec,original=pattern.original
                field["values"]=original if original and spec==pattern.text() else aliases(pattern.text())
            fields.append(field)
        return dict(schemaVersion=1,name=self.name.text().strip(),fields=fields)

    def evaluate(self,doc):
        rules=validate(doc)
        b=self.builder
        axes=[]
        known={normal(k):k for k in ("Condition",*b.axes)}
        targets=[]
        for (name,patterns),field in zip(rules,doc["fields"]):
            if field["type"]=="CONDITION":
                if normal(name) not in known:
                    validate_axis(name,[*b.axes,*axes])
                    axes.append(name)
                    known[normal(name)]=name
                name=known[normal(name)]
            targets.append((name,patterns))
        rows=[]
        for i,src,values in b.rows():
            seed=src.path.name
            if src.count>1:
                seed+=" - "+(src.series_name or f"series {src.index+1}")
            try:
                matches=resolve(targets,seed)
            except (ValueError,TimeoutError) as exc:
                raise ValueError(f"{seed}: {exc}") from exc
            rows.append((i,seed,values,matches))
        return axes,list(dict.fromkeys(k for k,_ in targets)),rows

    def preview(self):
        self.timer.stop()
        self.grid.clear()
        self.grid.setRowCount(0)
        self.grid.setColumnCount(0)
        self.ok.setEnabled(False)
        self.changes=[]
        b=self.builder
        try:
            self.axes,keys,rows=self.evaluate(self.document())
        except (ValueError,TypeError) as exc:
            self.status.setText(str(exc))
            return
        self.grid.setColumnCount(1+len(keys))
        self.grid.setHorizontalHeaderLabels(["File / series",*keys])
        self.grid.setRowCount(len(rows))
        for r,(i,seed,values,matches) in enumerate(rows):
            self.grid.setItem(r,0,W.QTableWidgetItem(seed))
            for j,key in enumerate(keys,1):
                old=values.get(key,"")
                value=matches.get(key,old)
                display=old
                if old!=value:
                    if key in b.headers and b.table.item(i,b.headers.index(key)).data(Q.Qt.UserRole):
                        display=old+" (confirmed)"
                    else:
                        display=f"{old} → {value}" if old else value
                        self.changes.append((i,key,value))
                self.grid.setItem(r,j,W.QTableWidgetItem(display))
        self.grid.resizeColumnsToContents()
        for j in range(self.grid.columnCount()):
            self.grid.setColumnWidth(j,min(340,max(135,self.grid.columnWidth(j))))
        self.status.setText(f"{len(self.changes)} changes across {len(rows)} images. Review the preview before clicking OK.")
        self.ok.setEnabled(bool(rows and (self.changes or self.axes)))

    def commit(self):
        self.preview()
        if not self.ok.isEnabled():
            return
        b=self.builder
        with Q.QSignalBlocker(b.table):
            for name in self.axes:
                b.insert_axis(name)
            for i,key,value in self.changes:
                b.table.item(i,b.headers.index(key)).setText(value)
        b.refresh()
        if self.axes and b.table.rowCount():
            target=b.table.item(0,b.headers.index(self.axes[-1]))
            b.table.scrollToItem(target,W.QAbstractItemView.PositionAtCenter)
        self.accept()

    def save(self):
        try:
            doc=self.document()
            self.evaluate(doc)
            path=W.QFileDialog.getSaveFileName(self,"Save new grammar","grammar.json","JSON (*.json)")[0]
            if path:
                with Path(path).open("x",encoding="utf8") as out:
                    json.dump(doc,out,indent=2)
                self.status.setText(f"Saved {Path(path).name}.")
        except (OSError,ValueError,TypeError) as exc:
            self.status.setText(str(exc))

    def load(self):
        path=W.QFileDialog.getOpenFileName(self,"Load FLASH grammar","","JSON (*.json)")[0]
        if not path:
            return
        try:
            if Path(path).stat().st_size>2_000_000:
                raise ValueError("Choose a grammar file under 2 MB.")
            doc=json.loads(Path(path).read_text(encoding="utf-8-sig"))
            validate(doc)
            self.name.setText(doc["name"])
            self.rules.setRowCount(0)
            for field in doc["fields"]:
                self.add(field)
            self.preview()
        except (OSError,ValueError,TypeError,RecursionError) as exc:
            self.status.setText(str(exc))

"""Grouping, condition review and density options for completed FLASH measurements."""
import json
from pathlib import Path
import re

from qtpy import QtCore as Q, QtWidgets as W

from .aggregation import volumes
from .editor import button,combo,heading,note,row

GROUPS=("animal","hemisphere","region","section")
OUTPUTS=("both","raw","normalized")
STOCK={
    "Per-animal standard (raw + per-mm3)":("animal","both"),
    "Per-animal per-hemisphere":("hemisphere","both"),
    "Per-region subdivision":("region","both"),
    "Per-section exploratory (raw only)":("section","raw"),
}


class AggregationDialog(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.setWindowTitle("Combine results per condition / animal")
        self.resize(830,600)
        layout=W.QVBoxLayout(self)
        self.preset=combo([])
        for label,values in STOCK.items():
            self.preset.addItem(label,list(values))
        self.preset.setMinimumContentsLength(26)
        layout.addWidget(row(W.QLabel("Preset"),self.preset,
                             button("Open preset...",self.open_preset),button("Save as preset...",self.save_preset)))
        layout.addWidget(heading("Conditions"))
        layout.addWidget(note("Edit a condition once for all images of that animal. Changes apply to the current "
                              "project and tables. Export a new copy to keep them."))
        self.table=W.QTableWidget(len(w.fields),4)
        self.table.setHorizontalHeaderLabels(["Animal","Condition","Image","Hemisphere"])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.assignments={}
        self.sides=[]
        previous=w.aggregation or {}
        for i,f in enumerate(w.fields):
            for j,text in ((0,f.subject),(2,f.image)):
                cell=W.QTableWidgetItem(text)
                cell.setFlags(cell.flags() & ~Q.Qt.ItemIsEditable)
                self.table.setItem(i,j,cell)
            line=W.QLineEdit(f.condition)
            peers=self.assignments.setdefault(f.key[:2],[])
            peers.append(line)
            line.textEdited.connect(lambda name,boxes=peers:self.sync(boxes,name))
            self.table.setCellWidget(i,1,line)
            side=combo(["Choose...","LH","RH"])
            if previous.get("hemispheres"):
                side.setCurrentText(previous["hemispheres"][i])
            elif f.hemisphere:
                side.setCurrentText(f.hemisphere)
            else:
                parts=set(re.findall("[A-Za-z]+",f.image+" "+f.region))
                matches={p.upper() for p in parts}&{"LH","RH"}
                if len(matches)==1:
                    side.setCurrentText(matches.pop())
            self.table.setCellWidget(i,3,side)
            self.sides.append(side)
            self.table.setRowHeight(i,max(line.sizeHint().height(),side.sizeHint().height())+4)
        layout.addWidget(self.table,1)
        layout.addWidget(heading("Grouping Granularity"))
        self.group=combo(["Per-animal average","Per-animal per-hemisphere","Per-animal per-region","Per-section raw"])
        self.group.currentIndexChanged.connect(self.group_changed)
        layout.addWidget(row(W.QLabel("Granularity"),self.group))
        layout.addWidget(heading("Output"))
        self.output=[W.QRadioButton(k) for k in ("Raw + per-mm³","Raw only","Per-mm³ only")]
        layout.addWidget(row(*self.output))
        self.calibrated=bool(w.run_result.segmentation and volumes(w.project().scoped_fields()))
        for i in (0,2):
            self.output[i].setEnabled(self.calibrated)
        layout.addWidget(note("Density divides the total count by the total measured volume in each group."
                              if self.calibrated else "Only raw values are available. Densities require calibrated 3D object measurements."))
        self.error=note("")
        layout.addWidget(self.error)
        layout.addWidget(row(button("Cancel",self.reject),button("Apply conditions without re-running",self.conditions),
                             button("Combine",self.apply,True)))
        self.preset.activated.connect(self.choose)
        for control in self.sides:
            control.currentIndexChanged.connect(self.error.clear)
        for button_choice in self.output:
            button_choice.clicked.connect(self.custom)
        self.group.activated.connect(self.custom)
        settings=previous or dict(granularity="animal",output="both")
        self.set_options(settings["granularity"],settings["output"])
        self.preset.setCurrentIndex(next((i for i,pair in enumerate(STOCK.values())
                                          if pair==(settings["granularity"],settings["output"])),-1))

    def sync(self,boxes,name):
        self.error.clear()
        for box in boxes:
            if box.text()!=name:
                box.setText(name)

    def group_changed(self,*_):
        self.table.setColumnHidden(3,self.group.currentIndex()!=1)

    def set_options(self,group,output):
        if group not in GROUPS or output not in OUTPUTS:
            raise ValueError("Choose a FLASH aggregation preset.")
        self.group.setCurrentIndex(GROUPS.index(group))
        self.group_changed()
        self.output[OUTPUTS.index(output) if self.calibrated else 1].setChecked(True)
        self.error.clear()

    def custom(self,*_):
        self.preset.setCurrentIndex(-1)
        self.error.clear()

    def choose(self,i):
        self.preset.setCurrentIndex(i)
        self.set_options(*self.preset.itemData(i))

    def options(self):
        return dict(granularity=GROUPS[self.group.currentIndex()],
                    output=next(k for k,b in zip(OUTPUTS,self.output) if b.isChecked()),
                    hemispheres=[b.currentText() for b in self.sides])

    def open_preset(self):
        path=W.QFileDialog.getOpenFileName(self,"Open grouping preset","","Grouping preset (*.json)")[0]
        if not path:
            return
        try:
            data=json.loads(Path(path).read_text(encoding="utf-8-sig"))
            pair=[data["granularity"],data["output"]]
            self.set_options(*pair)
            self.preset.addItem(data["name"],pair)
            self.preset.setCurrentIndex(self.preset.count()-1)
        except (ValueError,KeyError,TypeError,OSError) as exc:
            self.error.setText(str(exc))

    def save_preset(self):
        path=W.QFileDialog.getSaveFileName(self,"Save new preset","grouping.json","Grouping preset (*.json)")[0]
        if path:
            try:
                cfg=self.options()
                with Path(path).open("x",encoding="utf8") as out:
                    json.dump(dict(name=Path(path).stem,libraryVersion="1",granularity=cfg["granularity"],
                                   output=cfg["output"]),out,indent=2)
            except OSError as exc:
                self.error.setText(str(exc))

    def conditions(self):
        self.apply(only_conditions=True)

    def apply(self,only_conditions=False):
        w=self.w
        try:
            choices={k:v[0].text().strip() for k,v in self.assignments.items()}
            w.apply_conditions(choices,aggregation=None if only_conditions else self.options())
        except (KeyError,ValueError,TypeError) as exc:
            self.error.setText(str(exc))
            return
        w.goto(4)
        w.message("Updated the measured tables. Save the project to retain these choices.")
        self.accept()

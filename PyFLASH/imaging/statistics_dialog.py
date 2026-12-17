"""Statistical Analysis settings and table for the imaging desktop."""
import json
from pathlib import Path
from qtpy import QtCore as Q, QtWidgets as W

from .editor import button,combo,heading,note,row
from .subject_tests import PRESETS,compare_subjects


class Statistics(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.setWindowTitle("Statistical Analysis")
        self.resize(850,610)
        self.workspace=w
        result=w.current_result()
        self.summary=result.summary
        box=W.QVBoxLayout(self)
        box.addWidget(heading("Statistical Analysis"))
        axes=list(dict.fromkeys(key for f in w.fields for key in f.condition_axes))
        self.axis=combo(["Condition",*axes])
        if axes:
            box.addWidget(row(W.QLabel("Condition axis"),self.axis))
        else:
            self.axis.setParent(self)
            self.axis.hide()
        self.source=combo([])
        self.load_sources(result)
        if len(self.sources)>1:
            box.addWidget(row(W.QLabel("Region and channel"),self.source))
        self.measurement=combo([])
        self.measurement.setMinimumContentsLength(23)
        self.source.currentIndexChanged.connect(self.select_source)
        self.select_source()
        self.presets=PRESETS.copy()
        self.saved_axes={}
        self.preset=combo([*self.presets,"Custom"])
        box.addWidget(row(button("Assign conditions...",self.conditions),
                          button("Open preset...",self.open_preset),button("Save preset...",self.save_preset)))
        box.addWidget(row(W.QLabel("Preset"),self.preset,W.QLabel("Subject mean"),self.measurement))
        box.addWidget(heading("Test Settings"))
        form=W.QFormLayout()
        box.addLayout(form)
        self.design=combo(["Unpaired","Within animal"])
        self.distribution=combo(["Auto","Parametric","Non-parametric"])
        self.post=combo(["Bonferroni","Tukey HSD","Dunn's","None"])
        form.addRow("Paired design",self.design)
        form.addRow("Distribution",self.distribution)
        form.addRow("Post-hoc (3+ groups)",self.post)
        self.post.setEnabled(self.summary.Condition.nunique()>2)
        box.addWidget(note("Within animal matches subjects by ID across conditions. Auto uses ranks when "
                           "a group has fewer than eight animals or fails the normality check."))
        self.table=W.QTableWidget()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        box.addWidget(self.table,1)
        self.info=note("")
        box.addWidget(self.info)
        self.export=button("Save CSV",self.save)
        box.addWidget(row(button("Close",self.reject),self.export,button("Run",self.run,True)))
        self.controls=(self.design,self.distribution,self.post)
        self.preset.currentTextChanged.connect(self.apply)
        for control in self.controls:
            control.currentIndexChanged.connect(self.custom)
        self.measurement.currentIndexChanged.connect(self.reset)
        self.axis.currentIndexChanged.connect(self.change_axis)
        self.apply(self.preset.currentText())

    def load_sources(self,result):
        label="Object analysis" if result.segmentation else "Primary summary"
        self.sources=[]
        if "Region" in result.summary:
            for name,frame in result.summary.groupby("Region",sort=False):
                self.source.addItem(f"{label} / {name}")
                self.sources.append(frame)
        else:
            self.source.addItem(label)
            self.sources.append(result.summary)
        if "combined" in result.tables:
            combined=result.tables["combined"]
            if "Image" not in combined:
                axis=next((k for k in ("Hemisphere","Region") if k in combined),None)
                if axis:
                    keys=["Hemisphere","Region"] if {"Hemisphere","Region"}<=set(combined) else axis
                    for value,frame in combined.groupby(keys,sort=False):
                        self.source.addItem(f"Combined / {value}")
                        self.sources.append(frame)
                else:
                    self.source.addItem("Combined / animal")
                    self.sources.append(combined)
        if "intensity_subjects" in result.tables:
            values=result.tables["intensity_subjects"]
            for (region,channel),frame in values.groupby(["Region","ChannelName"],sort=False):
                self.source.addItem(f"{region} / {channel}")
                self.sources.append(frame)
            if not result.segmentation:
                self.source.setCurrentIndex(self.source.findText(
                    f"{result.settings['region']} / {result.settings['signal']}"))

    def conditions(self):
        from .excel_dialog import _Conditions
        self.axis.setCurrentIndex(0)
        self.subjects=list(dict.fromkeys(f.key[:2] for f in self.workspace.fields))
        self.conditions_dialog=_Conditions(self,statistics=True)
        self.conditions_dialog.open()

    def assign(self,values):
        source=self.source.currentText()
        metric=self.measurement.currentText()
        self.workspace.apply_conditions(values)
        with Q.QSignalBlocker(self.source):
            self.source.clear()
            self.load_sources(self.workspace.current_result())
            self.source.setCurrentText(source)
        self.select_source()
        self.measurement.setCurrentText(metric)
        self.change_axis()

    def save_preset(self):
        path=W.QFileDialog.getSaveFileName(self,"Save new statistics preset","comparison.json","JSON (*.json)")[0]
        if not path:
            return
        doc=dict(schema="pyflash-statistics/1",name=Path(path).stem,axis=self.axis.currentText(),
                 design=self.design.currentText(),distribution=self.distribution.currentText(),
                 posthoc=self.post.currentText())
        try:
            with Path(path).open("x",encoding="utf8") as out:
                json.dump(doc,out,indent=2)
            self.info.setText(f"Saved {Path(path).name}. Open preset to reuse these test settings.")
        except OSError as exc:
            self.info.setText(str(exc))

    def open_preset(self):
        path=W.QFileDialog.getOpenFileName(self,"Open statistics preset","","JSON (*.json)")[0]
        if not path:
            return
        try:
            doc=json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(doc,dict) or doc.get("schema")!="pyflash-statistics/1":
                raise ValueError("Choose a PyFLASH statistics preset.")
            values=tuple(c.findText(str(doc[k])) for c,k in zip(self.controls,("design","distribution","posthoc")))
            if min(values)<0 or (values[0] and values[2] in (1,2)):
                raise ValueError("Check the design, distribution and post-hoc choices.")
            label="Saved / "+str(doc["name"])
            axis=doc.get("axis","Condition")
            if not isinstance(axis,str) or self.axis.findText(axis)<0:
                raise ValueError(f"Missing condition axis: {axis}. Check the project roster.")
            self.saved_axes[label]=axis
            self.presets[label]=values
            if self.preset.findText(label)<0:
                self.preset.addItem(label)
            self.preset.setCurrentText(label)
            self.apply(label)
        except (OSError,KeyError,ValueError) as exc:
            self.info.setText(str(exc))

    def grouped(self):
        from .aggregation import axis_assignments
        if not self.axis.currentIndex():
            return self.summary
        mapping=axis_assignments(self.workspace.fields,self.axis.currentText())
        frame=self.summary.copy()
        frame["Condition"]=[mapping[k] for k in zip(frame.Condition,frame.AnimalName)]
        return frame

    def change_axis(self,*_):
        self.reset()
        try:
            self.post.setEnabled(self.grouped().Condition.nunique()>2)
        except ValueError as exc:
            self.info.setText(str(exc))

    def select_source(self,*_):
        self.summary=self.sources[self.source.currentIndex()]
        if hasattr(self,"post"):
            self.post.setEnabled(self.summary.Condition.nunique()>2)
        self.measurement.clear()
        for name in self.summary.select_dtypes(include="number"):
            if (name.startswith("Mean") or name in ("Count_permm3","Count")) and self.summary[name].notna().any():
                self.measurement.addItem(name)
        self.measurement.setCurrentText("MeanIntensity")
        if hasattr(self,"controls"):
            self.change_axis()

    def apply(self,name):
        if name in self.presets:
            if name in self.saved_axes:
                self.axis.setCurrentText(self.saved_axes[name])
            for control,index in zip(self.controls,self.presets[name]):
                with Q.QSignalBlocker(control):
                    control.setCurrentIndex(index)
        self.reset()

    def custom(self,*_):
        self.preset.setCurrentText("Custom")
        self.reset()

    def reset(self,*_):
        self.data=None
        self.table.setRowCount(0)
        self.export.setEnabled(False)
        paired=bool(self.design.currentIndex())
        for i in (1,2):
            self.post.model().item(i).setEnabled(not paired)
        if paired and self.post.currentIndex() in (1,2):
            self.post.setCurrentIndex(0)
        self.info.setText("Choose a measurement and select Run. Each animal contributes one mean per condition.")

    def run(self):
        self.reset()
        try:
            result=compare_subjects(self.grouped(),self.measurement.currentText(),
                                    *(c.currentIndex() for c in self.controls))
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.data=result
        result["Source"]=self.source.currentText()
        result["ConditionAxis"]=self.axis.currentText()
        for name in ("Region","ChannelName","Hemisphere"):
            if name in self.summary:
                result[name]=self.summary[name].iloc[0]
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["Comparison","Test","Statistic","P","Adjusted P","Mean difference"])
        self.table.setRowCount(len(result))
        for i,values in enumerate(result.iloc[:,:6].fillna("").values):
            for j,value in enumerate(values):
                text=f"{value:.6g}" if isinstance(value,float) else str(value)
                self.table.setItem(i,j,W.QTableWidgetItem(text))
        self.table.resizeColumnsToContents()
        for col in range(5):
            self.table.setColumnWidth(col,max(72,self.table.columnWidth(col)+15))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.info.setText(f"{result.Subjects.iloc[0]}    {result.Distribution.iloc[0]}\n"
                          "Mean difference is second minus first. Tukey probabilities already include adjustment.")
        self.workspace.latest_stats=result.copy()
        self.export.setEnabled(True)

    def save(self):
        path=W.QFileDialog.getSaveFileName(self,"Save new table","statistics.csv","CSV (*.csv)")[0]
        if path:
            try:
                self.data.to_csv(path,index=False,mode="x")
                self.info.setText(f"Saved {Path(path).name}")
            except OSError as exc:
                self.info.setText(str(exc))

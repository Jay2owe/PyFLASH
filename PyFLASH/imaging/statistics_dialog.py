"""Statistical Analysis settings and table for the imaging desktop."""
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
        self.sources=[self.summary]
        self.source=combo(["Object analysis" if result.segmentation else "Primary summary"])
        if "combined" in result.tables:
            combined=result.tables["combined"]
            if "Image" not in combined:
                axis=next((k for k in ("Hemisphere","Region") if k in combined),None)
                if axis:
                    for value,frame in combined.groupby(axis,sort=False):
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
        if len(self.sources)>1:
            box.addWidget(row(W.QLabel("Region and channel"),self.source))
        self.measurement=combo([])
        self.measurement.setMinimumContentsLength(23)
        self.source.currentIndexChanged.connect(self.select_source)
        self.select_source()
        self.preset=combo([*PRESETS,"Custom"])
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
        self.apply(self.preset.currentText())

    def select_source(self,*_):
        self.summary=self.sources[self.source.currentIndex()]
        self.measurement.clear()
        for name in self.summary.select_dtypes(include="number"):
            if (name.startswith("Mean") or name in ("Count_permm3","Count")) and self.summary[name].notna().any():
                self.measurement.addItem(name)
        self.measurement.setCurrentText("MeanIntensity")

    def apply(self,name):
        if name in PRESETS:
            for control,index in zip(self.controls,PRESETS[name]):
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
            result=compare_subjects(self.summary,self.measurement.currentText(),
                                    *(c.currentIndex() for c in self.controls))
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.data=result
        result["Source"]=self.source.currentText()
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

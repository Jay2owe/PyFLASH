"""Main FLASH analysis chooser. Reuse the workspace settings and pipeline."""
from qtpy import QtWidgets as W, QtCore as Q, QtGui as G
from .editor import button, heading, note, row
from .recipe_controls import Recipes


class Toggle(W.QCheckBox):
    """Keep native keyboard and accessibility behaviour for the FLASH switch."""
    def sizeHint(self):
        return Q.QSize(self.fontMetrics().horizontalAdvance(self.text())+54,26)

    def hitButton(self,point):
        return self.rect().contains(point)

    def paintEvent(self,event):
        p=G.QPainter(self)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.setPen(self.palette().windowText().color())
        p.drawText(self.rect().adjusted(2,0,-48,0),Q.Qt.AlignLeft|Q.Qt.AlignVCenter,self.text())
        x,y=self.width()-44,self.height()//2-10
        p.setPen(Q.Qt.NoPen)
        p.setBrush(G.QColor("#4caf50" if self.isChecked() else "#bdbdbd"))
        p.drawRoundedRect(x,y,42,20,10,10)
        p.setBrush(G.QColor("white"))
        p.drawEllipse(x+(24 if self.isChecked() else 2),y+2,16,16)
        if self.hasFocus():
            p.setPen(self.palette().highlight().color())
            p.setBrush(Q.Qt.NoBrush)
            p.drawRect(self.rect().adjusted(0,0,-1,-1))
        p.end()


class Pipeline(Recipes,W.QFrame):
    analyses=("3D Object Analysis","Fluorescence Intensity Analysis","Object Intensity Profiling",
              "Spatial Analysis","Line Distance Analysis")
    keys={2:"profiles",3:"spatial",4:"lines"}

    def __init__(self,workspace):
        super().__init__()
        self.setObjectName("panel")
        self.workspace=workspace
        self.checks=[]
        outer=W.QVBoxLayout(self)
        self.summary=note("")
        outer.addWidget(row(self.summary,button("Edit setup...",self.setup)))
        outer.addWidget(self.build_recipes())
        outer.addWidget(self.recipe_help)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        body=W.QWidget()
        body.setObjectName("section")
        content=W.QVBoxLayout(body)
        content.setSpacing(4)
        scroll.setWidget(body)
        outer.addWidget(scroll,1)
        content.addWidget(heading("Setup"))
        content.addWidget(row(self.stage_button("CreateBin",button("Set Up Configuration",self.setup)),
                              self.stage_button("DrawROIs",button("Draw ROIs",self.regions))))
        content.addWidget(heading("Image Preparation"))
        content.addWidget(row(button("Macro Builder",lambda:workspace.goto(1)),
                              button("Prepare images...",workspace.prepare)))
        content.addWidget(row(
            self.stage_button("Deconvolution",button("Deconvolution",lambda:workspace.prepare_stage("Restore detection channel"))),
            self.stage_button("Spectral",button("Spectral Decontamination",lambda:workspace.prepare_stage("Spectral Decontamination (Experimental)")))))
        content.addWidget(heading("Display"))
        self.display=button("Make Presentation Images",self.presentation)
        content.addWidget(row(self.stage_button("SplitMerge",self.display),
                              self.stage_button("RepresentativeFigure",button("FigurePanelBuilder",workspace.choose_figure))))
        content.addWidget(heading("Image Analysis"))
        for i,name in enumerate(self.analyses):
            toggle=Toggle(name)
            toggle.toggled.connect(lambda checked,index=i:self.toggle(index,checked))
            self.checks.append(toggle)
            detail=button("Settings...",lambda index=i:self.focus(index))
            detail.setAccessibleName(name+" settings")
            detail.setFixedWidth(85)
            content.addWidget(row(toggle,detail))
        content.addWidget(heading("Results and Validation"))
        self.results=button("Combine results per condition / animal",self.combine)
        self.stats=button("Statistical Analysis",workspace.statistics)
        content.addWidget(self.stage_button("Aggregation",self.results))
        content.addWidget(self.stage_button("Statistics",self.stats))
        self.excel=button("Excel Summary Export",self.export_excel)
        content.addWidget(self.stage_button("Excel",self.excel))
        content.addStretch()
        outer.addWidget(row(button("Clear selection",self.clear),button("Check my data",self.check_inputs),button("Run",self.run,True)))

    def presentation(self):
        from .presentation_dialog import Presentation
        self.dialog=Presentation(self.workspace)
        self.dialog.open()

    def combine(self):
        from .aggregation_dialog import AggregationDialog
        self.dialog=AggregationDialog(self.workspace)
        self.dialog.open()

    def export_excel(self):
        from .excel_dialog import ExcelDialog
        self.dialog=ExcelDialog(self.workspace)
        self.dialog.open()

    def regions(self):
        from .region_dialog import Regions
        w=self.workspace
        if not w.fields or w.drawing or any(w.excluded.values()):
            w.fail("Load images, finish drawing and save any reviewed labels before drawing regions.")
            return
        self.dialog=Regions(w)
        self.dialog.open()

    def setup(self):
        from .setup_dialog import Setup
        w=self.workspace
        if not w.fields or w.drawing or any(w.excluded.values()):
            w.fail("Load images, finish drawing and save any reviewed labels before configuration.")
            return
        self.dialog=Setup(w)
        self.dialog.open()

    def update_status(self):
        w=self.workspace
        self.summary.setText(f"{len(w.fields)} images  /  {len({f.subject for f in w.fields})} subjects")
        self.display.setEnabled(bool(w.fields))
        self.results.setEnabled(w.run_result is not None)
        self.stats.setEnabled(w.run_result is not None)
        self.excel.setEnabled(w.run_result is not None)
        self.results.setToolTip("Measure fields to see the subject tables.")

    def selected(self):
        return {i for i,w in enumerate(self.checks) if w.isChecked()}

    def set_selection(self,indices):
        for i,w in enumerate(self.checks):
            with Q.QSignalBlocker(w):
                w.setChecked(i in indices)
        self.update_status()

    def restore(self,kind,opts):
        indices={kind}
        if kind!=1:
            indices.add(0)
            indices.update(i for i,key in self.keys.items() if opts.get(key) is not None)
            if opts.get("planes"):
                indices.add(1)
        self.set_selection(indices)

    def clear(self):
        if any(self.workspace.excluded.values()):
            self.workspace.fail("Save your reviewed labels before changing recipes.")
            return
        for check in self.extra_stages.values():
            check.setChecked(False)
        self.custom_selection()
        self.set_selection(set())
        self.change_focus(0)
        self.workspace.invalidate()
        self.workspace.message("Choose an analysis to run.")

    def toggle(self,index,checked):
        self.custom_selection()
        active=self.selected()
        if checked and index>=2:
            active.add(0)
        if index==0 and not checked:
            active.intersection_update({1})
        self.set_selection(active)
        focus=index if checked and index!=1 else 1 if active=={1} else max(active-{1},default=0)
        self.change_focus(focus)
        self.workspace.invalidate()
        if active=={1}:
            self.workspace.next.setText("Measure intensity")
        else:
            target=self.workspace.next_stage(0,1)
            self.workspace.next.setText("Next - "+self.workspace.stages[target])

    def change_focus(self,index):
        w=self.workspace
        with Q.QSignalBlocker(w.task):
            w.task.setCurrentIndex(index)
        w.details.setVisible(index in (1,2,3,4))
        w.params.setCurrentIndex(index)
        w.params.setFixedHeight(w.params.currentWidget().sizeHint().height()+10)

    def focus(self,index):
        if index==0:
            from .objects_dialog import Objects
            self.dialog=Objects(self.workspace)
            self.dialog.open()
            return
        if index==4:
            from .line_dialog import LineDialog
            self.dialog=LineDialog(self.workspace)
            self.dialog.open()
            return
        if index==1:
            from .intensity_dialog import IntensityDialog
            w=self.workspace
            self.dialog=IntensityDialog(w)
            def apply():
                w.intensity_settings=self.dialog.settings
                self.checks[1].setChecked(True)
                w.invalidate()
                w.message("Intensity settings applied. Run to measure each channel.")
            self.dialog.accepted.connect(apply)
            self.dialog.open()
            return
        if index in (2,3):
            from .measurement_settings import MeasurementSettings
            if not MeasurementSettings(self.workspace,index).exec():
                return
        if not self.checks[index].isChecked():
            self.checks[index].setChecked(True)
        if index in (2,3):
            self.change_focus(index)
        else:
            self.change_focus(index)
            self.workspace.show_pipeline(False)

    def run(self):
        w=self.workspace
        try:
            self.run_stages()
        except (ValueError,TypeError,KeyError,OSError,RuntimeError) as exc:
            w.fail(exc)

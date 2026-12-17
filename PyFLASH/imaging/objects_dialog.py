"""Configure directional object comparisons independently of spatial statistics."""
from qtpy import QtWidgets as W
from .editor import heading, note, row, button, combo
from .setup_dialog import number
from .intensity_spatial_dialog import _Switch

METHODS={"volume":"Volumetric overlap (%)","centroid":"Centroid coincidence (CPC)",
         "intensity":"Intensity Colocalization",
         "box":"Bounding-box overlap (% / BBColoc)","inside":"Bounding-box centroid coincidence (BB-CPC)",
         "fill":"Bounding-box volume fill (BBVolColoc)"}


class Process(W.QDialog):
    def __init__(self,parent,names,config):
        super().__init__(parent)
        self.setWindowTitle("Process Analysis")
        self.resize(510,300)
        layout=W.QVBoxLayout(self)
        layout.addWidget(heading("Process Analysis"))
        self.nuclear=combo(names)
        self.nuclear.setCurrentText(config.get("nuclear",names[0]))
        layout.addWidget(row(W.QLabel("Nuclear Marker Channel"),self.nuclear))
        layout.addWidget(note("Select process channels. Each plane is thinned and the marker skeleton "
                              "is subtracted. Length uses the geometric mean of the three voxel spacings. "
                              "Without XYZ calibration only the skeleton voxel count is available."))
        self.targets={k:W.QCheckBox(k) for k in names}
        for key,check in self.targets.items():
            check.setChecked(key in config.get("channels",[]))
            layout.addWidget(check)
        self.nuclear.currentTextChanged.connect(self.enable)
        self.enable()
        layout.addStretch()
        self.status=note("")
        layout.addWidget(self.status)
        layout.addWidget(row(button("Back",self.reject),button("Apply",self.save,True)))

    def enable(self):
        for key,c in self.targets.items():
            c.setEnabled(key!=self.nuclear.currentText())
            c.setVisible(c.isEnabled())

    def save(self):
        channels=[k for k,c in self.targets.items() if c.isEnabled() and c.isChecked()]
        if not channels:
            self.status.setText("Select at least one process channel.")
            return
        self.options=dict(nuclear=self.nuclear.currentText(),channels=channels)
        self.accept()


class Objects(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.setWindowTitle("3D Object Analysis")
        self.resize(820,610)
        self.w=w
        self.primary=w.detection.currentText()
        cfg=w.advanced.get("object_comparison") or {}
        layout=W.QVBoxLayout(self)
        layout.addWidget(heading("3D Object Analysis"))
        layout.addWidget(row(note(f"Primary objects   /   {self.primary}   /   {w.method.currentText()}"),
                             button("Detection settings...",self.detection)))
        self.scroll=scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        body=W.QWidget()
        scroll.setWidget(body)
        layout.addWidget(scroll)
        body.setStyleSheet("QDoubleSpinBox:disabled {background:#ebeff1; color:#6b757b; border-color:#d9dfe2;}")
        content=W.QVBoxLayout(body)
        content.addWidget(heading("Input"))
        self.inputs=w.object_input()
        self.deconvolved=_Switch("Use deconvolved stacks if available")
        self.deconvolved.setChecked(self.inputs["deconvolved"])
        content.addWidget(self.deconvolved)
        self.sources=note("")
        content.addWidget(self.sources)
        self.methods={}
        for key,text in METHODS.items():
            if key in ("volume","box"):
                content.addWidget(heading("Colocalization Method" if key=="volume" else "Bounding-box Colocalization"))
            toggle=_Switch(text)
            toggle.setChecked(key in cfg.get("methods",["volume","centroid"]))
            toggle.toggled.connect(self.enable)
            self.methods[key]=toggle
            content.addWidget(toggle)
            if key=="intensity":
                self.intensity_help=note("Pearson and Manders use unfiltered intensities inside each source object. "
                                         "Costes thresholds and p-values are reported per object and per region.")
                content.addWidget(self.intensity_help)
        content.addWidget(heading("Colocalisation Thresholds (%)"))
        content.addWidget(note("Select partner channels to compare in both directions. Partner objects use "
                               "3D Objects Counter+. The primary channel uses your detection settings."))
        self.strictness=combo(["Custom","Loose (10%)","Standard (30%)","Strict (60%)"])
        content.addWidget(row(W.QLabel("Volumetric overlap strictness"),self.strictness))
        grid=W.QGridLayout()
        content.addLayout(grid)
        for j,title in enumerate(("Channel","Detection threshold","Coloc %","BB Coloc %")):
            grid.addWidget(W.QLabel(title),0,j)
        self.rows={}
        for i,name in enumerate(w.fields[0].channels,1):
            selected=W.QCheckBox(name)
            selected.setChecked(name==self.primary or name in cfg.get("partners",{}))
            selected.setEnabled(name!=self.primary)
            selected.toggled.connect(self.enable)
            threshold=number(cfg.get("partners",{}).get(name,w.partner_cut.value()))
            if name==self.primary:
                threshold.setValue(w.threshold.value())
                if not w.threshold.isEnabled():
                    threshold.setSpecialValueText(w.method.currentText())
                    threshold.setValue(threshold.minimum())
            limits=cfg.get("thresholds",{}).get(name,[30,30])
            self.rows[name]=(selected,threshold,*[number(v,0,100) for v in limits])
            for j,control in enumerate(self.rows[name]):
                grid.addWidget(control,i,j)
        for controls in self.rows.values():
            controls[2].valueChanged.connect(self.show_strictness)
        self.show_strictness()
        self.strictness.activated.connect(self.set_strictness)
        content.addWidget(heading("Resolve Fused Objects"))
        self.marker=combo(["None",*self.rows])
        self.marker.setCurrentText(cfg.get("marker") or "None")
        self.marker.currentIndexChanged.connect(self.enable)
        content.addWidget(row(W.QLabel("Marker channel"),self.marker))
        self.targets={key:W.QCheckBox(key) for key in self.rows}
        for key,target in self.targets.items():
            target.setChecked(key in cfg.get("targets",self.rows))
            content.addWidget(target)
        self.regions={}
        if w.region_sets:
            content.addWidget(heading("Regions"))
            content.addWidget(note("Count objects separately for each checked region. Images without a drawing are skipped."))
            included=w.advanced.get("object_regions",list(w.region_sets))
            for key in w.region_sets:
                toggle=_Switch(key)
                toggle.setChecked(key in included)
                toggle.toggled.connect(self.enable)
                self.regions[key]=toggle
                content.addWidget(toggle)
            content.addWidget(row(button("Select all",lambda:self.select_regions(True)),
                                  button("Clear",lambda:self.select_regions(False))))
        self.process=W.QCheckBox("Extract Process Length")
        self.process.setChecked(bool(cfg.get("process")))
        content.addWidget(self.process)
        self.centroid=W.QCheckBox("Use Centroid ROI Filtering (Classical)")
        self.centroid.setChecked(w.centroid_roi)
        content.addWidget(self.centroid)
        content.addWidget(note("Keep whole objects whose rounded centre lies in the region. "
                               "Turn off to crop to the region before counting."))
        content.addWidget(heading("Additional analyses"))
        self.profiles=W.QCheckBox("Object Intensity Profiling")
        self.spatial=W.QCheckBox("Run Spatial Analysis")
        self.profiles.setChecked(2 in w.pipeline.selected())
        self.spatial.setChecked(3 in w.pipeline.selected())
        content.addWidget(row(self.profiles,self.spatial))
        content.addStretch()
        self.status=note("")
        layout.addWidget(self.status)
        layout.addWidget(row(button("Cancel",self.reject),button("Apply",self.apply,True)))
        self.deconvolved.toggled.connect(self.enable)
        self.enable()

    def show_strictness(self,*_):
        current={controls[2].value() for controls in self.rows.values()}
        self.strictness.setCurrentIndex({10:1,30:2,60:3}.get(next(iter(current)),0) if len(current)==1 else 0)

    def set_strictness(self,index):
        if index:
            for controls in self.rows.values():
                controls[2].setValue((10,30,60)[index-1])
        self.show_strictness()

    def enable(self):
        self.strictness.setEnabled(self.methods["volume"].isChecked())
        restored=self.inputs["restored"]
        if self.deconvolved.isChecked() and restored:
            self.sources.setText("Restored inputs: " + ", ".join(restored) + ". Other channels use their original stacks.")
        elif restored:
            self.sources.setText("Original stacks selected. Restored inputs available for " + ", ".join(restored) + ".")
        else:
            self.sources.setText("No restored stacks prepared. Original stacks will be used.")
        intensity=self.methods["intensity"].isChecked()
        self.intensity_help.setVisible(intensity)
        count=sum(controls[0].isChecked() for controls in self.rows.values())
        if count>1:
            self.status.setText(f"{count} channels selected. Each pair is measured in both directions.")
        elif intensity:
            self.status.setText("Select at least one partner channel for intensity colocalization.")
        else:
            self.status.setText("Select a partner to compare channels. Leave only the primary selected for counts alone.")
        for key,(selected,threshold,volume,box) in self.rows.items():
            self.targets[key].setVisible(self.marker.currentIndex()>0 and key!=self.marker.currentText())
            self.targets[key].setEnabled(selected.isChecked() and key!=self.marker.currentText())
            threshold.setEnabled(selected.isChecked() and key!=self.primary)
            volume.setEnabled(selected.isChecked() and self.methods["volume"].isChecked())
            box.setEnabled(selected.isChecked() and (self.methods["box"].isChecked() or self.methods["fill"].isChecked()))

    def detection(self):
        self.reject()
        self.w.goto(2)

    def select_regions(self,state):
        for toggle in self.regions.values():
            toggle.setChecked(state)

    def apply(self):
        if self.regions and not any(t.isChecked() for t in self.regions.values()):
            self.status.setText("Select at least one region for object analysis.")
            return
        partners={k:r[1].value() for k,r in self.rows.items() if k!=self.primary and r[0].isChecked()}
        methods=[k for k,t in self.methods.items() if t.isChecked()]
        if "intensity" in methods and not partners:
            self.status.setText("Select at least one partner channel for intensity colocalization.")
            return
        if self.deconvolved.isChecked():
            sources=[self.inputs["restored"].get(k,k) for k in (self.primary,*partners)]
            if len(set(sources))!=len(sources):
                self.status.setText("Both channels use the same restored stack. Select another partner or use original stacks.")
                return
        if partners and not methods:
            self.status.setText("Select a comparison method or clear the partner channels.")
            return
        marker=self.marker.currentText() if self.marker.currentIndex()>0 else None
        targets=[k for k,c in self.targets.items() if c.isChecked() and c.isEnabled()] if marker else []
        if marker and (not targets or not self.rows[marker][0].isChecked()):
            self.status.setText("Select the marker and at least one different target in the channel table.")
            return
        if self.process.isChecked():
            if not partners:
                self.status.setText("Select at least two channels in the channel table.")
                return
            old=self.w.advanced.get("object_comparison") or {}
            self.child=Process(self,[self.primary,*partners],old.get("process") or {})
            self.child.accepted.connect(lambda:self.commit(partners,methods,marker,targets,self.child.options))
            self.child.open()
        else:
            self.commit(partners,methods,marker,targets,None)

    def commit(self,partners,methods,marker,targets,process):
        w=self.w
        if self.regions:
            w.advanced["object_regions"]=[k for k,t in self.regions.items() if t.isChecked()]
        w.centroid_roi=self.centroid.isChecked()
        w.advanced["object_input"]=dict(self.inputs,deconvolved=self.deconvolved.isChecked())
        if partners:
            thresholds={k:[v.value(),b.value()] for k,(_,_,v,b) in self.rows.items()}
            w.advanced["object_comparison"]=dict(primary=self.primary,partners=partners,
                                                 thresholds=thresholds,methods=methods,marker=marker,
                                                 targets=targets,process=process)
        else:
            w.advanced.pop("object_comparison",None)
        active=w.pipeline.selected()|{0}
        for index,c in [(2,self.profiles),(3,self.spatial)]:
            if c.isChecked():
                active.add(index)
            else:
                active.discard(index)
        w.pipeline.set_selection(active)
        w.pipeline.change_focus(0)
        w.invalidate()
        w.message("3D Object settings applied. Choose Run to measure.")
        self.accept()

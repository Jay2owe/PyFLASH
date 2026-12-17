"""Configure directional object comparisons independently of spatial statistics."""
from qtpy import QtWidgets as W
from .editor import heading, note, row, button
from .setup_dialog import number

METHODS={"volume":"Volumetric overlap (%)","centroid":"Centroid coincidence (CPC)",
         "box":"Bounding-box overlap (% / BBColoc)","inside":"Bounding-box centroid coincidence (BB-CPC)",
         "fill":"Bounding-box volume fill (BBVolColoc)"}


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
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        body=W.QWidget()
        scroll.setWidget(body)
        layout.addWidget(scroll)
        content=W.QVBoxLayout(body)
        self.methods={}
        for key,text in METHODS.items():
            if key in ("volume","box"):
                content.addWidget(heading("Colocalization Method" if key=="volume" else "Bounding-box Colocalization"))
            toggle=W.QCheckBox(text)
            toggle.setChecked(key in cfg.get("methods",["volume","centroid"]))
            toggle.toggled.connect(self.enable)
            self.methods[key]=toggle
            content.addWidget(toggle)
        content.addWidget(heading("Colocalisation Thresholds (%)"))
        content.addWidget(note("Select partner channels to compare in both directions. Partner objects use "
                               "3D Objects Counter+. The primary channel uses your detection settings."))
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
        content.addWidget(heading("Additional analyses"))
        self.profiles=W.QCheckBox("Object Intensity Profiling")
        self.spatial=W.QCheckBox("Run Spatial Analysis")
        self.profiles.setChecked(2 in w.pipeline.selected())
        self.spatial.setChecked(3 in w.pipeline.selected())
        content.addWidget(row(self.profiles,self.spatial))
        content.addStretch()
        self.status=note("Select a partner to calculate overlap. Leave only the primary selected for counts alone.")
        layout.addWidget(self.status)
        layout.addWidget(row(button("Cancel",self.reject),button("Apply",self.apply,True)))
        self.enable()

    def enable(self):
        for key,(selected,threshold,volume,box) in self.rows.items():
            threshold.setEnabled(selected.isChecked() and key!=self.primary)
            volume.setEnabled(selected.isChecked() and self.methods["volume"].isChecked())
            box.setEnabled(selected.isChecked() and (self.methods["box"].isChecked() or self.methods["fill"].isChecked()))

    def detection(self):
        self.reject()
        self.w.goto(2)

    def apply(self):
        partners={k:r[1].value() for k,r in self.rows.items() if k!=self.primary and r[0].isChecked()}
        methods=[k for k,t in self.methods.items() if t.isChecked()]
        if partners and not methods:
            self.status.setText("Select a comparison method or clear the partner channels.")
            return
        w=self.w
        if partners:
            thresholds={k:[v.value(),b.value()] for k,(_,_,v,b) in self.rows.items()}
            w.advanced["object_comparison"]=dict(primary=self.primary,partners=partners,
                                                 thresholds=thresholds,methods=methods)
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

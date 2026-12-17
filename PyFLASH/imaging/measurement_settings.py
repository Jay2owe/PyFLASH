"""Transactional settings dialogs for profile and spatial measurements."""
from qtpy import QtCore as Q, QtWidgets as W

from .editor import button, combo, note, row


class MeasurementSettings(W.QDialog):
    def __init__(self,workspace,index):
        super().__init__(workspace)
        self.source=workspace
        self.index=index
        self.pairs=[]
        self.setWindowTitle("Object Intensity Profiling" if index==2 else "Object Colocalization Suite")
        root=W.QVBoxLayout(self)
        self.message=note("")
        root.addWidget(self.message)
        grid=W.QGridLayout()
        root.addLayout(grid)
        def section(name,r,c):
            group=W.QGroupBox(name)
            form=W.QFormLayout(group)
            grid.addWidget(group,r,c)
            return form

        inputs=section("Input",0,0)
        self.detection=self.copy(workspace.detection)
        self.detection.setEnabled(index==3 or workspace.method.currentIndex()!=6)
        self.signal=self.copy(workspace.signal)
        inputs.addRow("Objects from",self.detection)
        inputs.addRow("Raw 1" if index==2 else "Second channel",self.signal)
        if index==2:
            self.raw=[]
            for i,box in enumerate(workspace.raw_channels,2):
                widget=self.copy(box)
                inputs.addRow(f"Raw {i}",widget)
                self.raw.append(widget)
            previous=workspace.advanced.get("profiles") or {}
            self.reference=combo([f"Raw {i}" for i in range(1,5)])
            for i,widget in enumerate([self.signal,*self.raw]):
                if previous.get("reference")==widget.currentText():
                    self.reference.setCurrentIndex(i)
            inputs.addRow("Correlation reference",self.reference)
            profiles=section("Sampling",0,1)
            region=self.copy(workspace.region_mode)
            profiles.addRow("Sampling area",region)
            self.region=region
            self.norm=combo(["Per-object min/max","Divide by mean","Z-score"])
            self.norm_modes=("minmax","mean","zscore")
            self.norm.setCurrentIndex(self.norm_modes.index(previous.get("normalization","minmax")))
            profiles.addRow("Profile normalisation",self.norm)
            margin=self.copy(workspace.extra["margin"])
            self.padding=W.QDoubleSpinBox()
            self.padding.setRange(0,1e6)
            self.padding.setDecimals(3)
            self.padding.setValue(previous.get("padding_percent",0))
            profiles.addRow("Box padding (%)",self.padding)
            profiles.addRow("Box margin (px)",margin)
            self.padding.setEnabled(bool(region.currentIndex()))
            region.currentIndexChanged.connect(lambda i:self.padding.setEnabled(bool(i)))
            self.padding.valueChanged.connect(lambda v:margin.setValue(0) if v else None)
            margin.valueChanged.connect(lambda v:self.padding.setValue(0) if v else None)
            margin.setEnabled(bool(region.currentIndex()))
            region.currentIndexChanged.connect(lambda i:margin.setEnabled(bool(i)))
            profiles.addRow("Radial bins",self.copy(workspace.bins))
            for key,title in (("angular_bins","Angular bins"),("shells","Shells"),("ring_percent","Ring threshold (%)")):
                profiles.addRow(title,self.copy(workspace.extra[key]))
            self.curves=W.QSpinBox()
            self.curves.setRange(1,512)
            self.curves.setValue(previous.get("curve_bins") or (workspace.bins.value() if previous else 50))
            profiles.addRow("Curve bins",self.curves)
            outputs=section("Profiles",1,0)
            self.outputs={}
            for key,title in (("radial_profile","Radial"),("marginal","Marginal X/Y/Z"),
                              ("principal","Principal axis"),("angular","Angular / ring completeness"),
                              ("concentric","Concentric shells"),("correlation","Pearson, overlap and Manders")):
                box=W.QCheckBox(title)
                box.setChecked(previous.get(key,True))
                outputs.addRow(box)
                self.outputs[key]=box
            texture=section("Thresholds and texture",1,1)
            self.cuts={}
            for key,title in (("reference_threshold","Reference threshold"),("partner_threshold","Partner threshold")):
                cut=W.QDoubleSpinBox()
                cut.setDecimals(5)
                cut.setRange(-1e12,1e12)
                cut.setValue(previous.get(key,0))
                texture.addRow(title,cut)
                self.cuts[key]=cut
            for widget in [self.reference,*self.cuts.values()]:
                widget.setEnabled(self.outputs["correlation"].isChecked())
                self.outputs["correlation"].toggled.connect(widget.setEnabled)
            texture.addRow("Grey levels",self.copy(workspace.extra["texture_levels"]))
            self.message.setText("The object labels define the sampling area. Select up to four raw images.")
        else:
            from .method_catalog import choose_methods
            inputs.addRow("Second threshold",self.copy(workspace.partner_cut))
            self.methods=workspace.spatial_methods
            self.checks=workspace.spatial_checks
            title=f"Methods... ({len(self.methods)})" if self.methods else "Methods..."
            self.method_button=button(title,lambda:choose_methods(self))
            inputs.addRow(self.method_button)
            overlap=section("Object overlap",0,1)
            for key,title in (("overlap","Volume overlap (%)"),("jaccard","Jaccard index"),("containment","Containment (%)")):
                overlap.addRow(title,self.copy(workspace.extra[key]))
            proximity=section("Object proximity and territories",1,0)
            proximity.addRow("Distance tolerance",self.copy(workspace.extra["tolerance"]))
            self.territory=self.copy(workspace.territory)
            self.radii=self.copy(workspace.radii)
            proximity.addRow(self.territory)
            proximity.addRow("XY radii",self.radii)
            proximity.addRow("Edge correction",self.copy(workspace.edge_mode))
            intensity=section("Volumetric colocalization",1,1)
            method=self.copy(workspace.intensity_mode)
            intensity.addRow("Thresholds",method)
            for name,box in zip(("Reference","Partner"),workspace.intensity_cuts):
                value=self.copy(box)
                intensity.addRow(name,value)
                value.setEnabled(bool(method.currentIndex()))
                method.currentIndexChanged.connect(lambda i,w=value:w.setEnabled(bool(i)))
            for key,title in (("permutations","Permutations"),("block","Block size"),("seed","Seed")):
                intensity.addRow(title,self.copy(workspace.extra[key]))
            self.message.setText("Compare both directions. The second detector uses the raw partner image.")
        root.addStretch()
        buttons=W.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button("Cancel",self.reject))
        buttons.addWidget(button("OK",self.apply,True))
        root.addLayout(buttons)
        self.resize(730,460 if index==3 else 370)

    def copy(self,source):
        if isinstance(source,W.QComboBox):
            target=combo([source.itemText(i) for i in range(source.count())])
            target.setCurrentIndex(source.currentIndex())
            read,write=target.currentIndex,source.setCurrentIndex
        elif isinstance(source,W.QCheckBox):
            target=W.QCheckBox(source.text())
            target.setChecked(source.isChecked())
            read,write=target.isChecked,source.setChecked
        elif isinstance(source,W.QLineEdit):
            target=W.QLineEdit(source.text())
            target.setPlaceholderText(source.placeholderText())
            read,write=target.text,source.setText
        else:
            target=type(source)()
            if isinstance(source,W.QDoubleSpinBox):
                target.setDecimals(source.decimals())
            target.setRange(source.minimum(),source.maximum())
            target.setValue(source.value())
            read,write=target.value,source.setValue
        target.setEnabled(source.isEnabled())
        self.pairs.append((source,read,write))
        return target

    def apply(self):
        if self.index==2:
            channels=[self.signal.currentText()]+[w.currentText() for w in self.raw if w.currentIndex()>0]
            if len(channels)!=len(set(channels)):
                self.message.setText("Choose distinct raw images.")
                return
            selected=[self.signal,*self.raw][self.reference.currentIndex()]
            settings=dict(self.source.advanced.get("profiles") or {})
            settings.update({key:box.isChecked() for key,box in self.outputs.items()})
            if not any(box.isChecked() for box in self.outputs.values()):
                self.message.setText("Choose at least one profile.")
                return
            if settings["correlation"] and selected.currentText() not in channels:
                self.message.setText("Select a raw image for the correlation reference.")
                return
            settings["reference"]=selected.currentText() if settings["correlation"] else None
            settings.update({key:cut.value() for key,cut in self.cuts.items()})
            settings["curve_bins"]=self.curves.value()
            settings["padding_percent"]=self.padding.value() if self.region.currentIndex() else 0.
            settings["normalization"]=self.norm_modes[self.norm.currentIndex()]
            self.source.advanced["profiles"]=settings
        elif self.detection.currentText()==self.signal.currentText():
            self.message.setText("Choose two different object channels.")
            return
        if self.index==3 and self.methods is not None:
            from .method_catalog import CURVES
            if set(self.methods)&CURVES.keys() and not self.radii.text().strip():
                self.message.setText("Enter XY radii for the selected spatial curves.")
                return
            if self.methods==["territory-occupancy"] and not self.territory.isChecked():
                self.message.setText("Choose at least one method.")
                return
            self.source.spatial_methods=self.methods
            self.source.spatial_checks=self.checks
        for source,read,write in self.pairs:
            with Q.QSignalBlocker(source):
                write(read())
        self.source.extra["margin"].setEnabled(bool(self.source.region_mode.currentIndex()))
        self.source.invalidate()
        self.accept()

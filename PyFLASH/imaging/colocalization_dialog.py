"""Compare existing object maps directly from FLASH Home."""
from pathlib import Path
from qtpy import QtCore as Q, QtWidgets as W

from .colocalization import read_channels,native_tables,save_tables
from .editor import button,combo,note,row,heading
from .method_catalog import choose_methods,PRESETS,CURVES,METHODS


def calibration_text(pitch):
    if pitch is None:
        return "Channel 1 · No calibration · Distances in pixels"
    return "Channel 1 · " + "  ".join(f"{axis} {value:g}" for axis,value in zip("XYZ",reversed(pitch))) + " µm"


def preferences():
    return Q.QSettings('PyFLASH','Object Colocalization Suite')


class Colocalization(W.QDialog):
    def __init__(self,home):
        super().__init__(home)
        self.setWindowTitle("Object Colocalization Suite")
        self.resize(900,650)
        layout=W.QVBoxLayout(self)
        self.pages=W.QStackedWidget()
        layout.addWidget(self.pages,1)
        panel=W.QWidget()
        body=W.QVBoxLayout(panel)
        body.setContentsMargins(6,4,6,4)
        body.setSpacing(4)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        self.pages.addWidget(scroll)
        from .fiji_inputs import connect_button
        def fields():
            return [(f"{label} {i+1}",field,"image") for i in range(5)
                    for label,field in (("Labels",self.labels[i]),("Intensity",self.signals[i]))]+[
                    ("Region",self.region,"region")]
        body.addWidget(row(heading("Label images"),connect_button(self,fields)))
        body.addWidget(note("Choose two to five aligned object maps. Each positive number identifies one object. "
                            "For intensity measurements supply a raw image for every channel."))
        grid=W.QGridLayout()
        grid.setVerticalSpacing(4)
        body.addLayout(grid)
        grid.addWidget(W.QLabel("Labels"),0,1)
        grid.addWidget(W.QLabel("Intensity (optional)"),0,3)
        grid.setColumnStretch(1,1)
        grid.setColumnStretch(3,1)
        self.labels=[]
        self.signals=[]
        for i in range(5):
            grid.addWidget(W.QLabel(f"Channel {i+1}"),i+1,0)
            for column,items in ((1,self.labels),(3,self.signals)):
                path=W.QLineEdit()
                items.append(path)
                path.setPlaceholderText("Required" if i<2 and column==1 else "Optional")
                grid.addWidget(path,i+1,column)
                grid.addWidget(button("Browse...",lambda checked=False,p=path:self.pick(p)),i+1,column+1)
        self.region=W.QLineEdit()
        self.region.setPlaceholderText("Optional ImageJ region (.roi or .zip)")
        grid.addWidget(W.QLabel("Region"),6,0)
        grid.addWidget(self.region,6,1,1,3)
        grid.addWidget(button("Browse...",lambda:self.pick(self.region)),6,4)
        self.region_info=note("Whole-image intensity uses selected pixels. Territories use the XY region across depth. "
                              "Spatial curves use its bounding rectangle. Object measurements keep full labels.")
        self.region_info.hide()
        self.region.textChanged.connect(lambda text:self.region_info.setVisible(bool(text.strip())))
        grid.addWidget(self.region_info,8,0,1,5)
        self.output=W.QLineEdit()
        self.output.setPlaceholderText("Optional new results folder")
        grid.addWidget(W.QLabel("Output"),7,0)
        grid.addWidget(self.output,7,1,1,3)
        grid.addWidget(button("Parent...",self.folder),7,4)
        self.show_tables=W.QCheckBox("Show result tables")
        self.show_tables.setChecked(True)
        self.engine=combo(["Python","Fiji plugin"])
        self.calibration=note("")
        self.calibration.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Preferred)
        body.addWidget(row(W.QLabel("Engine"),self.engine,self.show_tables,self.calibration))
        body.addWidget(heading("Methods and thresholds"))
        self.methods=list(PRESETS["Quick look"])
        self.checks=None
        self.method_button=button("Methods... (2)",self.choose)
        self.summary=note("")
        body.addWidget(row(self.method_button,self.summary))
        limits=W.QGridLayout()
        body.addLayout(limits)
        self.limits={}
        for i,(key,title,value,maximum) in enumerate((
                ("volume-overlap","Volume overlap (%)",30,100),("jaccard-dice","Jaccard index",.5,1),
                ("distance-tolerance","Distance tolerance",5,1e8),("containment","Containment (%)",98,100),
                ("bounding-box","Bounding box (%)",30,100))):
            spin=W.QDoubleSpinBox()
            spin.setRange(0,maximum)
            spin.setDecimals(4)
            spin.setValue(value)
            self.limits[key]=spin
            limits.addWidget(W.QLabel(title),i//2,(i%2)*2)
            limits.addWidget(spin,i//2,(i%2)*2+1)
        self.radii=W.QLineEdit("1, 2, 4")
        self.radii.setToolTip("Use channel 1 calibration in micrometres, or pixels for uncalibrated images.")
        self.radii_label=W.QLabel()
        body.addWidget(row(self.radii_label,self.radii))
        self.engine.currentIndexChanged.connect(self.refresh)
        self.refresh()
        body.addStretch()
        results=W.QWidget()
        self.pages.addWidget(results)
        result_layout=W.QVBoxLayout(results)
        self.selection=combo([])
        self.selection.currentIndexChanged.connect(self.display)
        self.inspect_button=button("Inspect objects",self.inspect_objects)
        result_layout.addWidget(row(self.selection,self.inspect_button))
        from .result_table import ResultTable
        self.table=ResultTable()
        result_layout.addWidget(self.table,1)
        self.status=note("")
        layout.addWidget(self.status)
        self.back=button("Back",self.previous)
        self.back.hide()
        self.run_button=button("Run",self.run,True)
        self.export_button=button("Save tables...",self.save,True)
        self.export_button.hide()
        layout.addWidget(row(button("Close",self.reject),self.back,self.run_button,self.export_button))
        for path in [*self.labels,*self.signals,self.region,self.output]:
            path.textChanged.connect(self.status.clear)

        self.labels[0].textChanged.connect(self.show_calibration)
        self.show_calibration()
        self.restore()

    def show_calibration(self):
        from .fields import map_spacing
        path=self.labels[0].text().strip()
        self.preview_pitch=()
        unit=""
        message="Choose channel 1 to check distance units."
        if path.startswith("From Fiji: "):
            message="Reconnect to Fiji to check distance units."
        elif path.lower().endswith((".tif",".tiff")):
            try:
                pitch=map_spacing(path)
            except Exception:
                message="Check the channel 1 file and calibration."
            else:
                self.preview_pitch=pitch
                message=calibration_text(pitch)
                unit=" µm" if pitch else " px"
        self.calibration.setText(message)
        self.limits["distance-tolerance"].setSuffix(unit)
        self.radii_label.setText(f"XY radii (Python{','+unit if unit else ''})")

    def remember(self):
        store=preferences()
        store.remove("fiji")
        for i,field in enumerate([*self.labels,*self.signals,self.region,self.output]):
            path=field.text().strip()
            if path in self.fiji_titles:
                label,title=self.fiji_titles[path]
                store.setValue("fiji/"+label,title)
                path=""
            store.setValue(f"path{i}",str(Path(path).absolute()) if path else "")
        store.setValue("methods",",".join(self.methods))
        store.setValue("engine",self.engine.currentText())
        store.setValue("tables",self.show_tables.isChecked())
        store.setValue("radii",self.radii.text())
        for key,spin in self.limits.items():
            store.setValue(key,spin.value())
        for key,value in self.settings["checks"].items():
            store.setValue("checks/"+key,str(value))

    def restore(self):
        store=preferences()
        if not store.contains("methods"):
            return
        methods=store.value("methods","",type=str).split(",")
        if all(key in METHODS for key in methods):
            self.methods=methods
        self.engine.setCurrentText(store.value("engine","Python",type=str))
        self.radii.setText(store.value("radii","1, 2, 4",type=str))
        for key,spin in self.limits.items():
            value=store.value(key,spin.value(),type=float)
            if spin.minimum()<=value<=spin.maximum():
                spin.setValue(value)
        if self.engine.currentIndex():
            self.checks={key:store.value("checks/"+key,"False",type=str)=="True"
                         for key in ("chance","agreement","sweep","discovery")}
            for key,default in (("shuffles",1000),("seed",20260812)):
                try:
                    self.checks[key]=int(store.value("checks/"+key,str(default),type=str))
                except ValueError:
                    self.checks[key]=default
        missing=[]
        for i,field in enumerate([*self.labels,*self.signals,self.region]):
            path=store.value(f"path{i}","",type=str)
            if i<5:
                name=f"Labels {i+1}"
            elif i<10:
                name=f"Intensity {i-4}"
            else:
                name="Region"
            title=store.value("fiji/"+name,"",type=str)
            if title:
                field.setText("From Fiji: "+title)
            elif path:
                field.setText(path)
                if not Path(path).is_file():
                    missing.append(Path(path).name)
        output=store.value("path11","",type=str)
        if output:
            self.output.setPlaceholderText(f"Choose a new folder. Last output was {output}")
        self.show_tables.setChecked(store.value("tables",True,type=bool))
        self.refresh()
        if missing:
            self.status.setText("Replace or clear missing inputs before running: "+", ".join(missing))
        elif "fiji" in store.childGroups():
            self.status.setText("Choose From Fiji... to reconnect the images from your last run.")
        elif not self.show_tables.isChecked():
            self.status.setText("Choose a new output folder or turn on Show result tables.")

    def pick(self,path):
        filters="ImageJ regions (*.roi *.zip)" if path is self.region else "TIFF images (*.tif *.tiff)"
        name,_=W.QFileDialog.getOpenFileName(self,"Choose image or region",path.text(),filters)
        if name:
            path.setText(name)

    def folder(self):
        name=W.QFileDialog.getExistingDirectory(self,"Choose output parent")
        if name:
            self.output.setText(str(Path(name)/"Colocalization results"))

    def refresh(self):
        self.method_button.setText(f"Methods... ({len(self.methods)})")
        self.summary.setText(", ".join("Centroid coincidence" if m=="cpc" else m.replace("-"," ").capitalize()
                                      for m in self.methods))
        if self.engine.currentIndex() and self.checks:
            enabled=[name for name in ("chance","agreement","sweep") if self.checks.get(name)]
            if enabled:
                self.summary.setText(self.summary.text()+". Checks: "+", ".join(enabled))
        if not self.engine.currentIndex():
            self.checks=None
        for key,spin in self.limits.items():
            spin.setEnabled(key in self.methods)
        self.radii.setEnabled(not self.engine.currentIndex() and bool(set(self.methods)&CURVES.keys()))

    def choose(self):
        choose_methods(self,standalone=True)
        self.refresh()

    def previous(self):
        self.show_calibration()
        self.pages.setCurrentIndex(0)
        self.back.hide()
        self.export_button.hide()
        self.run_button.show()
        self.status.clear()

    def values(self):
        labels=[p.text().strip() for p in self.labels]
        signals=[p.text().strip() for p in self.signals]
        count=sum(bool(p) for p in labels)
        if count<2 or not all(labels[:count]):
            raise ValueError("Fill the label rows in order, starting with channels 1 and 2.")
        if any(signals) and list(map(bool,signals))!=list(map(bool,labels)):
            raise ValueError("Choose an intensity image for every labelled channel or none.")
        if not any(signals) and any(k.endswith("-intensity") for k in self.methods):
            raise ValueError("Add the intensity images or clear the intensity methods.")
        return list(filter(bool,labels)),list(filter(bool,signals))

    def run(self):
        try:
            if any(field.text().startswith("From Fiji: ") for field in [*self.labels,*self.signals,self.region]):
                raise ValueError("Reconnect with From Fiji... or clear the previous Fiji inputs.")
            labels,signals=self.values()
            destination=self.output.text().strip()
            if not destination and not self.show_tables.isChecked():
                raise ValueError("Show result tables or choose an output folder.")
            if destination and Path(destination).exists():
                raise ValueError("Choose a new output folder. Existing files are protected.")
            names,maps,raw,spacing=read_channels(labels,signals)
            if self.preview_pitch!=spacing:
                self.show_calibration()
                if self.preview_pitch!=spacing:
                    raise ValueError("Cannot confirm channel 1 calibration. Check the label image.")
                raise ValueError("Channel 1 calibration changed. Check the distance settings and run again.")
            region=self.region.text().strip()
            thresholds={k:v.value() for k,v in self.limits.items() if v.isEnabled()}
            checks=self.checks or dict(chance=False,agreement=False,sweep=False,discovery=False,
                                       seed=20260812,shuffles=1000)
            if checks["chance"] and not region:
                raise ValueError("Choose a region for the chance test.")
            settings=dict(engine=self.engine.currentText(),labels=labels,intensities=signals,
                          spacing_um=spacing,region=region,methods=self.methods,thresholds=thresholds,checks=checks)
            if self.engine.currentIndex():
                from .ocs_bridge import suite_tables
                data=suite_tables(names,maps,raw,spacing,self.methods,checks,thresholds,region)
            else:
                if any(checks[k] for k in ("chance","agreement","sweep","discovery")):
                    raise ValueError("Choose Fiji plugin for diagnostic checks.")
                options={key:thresholds[method] for key,method in (
                    ("overlap","volume-overlap"),("jaccard","jaccard-dice"),
                    ("containment","containment"),("box_overlap","bounding-box"),("tolerance","distance-tolerance")) if method in thresholds}
                if region:
                    options["region"]=region
                if set(self.methods)&CURVES.keys():
                    options["radii"]=[float(v) for v in self.radii.text().replace(","," ").split()]
                    if not options["radii"]:
                        raise ValueError("Enter XY radii for spatial curves.")
                    settings["radii"]=options["radii"]
                data=native_tables(names,maps,raw,spacing,self.methods,options)
            if not data:
                raise ValueError("No measurements returned. Check the labels and selected methods.")
            if destination:
                save_tables(data,settings,destination)
            self.data,self.settings=data,settings
            self.maps=dict(zip(names,maps))
            self.remember()
            if not self.show_tables.isChecked():
                self.status.setText(f"Saved results to {destination}")
                return
            self.pages.setCurrentIndex(1)
            self.run_button.hide()
            self.back.show()
            self.export_button.show()
            with Q.QSignalBlocker(self.selection):
                self.selection.clear()
                self.selection.addItems(list(data))
            self.display()
        except Exception as exc:
            self.status.setText(str(exc))

    def inspect_objects(self):
        from .linked_objects import ObjectView
        frame=self.data[self.selection.currentText()]
        self.linked=ObjectView(self,frame,maps=self.maps,start=max(0,self.table.currentIndex().row()))
        self.linked.show()

    def display(self):
        data=self.data[self.selection.currentText()]
        self.inspect_button.setVisible(not data.empty and {"Source Channel","Target Channel","Label"}<=set(data))
        self.table.show_frame(data)
        pitch=self.settings["spacing_um"]
        self.status.setText(f"{len(data)} rows. Select cells and press Ctrl+C to copy. {calibration_text(pitch)}")

    def save(self):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose parent for new result tables")
        if folder:
            name,ok=W.QInputDialog.getText(self,"Save results","New folder name",text="Colocalization results")
            if ok:
                try:
                    if not name.strip() or Path(name).name!=name or name in (".",".."):
                        raise ValueError("Choose a new folder name.")
                    save_tables(self.data,self.settings,Path(folder)/name)
                    self.status.setText(f"Saved tables in {name}.")
                except Exception as exc:
                    self.status.setText(str(exc))

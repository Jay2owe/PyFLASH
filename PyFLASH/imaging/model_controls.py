"""Shared settings and foreground progress for model-based instance segmentation."""
from concurrent.futures import ThreadPoolExecutor
from qtpy import QtCore as C, QtWidgets as W
from ObjectSegmentation import MODELS
from .editor import combo, note, button

TITLES=["StarDist · 2D","StarDist · 2D + TrackMate","StarDist · 3D","Cellpose · 2D or 3D"]


class SizeFilters(W.QGroupBox):
    changed=C.Signal()

    def __init__(self):
        super().__init__("Filters")
        form=W.QFormLayout(self)
        self.min_size=W.QSpinBox()
        self.min_size.setRange(1,2147483647)
        self.max_size=W.QSpinBox()
        self.max_size.setRange(0,2147483647)
        self.max_size.setSpecialValueText("Infinity")
        for title,w in (("Min size (voxels)",self.min_size),("Max size (voxels)",self.max_size)):
            form.addRow(title,w)
            w.valueChanged.connect(lambda *_:self.changed.emit())
        self.edges=W.QCheckBox("Exclude objects on XY edges")
        self.edges.toggled.connect(lambda *_:self.changed.emit())
        form.addRow(self.edges)

    def options(self):
        return dict(min_size=self.min_size.value(),max_size=self.max_size.value() or None,
                    exclude_xy_edges=self.edges.isChecked())


class ModelOptions(W.QWidget):
    changed=C.Signal()

    def __init__(self,detection=None):
        super().__init__()
        self.detection=detection
        if detection is not None:
            detection.currentTextChanged.connect(self.refresh_channels)
        self.form=W.QFormLayout(self)
        self.form.setContentsMargins(0,0,0,0)
        self.form.setRowWrapPolicy(W.QFormLayout.WrapLongRows)
        self.method=None
        self.hide()

    def configure(self,method,values=None):
        while self.form.rowCount():
            self.form.removeRow(0)
        self.method=method
        self.setVisible(method in MODELS)
        if method not in MODELS:
            return
        self.selector=combo(MODELS[method])
        self.form.addRow("Model",self.selector)
        self.params={}
        values=dict(values or {})
        name=values.pop("model",MODELS[method][0])
        if name not in MODELS[method]:
            raise ValueError(f"Unsupported model {name}")
        self.selector.setCurrentText(name)
        self.selector.currentTextChanged.connect(lambda *_: self.changed.emit())
        self.gpu=W.QCheckBox("Request GPU")
        self.gpu.setChecked(values.pop("gpu",False))
        self.gpu.toggled.connect(lambda *_:self.changed.emit())

        def add(key,title,start,low=0.,high=1.):
            w=W.QSpinBox() if key in ("gap","min_slices") else W.QDoubleSpinBox()
            if isinstance(w,W.QDoubleSpinBox):
                w.setDecimals(5)
                w.setSingleStep(.05 if high<=1 else 1.)
            w.setRange(low,high)
            value=values.pop(key,start)
            w.setValue(value)
            if w.value()!=value:
                raise ValueError(f"Desktop cannot represent {key}={value}")
            self.params[key]=w
            self.form.addRow(title,w)
            w.valueChanged.connect(lambda *_:self.changed.emit())

        if method=="cellpose":
            from .macro import Macro
            self.companion=W.QComboBox()
            self.companion_filter=combo(["Default","Raw",*[k for k in Macro.presets() if k!="Default"]])
            self.form.addRow("Companion channel",self.companion)
            self.companion_recipe=None
            self.load_filter=W.QPushButton("Load filter...")
            self.load_filter.clicked.connect(self.choose_filter)
            filters=W.QHBoxLayout()
            filters.addWidget(self.companion_filter,1)
            filters.addWidget(self.load_filter)
            self.form.addRow("Companion filter",filters)
            self.refresh_channels()
            channel=values.pop("companion_channel",None)
            if channel is not None:
                index=self.companion.findData(channel)
                if index<1 or name not in ("cyto3","cyto2"):
                    raise ValueError("Choose a different companion channel with cyto2 or cyto3")
                self.companion.setCurrentIndex(index)
                preset=values.pop("companion_filter","Raw")
                if preset=="Custom":
                    self.set_filter_recipe(values.pop("companion_recipe",None))
                if self.companion_filter.findText(preset)<0:
                    raise ValueError("Unknown companion filter")
                self.companion_filter.setCurrentText(preset)
            self.selector.currentTextChanged.connect(self.sync_companion)
            self.companion.currentIndexChanged.connect(self.sync_companion)
            self.companion_filter.currentTextChanged.connect(lambda *_:self.changed.emit())
            self.sync_companion()
            add("diameter","Diameter · pixels",30.,.00001,100000.)
            add("flow_threshold","Flow threshold",.4,0.,100.)
            add("cellprob_threshold","Cell probability score",0.,-100.,100.)
            self.form.addRow(note("A stack uses 3D inference and calibrated Z/XY spacing. Cellpose 3 supports cyto3, cyto2 and nuclei. cpsam requires Cellpose 4."))
        else:
            add("probability","Probability",.5)
            add("nms","Overlap (NMS)",.4)
            add("low","Lower percentile",1.,0.,100.)
            add("high","Upper percentile",99.8,0.,100.)
            if method=="stardist_trackmate":
                self.form.addRow(W.QLabel("<b>Linking through Z</b>"))
                add("distance","Linking max distance",5.,0.,100000.)
                add("gap_distance","Gap closing max distance",5.,0.,100000.)
                add("gap","Max slice gap",1,0,10000)
                add("min_slices","Min. slices per object",1,1,10000)
                self.form.addRow(note("Z acts as time. Distances use µm with calibration, otherwise pixels. Use 2 to bridge one empty slice."))
        model_folder=values.pop("model_folder",None) if method=="stardist_3d" else None
        if values:
            raise ValueError(f"Use Python for these settings: {sorted(values)}")
        if method=="stardist_3d":
            self.folder=W.QLineEdit()
            self.folder.setPlaceholderText("Use pretrained model")
            self.folder.setReadOnly(True)
            self.folder.setText(model_folder or "")
            self.form.addRow("3D model folder",self.folder)
            self.form.addRow(button("StarDist Options...",self.training))
            self.form.addRow(button("Use pretrained model",lambda:self.select_model("",{})))
            self.folder.textChanged.connect(lambda *_:self.changed.emit())
            self.selector.setEnabled(not self.folder.text())
            self.gpu.setEnabled(not self.folder.text())
            for key in ("low","high"):
                self.params[key].setEnabled(not self.folder.text())
        self.form.addRow(self.gpu)
        self.form.addRow(note("First use downloads the selected weights. Review predictions before measuring."))
        self.ensurePolished()
        self.form.invalidate()
        self.form.activate()
        self.sync_height()
        C.QTimer.singleShot(0,self.sync_height)

    def refresh_channels(self,*_):
        if self.method!="cellpose":
            return
        previous=self.companion.currentData()
        self.companion.blockSignals(True)
        self.companion.clear()
        self.companion.addItem("None")
        if self.detection is not None:
            for i in range(self.detection.count()):
                name=self.detection.itemText(i)
                if name!=self.detection.currentText():
                    self.companion.addItem(name,name)
        self.companion.setCurrentIndex(max(0,self.companion.findData(previous)))
        self.companion.blockSignals(False)
        self.sync_companion()

    def choose_filter(self):
        from .macro import Macro
        path,_=W.QFileDialog.getOpenFileName(self,"Companion filter","","Macro Builder (*.ijm *.json)")
        if not path:
            return
        try:
            self.set_filter_recipe(Macro.load(path).to_dict())
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
            W.QMessageBox.warning(self,"Cannot load companion filter",str(exc))

    def set_filter_recipe(self,recipe):
        from .workflow import companion_macro
        macro=companion_macro(recipe)
        self.companion_recipe=macro.to_dict()
        if self.companion_filter.findText("Custom")<0:
            self.companion_filter.addItem("Custom")
        self.load_filter.setToolTip("Loaded filter: "+", ".join(s.name for s in macro.steps))
        if self.companion_filter.currentText()=="Custom":
            self.changed.emit()
        else:
            self.companion_filter.setCurrentText("Custom")

    def sync_companion(self,*_):
        supported=self.selector.currentText() in ("cyto3","cyto2") and self.companion.count()>1
        self.companion.setEnabled(supported)
        self.companion.setToolTip("Choose a second aligned image with cyto2 or cyto3.")
        enabled=supported and self.companion.currentData() is not None
        self.companion_filter.setEnabled(enabled)
        self.load_filter.setEnabled(enabled)
        self.changed.emit()

    def sync_height(self):
        if self.method in MODELS:
            height=max(self.form.heightForWidth(max(220,self.width())),self.form.sizeHint().height())
            self.setMinimumHeight(max(height,32*self.form.rowCount())+20)
            self.updateGeometry()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.sync_height()

    def training(self):
        from .training import Training
        dialog=Training(self)
        dialog.model.setText(self.folder.text())
        dialog.selected.connect(self.select_model)
        dialog.exec()

    def select_model(self,folder,metadata):
        self.selector.setEnabled(not folder)
        self.gpu.setEnabled(not folder)
        for key in ("low","high"):
            self.params[key].setEnabled(not folder)
        if folder:
            self.gpu.setChecked(False)
        self.folder.setText(folder)
        limits=metadata.get("thresholds",{})
        data=metadata.get("training_config",{}).get("data",{})
        for source,key,name in ((limits,"probability","probability"),(limits,"overlap","nms"),
                                (data,"lower_percentile","low"),(data,"upper_percentile","high")):
            if key in source:
                self.params[name].setValue(source[key])

    def options(self):
        kwargs={}
        if (self.method=="cellpose" and self.selector.currentText() in ("cyto3","cyto2")
                and self.companion.currentData() is not None):
            kwargs.update(companion_channel=self.companion.currentData(),companion_filter=self.companion_filter.currentText())
            if kwargs["companion_filter"]=="Custom":
                kwargs["companion_recipe"]=self.companion_recipe
        if self.method=="stardist_3d" and self.folder.text():
            kwargs["model_folder"]=self.folder.text()
        return dict(model=self.selector.currentText(),gpu=self.gpu.isChecked(),**kwargs,
                    **{k:w.value() for k,w in self.params.items()})


def measure_project(parent,project):
    if project.settings.get("method") not in MODELS:
        return project.run()
    dialog=W.QProgressDialog("Loading the model and measuring images…",None,0,0,parent)
    dialog.setWindowTitle("PyFLASH Imaging")
    dialog.setWindowModality(C.Qt.ApplicationModal)
    dialog.setMinimumDuration(0)
    dialog.show()
    loop=C.QEventLoop()
    timer=C.QTimer()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            job=executor.submit(project.run)
            timer.timeout.connect(lambda:loop.quit() if job.done() else None)
            timer.start(80)
            loop.exec()
            return job.result()
    finally:
        timer.stop()
        dialog.close()

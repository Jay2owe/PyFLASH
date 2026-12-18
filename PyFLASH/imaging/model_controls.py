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
        self.model_note=note("")
        self.form.insertRow(1,self.model_note)
        self.check_device=button("Check hardware",self.probe_hardware)
        self.form.insertRow(2,self.check_device)
        self.selector.currentTextChanged.connect(self.describe_model)
        self.selector.currentTextChanged.connect(lambda *_:self.check_device.setText("Check hardware"))
        if method=="stardist_3d":
            self.folder.textChanged.connect(self.describe_model)
        self.describe_model()
        self.ensurePolished()
        self.form.invalidate()
        self.form.activate()
        self.sync_height()
        C.QTimer.singleShot(0,self.sync_height)

    def describe_model(self,*_):
        from ObjectSegmentation.models import weight_file
        if self.method not in MODELS or not hasattr(self,"model_note"):
            return
        name=self.selector.currentText()
        custom=self.method=="stardist_3d" and self.folder.text()
        target=weight_file(self.method,name)
        state=("Local model folder" if custom else
               f"Weights on disk ({target.stat().st_size/1024**2:.1f} MiB)." if target else
               "Weights not found locally. First use may download them.")
        guidance={"stardist_2d":"One plane of fluorescent nuclei.",
                  "stardist_trackmate":"Detect nuclei per plane, then link through depth.",
                  "stardist_3d":"Detect whole nuclei in a 3D volume.",
                  "cellpose":"Segment nuclei." if name=="nuclei" else "Segment cells with optional companion signal."}
        extra=""
        if getattr(self,"field_source",None):
            try:
                image=next(iter(self.field_source().channels.values()))
                # Float input and an int32 label volume. No assumption about the network.
                size=image.size*8/1024**2
                extra=f" Input and label estimate {size:.2f} MiB, plus model and working memory."
            except (IndexError,StopIteration):
                pass
        self.model_note.setText(guidance[self.method]+" "+state+extra)
        self.sync_height()

    def probe_hardware(self):
        import os,sys,subprocess
        from ObjectSegmentation.models import model_runtime
        method=self.method
        name=self.selector.currentText()
        python,_=model_runtime(dict(method=method,model=name))
        probe=("import torch; print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU only')"
               if method=="cellpose" else
               "import tensorflow as tf; print(', '.join(d.name for d in tf.config.list_physical_devices('GPU')) or 'CPU only')")
        self.check_device.setEnabled(False)
        self.check_device.setText("Checking model runtime…")
        try:
            process=subprocess.Popen([python or sys.executable,"-I","-c",probe],
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
                env=dict(os.environ,OMP_NUM_THREADS="1",TF_NUM_INTRAOP_THREADS="1",TF_NUM_INTEROP_THREADS="1"),
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError as exc:
            self.check_device.setText("Runtime unavailable")
            self.check_device.setToolTip(str(exc))
            self.check_device.setEnabled(True)
            return
        timer=C.QTimer(self)
        button_ref=self.check_device
        import time
        deadline=time.monotonic()+45
        def poll():
            if process.poll() is None:
                if time.monotonic()>deadline:
                    process.kill()
                return
            timer.stop()
            timer.deleteLater()
            output=process.stdout.read().strip()
            process.stdout.close()
            if self.method==method and self.check_device is button_ref:
                button_ref.setEnabled(True)
                if name==self.selector.currentText():
                    button_ref.setText(output.splitlines()[-1] if output and not process.returncode else "Check model installation")
                button_ref.setToolTip("Hardware visible to the selected model runtime. Click to check again.")
                self.sync_height()
        timer.timeout.connect(poll)
        timer.start(150)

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
    from threading import Event
    from .execution import Execution,StageCache
    stop=Event()
    cache=getattr(parent,"stage_cache",None)
    session=Execution(cache if cache is not None else StageCache(),stop)
    dialog=W.QProgressDialog("Preparing images","Stop",0,0,parent)
    dialog.setWindowTitle("PyFLASH Imaging")
    dialog.setWindowModality(C.Qt.ApplicationModal)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setMinimumDuration(350)
    dialog.canceled.connect(stop.set)
    dialog.setValue(0)
    loop=C.QEventLoop()
    timer=C.QTimer()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            job=executor.submit(session.run,project)
            def update():
                if job.done():
                    loop.quit()
                    return
                label,done,total=session.progress
                if stop.is_set():
                    dialog.setLabelText("Stopping after the current operation…")
                    dialog.setCancelButton(None)
                    dialog.show()
                else:
                    dialog.setLabelText(label)
                    dialog.setRange(0,total)
                    dialog.setValue(done)
            timer.timeout.connect(update)
            timer.start(40)
            loop.exec()
            result=job.result()
            session.update("Complete")
            return result
    finally:
        timer.stop()
        dialog.reset()
        dialog.deleteLater()

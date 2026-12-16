"""Shared settings and foreground progress for model-based instance segmentation."""
from concurrent.futures import ThreadPoolExecutor
from qtpy import QtCore as C, QtWidgets as W
from ObjectSegmentation import MODELS
from .editor import combo, note

TITLES=["StarDist · 2D","StarDist · 2D + TrackMate","StarDist · 3D","Cellpose · 2D or 3D"]


class ModelOptions(W.QWidget):
    changed=C.Signal()

    def __init__(self):
        super().__init__()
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
            w=W.QSpinBox() if key=="gap" else W.QDoubleSpinBox()
            if key!="gap":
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
            add("diameter","Diameter · pixels",30.,.00001,100000.)
            add("flow_threshold","Flow threshold",.4,0.,100.)
            add("cellprob_threshold","Cell probability score",0.,-100.,100.)
            self.form.addRow(note("A stack uses 3D inference and calibrated Z/XY spacing. Cellpose 3 supports cyto3, cyto2 and nuclei. cpsam requires Cellpose 4."))
        else:
            add("probability","Probability",.5)
            add("nms","Overlap limit",.4)
            add("low","Lower percentile",1.,0.,100.)
            add("high","Upper percentile",99.8,0.,100.)
            if method=="stardist_trackmate":
                add("distance","Link distance",5.,0.,100000.)
                add("gap_distance","Gap distance",5.,0.,100000.)
                add("gap","Max frame gap",1,0,10000)
                self.form.addRow(note("Z acts as time. Distances use µm with calibration, otherwise pixels. Use 2 to bridge one empty slice."))
        if values:
            raise ValueError(f"Use Python for these settings: {sorted(values)}")
        self.form.addRow(self.gpu)
        self.form.addRow(note("First use downloads the selected weights. Review predictions before measuring."))
        self.form.invalidate()
        self.setMinimumHeight(max(self.form.heightForWidth(267),self.form.sizeHint().height())+12)
        self.updateGeometry()

    def options(self):
        return dict(model=self.selector.currentText(),gpu=self.gpu.isChecked(),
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

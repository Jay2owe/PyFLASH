"""Two-axis segmentation comparison for the current field."""
from decimal import Decimal
import numpy as np
from qtpy import QtCore as Q, QtWidgets as W, QtGui as G
from .editor import button, row, combo, note


class SweepDialog(W.QDialog):
    def __init__(self,workspace):
        super().__init__(workspace)
        self.workspace=workspace
        self.setWindowTitle("Object Segmentation Sweep")
        self.resize(800,520)
        self.result=None
        self.source,self.options=workspace.sweep_input()
        self.filter_result=workspace.sweep_filter()
        layout=W.QVBoxLayout(self)
        form=W.QFormLayout()
        layout.addLayout(form)
        field=workspace.current()
        form.addRow(W.QLabel("<b>INPUT</b>"))
        form.addRow("Image",note(f"{field.image} / {workspace.detection.currentText()}"))
        form.addRow("Calibration",note(str(field.spacing_um)+" um" if field.spacing_um else "Uncalibrated"))
        form.addRow("Region",note("Selected region" if field.roi is not None else "Whole image"))
        form.addRow(W.QLabel("<b>ANALYSIS</b>"))
        form.addRow("Engine",note(workspace.method.currentText()))
        self.controls={}
        if "threshold" in self.options:
            self.controls["threshold"]=workspace.threshold
        if "model" in self.options:
            self.controls.update({k:w for k,w in workspace.model_settings.params.items() if w.isEnabled()})
        self.controls.update(min_size=workspace.min_size,max_size=workspace.max_size)
        self.axis=combo(self.controls)
        self.axis.currentTextChanged.connect(self.suggest)
        form.addRow("Display",self.axis)
        self.start,self.end,self.step=(W.QLineEdit() for _ in range(3))
        for widget in (self.start,self.end,self.step):
            widget.setMaximumWidth(110)
            widget.textChanged.connect(self.invalidate)
        form.addRow("From",row(self.start,W.QLabel("To"),self.end,W.QLabel("Step"),self.step,
                               button("Suggest range",self.suggest)))
        self.custom=W.QLineEdit()
        self.custom.setPlaceholderText("Optional comma-separated values instead of a range")
        self.custom.textChanged.connect(self.invalidate)
        form.addRow("Values",self.custom)
        self.second=combo(["(none)",*self.controls])
        self.other=W.QLineEdit()
        self.other.setPlaceholderText("Comma-separated values")
        self.other.setEnabled(False)
        self.second.currentIndexChanged.connect(lambda i:self.other.setEnabled(bool(i)))
        self.second.currentIndexChanged.connect(self.invalidate)
        self.other.textChanged.connect(self.invalidate)
        form.addRow("Also sweep",row(self.second,self.other))
        self.status=note("")
        layout.addWidget(self.status)
        self.tabs=W.QTabWidget()
        self.table=W.QTableWidget(0,4)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.grid=W.QListWidget()
        self.grid.setViewMode(W.QListView.IconMode)
        self.grid.setMovement(W.QListView.Static)
        self.grid.setResizeMode(W.QListView.Adjust)
        self.grid.setIconSize(Q.QSize(140,110))
        self.grid.setSpacing(6)
        self.tabs.addTab(self.grid,"Grid")
        self.tabs.addTab(self.table,"Results")
        layout.addWidget(self.tabs,1)
        self.grid.currentRowChanged.connect(self.table.selectRow)
        self.table.currentCellChanged.connect(lambda i,*_:self.grid.setCurrentRow(i))
        self.knee=button("Count curve bend",lambda:self.select(self.result.knee))
        self.stable=button("Stable foreground",lambda:self.select(self.result.stable))
        self.apply=button("Use selected value",self.use)
        layout.addWidget(row(self.knee,self.stable,self.apply,button("Cancel",self.reject),button("Run",self.run,True)))
        self.suggest()

    def suggest(self,*_):
        self.custom.clear()
        key=self.axis.currentText()
        if key in ("min_size","max_size"):
            lo,hi,step=1,101,10
        elif key!="threshold":
            control=self.controls[key]
            step=control.singleStep()
            lo=max(control.minimum(),control.value()-2*step)
            hi=min(control.maximum(),lo+4*step)
        else:
            lo,hi=float(self.source.min()),float(self.source.max())
            lo=round(lo,3)
            step=max(.001,round((hi-lo)/10,3))
            hi=lo+10*step
        for widget,value in zip((self.start,self.end,self.step),(lo,hi,step)):
            widget.setText(f"{value:.9g}")
        self.invalidate()

    def invalidate(self,*_):
        self.result=None
        self.grid.clear()
        self.table.setRowCount(0)
        self.status.clear()
        for btn in (self.knee,self.stable,self.apply):
            btn.setEnabled(False)

    def values(self):
        if self.custom.text().strip():
            values=[float(v) for v in self.custom.text().split(",")]
        else:
            start,end,step=(Decimal(w.text()) for w in (self.start,self.end,self.step))
            if not all(v.is_finite() for v in (start,end,step)) or step<=0 or end<=start:
                raise ValueError("Enter an increasing range and a positive step.")
            count=1+int((end-start)/step)
            if count>100:
                raise ValueError("Increase the step to display at most 100 values.")
            values=[float(start+i*step) for i in range(count)]
        return self.checked(self.axis.currentText(),values)

    def checked(self,key,values):
        if not 2<=len(values)<=100 or len(set(values))!=len(values) or not np.isfinite(values).all():
            raise ValueError("Choose 2 to 100 distinct finite values.")
        widget=self.controls[key]
        decimals=widget.decimals() if isinstance(widget,W.QDoubleSpinBox) else 0
        minimum=1 if key=="max_size" else widget.minimum()
        if any(x<minimum or x>widget.maximum() or round(x,decimals)!=x for x in values):
            raise ValueError(f"Use valid {key} values with at most {decimals} decimal places.")
        return sorted(int(v) if not decimals else v for v in values)

    def run(self):
        from concurrent.futures import ThreadPoolExecutor
        from ObjectSegmentation import model_session
        from ObjectSegmentation.experiments import _series
        import threading
        self.invalidate()
        try:
            key=self.axis.currentText()
            secondary=self.second.currentText() if self.second.currentIndex() else None
            if key==secondary:
                raise ValueError("Choose different parameters for the two axes.")
            groups=[None] if not secondary else self.checked(secondary,[float(v) for v in self.other.text().split(",")])
            values=self.values()
            if len(groups)*len(values)>100:
                raise ValueError("Display up to 100 combinations at a time.")
            opts=self.options.copy()
            method=opts.pop("method")
            opts.pop(key,None)
            z=self.workspace.slice.value()-1
            images=[]
            cancelled=threading.Event()
            def image(result):
                if cancelled.is_set():
                    raise InterruptedError("Sweep cancelled.")
                self.filter_result(result)
                labels=result.labels
                plane=labels[z] if labels.ndim==3 else labels
                # Retain display thumbnails only, never the complete volume grid.
                pixels=np.ascontiguousarray((plane>0)*255,dtype=np.uint8)
                h,w=pixels.shape
                q=G.QImage(pixels.data,w,h,w,G.QImage.Format_Grayscale8)
                images.append(q.scaled(140,110,Q.Qt.KeepAspectRatio).copy())
            def compute():
                results=[]
                with model_session():
                    for value in groups:
                        if secondary:
                            opts[secondary]=value
                        results.append(_series(self.source,values,key,method,opts.copy(),image))
                return results
            progress=W.QProgressDialog("Comparing segmentations...","Cancel",0,len(values)*len(groups),self)
            progress.setWindowModality(Q.Qt.WindowModal)
            progress.setMinimumDuration(300)
            progress.canceled.connect(cancelled.set)
            loop=Q.QEventLoop()
            timer=Q.QTimer()
            try:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    task=executor.submit(compute)
                    timer.timeout.connect(lambda:loop.quit() if task.done() else progress.setValue(len(images)))
                    timer.start(40)
                    loop.exec()
                    results=task.result()
            finally:
                timer.stop()
                progress.close()
            if cancelled.is_set() and len(images)<len(groups)*len(values):
                raise InterruptedError("Sweep cancelled.")
            self.table.setColumnCount(5 if secondary else 4)
            self.table.setHorizontalHeaderLabels([key]+([secondary] if secondary else [])+["Objects","Pixels / voxels","Stability"])
            self.table.setRowCount(len(images))
            self.settings=[]
            for other,result in zip(groups,results):
                for entry in result.table.itertuples(index=False,name=None):
                    i=len(self.settings)
                    settings={key:entry[0]}
                    if secondary:
                        settings[secondary]=other
                    self.settings.append(settings)
                    for j,value in enumerate([*settings.values(),*entry[1:]]):
                        self.table.setItem(i,j,W.QTableWidgetItem(f"{value:.6g}"))
                    icon=G.QIcon(G.QPixmap.fromImage(images[i]))
                    caption=" / ".join(f"{v:g}" for v in settings.values())
                    noun="object" if entry[1]==1 else "objects"
                    self.grid.addItem(W.QListWidgetItem(icon,f"{caption} / {entry[1]} {noun}"))
            self.result=results[0]
            self.grid.setCurrentRow(0)
            self.knee.setEnabled(not secondary and self.result.knee is not None)
            self.stable.setEnabled(not secondary and self.result.stable is not None)
            self.apply.setEnabled(True)
            self.status.setText(f"Slice {z+1}. Counts describe the entire field. Select a tile or table row.")
        except Exception as exc:
            self.invalidate()
            self.status.setText(str(exc))

    def select(self,value):
        self.grid.setCurrentRow(list(self.result.table.iloc[:,0]).index(value))

    def use(self):
        i=self.grid.currentRow()
        if i>=0 and self.result is not None:
            for key,value in self.settings[i].items():
                control=self.controls[key]
                control.setValue(int(value) if isinstance(control,W.QSpinBox) else float(value))
            self.accept()

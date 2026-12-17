"""Compare FLASH point spread models and iteration counts on one shared crop."""
from dataclasses import replace
import numpy as np
from qtpy import QtCore as C, QtWidgets as W, QtGui as G

from .editor import button, note, row
from .restoration_dialog import restore, GAUSSIAN, MODELS
from .restoration_algorithms import ALGORITHMS, ENGINES, REFLECT, ITERATIVE, REGULARIZED, REPLAY, WIENER, REPLAY_LABELS, algorithms_for, output_name


class GridWorker(C.QThread):
    progress=C.Signal(int)

    def __init__(self,owner,field,channel,plans):
        super().__init__(owner)
        self.field,self.channel,self.plans=field,channel,plans
        self.outputs=[]
        self.error=""

    def run(self):
        try:
            for cfg in self.plans:
                if self.isInterruptionRequested():
                    return
                data=restore(self.field,self.channel,cfg,self.isInterruptionRequested).channels[output_name(self.channel,cfg)]
                self.outputs.append(data.astype(np.float32))
                self.progress.emit(len(self.outputs))
        except Exception as exc:
            self.error=str(exc) or type(exc).__name__


class Variations(W.QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.channel=owner.channel.currentText()
        self.setWindowTitle("Deconvolution variations - "+self.channel)
        self.resize(850,640)
        self.setStyleSheet("QCheckBox:disabled, QLineEdit:disabled {color:#73777a;} QLineEdit:disabled {background:#eeeeee;}")
        self.worker=None
        self.outputs=[]
        self.selected=None
        self.plans=[]
        a=owner.field.channels[self.channel]
        bounds=[]
        for n,limit in zip(a.shape,(9,96,96)[-a.ndim:]):
            start=max(0,(n-limit)//2)
            bounds.append(slice(start,start+limit))
        self.raw=a[tuple(bounds)]
        self.field=replace(owner.field,channels={self.channel:self.raw},labels=None,roi=None)
        layout=W.QVBoxLayout(self)
        layout.addWidget(note("Tick the axes to sweep, set the values, then generate the grid. Click the best result to use it."))
        self.iterations=W.QCheckBox("Iterations")
        self.iterations.setChecked(owner.algorithm.currentText() in ITERATIVE)
        n=owner.iterations.value()
        self.values=W.QLineEdit(", ".join(map(str,sorted({max(1,n//2),n,min(1000,n*2)}))))
        self.generate=button("Generate grid",self.start,True)
        layout.addWidget(row(self.iterations,self.values,self.generate))
        self.models=W.QCheckBox("PSF model")
        self.choices=[W.QCheckBox(name.replace("&","&&")) for name in (GAUSSIAN,*MODELS)]
        for index,box in enumerate(self.choices):
            box.setChecked(index==owner.model.currentIndex())
        layout.addWidget(row(self.models,*self.choices))
        self.engines=W.QCheckBox("Engine")
        self.engine_choices=[W.QCheckBox(text) for text in ENGINES]
        self.algorithms=W.QCheckBox("Algorithm")
        self.algorithm_choices=[W.QCheckBox(text) for text in ALGORITHMS]
        for toggle,choices,current in ((self.engines,self.engine_choices,owner.engine),
                                       (self.algorithms,self.algorithm_choices,owner.algorithm)):
            for box in choices:
                box.setChecked(box.text()==current.currentText())
            layout.addWidget(row(toggle,*choices))
        self.regularization=W.QCheckBox("Regularization")
        self.strengths=W.QLineEdit("0.001, 0.01, 0.05")
        layout.addWidget(row(self.regularization,self.strengths))
        self.info=note("")
        layout.addWidget(self.info)
        self.grid=W.QListWidget()
        self.grid.setViewMode(W.QListView.IconMode)
        self.grid.setMovement(W.QListView.Static)
        self.grid.setResizeMode(W.QListView.Adjust)
        self.grid.setIconSize(C.QSize(224,142))
        self.grid.setGridSize(C.QSize(246,214))
        self.grid.itemClicked.connect(self.choose)
        layout.addWidget(self.grid,1)
        self.slider=W.QSlider(C.Qt.Horizontal)
        self.slider.setRange(1,len(self.raw) if a.ndim==3 else 1)
        self.slider.setValue((self.slider.maximum()+1)//2)
        self.slider.valueChanged.connect(self.draw)
        self.depth=W.QLabel()
        self.cancel=button("Cancel",self.reject)
        layout.addWidget(row(self.depth,self.slider,self.cancel))
        self.progress=W.QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        self.values.textChanged.connect(self.update_plan)
        self.strengths.textChanged.connect(self.update_plan)
        self.checks=[self.iterations,self.models,*self.choices,self.engines,*self.engine_choices,
                     self.algorithms,*self.algorithm_choices,self.regularization]
        for box in self.checks:
            box.toggled.connect(self.update_plan)
        self.update_plan()

    def update_plan(self,*_):
        self.outputs=[]
        self.grid.clear()
        self.plans=[]
        def selected(toggle,boxes,current):
            return [box.text() for box in boxes if box.isChecked()] if toggle.isChecked() else [current.currentText()]
        pairs=[(engine,algorithm)
               for engine in selected(self.engines,self.engine_choices,self.owner.engine)
               for algorithm in selected(self.algorithms,self.algorithm_choices,self.owner.algorithm)
               if algorithm in algorithms_for(engine)]
        self.iterations.setEnabled(any(a in ITERATIVE for _,a in pairs))
        self.regularization.setEnabled(any(e!=REPLAY and a in REGULARIZED for e,a in pairs))
        self.models.setEnabled(any(e!=REPLAY or a!=WIENER for e,a in pairs))
        self.values.setEnabled(self.iterations.isEnabled() and self.iterations.isChecked())
        self.strengths.setEnabled(self.regularization.isEnabled() and self.regularization.isChecked())
        for toggle,boxes in ((self.models,self.choices),(self.engines,self.engine_choices),
                             (self.algorithms,self.algorithm_choices)):
            for box in boxes:
                box.setEnabled(toggle.isEnabled() and toggle.isChecked())
        try:
            if self.values.isEnabled():
                counts=list(dict.fromkeys(int(x.strip()) for x in self.values.text().split(",")))
            else:
                counts=[self.owner.iterations.value()]
            if not counts or min(counts)<1 or max(counts)>1000:
                raise ValueError()
        except ValueError:
            self.info.setText("Enter comma-separated iteration counts from 1 to 1000.")
            self.generate.setEnabled(False)
            return
        indexes=[i for i,box in enumerate(self.choices) if box.isChecked()] if self.models.isEnabled() and self.models.isChecked() else [self.owner.model.currentIndex()]
        try:
            weights=(list(dict.fromkeys(float(t.strip()) for t in self.strengths.text().split(",")))
                     if self.strengths.isEnabled() else [self.owner.regularization.value()])
            if not all(0<=v<=.1 for v in weights):
                raise ValueError()
        except ValueError:
            self.info.setText("Enter regularization values from 0 to 0.1.")
            self.generate.setEnabled(False)
            return
        for engine,algorithm in pairs:
            ns=counts if algorithm in ITERATIVE else [self.owner.iterations.value()]
            strengths=weights if engine!=REPLAY and algorithm in REGULARIZED else [self.owner.regularization.value()]
            models=indexes[:1] if engine==REPLAY and algorithm==WIENER else indexes
            if len(self.plans)+len(ns)*len(strengths)*len(models)>400:
                self.info.setText("Select at most 400 combinations.")
                self.generate.setEnabled(False)
                return
            for index in models:
                for n in ns:
                    for value in strengths:
                        self.plans.append(dict(self.owner.parameters(index),engine=engine,algorithm=algorithm,
                                               iterations=n,regularization=value))
        count=len(self.plans)
        self.generate.setEnabled(count>0)
        if count==0:
            self.info.setText("Choose Richardson-Lucy for reflected edges, or Wiener or Tikhonov-Miller for FLASH replay.")
            return
        self.info.setText(f"{count} variations · centre crop {' × '.join(map(str,self.raw.shape))} · shared raw intensity range")
        self.draw()

    def start(self):
        self.grid.clear()
        self.outputs=[]
        self.stopping=False
        self.progress.setRange(0,len(self.plans))
        self.progress.setValue(0)
        self.progress.show()
        for w in [*self.checks,self.values,self.strengths,self.generate]:
            w.setEnabled(False)
        self.worker=GridWorker(self,self.field,self.channel,self.plans)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.complete_grid)
        self.worker.start()

    def complete_grid(self):
        job,self.worker=self.worker,None
        job.deleteLater()
        self.progress.hide()
        for w in self.checks:
            w.setEnabled(True)
        self.update_plan()
        if self.stopping or job.error:
            self.info.setText(job.error or "Cancelled. Settings are unchanged.")
            return
        self.outputs=job.outputs
        self.draw()

    def draw(self,*_):
        self.depth.setText(f"Z {self.slider.value()} / {self.slider.maximum()}")
        self.grid.clear()
        low,high=float(self.raw.min()),float(self.raw.max())
        for i,a in enumerate([self.raw,*self.outputs]):
            plane=a if a.ndim==2 else a[self.slider.value()-1]
            data=np.ascontiguousarray(np.clip((plane.astype(float)-low)*255/(high-low or 1),0,255),dtype=np.uint8)
            q=G.QImage(data.data,data.shape[1],data.shape[0],data.strides[0],G.QImage.Format_Grayscale8)
            pix=G.QPixmap.fromImage(q.copy()).scaled(self.grid.iconSize(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation)
            icon=G.QIcon(pix)
            icon.addPixmap(pix,G.QIcon.Selected)
            cfg=self.plans[i-1] if i else None
            label="Raw"
            if cfg:
                edge="reflected" if cfg["engine"]==REFLECT else "Fourier"
                desc=[]
                if cfg["algorithm"] in ITERATIVE:
                    desc.append(f"{cfg['iterations']} iterations")
                if cfg["engine"]==REPLAY:
                    edge="FLASH 5.4.0"
                    desc.append(REPLAY_LABELS[cfg["algorithm"]]+" only")
                elif cfg["algorithm"] in REGULARIZED:
                    desc.append(f"reg. {cfg['regularization']:g}")
                label=f"{cfg['model']}\n{cfg['algorithm']} ({edge})\n"+", ".join(desc)
            item=W.QListWidgetItem(icon,label)
            item.setData(C.Qt.UserRole,i-1)
            self.grid.addItem(item)

    def choose(self,item):
        index=item.data(C.Qt.UserRole)
        if index>=0 and self.worker is None:
            self.selected=self.plans[index]
            self.accept()

    def reject(self):
        if self.worker is not None:
            self.stopping=True
            self.worker.requestInterruption()
            self.info.setText("Cancelling after this variation...")
        else:
            super().reject()

    def closeEvent(self,event):
        if self.worker is None:
            super().closeEvent(event)
        else:
            self.reject()
            event.ignore()

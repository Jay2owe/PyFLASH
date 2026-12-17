"""FLASH optical settings and linked before/after deconvolution preview."""
import numpy as np
from qtpy import QtCore as C, QtWidgets as W, QtGui as G
from MacroBuilder.display import DisplayDialog, LargeView, paint_image
from .editor import button, combo, heading, note, row
from .optics import MODELS, SCOPES, optical_psf
from .preparation import gaussian_psf, deconvolve


GAUSSIAN = "Gaussian (manual sigma)"


def restore(field, channel, settings):
    if not field.spacing_um:
        raise ValueError("Set pixel spacing for every field first.")
    values = settings.copy()
    n = values.pop("iterations")
    if values["model"] == GAUSSIAN:
        kernel = gaussian_psf(values["sigma"],field.spacing_um)
    else:
        kernel = optical_psf(field.spacing_um,**values)
    return deconvolve(field,channel,kernel,iterations=n)


class RestoreWorker(C.QThread):
    progress = C.Signal(int)

    def __init__(self,owner,fields,channel,config):
        super().__init__(owner)
        self.fields,self.channel,self.config = fields,channel,config
        self.prepared = []
        self.error = ""

    def run(self):
        try:
            for i,field in enumerate(self.fields):
                if self.isInterruptionRequested():
                    break
                self.prepared.append(restore(field,self.channel,self.config))
                self.progress.emit(i+1)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def number(value, minimum=.001, maximum=10000., decimals=3):
    w = W.QDoubleSpinBox() if decimals else W.QSpinBox()
    if decimals:
        w.setDecimals(decimals)
    w.setRange(minimum, maximum)
    w.setValue(value)
    return w


class RestoreDialog(W.QDialog):
    def __init__(self,workspace):
        super().__init__(workspace)
        self.setWindowTitle("Deconvolution")
        self.resize(860,620)
        self.workspace=workspace
        self.worker=self.enlarged=self.limits=None
        self.source_range=self.display_range=None
        self.grey=True
        self.prepared=[]
        self.field=workspace.current()
        self.dim=len(next(iter(self.field.channels.values())).shape)
        root=W.QVBoxLayout(self)
        self.stage=heading("Deconvolution settings")
        root.addWidget(self.stage)
        self.pages=W.QStackedWidget()
        root.addWidget(self.pages,1)
        form=W.QWidget()
        settings=W.QGridLayout(form)
        settings.setContentsMargins(2,2,2,2)
        left=W.QGroupBox("Channel and restoration")
        right=W.QGroupBox("Point spread function (PSF)")
        settings.addWidget(left,0,0)
        settings.addWidget(right,0,1)
        for i in (0,1):
            settings.setColumnStretch(i,1)
        opts=W.QFormLayout(left)
        self.channel=combo(list(self.field.channels))
        self.channel.setCurrentText(workspace.detection.currentText())
        opts.addRow("Channel",self.channel)
        opts.addRow("Algorithm",W.QLabel("Richardson-Lucy"))
        self.iterations=number(10,1,1000,0)
        opts.addRow("Iterations",self.iterations)
        spacing=self.field.spacing_um
        axes="ZYX"[-self.dim:]
        opts.addRow(f"Spacing {axes} (µm)",W.QLabel(" × ".join(f"{x:g}" for x in spacing) if spacing else "Not set"))
        opts.addRow(note("Preview uses the current field. Running the batch adds a restored channel to every field and keeps the original pixels."))
        opts.addRow(note("Use measured optical values for your microscope. The starting values are examples."))
        psf=W.QFormLayout(right)
        self.model=combo([GAUSSIAN,*MODELS])
        psf.addRow("Model",self.model)
        self.models=W.QStackedWidget()
        psf.addRow(self.models)
        manual=W.QWidget()
        fields=W.QFormLayout(manual)
        fields.setContentsMargins(0,4,0,0)
        self.sigma=[]
        for axis,pitch in zip(axes,spacing or (1.,)*self.dim):
            field=number(float(pitch))
            fields.addRow(f"Sigma {axis} (µm)",field)
            self.sigma.append(field)
        fields.addRow(note("Enter the standard deviation of the blur along each axis in micrometres."))
        self.models.addWidget(manual)
        optical=W.QWidget()
        fields=W.QFormLayout(optical)
        fields.setContentsMargins(0,4,0,0)
        self.scope=combo(SCOPES)
        fields.addRow("Microscope",self.scope)
        self.optical={}
        for key,label,w in (
            ("wavelength_nm","Emission (nm)",number(525.,1.,5000.,1)),
            ("aperture","Numerical aperture",number(1.2,.001,3.)),
            ("immersion_ri","Immersion index",number(1.515,1.,3.,4)),
            ("sample_ri","Sample index",number(1.33,1.,3.,4)),
            ("width","XY size (pixels)",number(31,3,511,0)),
            ("depth","Z size (slices)",number(15 if self.dim==3 else 1,1,255,0))):
            self.optical[key]=w
            fields.addRow(label,w)
        self.optical["width"].setSingleStep(2)
        self.optical["depth"].setSingleStep(2)
        self.optical["depth"].setEnabled(self.dim==3)
        self.models.addWidget(optical)
        self.model.currentIndexChanged.connect(self.change_model)
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(W.QFrame.NoFrame)
        scroll.setWidget(form)
        self.pages.addWidget(scroll)
        self.build_preview()
        self.status=note("")
        root.addWidget(self.status)
        self.progress=W.QProgressBar()
        self.progress.hide()
        root.addWidget(self.progress)
        self.back=button("Back to settings",self.settings_page)
        self.run_button=button("Use settings && run batch",lambda:self.start(True),True)
        self.preview=button("Preview",lambda:self.start(False),True)
        self.cancel=button("Cancel",self.reject)
        root.addWidget(row(self.back,self.preview,self.run_button,self.cancel))
        for b in self.findChildren(W.QPushButton):
            b.setAutoDefault(False)
        self.variations=button("Create variations...",self.vary)
        opts.addRow(self.variations)
        for field in [self.iterations,*self.sigma,*self.optical.values()]:
            field.valueChanged.connect(self.refresh_message)
        for field in [self.scope,self.model,self.channel]:
            field.currentIndexChanged.connect(self.refresh_message)
        self.settings_page()

    def refresh_message(self,*_):
        self.status.setText("Check the channel, pixel spacing and model before previewing.")

    def vary(self):
        from .restoration_variations import Variations
        d=Variations(self)
        if d.exec_() and d.selected:
            self.model.setCurrentText(d.selected["model"])
            self.iterations.setValue(d.selected["iterations"])
            self.status.setText("Variation selected. Preview the full field before running the batch.")
        d.deleteLater()

    def change_model(self,index):
        self.models.setCurrentIndex(int(index>0))
        self.optical["sample_ri"].setEnabled(index==2)

    def parameters(self,index=None):
        if index is None:
            index=self.model.currentIndex()
        config=dict(model=self.model.itemText(index),iterations=self.iterations.value())
        if index==0:
            config["sigma"]=[w.value() for w in self.sigma]
        else:
            config.update(scope=self.scope.currentText(),**{k:w.value() for k,w in self.optical.items()})
        return config

    def build_preview(self):
        preview=W.QWidget()
        layout=W.QVBoxLayout(preview)
        self.lut=button("Grey LUT",self.toggle_lut)
        layout.addWidget(row(button("Large view",self.large_view),
                             button("Adjust Brightness/Contrast",self.contrast),self.lut))
        grid=W.QGridLayout()
        grid.setRowStretch(1,1)
        layout.addLayout(grid,1)
        self.raw,self.rendered=W.QLabel(),W.QLabel()
        for i,(title,view) in enumerate((("Raw",self.raw),("Deconvolved",self.rendered))):
            grid.addWidget(heading(title),0,i)
            view.setAlignment(C.Qt.AlignCenter)
            view.setStyleSheet("background:black;")
            view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
            grid.addWidget(view,1,i)
            grid.setColumnStretch(i,1)
        self.depth=W.QLabel()
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.slice.valueChanged.connect(self.draw)
        layout.addWidget(row(self.slice,self.depth))
        self.pages.addWidget(preview)

    def settings_page(self):
        for child in (self.enlarged,self.limits):
            if child:
                child.hide()
        self.stage.setText("Deconvolution settings")
        self.pages.setCurrentIndex(0)
        self.status.setText("Check the channel, pixel spacing and model before previewing.")
        self.preview.show()
        self.back.hide()
        self.run_button.hide()

    def start(self,batch):
        if self.worker is not None:
            return
        self.batch=batch
        self.stopping=False
        self.name=self.channel.currentText()
        self.settings=self.parameters()
        if any(self.name+" restored" in field.channels for field in self.workspace.fields):
            self.status.setText("A restored channel already exists. Choose another source channel.")
            return
        fields=self.workspace.fields if batch else [self.field]
        self.status.setText("Restoring fields..." if batch else "Restoring current field...")
        self.progress.setRange(0,len(fields))
        self.progress.setValue(0)
        self.progress.show()
        for w in (self.pages,self.preview,self.back,self.run_button):
            w.setEnabled(False)
        self.worker=RestoreWorker(self,fields,self.name,self.settings)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.finished_work)
        self.worker.start()

    def finished_work(self):
        job,self.worker=self.worker,None
        job.deleteLater()
        self.progress.hide()
        for w in (self.pages,self.preview,self.back,self.run_button,self.cancel):
            w.setEnabled(True)
        if self.stopping:
            self.status.setText("Cancelled. All fields are unchanged.")
            return
        if job.error:
            self.status.setText(job.error)
            return
        if self.batch:
            self.prepared=job.prepared
            self.accept()
            return
        self.input=self.field.channels[self.name]
        self.output=job.prepared[0].channels[self.name+" restored"]
        low,high=float(self.input.min()),float(self.input.max())
        self.source_range=self.display_range=(low,high) if low < high else None
        config=self.workspace.configuration or {}
        colour=config.get("channels",{}).get(self.name,{}).get("color","Gray")
        rgb=G.QColor(colour)
        self.palette=None
        if rgb.isValid() and len(set(rgb.getRgb()[:3]))>1:
            self.palette=(np.arange(256)[:,None]*np.array(rgb.getRgb()[:3])/255).astype(np.uint8)
        self.lut.setEnabled(self.palette is not None)
        self.grey=self.palette is None
        self.stage.setText(f"Deconvolution preview · {self.name}")
        self.pages.setCurrentIndex(1)
        self.back.show()
        self.run_button.show()
        self.preview.hide()
        self.slice.setRange(1,len(self.input) if self.dim==3 else 1)
        self.slice.setValue((self.slice.maximum()+1)//2)
        self.status.setText(f"{self.settings['model']} · {self.iterations.value()} iterations. Display adjustments do not change saved pixels.")
        self.draw()
        C.QTimer.singleShot(0,self.draw)

    def large_view(self):
        if self.enlarged is None:
            self.enlarged=LargeView(self)
        self.enlarged.show()
        self.draw()

    def contrast(self):
        if self.limits is None:
            self.limits=DisplayDialog(self)
        self.limits.refresh()
        self.limits.show()

    def toggle_lut(self):
        self.grey=not self.grey
        self.draw()

    def draw(self,*_):
        if not hasattr(self,"output"):
            return
        self.depth.setText(f"Z  {self.slice.value()} / {self.slice.maximum()}")
        self.lut.setText("Channel LUT" if self.grey and self.palette is not None else "Grey LUT")
        views=[(self.raw,self.rendered)]
        if self.enlarged is not None and self.enlarged.isVisible():
            self.enlarged.sync()
            views.append((self.enlarged.raw,self.enlarged.result))
        for left,right in views:
            palette=None if self.grey else self.palette
            paint_image(left,self.input,self.slice.value()-1,self.source_range,palette)
            paint_image(right,self.output,self.slice.value()-1,self.display_range,palette)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.draw()

    def reject(self):
        if self.worker is not None:
            self.stopping=True
            self.cancel.setEnabled(False)
            self.worker.requestInterruption()
            self.status.setText("Cancelling after the current field...")
        else:
            super().reject()

    def closeEvent(self,event):
        if self.worker is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)

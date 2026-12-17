"""FLASH optical settings and linked before/after deconvolution preview."""
from dataclasses import replace
import json
import numpy as np
from qtpy import QtCore as C, QtWidgets as W, QtGui as G
from MacroBuilder.display import DisplayDialog, LargeView, paint_image
from .editor import button, combo, heading, note, row
from .optics import MODELS, SCOPES, optical_psf, flash_kernel_shape
from .restoration_algorithms import (ENGINES,FOURIER,REFLECT,ITERATIVE,REPLAY,
                                     algorithms_for,output_name,replay_flash_540,REPLAY_LABELS,
                                     REGULARIZED,RL,TM,WIENER,fourier_restore,sampling)
from .preparation import gaussian_psf, deconvolve


GAUSSIAN = "Gaussian (manual sigma)"


def restore(field, channel, settings, cancel=None):
    if not field.spacing_um:
        raise ValueError("Set pixel spacing for every field first.")
    output=output_name(channel,settings)
    if output in field.channels:
        raise ValueError(f"{output} already exists. Choose another channel.")
    values = settings.copy()
    values.pop("restoration_channels",None)
    values.pop("reuse_cache",None)
    strict = values.pop("strict_nyquist",False)
    n = values.pop("iterations")
    engine = values.pop("engine",REFLECT)
    algorithm = values.pop("algorithm",RL)
    strength = values.pop("regularization",.01)
    if values["model"] == GAUSSIAN:
        if strict:
            raise ValueError("Strict Nyquist needs an optical model and emission wavelength.")
        kernel = gaussian_psf(values["sigma"],field.spacing_um)
    else:
        warning = sampling(field.spacing_um,values)
        if strict and warning.startswith("Under"):
            raise ValueError(f"{field.image}, {channel}. {warning}. No fields changed.")
        if values.pop("match_flash",False):
            values["image_shape"]=field.channels[channel].shape
        kernel = optical_psf(field.spacing_um,**values)
    if engine==REFLECT and algorithm==RL:
        return deconvolve(field,channel,kernel,iterations=n)
    if engine==REPLAY:
        if not 0<=strength<=.1:
            raise ValueError("FLASH replay requires regularization from 0 to 0.1.")
        result=replay_flash_540(field.channels[channel],kernel,algorithm,cancel)
        return replace(field,channels={**field.channels,output:result})
    if engine!=FOURIER:
        raise ValueError("Choose the Fourier engine for this algorithm.")
    result = fourier_restore(field.channels[channel],kernel,algorithm,n,strength,cancel)
    return replace(field,channels={**field.channels,channel+" restored":result})


class RestoreWorker(C.QThread):
    progress = C.Signal(int)

    def __init__(self,owner,fields,plans,cache):
        super().__init__(owner)
        self.fields,self.plans,self.cache = fields,plans,cache
        self.prepared = []
        self.warnings = []
        self.error = ""

    def run(self):
        try:
            for i,field in enumerate(self.fields):
                prepared = field
                for j,(channel,settings) in enumerate(self.plans.items(),1):
                    if self.isInterruptionRequested():
                        return
                    if field.spacing_um:
                        warning = sampling(field.spacing_um,settings)
                        if warning:
                            self.warnings.append(f"{channel}: {warning}")
                    key = (id(field),channel,json.dumps(settings,sort_keys=True))
                    output=output_name(channel,settings)
                    if self.cache is not None and key in self.cache:
                        prepared = replace(prepared,channels={**prepared.channels,output:self.cache[key]})
                    else:
                        prepared = restore(prepared,channel,settings,self.isInterruptionRequested)
                        if self.cache is not None and len(self.fields)==1:
                            self.cache[key] = prepared.channels[output]
                    self.progress.emit(i*len(self.plans)+j)
                self.prepared.append(prepared)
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
        self.setStyleSheet("QSpinBox:disabled, QDoubleSpinBox:disabled {color:#73777a; background:#eeeeee;}")
        self.workspace=workspace
        self.worker=self.enlarged=self.limits=None
        self.source_range=self.display_range=None
        self.grey=True
        self.prepared=[]
        self.field=workspace.current()
        self.cache={}
        self.saved={}
        self.display={}
        self.active=None
        self.preview_name=None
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
        self.active=self.channel.currentText()
        self.images=combo([f"{f.image}  /  {f.subject}  /  {f.region}" for f in workspace.fields])
        self.images.setCurrentIndex(workspace.field.currentIndex())
        opts.addRow("Preview image",self.images)
        options=W.QWidget()
        toggles=W.QGridLayout(options)
        toggles.setContentsMargins(0,0,0,0)
        self.channels={}
        for i,name in enumerate(self.field.channels):
            check=W.QCheckBox(name.replace("&","&&"))
            check.setChecked(name==self.active)
            check.toggled.connect(self.refresh_message)
            self.channels[name]=check
            toggles.addWidget(check,i//2,i%2)
        opts.addRow("Channels to deconvolve",options)
        opts.addRow("Configure channel",self.channel)
        opts.addRow(row(button("Select all",self.select_all),button("Copy to selected",self.copy_all)))
        self.engine=combo(ENGINES)
        self.algorithm=combo([RL])
        opts.addRow("Engine",self.engine)
        opts.addRow("Algorithm",self.algorithm)
        self.iterations=number(10,1,1000,0)
        opts.addRow("Iterations",self.iterations)
        self.regularization=number(.01,0.,.1,3)
        self.regularization.setSingleStep(.001)
        self.strength=W.QSlider(C.Qt.Horizontal)
        self.strength.setRange(0,100)
        self.strength.setValue(10)
        self.strength.valueChanged.connect(lambda n:self.regularization.setValue(n/1000))
        self.regularization.valueChanged.connect(lambda v:self.strength.setValue(round(v*1000)))
        self.reg_row=row(self.strength,self.regularization)
        opts.addRow("Regularization strength",self.reg_row)
        self.reg_row.setEnabled(False)
        self.strict=W.QCheckBox("Strict Nyquist")
        self.reuse=W.QCheckBox("Reuse matching cached outputs")
        self.reuse.setChecked(True)
        self.reuse.setToolTip("Reuse previews for unchanged fields, channels and settings while this dialog is open.")
        self.reuse.toggled.connect(lambda on:None if on else self.cache.clear())
        opts.addRow(self.strict)
        opts.addRow(self.reuse)
        spacing=self.field.spacing_um
        axes="ZYX"[-self.dim:]
        self.pitch=W.QLabel()
        opts.addRow("Spacing "+axes+" (um)",self.pitch)
        self.explanation=note("Original channels are retained. Choose a channel to edit its settings.")
        opts.addRow(self.explanation)
        self.images.currentIndexChanged.connect(self.select_image)
        self.select_image(self.images.currentIndex())
        self.engine.currentTextChanged.connect(self.engine_changed)
        self.algorithm.currentTextChanged.connect(self.algorithm_changed)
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
        self.match_flash=W.QCheckBox("Match FLASH to image")
        self.match_flash.setChecked(True)
        self.match_flash.setToolTip("Size each axis from the image and centre the brightest voxel separately for each field.")
        self.pinhole_label=W.QLabel("Pinhole (Airy units)")
        self.pinhole=number(1.,.001,100.,3)
        self.pinhole.setToolTip("Recorded for confocal images. The FLASH model assumes about one Airy unit regardless of this entry.")
        fields.addRow(self.pinhole_label,self.pinhole)
        self.optical={}
        for key,label,w in (
            ("wavelength_nm","Emission (nm)",number(525.,1.,5000.,1)),
            ("aperture","Numerical aperture",number(1.2,.001,3.)),
            ("immersion_ri","Immersion index",number(1.515,1.,3.,4)),
            ("sample_ri","Sample index",number(1.33,1.,3.,4)),
            ("width","XY size (pixels)",number(31,3,511,0)),
            ("depth","Z size (slices)",number(15 if self.dim==3 else 1,1,255,0))):
            if key=="width":
                fields.addRow(self.match_flash)
            self.optical[key]=w
            fields.addRow(label,w)
        self.optical["width"].setSingleStep(2)
        self.optical["depth"].setSingleStep(2)
        self.match_flash.toggled.connect(self.refresh_message)
        self.pinhole.valueChanged.connect(self.refresh_message)
        self.models.addWidget(optical)
        self.model.currentIndexChanged.connect(self.change_model)
        self.raw_thumb,self.after_thumb=W.QLabel(),W.QLabel()
        for view in (self.raw_thumb,self.after_thumb):
            view.setAlignment(C.Qt.AlignCenter)
            view.setStyleSheet("background:black;color:white;")
            view.setMinimumHeight(82)
            view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        self.quick=button("Preview channel",lambda:self.start(False,inline=True))
        self.plane=W.QSlider(C.Qt.Horizontal)
        self.plane.valueChanged.connect(self.draw_inline)
        self.number=W.QLabel()
        self.output_heading=heading("Deconvolved")
        psf.addRow(row(heading("Raw"),self.output_heading))
        psf.addRow(row(self.raw_thumb,self.after_thumb))
        psf.addRow(row(self.plane,self.number,self.quick))
        self.inline_image=None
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
        for field in [self.iterations,self.regularization,*self.sigma,*self.optical.values()]:
            field.valueChanged.connect(self.refresh_message)
        for field in [self.scope,self.model,self.channel,self.engine,self.algorithm,self.images]:
            field.currentIndexChanged.connect(self.refresh_message)
        self.strict.toggled.connect(self.refresh_message)
        self.defaults=self.snapshot()
        self.channel.currentTextChanged.connect(self.switch)
        self.settings_page()
        self.refresh_message()

    def select_image(self,index):
        self.field=self.workspace.fields[index]
        self.pitch.setText(" x ".join(f"{v:g}" for v in self.field.spacing_um) if self.field.spacing_um else "Not set")

    def engine_changed(self,text):
        current=self.algorithm.currentText()
        with C.QSignalBlocker(self.algorithm):
            self.algorithm.clear()
            self.algorithm.addItems(algorithms_for(text))
            if self.algorithm.findText(current)>=0:
                self.algorithm.setCurrentText(current)
        self.algorithm_changed(self.algorithm.currentText())

    def algorithm_changed(self,text):
        self.iterations.setEnabled(text in ITERATIVE)
        replay=self.engine.currentText()==REPLAY
        self.reg_row.setEnabled(not replay and text in REGULARIZED)
        self.reg_row.setToolTip("Replay does not use regularization." if replay else "")
        self.output_heading.setText(REPLAY_LABELS[text] if replay else "Deconvolved")
        if replay:
            self.explanation.setText("FLASH 5.4.0 with DeconvolutionLab2 2.1.2 returned "+
                ("the input unchanged." if text==WIENER else "only the initial estimate.")+
                " For comparison only. Use Native Fourier for restoration.")
        elif text in (TM,WIENER):
            self.explanation.setText("Native regularized inverse filter. May produce negative values near edges.")
        elif text==RL and self.engine.currentText()==REFLECT:
            self.explanation.setText("Original channels are retained. Choose a channel to edit its settings.")
        else:
            self.explanation.setText("Fourier restoration uses periodic boundaries. Opposite edges can affect each other.")

    def snapshot(self):
        return dict(engine=self.engine.currentText(),algorithm=self.algorithm.currentText(),
                    iterations=self.iterations.value(),regularization=self.regularization.value(),
                    model=self.model.currentText(),scope=self.scope.currentText(),
                    match_flash=self.match_flash.isChecked(),pinhole_airy=self.pinhole.value(),
                    sigma=[w.value() for w in self.sigma],**{k:w.value() for k,w in self.optical.items()})

    def populate(self,cfg):
        self.engine.setCurrentText(cfg["engine"])
        self.algorithm.setCurrentText(cfg["algorithm"])
        self.iterations.setValue(cfg["iterations"])
        self.regularization.setValue(cfg["regularization"])
        self.model.setCurrentText(cfg["model"])
        self.scope.setCurrentText(cfg["scope"])
        self.match_flash.setChecked(cfg.get("match_flash",False))
        self.pinhole.setValue(cfg.get("pinhole_airy",1.))
        for w,value in zip(self.sigma,cfg["sigma"]):
            w.setValue(value)
        for key,w in self.optical.items():
            w.setValue(cfg[key])

    def switch(self,name):
        self.saved[self.active]=self.snapshot()
        if not self.channels[name].isChecked():
            if sum(w.isChecked() for w in self.channels.values())==1:
                self.channels[self.active].setChecked(False)
            self.channels[name].setChecked(True)
        self.active=name
        self.populate(self.saved.get(name,self.defaults))

    def select_all(self):
        for check in self.channels.values():
            check.setChecked(True)

    def copy_all(self):
        for name,check in self.channels.items():
            if check.isChecked():
                self.saved[name]=self.snapshot()
        self.status.setText(f"Copied {self.active} settings to selected channels. Check the emission wavelengths.")

    def refresh_message(self,*_):
        self.status.setText("Check the channel, pixel spacing and model before previewing.")
        self.inline_image=None
        image=self.field.channels[self.channel.currentText()]
        confocal=self.scope.currentText()=="Confocal"
        self.pinhole_label.setVisible(confocal)
        self.pinhole.setVisible(confocal)
        dims=" × ".join(map(str,reversed(flash_kernel_shape(image.shape))))
        self.match_flash.setText(f"Match FLASH to image ({dims})")
        auto=self.match_flash.isChecked()
        for key in ("width","depth"):
            field=self.optical[key]
            field.setVisible(not auto)
            field.parentWidget().layout().labelForField(field).setVisible(not auto)
        self.optical["depth"].setEnabled(self.dim==3)
        depth=len(image) if image.ndim==3 else 1
        if self.plane.maximum()!=depth or self.plane.minimum()!=1:
            with C.QSignalBlocker(self.plane):
                self.plane.setRange(1,depth)
                self.plane.setValue((depth+1)//2)
        self.draw_inline()

    def draw_inline(self,*_):
        if not hasattr(self,"inline_image"):
            return
        image=self.field.channels[self.channel.currentText()]
        index=self.plane.value()-1
        self.number.setText(f"Z {index+1} / {self.plane.maximum()}")
        limits=float(image.min()),float(image.max())
        paint_image(self.raw_thumb,image,index,limits,None)
        if self.inline_image is None:
            self.after_thumb.setText("Preview channel")
        else:
            paint_image(self.after_thumb,self.inline_image,index,limits,None)

    def vary(self):
        from .restoration_variations import Variations
        d=Variations(self)
        if d.exec_() and d.selected:
            self.populate(self.snapshot()|d.selected)
            self.status.setText("Variation selected. Preview the full field before running the batch.")
        d.deleteLater()

    def change_model(self,index):
        self.models.setCurrentIndex(int(index>0))
        self.optical["sample_ri"].setEnabled(index==2)

    def parameters(self,index=None):
        settings=self.snapshot()
        if index is not None:
            settings["model"]=self.model.itemText(index)
        return self.config(settings)

    def config(self,snapshot):
        cfg=snapshot.copy()
        if cfg["model"]==GAUSSIAN:
            for k in ("scope","match_flash","pinhole_airy",*self.optical):
                cfg.pop(k)
        else:
            cfg.pop("sigma")
            if cfg["scope"]!="Confocal":
                cfg.pop("pinhole_airy")
            if cfg["match_flash"]:
                cfg.pop("width")
                cfg.pop("depth")
        cfg["strict_nyquist"]=self.strict.isChecked()
        return cfg

    def build_preview(self):
        preview=W.QWidget()
        layout=W.QVBoxLayout(preview)
        self.lut=button("Grey LUT",self.toggle_lut)
        self.preview_channel=combo([])
        self.preview_channel.currentTextChanged.connect(self.display_channel)
        self.previous=button("Previous channel",lambda:self.move(-1))
        self.following=button("Next channel",lambda:self.move(1))
        self.pick=row(self.previous,self.preview_channel,self.following)
        layout.addWidget(self.pick)
        layout.addWidget(row(button("Large view",self.large_view),
                             button("Adjust Brightness/Contrast",self.contrast),self.lut))
        self.comparisons=W.QScrollArea()
        self.comparisons.setWidgetResizable(True)
        self.comparisons.setFrameShape(W.QFrame.NoFrame)
        layout.addWidget(self.comparisons,1)
        self.pairs={}
        self.depth=W.QLabel()
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.slice.valueChanged.connect(self.draw)
        layout.addWidget(row(self.slice,self.depth))
        self.pages.addWidget(preview)

    def build_pairs(self):
        panel=W.QWidget()
        layout=W.QVBoxLayout(panel)
        layout.setContentsMargins(0,0,0,0)
        self.pairs={}
        self.palettes={}
        self.base_ranges={}
        for name in self.plans:
            if len(self.plans)>1:
                layout.addWidget(heading(name))
            grid=W.QGridLayout()
            grid.setRowStretch(1,1)
            layout.addLayout(grid,1)
            pair=(W.QLabel(),W.QLabel())
            plan=self.plans[name]
            title=REPLAY_LABELS[plan["algorithm"]] if plan["engine"]==REPLAY else "Deconvolved"
            for i,(title,view) in enumerate(zip(("Raw",title),pair)):
                grid.addWidget(heading(title),0,i)
                view.setAlignment(C.Qt.AlignCenter)
                view.setStyleSheet("background:black;")
                view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
                view.setMinimumHeight(110)
                grid.addWidget(view,1,i)
                grid.setColumnStretch(i,1)
            self.pairs[name]=pair
            source=self.field.channels[name]
            low,high=float(source.min()),float(source.max())
            self.base_ranges[name]=(low,high) if low<high else None
            channels=(self.workspace.configuration or {}).get("channels",{})
            rgb=G.QColor(channels.get(name,{}).get("color","Gray"))
            self.palettes[name]=None
            if rgb.isValid() and len(set(rgb.getRgb()[:3]))>1:
                self.palettes[name]=(np.arange(256)[:,None]*np.array(rgb.getRgb()[:3])/255).astype(np.uint8)
        self.comparisons.setWidget(panel)
        self.lut.setEnabled(any(p is not None for p in self.palettes.values()))
        self.grey=not self.lut.isEnabled()

    def settings_page(self):
        for child in (self.enlarged,self.limits):
            if child:
                child.hide()
        self.stage.setText("Deconvolution settings")
        self.pages.setCurrentIndex(0)
        C.QTimer.singleShot(0,self.draw_inline)
        self.status.setText("Check the channel, pixel spacing and model before previewing.")
        self.preview.show()
        self.back.hide()
        self.run_button.hide()

    def start(self,batch,inline=False):
        if self.worker is not None:
            return
        self.batch=batch
        self.inline=inline
        self.stopping=False
        if not batch:
            self.saved[self.active]=self.snapshot()
            self.plans={k:self.config(self.saved.get(k,self.defaults)) for k,w in self.channels.items() if w.isChecked()}
            if inline:
                self.plans={self.active:self.config(self.saved[self.active])}
            if not self.plans:
                self.status.setText("Select at least one channel to deconvolve.")
                return
            self.name=self.active if self.active in self.plans else next(iter(self.plans))
            self.settings=dict(self.plans[self.name],reuse_cache=self.reuse.isChecked())
            if len(self.plans)>1:
                self.settings["restoration_channels"]=self.plans
            for name in self.plans:
                output=output_name(name,self.plans[name])
                if any(output in field.channels for field in self.workspace.fields):
                    self.status.setText(f"{output} already exists. Choose another source channel.")
                    return
            self.cache={k:v for k,v in self.cache.items() if k[0]==id(self.field) and k[1] in self.plans
                        and k[2]==json.dumps(self.plans[k[1]],sort_keys=True)}
        fields=self.workspace.fields if batch else [self.field]
        self.status.setText("Restoring fields..." if batch else "Restoring current field...")
        self.progress.setRange(0,len(fields)*len(self.plans))
        self.progress.setValue(0)
        self.progress.show()
        for w in (self.pages,self.preview,self.back,self.run_button):
            w.setEnabled(False)
        self.worker=RestoreWorker(self,fields,self.plans,self.cache if self.reuse.isChecked() else None)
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
        if self.inline:
            self.inline_image=job.prepared[0].channels[output_name(self.active,self.plans[self.active])]
            self.draw_inline()
            self.status.setText(" ".join(job.warnings) or f"Preview complete for {self.active}.")
            return
        self.preview_field=job.prepared[0]
        self.display.clear()
        self.preview_name=None
        self.warnings=job.warnings
        with C.QSignalBlocker(self.preview_channel):
            self.preview_channel.clear()
            self.preview_channel.addItems(list(self.plans))
            self.preview_channel.setCurrentText(self.name)
        self.pick.setVisible(len(self.plans)>1)
        self.build_pairs()
        self.pages.setCurrentIndex(1)
        self.back.show()
        self.run_button.show()
        self.preview.hide()
        self.display_channel(self.name)

    def move(self,step):
        self.preview_channel.setCurrentIndex(self.preview_channel.currentIndex()+step)

    def display_channel(self,name):
        if not name:
            return
        if self.preview_name:
            self.display[self.preview_name]=(self.source_range,self.display_range)
        self.input=self.field.channels[name]
        self.output=self.preview_field.channels[output_name(name,self.plans[name])]
        self.previous.setEnabled(self.preview_channel.currentIndex()>0)
        self.following.setEnabled(self.preview_channel.currentIndex()<len(self.plans)-1)
        self.raw,self.rendered=self.pairs[name]
        self.palette=self.palettes[name]
        self.source_range,self.display_range=self.display.get(name,(self.base_ranges[name],)*2)
        self.comparisons.ensureWidgetVisible(self.raw)
        self.stage.setText(f"Deconvolution preview - {name} - {self.field.image} / {self.field.subject}")
        with C.QSignalBlocker(self.slice):
            self.slice.setRange(1,len(self.input) if self.dim==3 else 1)
            if self.preview_name is None:
                self.slice.setValue((self.slice.maximum()+1)//2)
        self.preview_name=name
        if self.limits is not None:
            self.limits.refresh()
        cfg=self.plans[name]
        text=f"{cfg['model']} / {cfg['algorithm']}"
        if cfg["algorithm"] in ITERATIVE:
            text+=f" / {cfg['iterations']} iterations"
        if cfg["engine"]==REPLAY:
            text=f"FLASH 5.4.0 replay / {cfg['algorithm']} / {REPLAY_LABELS[cfg['algorithm']]} only"
        elif cfg["algorithm"] in REGULARIZED:
            text+=f" / regularization {cfg['regularization']:.3f}"
        count=len(self.plans)
        text+=f". Add {count} output "+("channel" if count==1 else "channels")+f" to {len(self.workspace.fields)} fields."
        self.status.setText(text+" "+" ".join(self.warnings))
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
        if self.preview_name is None or self.pages.currentIndex()!=1:
            return
        self.depth.setText(f"Z  {self.slice.value()} / {self.slice.maximum()}")
        self.lut.setText("Channel LUT" if self.grey and self.lut.isEnabled() else "Grey LUT")
        self.display[self.preview_name]=(self.source_range,self.display_range)
        index=self.slice.value()-1
        for name,(left,right) in self.pairs.items():
            limits=self.display.get(name,(self.base_ranges[name],)*2)
            palette=None if self.grey else self.palettes[name]
            paint_image(left,self.field.channels[name],index,limits[0],palette)
            paint_image(right,self.preview_field.channels[output_name(name,self.plans[name])],index,limits[1],palette)
        if self.enlarged is not None and self.enlarged.isVisible():
            self.enlarged.sync()
            palette=None if self.grey else self.palette
            paint_image(self.enlarged.raw,self.input,index,self.source_range,palette)
            paint_image(self.enlarged.result,self.output,index,self.display_range,palette)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.draw_inline()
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

"""Workspace wizard for spectral decontamination, parameter sweeps and review."""
import json
from pathlib import Path
import numpy as np
from qtpy import QtCore as Q, QtWidgets as W

from . import spectral as sp, spectral_io as io
from .editor import button, combo, heading, note, row
from .spectral_variations import SpectralVariations, pixmap, projection


HELP = {
    sp.SAT:"Check for saturation in the selected channels.",
    sp.LINEAR:"Estimate bleed-through in quiet pixels and subtract the fitted contribution.",
    sp.GLOBAL:"Estimate one autofluorescence ratio for the field.",
    sp.LOCAL:"Fit autofluorescence within a moving window.",
    sp.GATE:"Keep high corrected signal with quiet contaminant channels.",
    sp.THRESHOLD:"Threshold the corrected target by intensity percentile.",
    sp.SIZE:"Remove connected components outside the voxel range.",
    sp.HARD:"Flag the brightest contaminant pixels for removal.",
    sp.CORR:"Flag local patterns shared with autofluorescence.",
    sp.VETO:"Remove flagged pixels from the mask.",
    sp.FULL:"Fit local autofluorescence and bleed-through together.",
    sp.ENVELOPE:"Remove residual signal predicted by the dominant contaminant.",
    sp.ROC:"Choose a threshold using controls and experimental images."
}


class Worker(Q.QThread):
    def __init__(self,parent):
        super().__init__(parent)
        self.fields = parent.fields
        self.cfg = dict(parent.cfg)
        self.error = ""

    def run(self):
        try:
            self.states = sp.run_spectral(self.fields,self.cfg,cancel=self.isInterruptionRequested)
            self.result = sp.prepare(self.states,self.cfg)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


def numbered(value,low=0,high=100):
    box = W.QSpinBox() if type(value)==int else W.QDoubleSpinBox()
    if isinstance(box,W.QDoubleSpinBox):
        box.setDecimals(4)
        box.setSingleStep(.01 if high==1 else 1.)
    box.setRange(low,high)
    box.setValue(value)
    box.setKeyboardTracking(False)
    return box


def group(title,layout):
    box = W.QGroupBox(title)
    box.setLayout(layout)
    return box


def selected(items,text):
    widget = combo(items)
    widget.setCurrentText(text)
    return widget


class SpectralDialog(W.QDialog):
    def __init__(self,workspace):
        super().__init__(workspace)
        self.saved = io.saved_settings(getattr(workspace,"project_root",None))
        self.fields = list(workspace.fields)
        self.names = list(self.fields[0].channels)
        target = workspace.signal.currentText()
        self.cfg = sp.defaults(self.fields,target if target in self.names else None)
        self.index = max(0,workspace.field.currentIndex())
        self.prepared,self.settings = [],{}
        self.worker = None
        self.use_grid = True
        self.crop_mode = 0
        self.destination = ""
        self.setWindowTitle("Spectral Decontamination")
        self.resize(1010,690)
        root = W.QVBoxLayout(self)
        self.title = heading("Spectral Decontamination (Experimental)")
        self.track = W.QLabel()
        self.track.setWordWrap(True)
        root.addWidget(self.title)
        root.addWidget(self.track)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        root.addWidget(self.scroll,1)
        self.status = note("")
        root.addWidget(self.status)
        self.next = button("Next",self.advance,True)
        self.back = button("Back",self.previous)
        self.save = button("Save as preset…",self.save_preset)
        self.cancel = button("Cancel",self.reject)
        footer = W.QHBoxLayout()
        footer.addWidget(self.save)
        footer.addStretch()
        for b in (self.back,self.cancel,self.next):
            b.setMinimumWidth(92)
            b.setAutoDefault(False)
            footer.addWidget(b)
        root.addLayout(footer)
        self.render("Setup")

    def steps(self):
        pages = ["Setup","Conditions","Correction stack"]
        if set(self.cfg["stack"]) & {sp.FULL,sp.ENVELOPE,sp.ROC}:
            pages.append("Expert settings")
        if self.cfg["stack"]:
            pages.append("Parameter variations")
        return pages+["Preview","Run"]

    def render(self,page):
        self.page = page
        pages = self.steps()
        self.track.setText(" &nbsp; › &nbsp; ".join(
            f"<b>{i}  {p}</b>" if page==p else f"{i}  {p}" for i,p in enumerate(pages,1)))
        self.status.clear()
        self.back.setEnabled(page!="Setup")
        self.next.setText({"Preview":"Run spectral batch","Run":"Apply"}.get(page,"Next"))
        body = W.QWidget()
        self.layout_body = W.QVBoxLayout(body)
        self.layout_body.setContentsMargins(4,6,8,6)
        self.add = self.layout_body.addWidget
        getattr(self,"show_"+page.lower().replace(" ","_"))()
        self.layout_body.addStretch()
        old = self.scroll.takeWidget()
        if old:
            old.hide()
            old.deleteLater()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().setValue(0)

    def previous(self):
        pages = self.steps()
        if self.page=="Preview":
            self.worker = None
        self.render(pages[pages.index(self.page)-1])

    def reject(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.requestInterruption()
            self.status.setText("Stopping after the current correction…")
            return
        super().reject()

    def advance(self):
        try:
            if self.page=="Setup":
                sp.validate(self.fields,self.cfg,0)
            elif self.page=="Conditions":
                sp.validate(self.fields,self.cfg,1)
                if not self.cfg["stack"] and self.cfg["goal"]!="score":
                    self.cfg["stack"] = list(sp.PRESETS[sp.recommended(self.cfg)])
            elif self.page=="Parameter variations" and self.sweep.isChecked():
                self.variations = SpectralVariations(self,self.fields,self.index,self.cfg,self.region())
                self.variations.finished.connect(self.chosen)
                self.variations.open()
                return
            elif self.page=="Run":
                fields,settings = self.worker.result
                if not self.destination and self.cfg["write_maps"] and sp.FULL in self.cfg["stack"]:
                    raise ValueError("Choose a new run folder for the requested coefficient maps.")
                if self.destination:
                    io.export_run(self.destination,self.worker.states,settings)
                self.prepared,self.settings = fields,settings
                self.accept()
                return
            else:
                sp.validate(self.fields,self.cfg)
            pages = self.steps()
            target = pages[pages.index(self.page)+1]
            if target=="Preview":
                self.compute()
            else:
                self.render(target)
        except (ValueError,OSError,TypeError,OverflowError) as exc:
            self.status.setText(str(exc))

    def chosen(self,code):
        if code and self.variations.choice:
            self.cfg = self.variations.choice
            self.compute()

    def compute(self):
        self.worker = Worker(self)
        self.worker.finished.connect(self.processed)
        self.status.setText(f"Correcting {len(self.fields)} fields for review…")
        for w in (self.next,self.back,self.save,self.scroll):
            w.setEnabled(False)
        self.worker.start()

    def processed(self):
        for w in (self.next,self.back,self.save,self.scroll):
            w.setEnabled(True)
        if self.worker.isInterruptionRequested() or self.worker.error=="Cancelled":
            super().reject()
        elif self.worker.error:
            self.status.setText(self.worker.error)
        else:
            self.render("Preview")

    def save_preset(self):
        path = W.QFileDialog.getSaveFileName(self,"Save as preset","spectral.json","JSON (*.json)")[0]
        if path:
            try:
                data = io.preset(self.cfg,self.names,Path(path).stem)
                Path(path).write_text(json.dumps(data,indent=2),encoding="utf8")
                self.status.setText(f"Saved {path}")
            except (ValueError,OSError) as exc:
                self.status.setText(str(exc))

    def load_preset(self,path=None):
        if not path:
            path = W.QFileDialog.getOpenFileName(self,"Load from run or preset","","Spectral settings (*.json *.jsonl)")[0]
        if path:
            try:
                self.cfg = io.read_settings(path,self.fields)
                self.render("Setup")
                self.status.setText(f"Loaded {Path(path).name}. Check the channel roles.")
            except (KeyError,AttributeError,TypeError,ValueError,OSError,OverflowError) as exc:
                self.status.setText(f"Cannot load preset. {exc}")

    def stock(self,title):
        if title in self.saved:
            self.load_preset(self.saved[title])
        elif title in sp.STOCK:
            goal,stack = sp.STOCK[title]
            self.cfg.update(goal=goal,stack=list(stack),expert=sp.FULL in stack,size_min=50 if stack else 1)
            self.render("Setup")
            self.library.blockSignals(True)
            self.library.setCurrentText(title)
            self.library.blockSignals(False)
            self.status.setText(f"Loaded {title}. Check the channel roles.")

    def show_setup(self):
        library = combo(["Choose a preset…",*sp.STOCK,*self.saved])
        library.currentTextChanged.connect(self.stock)
        self.library = library
        self.add(row(library,button("Load from run…",self.load_preset)))
        self.add(heading("Goal"))
        goals = W.QGridLayout()
        self.goals = {}
        self.goal_group = W.QButtonGroup(self)
        for i,(key,title) in enumerate(sp.GOALS.items()):
            radio = W.QRadioButton(title)
            self.goal_group.addButton(radio)
            radio.setChecked(self.cfg["goal"]==key)
            radio.clicked.connect(self.status.clear)
            radio.clicked.connect(lambda _,k=key:self.cfg.update(goal=k))
            self.goals[key] = radio
            card = W.QVBoxLayout()
            card.addWidget(radio)
            card.addWidget(note(("Write a corrected stack","Write a binary cleaned mask",
                                  "Score existing object maps","Measure cleaned signal only")[i]))
            goals.addWidget(group("",card),0,i)
            goals.setColumnStretch(i,1)
        self.layout_body.addLayout(goals)
        self.target = selected(self.names,self.cfg["target"])
        self.target.currentTextChanged.connect(self.status.clear)
        self.target.currentTextChanged.connect(lambda text:self.cfg.update(target=text))
        self.add(row(W.QLabel("Target channel"),self.target))
        self.roles = {}
        boxes = []
        for role,title in zip(io.ROLES,("Bleed-through","Autofluorescence","Excluded")):
            layout = W.QVBoxLayout()
            for name in self.names:
                check = W.QCheckBox(name)
                check.setChecked(name in self.cfg[role])
                self.roles[role,name] = check
                check.toggled.connect(self.status.clear)
                check.toggled.connect(lambda _,k=role:self.cfg.update({k:[n for n in self.names if self.roles[k,n].isChecked()]}))
                layout.addWidget(check)
            boxes.append(group(title,layout))
        self.add(row(*boxes))
        self.add(note("Keep the target separate. A contaminant can contribute both bleed-through and autofluorescence."))

    def show_conditions(self):
        self.add(heading("Assign conditions"))
        self.add(row(button("Use workspace",lambda:self.assign([f.condition for f in self.fields])),
                     button("Use file…",self.file_conditions),
                     button("Infer from names",lambda:self.assign([io.infer(f.subject) for f in self.fields]))))
        self.add(note("Edit the condition for each subject here. These assignments apply to spectral calibration only."))
        self.edits = {}
        form = W.QFormLayout()
        for f,c in zip(self.fields,self.cfg["conditions"]):
            if f.subject in self.edits:
                continue
            edit = W.QLineEdit(c)
            self.edits[f.subject] = edit
            form.addRow(f.subject,edit)
            edit.editingFinished.connect(self.manual)
        self.role_panel = W.QWidget()
        layout = W.QVBoxLayout(self.role_panel)
        layout.setContentsMargins(0,0,0,0)
        self.condition_roles()
        self.add(row(group("Subjects",form),self.role_panel))

    def file_conditions(self):
        path = W.QFileDialog.getOpenFileName(self,"Use conditions file","","CSV (*.csv)")[0]
        if path:
            try:
                self.assign(io.assignments(path,self.fields))
            except (OSError,ValueError) as exc:
                self.status.setText(str(exc))

    def assign(self,values):
        self.cfg["conditions"] = values
        for f,v in zip(self.fields,values):
            self.edits[f.subject].setText(v)
        self.condition_roles(True)

    def manual(self):
        values = [self.edits[f.subject].text().strip() for f in self.fields]
        if values!=self.cfg["conditions"]:
            self.assign(values)

    def condition_roles(self,reset=False):
        layout = self.role_panel.layout()
        if layout.count():
            layout.takeAt(0).widget().deleteLater()
        names = list(dict.fromkeys(self.cfg["conditions"]))
        if reset:
            self.cfg.update(controls=names[:1],experimental=names[1:])
        form = W.QFormLayout()
        self.assignments = {}
        for name in names:
            current = ("Control" if name in self.cfg["controls"] else "Experimental"
                       if name in self.cfg["experimental"] else "Ignore")
            choice = selected(["Control","Experimental","Ignore"],current)
            choice.setMinimumContentsLength(14)
            self.assignments[name] = choice
            form.addRow(name,choice)
            choice.currentTextChanged.connect(self.update_roles)
        layout.addWidget(group("Condition roles",form))

    def update_roles(self):
        self.status.clear()
        for key,title in (("controls","Control"),("experimental","Experimental")):
            self.cfg[key] = [n for n,w in self.assignments.items() if w.currentText()==title]

    def show_correction_stack(self):
        self.add(heading("Correction stack"))
        self.expert = W.QCheckBox("Expert mode")
        self.expert.setChecked(self.cfg["expert"])
        self.expert.toggled.connect(self.toggle_expert)
        self.preset = combo(["Custom",*sp.PRESETS])
        for title,keys in sp.PRESETS.items():
            if keys==self.cfg["stack"]:
                self.preset.setCurrentText(title)
        self.preset.currentTextChanged.connect(self.set_stack)
        self.add(row(W.QLabel("Preset"),self.preset,self.expert))
        self.add(note("Features run in order. Each step offers the corrections available for your channels and previous steps."))
        self.slots = []
        grid = W.QGridLayout()
        grid.setColumnStretch(1,2)
        grid.setColumnStretch(2,3)
        keys = self.cfg["stack"]
        for i in range(max(5,len(keys)+1)):
            options = sp.available(self.cfg,keys[:i])
            slot = combo(["None",*[sp.FEATURES[k] for k in options]])
            slot.setEnabled(i<=len(keys))
            key = keys[i] if i<len(keys) else ""
            if key:
                if key not in options:
                    slot.addItem(sp.FEATURES[key])
                slot.setCurrentText(sp.FEATURES[key])
            slot.currentTextChanged.connect(lambda t,index=i:self.change(index,t))
            grid.addWidget(W.QLabel(f"Feature {i+1}"),i,0)
            grid.addWidget(slot,i,1)
            grid.addWidget(note(HELP.get(key,"")),i,2)
            self.slots.append(slot)
        self.layout_body.addLayout(grid)
        self.numbers = {}
        form = W.QFormLayout()
        if sp.LINEAR in keys:
            self.param(form,"strength","Subtraction strength")
            self.param(form,"fit_percentile","Unmixing fit percentile")
        if sp.THRESHOLD in keys:
            self.param(form,"mask_percentile","Mask threshold percentile")
        if sp.SIZE in keys:
            self.param(form,"size_min","Minimum size (voxels)",1,1000000000)
            self.param(form,"size_max","Maximum size (0 for unlimited)",0,1000000000)
        if set(keys)&{sp.LOCAL,sp.GLOBAL} and sp.FULL not in keys:
            self.param(form,"af_quiet_percentile","Quiet target percentile")
            if sp.LOCAL in keys:
                self.param(form,"af_window_radius","Local window radius",1,1000)
        if form.rowCount():
            self.add(group("Parameters",form))

    def param(self,form,key,label,low=0,high=100):
        box = numbered(self.cfg[key],low,high)
        box.valueChanged.connect(lambda v:self.cfg.update({key:v}))
        self.numbers[key] = box
        form.addRow(label,box)

    def toggle_expert(self,on):
        self.cfg["expert"] = on
        self.render(self.page)

    def set_stack(self,title):
        if title in sp.PRESETS:
            self.cfg["stack"] = list(sp.PRESETS[title])
            if title=="Expert":
                self.cfg["expert"] = True
            self.render(self.page)

    def change(self,i,title):
        keys = self.cfg["stack"]
        stack = keys[:i]
        if title!="None":
            stack.append(next(k for k,v in sp.FEATURES.items() if v==title))
            for key in keys[i+1:]:
                if key in sp.available(self.cfg,stack):
                    stack.append(key)
        self.cfg["stack"] = stack
        self.render(self.page)

    def show_expert_settings(self):
        self.numbers = {}
        keys = self.cfg["stack"]
        if sp.FULL in keys:
            form = W.QFormLayout()
            self.param(form,"af_window_radius","Local window radius",1,1000)
            self.param(form,"af_quiet_percentile","Quiet target percentile")
            self.param(form,"source_quiet_percentile","Source quiet percentile")
            self.param(form,"source_bright_percentile","Source bright percentile")
            self.param(form,"min_local_fit_pixels","Minimum local fit pixels",1,10000000)
            self.param(form,"min_bleed_fit_pixels","Minimum bleed fit pixels",1,10000000)
            self.maps = W.QCheckBox("Write per-pixel coefficient maps")
            self.maps.setChecked(self.cfg["write_maps"])
            self.maps.toggled.connect(lambda on:self.cfg.update(write_maps=on))
            form.addRow(self.maps)
            self.add(group("Full forward model",form))
        if sp.ENVELOPE in keys:
            form = W.QFormLayout()
            self.param(form,"dominant_percentile","Dominant contaminant percentile")
            self.param(form,"envelope_percentile","Envelope percentile")
            self.param(form,"bin_count","Envelope bin count",4,65536)
            self.param(form,"min_bin_pixels","Minimum pixels per bin",2,10000000)
            self.add(group("Envelope correction",form))
        if sp.ROC in keys:
            form = W.QFormLayout()
            self.metric = selected(sp.METRICS,self.cfg["metric"])
            self.metric.currentTextChanged.connect(self.calibration)
            form.addRow("Calibration metric",self.metric)
            self.param(form,"roc_fpr","Allowed control false-positive rate",0,1)
            for k in ("min","max","step"):
                self.param(form,"threshold_"+k,"Threshold grid "+k,0,65535)
            self.param(form,"target_min_threshold","Minimum target for ratio",0,65535)
            self.add(group("ROC threshold search",form))

    def calibration(self,metric):
        self.cfg["metric"] = metric
        keys = ["threshold_min","threshold_max","threshold_step"]
        if metric==sp.METRICS[-1] and [self.cfg[k] for k in keys]==[0.,65535.,512.]:
            for k,v in zip(keys,(1.,10.,.25)):
                self.numbers[k].setValue(v)

    def show_parameter_variations(self):
        self.add(heading("Parameter variations"))
        self.sweep = W.QCheckBox("Open the parameter sweep grid")
        self.sweep.setChecked(self.use_grid)
        self.sweep.toggled.connect(lambda on:setattr(self,"use_grid",on))
        self.add(self.sweep)
        self.add(note("Compare candidate settings on one field. Click a corrected image to carry its settings into the batch preview."))
        form = W.QFormLayout()
        self.preview_field = combo([f"{f.image}  ·  {f.subject}  ·  {f.region}" for f in self.fields])
        self.preview_field.setCurrentIndex(self.index)
        self.preview_field.currentIndexChanged.connect(self.set_field)
        form.addRow("Preview image",self.preview_field)
        self.crop = combo(["Centred 256 × 256 (fast)","Full image","Custom rectangle…"])
        self.crop.setCurrentIndex(self.crop_mode)
        form.addRow("Preview region",self.crop)
        self.bounds = [numbered(0,0,1000000) for _ in range(4)]
        self.rectangle = row(*(row(W.QLabel(n),w) for n,w in zip(("X","Y","Width","Height"),self.bounds)))
        self.set_field(self.index)
        self.rectangle.setVisible(self.crop_mode==2)
        self.crop.currentIndexChanged.connect(self.show_crop)
        form.addRow(self.rectangle)
        box = group("Preview",form)
        box.setEnabled(self.use_grid)
        self.sweep.toggled.connect(box.setEnabled)
        self.add(box)
        self.add(note("The selected rectangle applies to the sweep only. Final measurements use the whole field."))

    def set_field(self,index):
        self.index = index
        h,w = self.fields[index].channels[self.cfg["target"]].shape[-2:]
        for widget,v in zip(self.bounds,(0,0,w,h)):
            widget.setValue(v)

    def show_crop(self,index):
        self.crop_mode = index
        self.rectangle.setVisible(index==2)

    def region(self):
        if self.crop_mode==1:
            return None
        if self.crop_mode==2:
            return tuple(w.value() for w in self.bounds)
        h,w = self.fields[self.index].channels[self.cfg["target"]].shape[-2:]
        return max(0,(w-256)//2),max(0,(h-256)//2),min(w,256),min(h,256)

    def show_preview(self):
        self.add(heading("Preview"))
        self.add(note("Maximum projections of representative fields. Green marks the final mask. Go back to adjust the corrections."))
        grid = W.QGridLayout()
        for col,name in enumerate(("Image","Raw target","Bleed-through","Autofluorescence","Corrected target","Final overlay","Metrics")):
            label = W.QLabel(f"<b>{name}</b>")
            grid.addWidget(label,0,col)
        i = 1
        for condition,states in sp.preview_groups(self.worker.states,self.cfg):
            label = W.QLabel(condition)
            label.setProperty("heading",True)
            grid.addWidget(label,i,0,1,7)
            i += 1
            for s in states:
                grid.addWidget(W.QLabel(f"{s.source.image}\n{s.source.subject}"),i,0)
                corrected = s.corrected if s.corrected is not None else s.target
                kept = s.maps.get("cleaned-objects")
                mask = kept>0 if kept is not None else s.mask
                views = (s.target,np.maximum.reduce(s.bleed) if s.bleed else None,
                         np.maximum.reduce(s.auto) if s.auto else None,s.corrected,corrected)
                for col,a in enumerate(views,1):
                    image = W.QLabel("—")
                    image.setAlignment(Q.Qt.AlignCenter)
                    if a is not None:
                        image.setPixmap(pixmap(projection(a,mask if col==5 else None),98,96))
                    grid.addWidget(image,i,col)
                m = s.metrics
                lines = [f"Positive  {m['positive_fraction']:.1%}",f"Mean  {m['corrected_mean']:.2f}"]
                if "saturated_fraction" in m:
                    lines.append(f"Saturated  {m['saturated_fraction']:.1%}")
                if "threshold" in m:
                    lines.append(f"Threshold  {m['threshold']:.3g}")
                if s.scores:
                    lines.append(f"Kept  {m['objects_kept']} / {m['objects_total']}")
                grid.addWidget(W.QLabel("\n".join(lines)),i,6)
                i += 1
        self.layout_body.addLayout(grid)

    def show_run(self):
        _,settings = self.worker.result
        self.add(heading(f"{sp.GOALS[self.cfg['goal']]}  ·  {len(self.fields)} fields"))
        records = settings["results"]
        metrics,objects = [],[]
        for r in records:
            info = dict(Image=r["image"],Subject=r["subject"],Condition=r["condition"],Frame=r["frame"])
            metrics.append({**info,**r["metrics"]})
            objects.extend({**info,"Label":score["Label"],"Keep":score["Keep"],"Score":score["Score"],
                            "Reasons":score["Reasons"],**score} for score in r["scores"])
        self.tabs = W.QTabWidget()
        for title,rows in (("Field measurements",metrics),("Object scores",objects)):
            if not rows:
                continue
            table = W.QTableWidget(len(rows),len(rows[0]))
            table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
            table.setHorizontalHeaderLabels([k.replace("_"," ") for k in rows[0]])
            for i,record in enumerate(rows):
                for j,v in enumerate(record.values()):
                    text = f"{v:.5g}" if isinstance(v,float) else "" if v is None else str(v)
                    table.setItem(i,j,W.QTableWidgetItem(text))
            table.resizeColumnsToContents()
            self.tabs.addTab(table,title)
        self.tabs.setMinimumHeight(185)
        self.add(self.tabs,1)
        self.add(note("Apply keeps the original channels. Choose a new run folder to save measurements, settings and any output images."))
        self.path = W.QLineEdit(self.destination)
        self.path.setPlaceholderText("Optional new run folder")
        self.path.textChanged.connect(lambda text:setattr(self,"destination",text.strip()))
        if self.cfg["write_maps"] and sp.FULL in self.cfg["stack"]:
            self.add(note("Choose a new run folder to keep the requested coefficient maps."))
        self.add(row(self.path,button("Choose folder…",self.choose_folder)))

    def choose_folder(self):
        path = W.QFileDialog.getExistingDirectory(self,"Parent folder")
        if path:
            self.path.setText(str(Path(path)/"Spectral Decontamination"))

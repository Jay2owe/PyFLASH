"""Spectral parameter sweep and synchronized quantitative merge previews."""
from dataclasses import replace
from itertools import product

import numpy as np
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from . import spectral as sp
from .editor import button, note, row
from .spectral_models import percentile


PARAMETERS = {
    "strength": ("Subtraction strength", "0.5, 1, 1.5", [sp.LINEAR]),
    "fit_percentile": ("Unmixing fit percentile", "25, 50, 75", [sp.LINEAR]),
    "af_mode": ("Autofluorescence mode", "global, local", [sp.GLOBAL,sp.LOCAL]),
    "af_window_radius": ("AF window radius", "1, 2, 4", [sp.LOCAL,sp.FULL]),
    "af_quiet_percentile": ("AF quiet percentile", "75, 85, 95", [sp.LOCAL,sp.GLOBAL,sp.FULL]),
    "mask_percentile": ("Mask threshold percentile", "80, 90, 95", [sp.THRESHOLD]),
    "roc_fpr": ("Allowed false-positive rate", "0.01, 0.05, 0.1", [sp.ROC]),
    "size_min": ("Min size (voxels)", "1, 10, 50", [sp.SIZE]),
    "size_max": ("Max size (voxels)", "0, 500, 2000", [sp.SIZE]),
}
PALETTE = ((1,0,1),(1,0,0),(1,1,0),(0,1,1),(0,0,1))


def pixmap(rgb, width, height):
    a = np.ascontiguousarray(rgb,dtype=np.uint8)
    image = G.QImage(a.data,a.shape[1],a.shape[0],a.strides[0],G.QImage.Format_RGB888)
    return G.QPixmap.fromImage(image.copy()).scaled(width,height,Q.Qt.KeepAspectRatio,Q.Qt.SmoothTransformation)


def scale(array, reference):
    high = percentile(reference,99.5) or max(1,float(reference.max()))
    return np.floor(np.clip(array.astype(float)*255/high,0,255)+.5)


def merge(s, z, before=False):
    def plane(a):
        return a[z] if a.ndim==3 else a
    target = s.target if before or s.corrected is None else s.corrected
    out = scale(plane(target),s.target)[...,None]*np.array([0,1,0])
    for i,source in enumerate(s.contaminants):
        out += scale(plane(source),source)[...,None]*np.array(PALETTE[i%len(PALETTE)])
    return out.clip(0,255).astype(np.uint8)


def projection(a, mask=None):
    plane = a.max(axis=0) if a.ndim==3 else a
    grey = scale(plane,plane).astype(np.uint8)
    rgb = np.repeat(grey[...,None],3,axis=2)
    if mask is not None:
        use = mask.any(axis=0) if mask.ndim==3 else mask
        g = grey[use].astype(int)
        rgb[use] = np.column_stack([g//3,np.minimum(255,g//2+140),g//3])
    return rgb


def crop(field, region):
    if region is None:
        return field
    h,w = next(iter(field.channels.values())).shape[-2:]
    x,y,width,height = region
    if width<=0 or height<=0 or x<0 or y<0 or x+width>w or y+height>h:
        raise ValueError("Choose a rectangle inside the preview image.")
    box = (...,slice(y,y+height),slice(x,x+width))
    return replace(field,channels={k:v[box] for k,v in field.channels.items()},
                   labels=None if field.labels is None else field.labels[box],roi=None)


def combinations(base, chosen):
    values = {}
    count = 1
    for key,text in chosen.items():
        tokens = list(dict.fromkeys(t.strip() for t in text.split(",") if t.strip()))
        if not tokens:
            raise ValueError("Enter values for each selected parameter.")
        if key=="af_mode":
            if set(tokens)-{"local","global"}:
                raise ValueError("Choose global, local or both.")
            values[key] = tokens
        else:
            numbers = [type(base[key])(v) for v in tokens]
            if not np.isfinite(numbers).all() or min(numbers)<0:
                raise ValueError("Use finite nonnegative parameter values.")
            values[key] = list(dict.fromkeys(numbers))
        count *= len(values[key])
        if count>400:
            raise ValueError("Reduce the sweep to at most 400 variations.")
    options = []
    seen = set()
    for selection in product(*values.values()):
        changes = dict(zip(values,selection))
        stack = list(base["stack"])
        if "af_mode" in changes:
            mode = sp.LOCAL if changes["af_mode"]=="local" else sp.GLOBAL
            stack = list(dict.fromkeys(mode if k in (sp.LOCAL,sp.GLOBAL) else k for k in stack))
        active = {k:v for k,v in changes.items() if set(stack).intersection(PARAMETERS[k][2])}
        key = tuple(active.items())
        if key in seen:
            continue
        seen.add(key)
        candidate = dict(base,stack=stack,**{k:v for k,v in active.items() if k!="af_mode"})
        if candidate["size_max"] and candidate["size_min"]>candidate["size_max"]:
            continue
        if any(k.endswith("percentile") and v>100 for k,v in candidate.items()):
            continue
        if candidate["size_min"]<1 or candidate["af_window_radius"]<1 or candidate["roc_fpr"]>1:
            continue
        label = "\n".join(f"{PARAMETERS[k][0]}  {v}" for k,v in active.items())
        options.append((candidate,label or "Current settings"))
    return options


class SpectralVariations(W.QDialog):
    def __init__(self,parent,fields,index,base,region):
        super().__init__(parent)
        self.setWindowTitle("Spectral Decontamination - Parameter variations")
        self.resize(910,650)
        self.base = base
        self.choice = None
        self.index = index
        self.fields = list(fields)
        self.fields[index] = crop(fields[index],region)
        self.preview = self.fields[index]
        self.raw = sp._start(self.preview,base,base["conditions"][index])
        root = W.QVBoxLayout(self)
        self.pages = W.QStackedWidget()
        root.addWidget(self.pages,1)
        editor = W.QWidget()
        self.pages.addWidget(editor)
        form = W.QFormLayout(editor)
        form.addRow(note("Tick the parameters to sweep and enter comma-separated values. The first tile is the uncorrected merge. Click a corrected merge to use its settings."))
        self.axes = {}
        self.status = note("")
        self.generate = button("Generate grid",self.build,True)
        for key,(title,text,steps) in PARAMETERS.items():
            if not set(steps).intersection(base["stack"]) and not (key=="af_window_radius" and sp.GLOBAL in base["stack"]):
                continue
            check = W.QCheckBox(title)
            field = W.QLineEdit(text)
            check.setChecked(not self.axes)
            field.setEnabled(check.isChecked())
            check.toggled.connect(field.setEnabled)
            check.toggled.connect(self.count)
            field.textChanged.connect(self.count)
            self.axes[key] = (check,field)
            form.addRow(check,field)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.pages.addWidget(self.scroll)
        self.slice = W.QSlider(Q.Qt.Horizontal)
        shape = self.raw.target.shape
        self.slice.setRange(1,shape[0] if len(shape)==3 else 1)
        self.slice.setValue((self.slice.maximum()+1)//2)
        self.slice.valueChanged.connect(self.refresh)
        self.z = W.QLabel()
        self.slider = row(self.z,self.slice)
        root.addWidget(self.slider)
        self.back = button("Back",self.edit)
        root.addWidget(self.status)
        root.addWidget(row(self.back,button("Cancel",self.reject),self.generate))
        self.timer = Q.QTimer(self)
        self.timer.timeout.connect(self.step)
        self.finished.connect(lambda *_:self.timer.stop())
        self.edit()

    def count(self):
        try:
            self.options = combinations(self.base,{k:v.text() for k,(c,v) in self.axes.items() if c.isChecked()})
            self.status.setText(f"{len(self.options)} variations")
            self.generate.setEnabled(bool(self.options))
        except ValueError as exc:
            self.status.setText(str(exc))
            self.generate.setEnabled(False)

    def edit(self):
        self.timer.stop()
        self.pages.setCurrentIndex(0)
        self.back.hide()
        self.generate.show()
        self.slider.hide()
        self.count()

    def build(self):
        self.tiles = []
        panel = W.QWidget()
        self.grid = W.QGridLayout(panel)
        self.grid.setSizeConstraint(W.QLayout.SetMinimumSize)
        self.scroll.setWidget(panel)
        self.pages.setCurrentIndex(1)
        self.back.show()
        self.generate.hide()
        self.slider.setVisible(self.slice.maximum()>1)
        self.done_count = 0
        self.failed = 0
        self.add_tile("Uncorrected",self.raw,None)
        self.refresh()
        self.timer.start(0)

    def add_tile(self,title,state,cfg):
        tile = W.QToolButton()
        tile.setText(title)
        tile.setToolButtonStyle(Q.Qt.ToolButtonTextUnderIcon)
        tile.setIconSize(Q.QSize(172,138))
        height = 154+len(title.splitlines())*tile.fontMetrics().lineSpacing()
        width = max(tile.fontMetrics().horizontalAdvance(line) for line in title.splitlines())+18
        tile.setMinimumSize(max(194,width),height)
        tile.setToolTip(title)
        if cfg is not None:
            tile.clicked.connect(lambda:self.commit(cfg))
        elif state is None:
            tile.setEnabled(False)
        i = len(self.tiles)
        self.grid.addWidget(tile,i//3,i%3)
        self.grid.setRowMinimumHeight(i//3,height)
        self.grid.activate()
        self.tiles.append((tile,state,cfg))
        self.draw(tile,state,cfg)
        return tile

    def step(self):
        cfg,title = self.options[self.done_count]
        try:
            if sp.ROC in cfg["stack"]:
                state = sp.run_spectral(self.fields,cfg)[self.index]
            else:
                state = sp.run_spectral([self.preview],dict(cfg,conditions=[self.raw.condition],
                                            controls=[self.raw.condition],experimental=[]))[0]
            if state.mask is not None:
                title += f"\nPositive  {state.mask.mean():.1%}"
            self.add_tile(title,state,cfg)
        except (ValueError,ArithmeticError) as exc:
            self.failed += 1
            self.add_tile(title+"\nUnavailable",None,None).setToolTip(str(exc))
        self.done_count += 1
        self.status.setText(f"{self.done_count} / {len(self.options)} variations, {self.failed} failed. Target in green.")
        if self.done_count==len(self.options):
            self.timer.stop()

    def draw(self,tile,state,cfg):
        if state is not None:
            rgb = merge(state,self.slice.value()-1,cfg is None)
            tile.setIcon(G.QIcon(pixmap(rgb,172,138)))

    def refresh(self):
        self.z.setText(f"Slice {self.slice.value()} / {self.slice.maximum()}")
        for args in self.tiles:
            self.draw(*args)

    def commit(self,cfg):
        self.choice = cfg
        self.accept()

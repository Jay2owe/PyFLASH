"""Intensity-Spatial Analysis settings shared by the FLASH intensity wizard and presets."""
import json
from pathlib import Path

from qtpy import QtCore as Q, QtWidgets as W, QtGui as G

from .editor import button, heading, note
from .intensity_spatial import DEFAULTS, MODES, PAIRED, RECOMMENDED, SINGLE, VOLUME, spatial_settings


# Keep the stock questions in the order shown by FLASH.
STOCK = {
    "Is the signal evenly distributed or pocketed?": ["patchiness","nullmodel"],
    "Where is the signal concentrated?": ["hotspots","nullmodel"],
    "Does signal change from the edge to the center?": ["depth"],
    "Are signal structures aligned or directional?": ["anisotropy"],
    "What texture or complexity does the signal have?": ["granularity","glcm","textureclass","scaledivergence"],
    "How do two channels relate spatially?": ["crossmark","mi","distance_shell"],
    "Do patterns continue through the z-stack?": list(VOLUME),
}
LABELS = {
    "patchiness": ("Patchiness / tile variation","Compare tile variation, inequality and lacunarity to distinguish diffuse from clumped signal."),
    "hotspots": ("Hotspot scan","Locate bright clusters. Reports the hotspot fraction, Moran's I and a permutation p-value."),
    "nullmodel": ("Random null model","Compare intensity variance with shot noise. The null model passes at p >= 0.05."),
    "granularity": ("Granularity scale","Find the strongest scale of variation to distinguish puncta from coarse blobs."),
    "depth": ("Depth profile / rim-core","Compare distance bands, rim and core means, peak depth and coupling to the region boundary."),
    "anisotropy": ("2D anisotropy","Measure directional alignment, orientation entropy and the dominant angle of fibres or stripes."),
    "periodicity": ("Periodicity","Find the wavelength, strength and angle of repeating bands in the frequency spectrum."),
    "glcm": ("GLCM texture","Use a grey-level co-occurrence matrix for contrast, entropy, homogeneity, angular second moment and correlation."),
    "textureclass": ("Texture classes","Cluster pixels by brightness, local contrast and gradients. Fractions run from dark to bright classes."),
    "scaledivergence": ("Scale divergence","Measure the width and asymmetry of the multifractal spectrum for patterns with several length scales."),
    "crosscorr": ("Fast cross-channel correlation","Compare direct Pearson correlation with the strongest correlation after shifting one channel."),
    "crossmark": ("Full CrossMark / Coloc2","Measure Pearson, shifted correlation, mark correlation, Costes randomisation and Manders overlap."),
    "mi": ("Cross-channel mutual information","Find nonlinear relationships using normalised mutual information and its peak after spatial shifts."),
    "distance_shell": ("Distance shells around binarised partner","Measure mean signal, slope and area under the curve in bands around the partner mask."),
    "anisotropy_3d": ("Native 3D anisotropy","Measure alignment across depth with the volume structure tensor."),
    "crossmark_3d": ("Native 3D cross-mark","Measure volumetric Pearson, Costes randomisation and Manders overlap without projecting the stack."),
    "distance_shell_3d": ("Native 3D distance shells","Measure mean intensity, slope and area under the curve in volumetric shells around the partner."),
}
PARAMETERS = {
    "patchiness":("tileScalesUm",),
    "hotspots":("permutations","seed"),
    "granularity":("granularityScalesUm",),
    "depth":("depthBinWidthUm","rimDepthUm"),
    "textureclass":("textureClassCount",),
    "crossmark":("costesPermutations",),
    "distance_shell":("shellWidthUm","shellCount"),
}
TITLES = dict(tileScalesUm="Tile scales (um)",permutations="Hotspot permutations",seed="Random seed",
              granularityScalesUm="Granularity scales (um)",depthBinWidthUm="Depth bin width (um)",
              rimDepthUm="Rim depth (um)",textureClassCount="Texture class count",
              costesPermutations="Costes permutations",shellWidthUm="Distance shell width (um)",
              shellCount="Distance shell count")
BLURBS = {
    "Per-Slice":"Measures each z-slice on its own. Best for dense or depth-varying signal.",
    "MIP":"Maximum intensity projection measures the brightest pixels across slices. Best for sparse, bright structures.",
    "3D":"Measures across the volume. Requires at least five z-slices.",
}


def _library():
    return Q.QSettings("PyFLASH","IntensitySpatial")


class _Switch(W.QCheckBox):
    """Keep native checkbox keyboard and accessible states with FLASH's trailing switch."""
    def __init__(self,label):
        super().__init__(label)
        self.setMinimumHeight(24)
        self.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Fixed)
        self.setCursor(Q.Qt.PointingHandCursor)

    def hitButton(self,point):
        return self.rect().contains(point)

    def paintEvent(self,event):
        painter=G.QPainter(self)
        painter.setRenderHint(G.QPainter.Antialiasing)
        try:
            enabled=self.isEnabled()
            on=self.isChecked()
            if self.hasFocus():
                painter.fillRect(self.rect(),G.QColor("#e2f3f1"))
            painter.setPen(G.QColor("#253a42" if enabled else "#81898e"))
            painter.drawText(self.rect().adjusted(2,0,-42,0),Q.Qt.AlignVCenter|Q.Qt.AlignLeft,self.text())
            x,y=self.width()-38,(self.height()-18)//2
            painter.setPen(Q.Qt.NoPen)
            painter.setBrush(G.QColor(("#307d59" if on else "#8c989d") if enabled else "#d3d8db"))
            painter.drawRoundedRect(x,y,36,18,9,9)
            painter.setBrush(G.QColor("white"))
            painter.drawEllipse(x+(20 if on else 2),y+2,14,14)
        finally:
            painter.end()


class SpatialDialog(W.QDialog):
    def __init__(self,parent,channels,settings=None,*,slice_count=None,binarised=None):
        super().__init__(parent)
        self.setWindowTitle("Intensity-Spatial Analysis")
        if parent is None:
            from .desktop import STYLE
            self.setStyleSheet(STYLE)
        self.resize(760,850)
        self.settings=None
        self.boxes={}
        self.fields={k:[] for k in DEFAULTS}
        self.library=_library()
        self.user=json.loads(self.library.value("presets","{}"))
        self.initial=spatial_settings(settings)
        root=W.QVBoxLayout(self)
        title=W.QHBoxLayout()
        title.addWidget(heading("Intensity-Spatial Analysis"))
        title.addStretch()
        title.addWidget(W.QLabel("Setup   /   Intensity-Spatial   /   Run"))
        root.addLayout(title)
        root.addWidget(note("Pick spatial metrics per mode. Each tab runs independently."))
        presets=W.QHBoxLayout()
        self.preset=W.QComboBox()
        self.preset.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(12)
        self.refresh_presets()
        self.preset.currentIndexChanged.connect(self.select_preset)
        presets.addWidget(self.preset,1)
        presets.addWidget(button("Save as preset...",self.save_preset))
        presets.addWidget(button("Manage...",self.manage))
        root.addLayout(presets)
        self.overlays=_Switch("Write verification overlays")
        self.overlays.setToolTip("Save a PNG with the region, foreground outline and first selected tile grid where applicable.")
        root.addWidget(self.overlays)
        self.tabs=W.QTabWidget()
        root.addWidget(self.tabs,1)
        self.summary=heading("")
        self.notice=note("")
        root.addWidget(self.summary)
        root.addWidget(self.notice)
        actions=W.QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Cancel",self.reject))
        self.run=button("Run intensity analysis",self.accept,True)
        actions.addWidget(self.run)
        root.addLayout(actions)
        for group,mode in MODES.items():
            scroll=W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(W.QFrame.NoFrame)
            pane=W.QWidget()
            pane.setObjectName("section")
            scroll.setWidget(pane)
            self.tabs.addTab(scroll,mode)
            form=W.QVBoxLayout(pane)
            form.setSpacing(4)
            unavailable=slice_count is not None and slice_count<{"Per-Slice":1,"MIP":2,"3D":5}[mode]
            description=BLURBS[mode]
            if unavailable:
                description=("MIP needs more than one slice." if mode=="MIP" else
                             "Native 3D needs at least five z-slices.")+" Unavailable for this selection."
            message=note(description)
            font=message.font()
            font.setItalic(True)
            message.setFont(font)
            form.addWidget(message)
            tools=W.QHBoxLayout()
            tools.addWidget(button("Recommended",lambda g=group:self.choose(g,RECOMMENDED[g])))
            tools.addWidget(button("Clear",lambda g=group:self.choose(g,[])))
            tools.addStretch()
            form.addLayout(tools)
            self.boxes[group]={}
            for pair,section in enumerate(("Same-Channel Metrics","Cross-Channel Metrics")):
                form.addWidget(heading(section))
                if pair and len(channels)<2:
                    form.addWidget(note("Cross-channel metrics require at least two channels."))
                elif pair and binarised is not None and not binarised:
                    form.addWidget(note("Distance shells require at least one binarised channel."))
                keys=(VOLUME[1:] if pair else VOLUME[:1]) if mode=="3D" else (PAIRED if pair else SINGLE)
                for key in keys:
                    enabled=not unavailable and (not pair or len(channels)>=2)
                    if key.startswith("distance_shell") and binarised is not None and not binarised:
                        enabled=False
                    self.metric_row(form,group,key,enabled)
            form.addStretch()
        self.load(self.initial)
        self.run.setDefault(True)
        screen=self.screen()
        if screen:
            self.resize(self.width(),min(self.height(),screen.availableGeometry().height()-80))

    def metric_row(self,form,group,key,enabled):
        label,tip=LABELS[key]
        box=_Switch(label)
        box.setObjectName(group+"_"+key)
        box.setToolTip(tip)
        box.setEnabled(enabled)
        self.boxes[group][key]=box
        form.addWidget(box)
        box.toggled.connect(self.summary_text)
        params=PARAMETERS.get(key.removesuffix("_3d"),())
        if not params:
            return
        block=W.QWidget()
        block.setStyleSheet("QLabel:disabled,QLineEdit:disabled { color:#81898e; } "
                            "QLineEdit:disabled { background:#f5f6f7; } QLineEdit { min-height:16px; }")
        layout=W.QGridLayout(block)
        layout.setContentsMargins(24,0,4,2)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(3)
        for i,name in enumerate(params):
            text=W.QLabel(TITLES[name])
            field=W.QLineEdit()
            field.setAccessibleName(TITLES[name])
            field.setObjectName(group+"_"+name)
            field.setMaximumWidth(208 if isinstance(DEFAULTS[name],list) else 105)
            text.setBuddy(field)
            field.setToolTip("Comma-separated physical scales in micrometres." if isinstance(DEFAULTS[name],list) else tip)
            self.fields[name].append(field)
            field.textChanged.connect(lambda value,k=name:self.sync(k,value))
            layout.addWidget(text,i,0)
            layout.addWidget(field,i,1,Q.Qt.AlignRight)
        layout.setColumnStretch(0,1)
        form.addWidget(block)
        block.setEnabled(False)
        box.toggled.connect(block.setEnabled)

    def sync(self,key,value):
        for field in self.fields[key]:
            if field.text()!=value:
                with Q.QSignalBlocker(field):
                    field.setText(value)

    def summary_text(self,*_):
        counts=[sum(b.isChecked() for b in group.values()) for group in self.boxes.values()]
        self.summary.setText("Will run    "+"   /   ".join(f"{m} {n}" for m,n in zip(MODES.values(),counts))+"   metrics")
        self.run.setEnabled(any(counts))
        self.notice.setVisible(not any(counts))
        self.notice.setText("Select at least one metric in a tab, or turn off spatial analysis.")

    def choose(self,group,selection):
        for key,box in self.boxes[group].items():
            box.setChecked(box.isEnabled() and key in selection)
        self.summary_text()

    def load(self,cfg):
        for group in MODES:
            self.choose(group,cfg[group])
        self.overlays.setChecked(cfg["overlays"])
        for key in self.fields:
            value=cfg[key]
            self.sync(key,", ".join(f"{x:g}" for x in value) if isinstance(value,list) else str(value))
        self.summary_text()

    def selected_settings(self):
        cfg={group:[k for k,box in boxes.items() if box.isChecked()] for group,boxes in self.boxes.items()}
        cfg["overlays"]=self.overlays.isChecked()
        for key,fields in self.fields.items():
            raw=fields[0].text().strip()
            default=DEFAULTS[key]
            try:
                value=[float(x) for x in raw.split(",")] if isinstance(default,list) else type(default)(raw)
                spatial_settings({key:value})
                if key=="costesPermutations" and value>199:
                    raise ValueError
                cfg[key]=value
            except (ValueError,OverflowError):
                field=next((field for field in fields if field.isEnabled()),None)
                if field is None:
                    cfg[key]=self.initial[key]
                    continue
                for i in range(self.tabs.count()):
                    scroll=self.tabs.widget(i)
                    if scroll.isAncestorOf(field):
                        self.tabs.setCurrentIndex(i)
                        scroll.ensureWidgetVisible(field)
                        break
                field.setFocus()
                field.selectAll()
                hint=" Enter 0 to 199." if key=="costesPermutations" else ""
                raise ValueError("Check "+TITLES[key]+"."+hint) from None
        result=spatial_settings(cfg)
        if not result["enabled"]:
            raise ValueError("Select at least one metric.")
        return result

    def accept(self):
        try:
            self.settings=self.selected_settings()
        except ValueError as exc:
            self.notice.setText(str(exc))
            self.notice.show()
            return
        super().accept()

    def refresh_presets(self):
        with Q.QSignalBlocker(self.preset):
            self.preset.clear()
            self.preset.addItems(["(choose preset)",*STOCK,*sorted(self.user)])

    def select_preset(self,index):
        if index<=0:
            return
        name=self.preset.currentText()
        if name in STOCK:
            keys=STOCK[name]
            cfg=spatial_settings(dict(analyses=keys,native3d=True,overlays=bool({"hotspots","crossmark"}&set(keys))))
        else:
            cfg=spatial_settings(self.user[name])
        self.load(cfg)

    def save_preset(self):
        try:
            cfg=self.selected_settings()
            name,ok=W.QInputDialog.getText(self,"Save Intensity-Spatial Preset","Preset name")
            if not ok:
                return
            name=name.strip()
            if not name or name in STOCK or name in self.user:
                raise ValueError("Choose a new, non-empty preset name.")
            self.user[name]=dict(name=name,libraryVersion="1",config=cfg)
            self.store()
            self.preset.setCurrentText(name)
        except ValueError as exc:
            self.notice.setText(str(exc))
            self.notice.show()

    def store(self):
        self.library.setValue("presets",json.dumps(self.user,allow_nan=False))
        self.library.sync()
        self.refresh_presets()

    def manage(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Manage Intensity-Spatial Presets")
        layout=W.QVBoxLayout(dialog)
        items=W.QListWidget()
        items.addItems(sorted(self.user))
        layout.addWidget(items)
        info=note("Built-in presets are read-only. Import or export named FLASH presets here.")
        layout.addWidget(info)
        def action(kind):
            try:
                if kind=="Import":
                    src=W.QFileDialog.getOpenFileName(dialog,"Import preset","","FLASH presets (*.json)")[0]
                    if not src:
                        return
                    raw=json.loads(Path(src).read_text(encoding="utf-8-sig"))
                    name=raw["name"].strip()
                    if not name or name in self.user or name in STOCK:
                        raise ValueError("Choose a preset with a new name.")
                    value=raw["config"]
                    if not any(k in value for k in (*MODES,"analyses")):
                        raise ValueError("Choose an intensity-spatial preset.")
                    cfg=spatial_settings(value)
                    self.user[name]=dict(name=name,libraryVersion="1",config=cfg)
                    items.addItem(name)
                    self.store()
                    return
                if not items.currentItem():
                    raise ValueError("Select a saved preset.")
                name=items.currentItem().text()
                if kind=="Export":
                    target=W.QFileDialog.getSaveFileName(dialog,"Export preset",name+".json","FLASH presets (*.json)")[0]
                    if target:
                        with Path(target).with_suffix(".json").open("x",encoding="utf8") as stream:
                            json.dump(self.user[name],stream,indent=2)
                elif W.QMessageBox.question(dialog,"Delete preset",f"Delete {name}?")==W.QMessageBox.Yes:
                    items.takeItem(items.currentRow())
                    del self.user[name]
                    self.store()
            except (KeyError,ValueError,TypeError,AttributeError,OverflowError,OSError) as exc:
                info.setText(str(exc))
        actions=W.QHBoxLayout()
        for title in ("Import","Export","Delete"):
            actions.addWidget(button(title,lambda k=title:action(k)))
        actions.addWidget(button("Close",dialog.accept))
        layout.addLayout(actions)
        dialog.exec()

"""FLASH configuration. Keep edits local until the final review is accepted."""
from dataclasses import replace
import random

import numpy as np
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .editor import button, combo, heading, note, row
from .macro import Macro
from .project import Project
from .setup_draft import SetupDraft

COLORS={"Cyan":"#00ffff","Magenta":"#ff00ff","Yellow":"#ffff00","Gray":"#ffffff",
        "Red":"#ff0000","Green":"#00ff00","Blue":"#0000ff","Orange":"#ff8800"}


def brightness(stack,first,last):
    """FLASH averages the brightest 1% of a projection of up to ten planes."""
    if stack.ndim==3:
        indices=np.floor(np.linspace(first-1,last-1,min(last-first+1,10))+.5).astype(int)
        stack=stack[indices].max(axis=0)
    data=stack.astype(np.float32).ravel()
    count=max(1,int(data.size*.01+.5))
    return np.partition(data,-count)[-count:].mean(dtype=float)


def tinted(plane,style):
    lo,hi=style["range"]
    factor=np.clip((plane.astype(float)-lo)/(hi-lo),0,1)
    return factor[...,None]*G.QColor(COLORS[style["color"]]).getRgbF()[:3]


def number(value,lo=-1e12,hi=1e12):
    box=W.QDoubleSpinBox()
    box.setDecimals(5)
    box.setRange(lo,hi)
    box.setValue(float(value))
    box.setKeyboardTracking(False)
    return box


def index(value,end):
    box=W.QSpinBox()
    box.setRange(1,end)
    box.setValue(value)
    return box


def rename_recipe(recipe,names):
    def visit(tree):
        for step in tree["steps"]:
            if "branch" in step:
                step["channel"]=names.get(step["channel"],step["channel"])
                visit(step["branch"])
    tree=recipe.to_dict()
    visit(tree)
    return Macro.from_dict(tree)


class Setup(SetupDraft,W.QDialog):
    titles=("Channel Identity","Analysis Scope","Settings Mode","Z-slice QC",
            "Quality Check","Review Configuration")

    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.setWindowTitle("Set Up Configuration")
        self.resize(790,590)
        layout=W.QVBoxLayout(self)
        self.title=heading("")
        layout.addWidget(self.title)
        self.pages=W.QStackedWidget()
        layout.addWidget(self.pages,1)
        self.error=note("")
        layout.addWidget(self.error)
        self.back=button("Back",lambda:self.move(-1))
        self.next=button("Next",lambda:self.move(1),True)
        layout.addWidget(row(button("Cancel",self.reject),self.back,self.next))
        self.fields=w.fields
        self.keys=list(self.fields[0].channels)
        self.depths=[a.shape[0] if a.ndim==3 else 1 for a in
                     (f.channels[self.keys[0]] for f in self.fields)]
        self.cfg=w.configuration or {}
        self.names=[]
        self.colors=[]
        self.ranges=[]
        identity=self.page("Assign each channel’s display name and colour. Names also appear in results.")
        grid=W.QGridLayout()
        for col,label in enumerate(("Input channel","Name","Colour")):
            grid.addWidget(W.QLabel(label),0,col)
        for i,k in enumerate(self.keys):
            name=W.QLineEdit(k)
            name.textChanged.connect(self.error.clear)
            color=combo(COLORS)
            color.setMinimumContentsLength(11)
            style=self.cfg.get("channels",{}).get(k)
            if style:
                lo,hi=style["range"]
                color.setCurrentText(style["color"])
            else:
                lo,hi=np.percentile(w.current().channels[k],[.2,99.9])
                if hi-lo<.0001:
                    hi=lo+1
                color.setCurrentIndex(i%len(COLORS))
            for j,c in enumerate(COLORS.values()):
                icon=G.QPixmap(18,14)
                icon.fill(G.QColor(c))
                color.setItemIcon(j,G.QIcon(icon))
            self.names.append(name)
            self.colors.append(color)
            self.ranges.append((number(lo),number(hi)))
            for col,item in enumerate((W.QLabel(k),name,color)):
                grid.addWidget(item,i+1,col)
        identity.addLayout(grid)
        identity.addStretch()
        scope=self.page("Use the full stack or select a contiguous range for each image. "
                        "Only the selected planes inside your regions are measured. Source stacks stay intact.")
        self.limit=W.QCheckBox("Restrict analysis to selected z-slices")
        self.limit.setChecked(bool(self.cfg.get("windows") or w.z_range))
        self.limit.setEnabled(max(self.depths)>1)
        scope.addWidget(self.limit)
        scope.addStretch()
        options=self.page("Select the settings to adjust during quality control.")
        self.all=W.QCheckBox("All Settings Mode Options")
        self.contrast=W.QCheckBox("Display minimum and maximum per channel")
        self.detect=W.QCheckBox("Object threshold and particle size")
        self.detect.setEnabled(w.method.currentIndex() in (0,7) and not w.intensity_only())
        self.detect.setToolTip("Use 3D Objects Counter+ or Watershed to set a manual threshold.")
        for box in (self.all,self.contrast,self.detect):
            options.addWidget(box)
        self.all.toggled.connect(self.toggle_all)
        self.all.setChecked(True)
        for box in (self.contrast,self.detect):
            box.toggled.connect(self.sync_all)
        options.addWidget(heading("Select Images for Quality Check"))
        self.mode=combo(("Manually select images","Randomly select images","Min and max overall",
                         "Min and max per condition"))
        self.count=index(min(3,len(self.fields)),len(self.fields))
        self.images=W.QListWidget()
        self.images.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.labels=[w.field.itemText(i) for i in range(len(self.fields))]
        self.images.addItems(self.labels)
        self.images.selectAll()
        self.mode.currentIndexChanged.connect(self.selection_mode)
        options.addWidget(row(self.mode,self.count))
        options.addWidget(self.images)
        self.tip=note("")
        options.addWidget(self.tip)
        options.addStretch()
        self.selection_mode(0)
        self.windows=[]
        for i,d in enumerate(self.depths):
            lo,hi=self.cfg["windows"][i] if self.cfg.get("windows") else w.z_range or (1,d)
            self.windows.append((index(lo,d),index(hi,d)))
        self.slice_page()
        self.quality_page()
        final=self.page("Check the settings before applying them. Save the project to reuse them later.")
        self.summary=W.QPlainTextEdit()
        self.summary.setReadOnly(True)
        final.addWidget(self.summary)
        self.show_step(0)
        self.init_draft()

    def page(self,hint):
        body=W.QWidget()
        panel=W.QVBoxLayout(body)
        panel.addWidget(note(hint))
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        self.pages.addWidget(scroll)
        return panel

    def toggle_all(self,checked):
        self.contrast.setChecked(checked)
        self.detect.setChecked(checked and self.detect.isEnabled())

    def sync_all(self,*_):
        with Q.QSignalBlocker(self.all):
            self.all.setChecked(self.contrast.isChecked() and
                                (self.detect.isChecked() or not self.detect.isEnabled()))

    def selection_mode(self,i):
        self.images.setVisible(i==0)
        self.count.setVisible(i==1)
        self.tip.setText(("", "Choose how many images to inspect.",
            "Inspect the dimmest and brightest images for each channel.",
            "Inspect the dimmest and brightest images for each channel within each condition.")[i])

    def selected(self):
        mode=self.mode.currentIndex()
        items=list(range(len(self.fields)))
        if mode==0:
            return sorted(idx.row() for idx in self.images.selectedIndexes())
        if mode==1:
            return sorted(random.sample(items,self.count.value()))
        groups={}
        for i,f in enumerate(self.fields):
            groups.setdefault(f.condition if mode==3 else "",[]).append(i)
        chosen={}
        channels=self.keys if self.contrast.isChecked() else [self.w.detection.currentText()]
        for k in channels:
            scores=[brightness(f.channels[k],*self.bounds(i)) for i,f in enumerate(self.fields)]
            for group in groups.values():
                ranked=sorted(group,key=scores.__getitem__)
                chosen[ranked[0]]=chosen[ranked[-1]]=None
        return list(chosen)

    def slice_page(self):
        page=self.page("Set the first and last slices to include. The preview shows the detection channel.")
        self.stack=combo(self.labels)
        self.stack.setMinimumContentsLength(14)
        self.stack.setCurrentIndex(self.w.field.currentIndex())
        self.slice_controls=W.QStackedWidget()
        for a,b in self.windows:
            self.slice_controls.addWidget(row(W.QLabel("First"),a,W.QLabel("Last"),b))
            for spin in (a,b):
                spin.valueChanged.connect(lambda v:self.slice.setValue(v))
        page.addWidget(row(self.stack,self.slice_controls,button("Apply to all",self.share)))
        self.preview=W.QLabel()
        self.preview.setAlignment(Q.Qt.AlignCenter)
        page.addWidget(self.preview,1)
        self.slice=W.QSlider(Q.Qt.Horizontal)
        self.z_label=W.QLabel()
        page.addWidget(row(self.z_label,self.slice))
        self.slice.valueChanged.connect(self.paint_slice)
        self.stack.currentIndexChanged.connect(self.choose_stack)

    def share(self):
        a,b=self.bounds(self.stack.currentIndex())
        if a>b or b>min(self.depths):
            self.error.setText("Choose a range that fits every stack or set each image individually.")
            return
        for first,last in self.windows:
            first.setValue(a)
            last.setValue(b)
        self.error.setText("Applied to all images.")

    def bounds(self,i):
        if self.limit.isChecked():
            return tuple(box.value() for box in self.windows[i])
        return 1,self.depths[i]

    def choose_stack(self,i):
        self.slice_controls.setCurrentIndex(i)
        self.slice.setRange(1,self.depths[i])
        self.slice.setValue(sum(self.bounds(i))//2)
        self.paint_slice()

    def paint_slice(self,*_):
        i=self.stack.currentIndex()
        z=self.slice.value()
        self.z_label.setText(f"Z  {z} / {self.depths[i]}")
        self.paint(self.preview,i,self.w.detection.currentIndex(),z)

    def quality_page(self):
        page=self.page("Adjust display levels without changing raw values. Red marks pixels at or above "
                       "the detection threshold after the macro, before size filtering.")
        self.image=combo([])
        self.channel=combo(self.keys)
        self.channel.setCurrentIndex(self.w.detection.currentIndex())
        page.addWidget(row(self.image,self.channel))
        self.inspect=W.QLabel()
        self.inspect.setAlignment(Q.Qt.AlignCenter)
        page.addWidget(self.inspect,1)
        self.z=W.QSlider(Q.Qt.Horizontal)
        self.position=W.QLabel()
        page.addWidget(row(self.position,self.z))
        self.levels=W.QStackedWidget()
        for a,b in self.ranges:
            self.levels.addWidget(row(W.QLabel("Display min"),a,W.QLabel("Display max"),b))
            for spin in (a,b):
                spin.valueChanged.connect(self.paint_quality)
        page.addWidget(self.levels)
        self.cut=number(self.w.threshold.value(),-1e9,1e9)
        self.cut.setDecimals(3)
        self.size=index(self.w.min_size.value(),self.w.min_size.maximum())
        self.detection=row(W.QLabel("Threshold"),self.cut,W.QLabel("Minimum size (voxels)"),self.size)
        page.addWidget(self.detection)
        self.cut.valueChanged.connect(self.paint_quality)
        self.z.valueChanged.connect(self.paint_quality)
        self.image.currentIndexChanged.connect(self.choose_image)
        self.channel.currentIndexChanged.connect(self.paint_quality)

    def choose_image(self,*_):
        i=self.image.currentData()
        if i is None:
            return
        a,b=self.bounds(i)
        self.z.setRange(a,b)
        self.z.setValue((a+b)//2)
        self.paint_quality()

    def paint_quality(self,*_):
        i=self.image.currentData()
        if i is None:
            return
        k=self.channel.currentIndex()
        self.levels.setCurrentIndex(k)
        self.position.setText(f"Z  {self.z.value()} / {self.depths[i]}")
        detection=self.detect.isChecked() and k==self.w.detection.currentIndex()
        self.detection.setVisible(detection)
        self.paint(self.inspect,i,k,self.z.value(),detection)

    def style_for(self,k):
        return dict(color=self.colors[k].currentText(),range=[s.value() for s in self.ranges[k]])

    def paint(self,label,i,k,z,detection=False):
        def plane(a):
            return a[z-1] if a.ndim==3 else a
        f=self.fields[i]
        a=f.channels[self.keys[k]]
        style=self.style_for(k)
        if style["range"][0]>=style["range"][1]:
            label.setText("Display maximum must exceed minimum.")
            return
        rgb=tinted(plane(a),style)
        if detection:
            try:
                processed=plane(self.w.editor.recipe.run(a,channels=f.channels))
            except ValueError as exc:
                label.setText(str(exc))
                return
            mask=(processed>=self.cut.value()) & (processed!=0)
            if f.roi is not None:
                mask &= plane(f.roi)
            rgb[mask]=[1,0,0]
        pixels=np.ascontiguousarray(rgb*255,dtype=np.uint8)
        h,w=pixels.shape[:2]
        img=G.QImage(pixels.data,w,h,3*w,G.QImage.Format_RGB888)
        label.setPixmap(G.QPixmap.fromImage(img).scaled(610,263,Q.Qt.KeepAspectRatio))

    def mapping(self):
        names=[box.text().strip() for box in self.names]
        if len(set(names))!=len(names) or any(not n or n.startswith("@") for n in names):
            raise ValueError("Use distinct names without a leading @ for all channels.")
        return dict(zip(self.keys,names))

    def draft(self):
        names=self.mapping()
        styles={name:self.style_for(i) for i,name in enumerate(names.values())}
        for name,style in styles.items():
            if style["range"][0]>=style["range"][1]:
                raise ValueError(f"{name} needs a maximum above its minimum.")
        config=dict(channels=styles)
        if self.limit.isChecked():
            config["windows"]=[list(self.bounds(i)) for i in range(len(self.fields))]
        fields=[replace(f,channels={names[k]:a for k,a in f.channels.items()}) for f in self.fields]
        w=self.w
        project=w.project(preparing=True)
        opts=project.settings.copy()
        for key in ("detection","signal"):
            if key in opts:
                opts[key]=names[opts[key]]
        if "macro" in opts:
            opts["macro"]=rename_recipe(opts["macro"],names)
        model=opts.get("model_options") or {}
        if "companion_channel" in model:
            opts["model_options"]=dict(model,companion_channel=names[model["companion_channel"]])
        opts.pop("z_range",None)
        if self.detect.isChecked():
            opts.update(threshold=self.cut.value(),min_size=self.size.value())
            if opts.get("max_size") and opts["min_size"]>opts["max_size"]:
                raise ValueError("Minimum size exceeds the maximum in object settings.")
        measures=opts.get("measurements") or {}
        profile=measures.get("profiles") or {}
        if profile.get("channels"):
            measures["profiles"]=dict(profile,channels=[names[k] for k in profile["channels"]])
        comparison=measures.get("object_comparison")
        if comparison:
            from copy import deepcopy
            c=deepcopy(comparison)
            c["primary"]=names[c["primary"]]
            for group in ("partners","thresholds"):
                c[group]={names[k]:v for k,v in c[group].items()}
            if c.get("marker"):
                c["marker"]=names[c["marker"]]
                c["targets"]=[names[k] for k in c["targets"]]
            if c.get("process"):
                process=c["process"]
                process["nuclear"]=names[process["nuclear"]]
                process["channels"]=[names[k] for k in process["channels"]]
            measures["object_comparison"]=c
        spatial=measures.get("spatial")
        if spatial:
            measures["spatial"]=dict(spatial,channel=names[spatial["channel"]],primary=names[spatial["primary"]])
        draft=Project(fields,opts,project.provenance,config)
        draft.scoped_fields()
        return draft

    def move(self,direction):
        self.error.clear()
        i=self.pages.currentIndex()
        try:
            if direction>0:
                self.mapping()
                if i==2:
                    if self.mode.currentIndex()==0 and not self.images.selectedIndexes() and (
                            self.contrast.isChecked() or self.detect.isChecked()):
                        raise ValueError("Select at least one image for quality control.")
                if i==3:
                    for j in range(len(self.fields)):
                        a,b=self.bounds(j)
                        if a>b:
                            self.stack.setCurrentIndex(j)
                            raise ValueError("First slice must be at or before the last slice.")
                if i==5:
                    w=self.w
                    names=self.mapping()
                    recipe=rename_recipe(w.editor.recipe,names)
                    from copy import deepcopy
                    intensity=deepcopy(w.intensity_settings)
                    if intensity:
                        for spec in intensity["channels"]:
                            spec["recipe"]=rename_recipe(Macro.from_dict(spec["recipe"]),names).to_dict(resolved=True)
                    if self.saved_text:
                        self.persist(None)
                    w.busy=True
                    try:
                        w.fields=self.pending.fields
                        w.configuration=self.pending.configuration
                        w.intensity_settings=intensity
                        w.z_range=None
                        if list(names)!=list(names.values()):
                            for box in (w.detection,w.signal,*w.raw_channels):
                                with Q.QSignalBlocker(box):
                                    for idx in range(box.count()):
                                        box.setItemText(idx,names.get(box.itemText(idx),box.itemText(idx)))
                            w.model_settings.configure(w.methods[w.method.currentIndex()],
                                                       self.pending.settings.get("model_options"))
                            w.editor.set_channels(list(names.values()))
                            w.editor.set_recipe(recipe,reset=True)
                        if self.detect.isChecked():
                            w.threshold.setValue(self.cut.value())
                            w.min_size.setValue(self.size.value())
                    finally:
                        w.busy=False
                    w.invalidate()
                    w.slice.setValue(sum(self.bounds(w.field.currentIndex()))//2)
                    w.show_pipeline(True)
                    w.message("Configuration applied. Save the project to keep these settings.")
                    self.accept()
                    return
            j=i+direction
            while (j==3 and not self.limit.isChecked()) or (j==4 and not (
                    self.contrast.isChecked() or self.detect.isChecked())):
                j+=direction
            self.show_step(j)
        except (OSError,KeyError,ValueError,TypeError) as exc:
            self.error.setText(str(exc))

    def show_step(self,i,*,picks=None):
        if i==3:
            self.choose_stack(self.stack.currentIndex())
        if i==4:
            for k,name in enumerate(self.mapping().values()):
                self.channel.setItemText(k,name)
            self.levels.setVisible(self.contrast.isChecked())
            if picks is None and self.pages.currentIndex()==5:
                picks=self.review_picks
            self.review_picks=None
            self.image.clear()
            for j in (self.selected() if picks is None else picks):
                self.image.addItem(self.labels[j],j)
            self.choose_image()
        if i==5:
            self.pending=self.draft()
            self.review_picks=picks if picks is not None else [self.image.itemData(j) for j in range(self.image.count())]
            opts=self.pending.settings
            lines=["Channels"]
            for k,style in self.pending.configuration["channels"].items():
                lo,hi=style["range"]
                lines.append(f"  {k}     {style['color']}     {lo:g} – {hi:g}")
            lines.extend(["","Analysis scope"])
            for j,name in enumerate(self.labels):
                a,b=self.bounds(j)
                lines.append(f"  {name}     Z {a} – {b}")
            lines.extend(["","Analysis"])
            for key in ("method","signal","detection","threshold","min_size","max_size"):
                if opts.get(key) is not None:
                    value=self.w.method.currentText() if key=="method" and opts[key]!="intensity" else opts[key]
                    lines.append(f"  {key.replace('_',' ').title()}     {value}")
            self.summary.setPlainText("\n".join(lines))
        self.pages.setCurrentIndex(i)
        self.title.setText(f"{i+1} of 6    {self.titles[i]}")
        self.back.setEnabled(i>0)
        self.next.setText("Apply" if i==5 else "Next")
        self.next.setDefault(True)

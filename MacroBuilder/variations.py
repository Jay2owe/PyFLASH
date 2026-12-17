"""Compare filter parameters using the same recipe executor as the editor."""
import numpy as np
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .commands import COMMANDS
from .editor import button, combo, row, note
from .macro import Macro


class Comparison(W.QDialog):
    def __init__(self,owner,indexes):
        super().__init__(owner)
        self.owner=owner
        self.indexes=indexes
        self.setWindowTitle("Compare variations")
        self.resize(800,480)
        box=W.QVBoxLayout(self)
        self.names=W.QLabel()
        self.names.setAlignment(C.Qt.AlignCenter)
        box.addWidget(self.names)
        self.display=W.QLabel()
        self.display.setAlignment(C.Qt.AlignCenter)
        self.display.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        box.addWidget(self.display,1)
        self.flicker=W.QCheckBox("Flicker")
        self.slider=W.QSlider(C.Qt.Horizontal)
        self.slider.setRange(1,owner.slice.maximum())
        self.slider.setValue(owner.slice.value())
        self.slider.setTracking(False)
        self.slider.setEnabled(owner.slice.isEnabled())
        self.slider.valueChanged.connect(self.plane)
        self.timer=C.QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.tick)
        self.flicker.toggled.connect(self.toggle)
        self.finished.connect(lambda *_:self.timer.stop())
        box.addWidget(row(self.flicker,W.QLabel("Z"),self.slider,button("Close",self.accept)))
        self.active=0

    def toggle(self,checked):
        if checked:
            self.timer.start()
        else:
            self.timer.stop()
        self.redraw()

    def tick(self):
        self.active=1-self.active
        self.redraw()

    def plane(self,value):
        self.owner.slice.setValue(value)
        if not self.owner.frames:
            self.reject()
        else:
            self.redraw()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.redraw()

    def redraw(self):
        indexes=[self.indexes[self.active]] if self.flicker.isChecked() else self.indexes
        self.names.setText("     |     ".join(self.owner.names[i] for i in indexes))
        area=self.display.size()
        if area.width()<4 or area.height()<2:
            return
        picture=G.QPixmap(area)
        picture.fill(C.Qt.black)
        painter=G.QPainter(picture)
        try:
            width=area.width()//len(indexes)
            for j,i in enumerate(indexes):
                img=self.owner.frames[i].scaled(width-2,area.height(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation)
                painter.drawPixmap(j*width+(width-img.width())//2,(area.height()-img.height())//2,img)
        finally:
            painter.end()
        self.display.setPixmap(picture)


class Variations(W.QDialog):
    def __init__(self,studio):
        super().__init__(studio)
        self.studio=studio
        self.setWindowTitle("Create Variations")
        self.resize(740,530)
        layout=W.QVBoxLayout(self)
        self.node=combo([])
        self.parameter=combo([])
        self.values=W.QLineEdit()
        self.values.setPlaceholderText("Comma-separated values")
        self.variants=[]
        self.mode=combo(["Sweep parameter","Swap filter"])
        self.mode.setMinimumContentsLength(16)
        self.mode.currentIndexChanged.connect(self.parameters)
        self.sampling=combo(["Values","Linear","Log"])
        self.sampling.currentIndexChanged.connect(self.suggest)
        self.minimum=W.QLineEdit()
        self.maximum=W.QLineEdit()
        self.steps=W.QSpinBox()
        self.steps.setRange(2,48)
        self.steps.setValue(4)
        self.low_high=row(W.QLabel("Min"),self.minimum,W.QLabel("Max"),self.maximum,W.QLabel("Steps"),self.steps)
        self.minimum.textChanged.connect(self.clear)
        self.maximum.textChanged.connect(self.clear)
        self.steps.valueChanged.connect(self.clear)
        self.swaps=W.QListWidget()
        self.swaps.setMaximumHeight(104)
        self.swaps.itemChanged.connect(self.clear)
        self.sweep=row(W.QLabel("Parameter"),self.parameter,W.QLabel("Scale"),self.sampling)
        layout.addWidget(row(W.QLabel("Mode"),self.mode,W.QLabel("Node"),self.node))
        layout.addWidget(self.sweep)
        layout.addWidget(self.swaps)
        self.generate_button=button("Generate",self.generate,True)
        layout.addWidget(row(self.values,self.low_high,self.generate_button))
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.slice.setRange(1,studio.slice.maximum())
        self.slice.setValue(studio.slice.value())
        self.slice.setTracking(False)
        self.slice.valueChanged.connect(self.refresh_planes)
        self.mip=W.QCheckBox("MIP")
        self.mip.setToolTip("Show the maximum intensity projection across slices")
        self.mip.toggled.connect(self.refresh_planes)
        self.shared=W.QCheckBox("Shared display range")
        self.shared.setChecked(True)
        self.shared.toggled.connect(self.refresh_planes)
        self.slice_title=W.QLabel()
        layout.addWidget(row(self.slice_title,self.slice,self.mip,self.shared))
        self.frames=[]
        self.names=[]
        self.compare=button("Compare",self.compare_selected)
        self.montage=button("Save montage",self.save_montage)
        self.grid=W.QListWidget()
        self.grid.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.grid.setViewMode(W.QListView.IconMode)
        self.grid.setResizeMode(W.QListView.Adjust)
        self.grid.setMovement(W.QListView.Static)
        self.grid.setIconSize(C.QSize(200,160))
        self.grid.setSpacing(6)
        self.grid.itemDoubleClicked.connect(self.apply)
        layout.addWidget(self.grid,1)
        self.info=note("")
        layout.addWidget(self.info)
        self.save_button=button("Save preset",self.save)
        self.copy_ijm=button("Copy IJM",self.copy_visible)
        self.copy_ijm.setToolTip("Copy all displayed variants as ImageJ macro text, in display order.")
        self.use=button("Apply selected",self.apply,True)
        layout.addWidget(row(self.compare,self.montage,self.copy_ijm,self.save_button,self.use,button("Cancel",self.reject)))
        self.paths=[]
        self.filters=[]
        def collect(recipe,location):
            for i,step in enumerate(recipe.steps):
                path=location+(i,)
                if step.branch is not None:
                    collect(step.branch,path)
                else:
                    number=".".join(str(p+1) for p in path)
                    self.node.addItem(f"{number}. {COMMANDS[step.name].title}")
                    self.paths.append(path)
                    self.filters.append(step)
        collect(studio.editor.recipe,())
        self.node.currentIndexChanged.connect(self.parameters)
        self.parameter.currentTextChanged.connect(self.suggest)
        self.values.textChanged.connect(self.clear)
        path=studio.editor.canvas.key
        if path in self.paths:
            self.node.setCurrentIndex(self.paths.index(path))
        self.parameters()
        self.refresh_planes()

    def clear(self):
        self.grid.clear()
        self.variants.clear()
        self.names.clear()
        self.frames.clear()
        self.compare.setEnabled(False)
        self.montage.setEnabled(False)
        self.save_button.setEnabled(False)
        self.copy_ijm.setEnabled(False)
        self.use.setEnabled(False)
        self.info.setText("Each variant runs the whole filter on this image.")

    def parameters(self):
        self.clear()
        swap=bool(self.mode.currentIndex())
        self.swaps.setVisible(swap)
        self.sweep.setVisible(not swap)
        self.values.setVisible(not swap and self.sampling.currentIndex()==0)
        self.low_high.setVisible(not swap and self.sampling.currentIndex()!=0)
        self.swaps.clear()
        self.parameter.clear()
        if self.node.currentIndex()<0:
            self.info.setText("Add a filter with a numeric setting first.")
            return
        step=self.filters[self.node.currentIndex()]
        if swap:
            for op in sorted(COMMANDS.values(),key=lambda op:(op.category,op.title)):
                if op.name==step.name:
                    continue
                item=W.QListWidgetItem(f"{op.category} · {op.title}")
                item.setData(C.Qt.UserRole,op.name)
                item.setCheckState(C.Qt.Unchecked)
                self.swaps.addItem(item)
            self.info.setText("Select replacement filters. Each uses its default settings. The first tile is the original.")
        else:
            self.parameter.addItems([key for key in COMMANDS[step.name].defaults() if key not in ("method","white")])
            if not self.parameter.count():
                self.info.setText("This filter has no parameters. Choose Swap filter.")

    def suggest(self):
        self.clear()
        key=self.parameter.currentText()
        if not key:
            return
        step=self.filters[self.node.currentIndex()]
        value=step.params.get(key,COMMANDS[step.name].defaults()[key])
        delta=max(1,abs(value)*.25)
        if isinstance(value,int):
            delta=round(delta)
        self.values.setVisible(not self.sampling.currentIndex())
        self.low_high.setVisible(bool(self.sampling.currentIndex()))
        self.minimum.setText(f"{value:g}")
        self.maximum.setText(f"{value+2*delta:g}")
        self.values.setText(", ".join(f"{v:g}" for v in (value,value+delta,value+2*delta)))

    def settings(self):
        node=self.node.currentIndex()
        if node<0:
            raise ValueError("Add a filter first.")
        step=self.filters[node]
        if self.mode.currentIndex():
            yield COMMANDS[step.name].title+" (baseline)",None
            for i in range(self.swaps.count()):
                item=self.swaps.item(i)
                if item.checkState()==C.Qt.Checked:
                    op=COMMANDS[item.data(C.Qt.UserRole)]
                    yield op.title,dict(command=op.name,parameters=op.defaults())
            return
        key=self.parameter.currentText()
        if not key:
            raise ValueError("Choose a filter with numeric settings.")
        if self.sampling.currentIndex():
            low,high=float(self.minimum.text()),float(self.maximum.text())
            if not np.isfinite([low,high]).all() or high<=low:
                raise ValueError("Max must be greater than Min.")
            log=self.sampling.currentIndex()==2
            if log and low<=0:
                raise ValueError("Log spacing needs positive values.")
            values=(np.geomspace if log else np.linspace)(low,high,self.steps.value())
        else:
            values=[float(v) for v in self.values.text().split(",")]
        if not 2<=len(values)<=48 or not np.isfinite(values).all() or len(set(values))!=len(values):
            raise ValueError("Supply 2 to 48 different finite values.")
        for value in values:
            params={**COMMANDS[step.name].defaults(),**step.params}
            params[key]=int(value) if float(value).is_integer() else float(value)
            yield f"{key} = {value:g}",dict(command=step.name,parameters=params)

    def generate(self):
        self.clear()
        try:
            choices=list(self.settings())
            if not 2<=len(choices)<=48:
                raise ValueError("Select 1 to 47 alternatives to the baseline.")
            for caption,replacement in choices:
                doc=self.studio.editor.recipe.to_dict()
                chain=doc
                path=self.paths[self.node.currentIndex()]
                for i in path[:-1]:
                    chain=chain["steps"][i]["branch"]
                if replacement:
                    chain["steps"][path[-1]].update(replacement)
                self.variants.append(Macro.from_dict(doc))
                self.names.append(caption)
            self.refresh_planes()
            if self.variants:
                self.studio.variation_log.append(self.node.currentText()+" / "+", ".join(self.names))
        except Exception as exc:
            self.clear()
            self.info.setText(str(exc))

    def refresh_planes(self,*_):
        self.slice.setEnabled(not self.mip.isChecked() and self.slice.maximum()>1)
        self.slice_title.setText("All slices" if self.mip.isChecked() else f"Z {self.slice.value()} / {self.slice.maximum()}")
        if not self.variants:
            return
        try:
            planes=[]
            for recipe in self.variants:
                data=recipe.run(self.studio.input,channels=self.studio.channels)
                if data.ndim>2:
                    data=data.max(axis=0) if self.mip.isChecked() else data[self.slice.value()-1]
                stride=max(1,(max(data.shape)+767)//768)
                planes.append(data[::stride,::stride].astype(np.float32,copy=True))
            low=min(p.min() for p in planes)
            high=max(p.max() for p in planes)
            self.frames.clear()
            selected=max(0,self.grid.currentRow())
            self.grid.clear()
            for plane,name in zip(planes,self.names):
                a,b=(low,high) if self.shared.isChecked() else (plane.min(),plane.max())
                pixels=np.ascontiguousarray((plane-a)*255/(b-a or 1),dtype=np.uint8)
                if a==b and a>0:
                    pixels.fill(255)
                h,w=pixels.shape
                q=G.QImage(pixels.data,w,h,w,G.QImage.Format_Grayscale8)
                frame=G.QPixmap.fromImage(q.copy())
                self.frames.append(frame)
                thumb=frame.scaled(200,160,C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation)
                icon=G.QIcon(thumb)
                icon.addPixmap(thumb,G.QIcon.Selected)
                self.grid.addItem(W.QListWidgetItem(icon,name))
            self.grid.setCurrentRow(selected)
            for btn in (self.compare,self.montage,self.copy_ijm,self.save_button,self.use):
                btn.setEnabled(True)
            self.info.setText("Select a tile to apply it. Ctrl-click a second tile to compare. Montage saves the displayed previews.")
        except Exception as exc:
            self.clear()
            self.info.setText(str(exc))

    def compare_selected(self):
        indexes=sorted({self.grid.row(item) for item in self.grid.selectedItems()})
        if len(indexes)==1:
            indexes=sorted({indexes[0],0 if indexes[0] else 1})
        if len(indexes)!=2:
            self.info.setText("Select two tiles to compare.")
            return
        self.comparison=Comparison(self,indexes)
        self.comparison.open()

    def save_montage(self):
        path=W.QFileDialog.getSaveFileName(self,"Save a new montage","montage.png","PNG (*.png)")[0]
        if not path:
            return
        try:
            columns=int(np.ceil(np.sqrt(len(self.frames))))
            rows=(len(self.frames)+columns-1)//columns
            canvas=G.QImage(columns*340,rows*288,G.QImage.Format_RGB32)
            canvas.fill(C.Qt.white)
            painter=G.QPainter(canvas)
            try:
                for i,(name,frame) in enumerate(zip(self.names,self.frames)):
                    x,y=i%columns*340,i//columns*288
                    tile=frame.scaled(332,250,C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation)
                    painter.drawPixmap(x+(340-tile.width())//2,y+(250-tile.height())//2,tile)
                    painter.drawText(C.QRect(x+2,y+250,336,36),C.Qt.AlignCenter|C.Qt.TextWordWrap,name)
            finally:
                painter.end()
            buf=C.QBuffer()
            buf.open(C.QIODevice.WriteOnly)
            if not canvas.save(buf,"PNG"):
                raise IOError("Could not encode the montage.")
            with open(path,"xb") as output:
                output.write(bytes(buf.data()))
            self.info.setText(f"Saved {path}")
        except Exception as exc:
            self.info.setText(str(exc))

    def copy_visible(self):
        blocks=[]
        try:
            for index in range(self.grid.count()):
                if self.grid.item(index).isHidden():
                    continue
                label=" ".join(self.names[index].splitlines())
                body=self.variants[index].to_imagej().split("\n",2)[2]
                blocks.append(f"// VARIANT: {label}\n{body}")
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        if blocks:
            W.QApplication.clipboard().setText("\n".join(blocks))
            self.info.setText(f"Copied {len(blocks)} variants. Run one block at a time on the original image.")

    def save(self):
        if self.grid.currentRow()>=0:
            from .imagej import save_dialog,save_with_status
            path=save_dialog(self)
            if path:
                try:
                    self.info.setText(save_with_status(self.variants[self.grid.currentRow()],path))
                except Exception as exc:
                    self.info.setText(str(exc))

    def apply(self,*_):
        index=self.grid.currentRow()
        if index>=0:
            self.studio.editor.set_recipe(self.variants[index])
            self.studio.editor.canvas.select(self.paths[self.node.currentIndex()])
            self.studio.process()
            self.accept()

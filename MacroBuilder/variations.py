"""Compare filter parameters using the same recipe executor as the editor."""
import numpy as np
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .commands import COMMANDS
from .display import plane_pixmap
from .editor import button, combo, row, note
from .macro import Macro


class Comparison(W.QDialog):
    def __init__(self,owner,indexes):
        super().__init__(owner)
        self.owner=owner
        self.indexes=indexes
        self.active=0
        self.setWindowTitle("Compare variations")
        self.resize(800,480)
        box=W.QVBoxLayout(self)
        self.flicker=W.QCheckBox("Flicker")
        self.flicker.setToolTip("Press Space to switch between alternating and side-by-side images.")
        self.rate=W.QDoubleSpinBox()
        self.rate.setAccessibleName("Flicker rate")
        self.rate.setRange(.5,5.)
        self.rate.setDecimals(1)
        self.rate.setSingleStep(.5)
        self.rate.setValue(2.)
        self.rate.setSuffix(" Hz")
        self.rate.setToolTip("Complete left–right cycles per second")
        self.depth=W.QLabel()
        toolbar=W.QHBoxLayout()
        toolbar.addWidget(self.flicker)
        toolbar.addWidget(self.rate)
        toolbar.addWidget(W.QLabel("Space to toggle"))
        toolbar.addStretch()
        toolbar.addWidget(self.depth)
        toolbar.addWidget(button("Close",self.accept))
        box.addLayout(toolbar)
        self.slider=W.QSlider(C.Qt.Vertical)
        self.slider.setInvertedAppearance(True)
        self.slider.setAccessibleName("Shared Z slice")
        self.slider.setRange(1,owner.slice.maximum())
        self.slider.setValue(owner.slice.value())
        self.slider.setTracking(False)
        self.slider.setEnabled(owner.slice.isEnabled())
        self.slider.valueChanged.connect(self.plane)
        self.timer=C.QTimer(self)
        self.rate.valueChanged.connect(self.set_rate)
        self.set_rate(self.rate.value())
        self.timer.timeout.connect(self.tick)
        self.flicker.toggled.connect(self.toggle)
        shortcut=getattr(G,"QShortcut",None) or W.QShortcut
        self.space=shortcut(G.QKeySequence("Space"),self)
        self.space.setAutoRepeat(False)
        self.space.activated.connect(self.flicker.toggle)
        self.finished.connect(lambda *_:self.timer.stop())
        body=W.QHBoxLayout()
        self.tiles=[]
        self.images=[]
        self.promote=[]
        self.save=[]
        for index in indexes:
            tile=W.QWidget()
            layout=W.QVBoxLayout(tile)
            layout.setContentsMargins(0,0,0,0)
            caption=W.QLabel(owner.names[index])
            caption.setAlignment(C.Qt.AlignCenter)
            caption.setWordWrap(True)
            layout.addWidget(caption)
            image=W.QLabel()
            image.setAlignment(C.Qt.AlignCenter)
            image.setStyleSheet("background: #1a1a1a;")
            image.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
            layout.addWidget(image,1)
            promote=button("Promote",lambda i=index:self.apply_tile(i))
            save=button("Save",lambda i=index:self.save_tile(i))
            promote.setToolTip("Apply this recipe to the visual pipeline")
            save.setToolTip("Save this recipe as a preset")
            if index:
                layout.addWidget(row(promote,save))
            else:
                layout.addSpacing(promote.sizeHint().height()+layout.spacing())
            self.promote.append(promote)
            self.save.append(save)
            self.tiles.append(tile)
            self.images.append(image)
            body.addWidget(tile,1)
        body.addWidget(self.slider)
        box.addLayout(body,1)
        self.message=note("")
        self.message.hide()
        box.addWidget(self.message)
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)

    def set_rate(self,hz):
        self.timer.setInterval(int(500/hz+.5))

    def apply_tile(self,index):
        self.owner.apply_recipe(index)
        for i,btn in zip(self.indexes,self.promote):
            btn.setText("Applied" if i==index else "Promote")
            btn.setEnabled(i!=index)

    def save_tile(self,index):
        self.timer.stop()
        try:
            message=self.owner.save_recipe(index,self)
            if message:
                self.message.setText(message)
                self.message.show()
        finally:
            if self.flicker.isChecked() and self.isVisible():
                self.timer.start()

    def toggle(self,checked):
        self.active=0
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
        self.depth.setText(self.owner.slice_title.text())
        for j,tile in enumerate(self.tiles):
            tile.setVisible(not self.flicker.isChecked() or self.active==j)
        self.layout().activate()
        for j,image in enumerate(self.images):
            if self.tiles[j].isHidden():
                continue
            self.tiles[j].layout().activate()
            frame=self.owner.frames[self.indexes[j]]
            image.setPixmap(frame.scaled(image.size(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation))


class TileGrid(W.QListWidget):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_tiles()

    def fit_tiles(self):
        if not self.count():
            return
        # Fiji's near-square grid, with scrolling for extra tiles or narrow screens.
        cols=min(4,int(np.ceil(np.sqrt(self.count()))))
        # A transient scrollbar during relayout must not push the last column
        # onto a new row and keep the scrollbar there permanently.
        available=self.maximumViewportSize()
        usable=available.width()-self.verticalScrollBar().sizeHint().width()-4
        gap=2*self.spacing()
        cols=min(cols,max(1,usable//(218+gap)))
        rows=min(4,(self.count()+cols-1)//cols)
        width=max(218,usable//cols-gap-1)
        height=max(132,available.height()//rows-gap-1)
        size=C.QSize(width,height)
        for i in range(self.count()):
            item=self.item(i)
            tile=self.itemWidget(item)
            if tile is None or item.sizeHint()==size:
                continue
            item.setSizeHint(size)
            tile.preview.setPixmap(tile.frame.scaled(width-8,height-66,C.Qt.KeepAspectRatio,
                                                     C.Qt.SmoothTransformation))
        self.doItemsLayout()


class Variations(W.QDialog):
    def __init__(self,studio):
        super().__init__(studio)
        self.studio=studio
        self.setWindowTitle("Create Variations")
        self.resize(810,710)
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
        self.grid=TileGrid()
        self.grid.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.grid.setViewMode(W.QListView.IconMode)
        self.grid.setResizeMode(W.QListView.Adjust)
        self.grid.setMovement(W.QListView.Static)
        self.grid.setSpacing(6)
        self.grid.itemDoubleClicked.connect(self.apply)
        self.grid.currentRowChanged.connect(self.update_actions)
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
        self.applied=None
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
            self.names.append("RAW")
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
        if not self.names:
            return
        try:
            planes=[]
            for recipe in [None,*self.variants]:
                data=self.studio.input if recipe is None else recipe.run(self.studio.input,channels=self.studio.channels)
                if data.ndim>2:
                    data=data.max(axis=0) if self.mip.isChecked() else data[self.slice.value()-1]
                stride=max(1,(max(data.shape)+767)//768)
                planes.append(data[::stride,::stride].astype(np.float32,copy=True))
            limits=self.studio.source_range or (planes[0].min(),planes[0].max())
            channel=max(0,self.studio.primary.currentIndex()-1)
            palette=None
            if not self.studio.grey and channel<len(self.studio.palettes):
                palette=self.studio.palettes[channel]
            self.frames.clear()
            selected=self.grid.currentRow()
            if selected<0 or selected>=len(self.names):
                selected=min(1,len(self.variants))
            picked=[self.grid.row(item) for item in self.grid.selectedItems()]
            self.buttons={}
            self.grid.clear()
            for plane,name in zip(planes,self.names):
                frame=plane_pixmap(plane,limits if self.shared.isChecked() else None,palette)
                self.frames.append(frame)
                self.add_tile(name,frame)
            self.grid.fit_tiles()
            self.grid.setCurrentRow(selected)
            for i in picked:
                if i<self.grid.count():
                    self.grid.item(i).setSelected(True)
            self.montage.setEnabled(True)
            self.compare.setEnabled(bool(self.variants))
            self.copy_ijm.setEnabled(bool(self.variants))
            self.update_actions(selected)
            self.info.setText("Select a tile to compare with RAW. Ctrl-click a second tile to compare two variants."
                              if self.variants else "Only RAW remains. Generate new variations to try again.")
        except Exception as exc:
            self.clear()
            self.info.setText(str(exc))

    def update_actions(self,index):
        self.use.setEnabled(index>0)
        self.save_button.setEnabled(index>0)

    def add_tile(self,name,frame):
        index=self.grid.count()
        item=W.QListWidgetItem()
        item.setData(C.Qt.AccessibleTextRole,name)
        item.setToolTip(name)
        self.grid.addItem(item)
        tile=W.QWidget()
        layout=W.QVBoxLayout(tile)
        layout.setContentsMargins(4,4,4,4)
        layout.setSpacing(2)
        caption=W.QLabel(name)
        caption.setAlignment(C.Qt.AlignCenter)
        caption.setToolTip(name)
        layout.addWidget(caption)
        preview=W.QLabel()
        preview.setAlignment(C.Qt.AlignCenter)
        preview.setStyleSheet("background: #1a1a1a;")
        tile.preview=preview
        tile.frame=frame
        preview.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        layout.addWidget(preview,1)
        if index:
            promote=button("Promote",lambda:self.apply_recipe(index))
            save=button("Save",lambda:self.save_tile(index))
            remove=button("×",lambda:self.eliminate(index))
            remove.setToolTip("Eliminate this variation")
            remove.setAccessibleName("Eliminate "+name)
            remove.setFixedWidth(30)
            for btn in (promote,save,remove):
                btn.setAutoDefault(False)
            self.buttons[index]=(promote,save,remove)
            if self.applied==index:
                promote.setText("Applied")
                promote.setEnabled(False)
            layout.addWidget(row(promote,save,remove))
        else:
            layout.addSpacing(self.use.sizeHint().height()+2)
        self.grid.setItemWidget(item,tile)
        tile.setAutoFillBackground(False)

    def eliminate(self,index):
        if not 0<index<=len(self.variants):
            return
        self.studio.variation_log.append("Eliminated "+self.names.pop(index))
        self.variants.pop(index-1)
        if self.applied==index:
            self.applied=None
        elif self.applied and self.applied>index:
            self.applied-=1
        self.grid.clear()
        self.refresh_planes()
        if len(self.variants)==1:
            self.compare_selected()

    def compare_selected(self):
        indexes=sorted({self.grid.row(item) for item in self.grid.selectedItems()})
        if len(indexes)==1:
            indexes=[0,indexes[0] or 1]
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
            for index in range(1,self.grid.count()):
                if self.grid.item(index).isHidden():
                    continue
                label=" ".join(self.names[index].splitlines())
                body=self.variants[index-1].to_imagej().split("\n",2)[2]
                blocks.append(f"// VARIANT: {label}\n{body}")
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        if blocks:
            W.QApplication.clipboard().setText("\n".join(blocks))
            self.info.setText(f"Copied {len(blocks)} variants. Run one block at a time on the original image.")

    def save_recipe(self,index,parent):
        from .imagej import save_dialog,save_with_status
        path=save_dialog(parent)
        if path:
            try:
                return save_with_status(self.variants[index-1],path)
            except Exception as exc:
                return str(exc)

    def save(self):
        self.save_tile(self.grid.currentRow())

    def save_tile(self,index):
        if index>0:
            message=self.save_recipe(index,self)
            if message:
                self.info.setText(message)

    def apply_recipe(self,index):
        self.studio.editor.set_recipe(self.variants[index-1])
        self.applied=index
        for i,(promote,_,_) in self.buttons.items():
            promote.setText("Applied" if i==index else "Promote")
            promote.setEnabled(i!=index)
        self.studio.variation_log.append("Applied "+self.names[index])
        self.studio.editor.canvas.select(self.paths[self.node.currentIndex()])
        self.studio.process()

    def apply(self,*_):
        index=self.grid.currentRow()
        if index>0:
            self.apply_recipe(index)
            self.accept()

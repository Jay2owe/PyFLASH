"""Standalone visual image recipe editor."""
from pathlib import Path
import numpy as np
from qtpy import QtWidgets as W, QtCore as C, QtGui as G
from . import demo_data, read_image, run_pipeline, Macro
from .editor import MacroEditor, button, row, note

_windows=set()


class Studio(W.QWidget):
    applied=C.Signal()

    def __init__(self,image=None,*,embedded=False,managed=False):
        super().__init__()
        self.setWindowTitle("Filter Builder")
        self.resize(1220,790)
        self.setMinimumSize(760,510)
        self.setStyleSheet("""
        QWidget { color:#212121; font-family:'Segoe UI'; font-size:12px; }
        Studio { background:#f5f5f5; }
        QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QListWidget {
          background:white; border:1px solid #c3c8cd; border-radius:3px; padding:4px; }
        QPushButton:hover { background:#f0f5fc; }
        QPushButton[primary=true],QPushButton:checked {
          background:#ebf8ef; color:#25673e; border:1px solid #6fad82; }
        QListWidget::item {padding:6px;}
        QListWidget::item:selected {background:#deefe7;color:#212121;}
        QLabel[heading=true] {font-size:15px;font-weight:600;color:#37474f;}
        QScrollArea { border:none; }""")
        root=W.QVBoxLayout(self)
        outer=W.QSplitter(C.Qt.Horizontal)
        outer.setChildrenCollapsible(False)
        root.addWidget(outer,1)
        previews=W.QWidget()
        left=W.QVBoxLayout(previews)
        left.setContentsMargins(0,0,4,0)
        outer.addWidget(previews)
        self.name=note("")
        if embedded:
            left.addWidget(self.name)
        else:
            left.addWidget(row(self.name,button("Open TIFF",self.open_file),button("Practice",lambda:self.load(None))))
        self.raw,self.result=W.QLabel(),W.QLabel()
        for view in (self.raw,self.result):
            view.setAlignment(C.Qt.AlignCenter)
            view.setMinimumSize(60,60)
            view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
            view.setStyleSheet("background:black;")
        left.addWidget(self.raw,1)
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.depth=note("")
        left.addWidget(row(self.depth,self.slice))
        self.prefix=button("Preview to selected point",lambda:self.preview(True))
        self.prefix.setCheckable(True)
        self.full=button("Preview full filter",lambda:self.preview(False))
        self.full.setCheckable(True)
        self.full.setChecked(True)
        left.addWidget(row(self.prefix,self.full))
        left.addWidget(row(button("Large view",self.large_view),button("Brightness/Contrast",self.contrast)))
        left.addWidget(self.result,1)
        self.variation_log=[]
        self.variation_actions=row(button("Create Variations",self.variations),button("Variation Log",self.log))
        left.addWidget(self.variation_actions)
        self.editor=MacroEditor(split=True)
        self.primary=W.QComboBox()
        self.primary.currentIndexChanged.connect(self.switch_channel)
        if not embedded:
            self.editor.pipeline.layout().insertWidget(1,row(note("Primary channel"),self.primary,button("Add channel",self.add_channel)))
        for pane in (self.editor.pipeline,self.editor):
            scroll=W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(pane)
            scroll.setMinimumWidth(215)
            outer.addWidget(scroll)
            if pane is self.editor.pipeline:
                self.chain_scroll=scroll
        outer.setSizes([410,430,350])
        outer.splitterMoved.connect(lambda *_:self.draw())
        self.status=note("")
        root.addWidget(self.status)
        if managed:
            self.actions=row(button("Batch TIFF files",self.batch),button("Export processed TIFF",self.export),
                             button("Save Macro",self.apply,True),button("Cancel",self.close))
            root.addWidget(self.actions)
        elif embedded:
            root.addWidget(row(button("Save Macro",self.apply,True),button("Cancel",self.close)))
        else:
            root.addWidget(row(button("Batch TIFF files",self.batch),button("Export processed TIFF",self.export),
                               button("Save Macro",self.editor.save,True),button("Cancel",self.close)))
        self.timer=C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.process)
        self.editor.changed.connect(lambda:self.timer.start(100))
        self.editor.error.connect(self.status.setText)
        self.editor.steps.currentRowChanged.connect(lambda *_:self.timer.start(100) if self.prefix.isChecked() else None)
        self.prefix.toggled.connect(lambda checked:self.full.setChecked(not checked))
        self.prefix.toggled.connect(self.process)
        self.slice.valueChanged.connect(self.draw)
        self.editor.set_recipe(Macro().gaussian(sigma=1).threshold(value=65),reset=True)
        self.load(image)

    def apply(self):
        self.prefix.setChecked(False)
        self.process()
        if self.output is not None:
            self.applied.emit()
            self.close()

    def load(self,image):
        a=demo_data() if image is None else read_image(image)
        self.channels={}
        self.variation_log.clear()
        self.editor.set_channels([])
        self.practice=image is None
        self.original=a
        self.input=a
        self.display_range=None
        self.primary.blockSignals(True)
        self.primary.clear()
        self.primary.addItem("@input")
        self.primary.blockSignals(False)
        self.output=None
        self.name.setText("Practice stack" if image is None else Path(image).name if isinstance(image,(str,Path)) else "Array")
        self.slice.setRange(1,1 if a.ndim==2 else len(a))
        self.slice.setValue((self.slice.maximum()+1)//2)
        self.process()

    def open_file(self):
        p=W.QFileDialog.getOpenFileName(self,"Open grayscale TIFF","","TIFF (*.tif *.tiff)")[0]
        if p:
            try:
                self.load(p)
            except Exception as exc:
                self.status.setText(str(exc))

    def add_channel(self):
        p=W.QFileDialog.getOpenFileName(self,"Open aligned channel","","TIFF (*.tif *.tiff)")[0]
        if p:
            try:
                a=read_image(p)
                if a.shape!=self.input.shape:
                    raise ValueError("Use a channel with the same dimensions")
                key,ok=W.QInputDialog.getText(self,"Branch channel","Name",text=Path(p).stem)
                if ok:
                    if not key.strip() or key in self.channels or key=="@input":
                        raise ValueError("Use a new channel name")
                    self.channels[key]=a
                    self.primary.addItem(key)
                    self.editor.set_channels(self.channels)
                    self.process()
            except Exception as exc:
                self.status.setText(str(exc))

    def switch_channel(self,*_):
        self.input=self.channels.get(self.primary.currentText(),self.original)
        self.display_range=None
        self.process()

    def preview(self,selected):
        self.prefix.setChecked(selected)
        self.full.setChecked(not selected)
        self.process()

    def large_view(self):
        if self.output is None:
            return
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Large view")
        layout=W.QVBoxLayout(dialog)
        view=W.QLabel()
        view.setAlignment(C.Qt.AlignCenter)
        view.setStyleSheet("background:black")
        view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
        layout.addWidget(view,1)
        slider=W.QSlider(C.Qt.Horizontal)
        slider.setRange(1,self.slice.maximum())
        slider.setValue(self.slice.value())
        slider.valueChanged.connect(self.slice.setValue)
        layout.addWidget(slider)
        dialog.resize(850,690)
        self.enlarged=view
        try:
            C.QTimer.singleShot(0,self.draw)
            dialog.exec()
        finally:
            self.enlarged=None

    def variations(self):
        from .variations import Variations
        Variations(self).exec()

    def log(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Variation Log")
        layout=W.QVBoxLayout(dialog)
        text=W.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n".join(self.variation_log) or "No variations generated.")
        layout.addWidget(text)
        layout.addWidget(button("Close",dialog.accept))
        dialog.exec()

    def contrast(self):
        if self.output is None:
            return
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Brightness/Contrast")
        form=W.QFormLayout(dialog)
        old=self.display_range
        limits=[]
        for label,value in zip(("Minimum","Maximum"),old or (self.output.min(),self.output.max())):
            spin=W.QDoubleSpinBox()
            spin.setRange(-1e12,1e12)
            spin.setDecimals(5)
            spin.setValue(float(value))
            limits.append(spin)
            form.addRow(label,spin)
        def update():
            lo,hi=(w.value() for w in limits)
            apply.setEnabled(hi>lo)
            if hi>lo:
                self.display_range=lo,hi
                self.draw()
        def auto():
            self.display_range=None
            dialog.accept()
        for spin in limits:
            spin.valueChanged.connect(update)
        apply=button("OK",dialog.accept)
        form.addRow(row(button("Auto",auto),apply,button("Cancel",dialog.reject)))
        update()
        if not dialog.exec():
            self.display_range=old
        self.draw()

    def process(self,*_):
        try:
            self.timer.stop()
            recipe=self.editor.recipe
            end=max(0,self.editor.steps.currentRow()+1) if self.prefix.isChecked() and recipe.steps else len(recipe.steps)
            self.output=recipe.run(self.input,channels=self.channels,until=end)
            self.status.setText(f"Step {end} of {len(recipe.steps)}   ·   {self.output.dtype}   ·   Range {self.output.min():.4g} to {self.output.max():.4g}\nEach preview uses its own display range. Export runs every step.")
        except Exception as exc:
            self.output=None
            self.status.setText(str(exc))
        self.draw()

    def draw(self,*_):
        if not hasattr(self,"input"):
            return
        k=self.slice.value()
        self.depth.setText(f"Z  {k} / {self.slice.maximum()}")
        views=[(self.raw,self.input),(self.result,self.output)]
        if getattr(self,"enlarged",None) is not None:
            views.append((self.enlarged,self.output))
        for view,data in views:
            if data is None:
                view.clear()
                continue
            a=np.asarray(data if data.ndim==2 else data[k-1],float)
            lo,hi=(self.display_range if view is not self.raw and self.display_range else (a.min(),a.max()))
            p=np.ascontiguousarray(np.clip((a-lo)*255/(hi-lo or 1),0,255),dtype=np.uint8)
            if hi==lo and a.flat[0]>0:
                p[:]=255
            q=G.QImage(p.data,p.shape[1],p.shape[0],p.strides[0],G.QImage.Format_Grayscale8).copy()
            view.setPixmap(G.QPixmap.fromImage(q).scaled(view.size(),C.Qt.KeepAspectRatio,C.Qt.SmoothTransformation))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.draw()

    def export(self):
        self.write(self.input,self.channels)

    def batch(self):
        paths=W.QFileDialog.getOpenFileNames(self,"Select grayscale inputs","","TIFF (*.tif *.tiff)")[0]
        if paths:
            self.write({str(i)+"-"+Path(p).stem:p for i,p in enumerate(paths,1)},None)

    def write(self,source,channels):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose a parent folder")
        if folder:
            name,ok=W.QInputDialog.getText(self,"New output folder","Name",text="Processed images")
            if not ok:
                return
            try:
                if not name.strip() or name in (".","..") or Path(name).name!=name:
                    raise ValueError("Enter a new folder name")
                run_pipeline(source,self.editor.recipe,channels=channels,output=Path(folder)/name)
                self.status.setText(f"Saved TIFFs and both recipes in {name}")
            except Exception as exc:
                self.status.setText(str(exc))


def launch(image=None):
    app=W.QApplication.instance()
    own=app is None
    app=app or W.QApplication([])
    from .session import Session
    studio=Session(image)
    _windows.add(studio)
    studio.setAttribute(C.Qt.WA_DeleteOnClose)
    studio.destroyed.connect(lambda *_:_windows.discard(studio))
    studio.show()
    return app.exec() if own else studio

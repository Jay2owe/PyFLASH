"""Standalone visual image recipe editor."""
from pathlib import Path
import numpy as np
from qtpy import QtWidgets as W, QtCore as C, QtGui as G
from . import demo_data, read_image, run_pipeline, Macro
from .editor import MacroEditor, button, row, note

_windows=set()


class Studio(W.QWidget):
    def __init__(self,image=None):
        super().__init__()
        self.setWindowTitle("MacroBuilder · Image recipes")
        self.resize(1150,750)
        self.setMinimumSize(730,500)
        self.setStyleSheet("""
        QWidget { background:#f3f7fa; color:#17394a; font-size:13px; }
        QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QListWidget { background:white; border:1px solid #b9cfdc; border-radius:5px; padding:5px; }
        QPushButton:hover { background:#dcf6ef; }
        QPushButton[primary=true] { background:#08776f; color:white; }
        QListWidget::item:selected {background:#d4f1eb;color:#153f49;}
        QScrollArea { border:none; }""")
        outer=W.QHBoxLayout(self)
        left=W.QVBoxLayout()
        outer.addLayout(left,1)
        self.name=note("")
        self.name.setStyleSheet("font-size:17px;font-weight:600")
        left.addWidget(row(self.name,button("Open TIFF",self.open_file),button("Add channel",self.add_channel),
                           button("Practice",lambda:self.load(None))))
        self.raw,self.result=W.QLabel(),W.QLabel()
        for view in (self.raw,self.result):
            view.setAlignment(C.Qt.AlignCenter)
            view.setMinimumSize(60,80)
            view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
            view.setStyleSheet("background:#102330;border-radius:6px;")
        previews=W.QHBoxLayout()
        for title,view in (("Original",self.raw),("Processed",self.result)):
            box=W.QVBoxLayout()
            box.addWidget(note(title))
            box.addWidget(view,1)
            previews.addLayout(box)
        left.addLayout(previews,1)
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.depth=note("")
        self.prefix=W.QCheckBox("Stop at selected step")
        left.addWidget(row(self.depth,self.slice,self.prefix))
        self.status=note("")
        self.status.setMinimumHeight(50)
        left.addWidget(self.status)
        left.addWidget(row(button("Export processed TIFF",self.export,True),button("Batch TIFF files",self.batch)))
        self.editor=MacroEditor()
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.editor)
        scroll.setMinimumWidth(330)
        scroll.setMaximumWidth(390)
        outer.addWidget(scroll)
        self.timer=C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.process)
        self.editor.changed.connect(lambda:self.timer.start(100))
        self.editor.error.connect(self.status.setText)
        self.editor.steps.currentRowChanged.connect(lambda *_:self.timer.start(100) if self.prefix.isChecked() else None)
        self.prefix.toggled.connect(self.process)
        self.slice.valueChanged.connect(self.draw)
        self.editor.set_recipe(Macro().gaussian(sigma=1).threshold(value=65),reset=True)
        self.load(image)

    def load(self,image):
        a=demo_data() if image is None else read_image(image)
        self.channels={}
        self.editor.set_channels([])
        self.input=a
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
                    self.editor.set_channels(self.channels)
                    self.process()
            except Exception as exc:
                self.status.setText(str(exc))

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
        for view,data in ((self.raw,self.input),(self.result,self.output)):
            if data is None:
                view.clear()
                continue
            a=np.asarray(data if data.ndim==2 else data[k-1],float)
            p=np.ascontiguousarray((a-a.min())*255/(np.ptp(a) or 1),dtype=np.uint8)
            if np.ptp(a)==0 and a.flat[0]>0:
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
    studio=Studio(image)
    _windows.add(studio)
    studio.setAttribute(C.Qt.WA_DeleteOnClose)
    studio.destroyed.connect(lambda *_:_windows.discard(studio))
    studio.show()
    return app.exec() if own else studio

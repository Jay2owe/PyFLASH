"""Standalone Macro Builder session and workflow launcher."""
from pathlib import Path
import json
import numpy as np
import tifffile
from qtpy import QtCore as C, QtGui as G, QtWidgets as W
from . import Macro, demo_data, read_image, run_pipeline
from .desktop import Studio
from .editor import button, heading, note


def tile_icon(kind):
    pix=G.QPixmap(60,60)
    pix.fill(C.Qt.transparent)
    p=G.QPainter(pix)
    p.setRenderHint(G.QPainter.Antialiasing)
    def ink(color):
        p.setPen(G.QPen(G.QColor(color),3))
    ink("#455967")
    if kind==0:
        p.drawLine(30,10,30,50)
        p.setBrush(G.QColor("#e6f2ff"))
        for x,y in [(11,5),(17,24),(11,43)]:
            p.drawRoundedRect(x,y,60-2*x,12,3,3)
    elif kind==1:
        p.drawEllipse(7,7,46,46)
        ink("#c04141")
        p.setBrush(G.QColor("#c04141"))
        p.drawEllipse(18,18,24,24)
    elif kind==2:
        p.drawRoundedRect(5,6,50,48,5,5)
        ink("#337752")
        p.setBrush(G.QColor("#9fd7b6"))
        for x,y,r in [(14,14,13),(34,18,10),(24,33,13)]:
            p.drawEllipse(x,y,r,r)
    else:
        p.setBrush(G.QColor("#f8d888"))
        p.drawRoundedRect(5,11,23,20,3,3)
        p.drawRoundedRect(5,18,50,31,3,3)
        p.drawLine(17,34,43,34)
        p.drawLine(34,26,43,34)
        p.drawLine(34,42,43,34)
    p.end()
    return G.QIcon(pix)


def batch_program(recipe):
    return recipe.to_python()+'''
from argparse import ArgumentParser
from pathlib import Path
from MacroBuilder import run_pipeline

if __name__ == "__main__":
    parser = ArgumentParser(description="Process grayscale TIFF files in a folder")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New output folder")
    args = parser.parse_args()
    paths = sorted(p for p in args.source.iterdir()
                   if p.is_file() and p.suffix.lower() in (".tif", ".tiff"))
    run_pipeline({f"{i}-{p.stem}": p for i,p in enumerate(paths,1)},
                 recipe, output=args.output)
'''


def session_settings():
    return C.QSettings("MacroBuilder","Desktop")


def needs_channels(recipe):
    return any((step.channel!="@input" and not step.channel.startswith("@node:"))
               or needs_channels(step.branch) for step in recipe.steps if step.branch is not None)


CONTAINERS=".lif .czi .nd2 .oib .oif .lsm .zvi .ome .ims .vsi .lei .mvd2 .mrxs .svs .scn".split()


class Session(W.QWidget):
    def __init__(self,image=None):
        super().__init__()
        self.setWindowTitle("Macro Builder")
        self.resize(980,470)
        self.settings=session_settings()
        self.recipe=Macro()
        self.channels={}
        self.primary="@input"
        self.current=image
        self.setStyleSheet("""
        QWidget {font: 13px 'Segoe UI';color:#243339;background:#f5f5f5;}
        QPushButton,QToolButton,QComboBox,QPlainTextEdit {
            border:1px solid #b9c1c6;background:white;padding:5px;border-radius:4px;}
        QPushButton:hover,QToolButton:hover {background:#e6f0fa;border-color:#5086bf;}
        QWidget:disabled {color:#858e92;background:#eee;}
        QLabel[heading=true] {font-weight:600;}
        QPlainTextEdit {font:13px Consolas,monospace;}
        QProgressBar {border:1px solid #c8ced1;text-align:center;background:white;}
        QProgressBar::chunk {background:#b5dfc3;}
        """)
        root=W.QVBoxLayout(self)
        shell=W.QHBoxLayout()
        root.addLayout(shell,1)
        left,center,right=W.QVBoxLayout(),W.QVBoxLayout(),W.QVBoxLayout()
        for column,weight in [(left,0),(center,1),(right,0)]:
            shell.addLayout(column,weight)
        left.addWidget(heading("Selected image"))
        self.name=note("")
        self.name.setFixedWidth(238)
        self.name.setTextFormat(C.Qt.PlainText)
        left.addWidget(self.name)
        left.addWidget(button("Use current image",lambda:self.select(self.current)))
        left.addWidget(button("Open Image/Container",self.open_image))
        left.addWidget(button("Open folder...",self.open_folder))
        left.addWidget(heading("Workflows"))
        tiles=W.QGridLayout()
        left.addLayout(tiles)
        self.tiles=[]
        for i,(text,slot) in enumerate([("Build Macro",self.build),("Macro Recorder",self.record),
                                        ("Test Counts",self.counts),("Open Last\nImage/Container",self.reopen)]):
            tile=W.QToolButton()
            tile.setText(text)
            tile.setToolButtonStyle(C.Qt.ToolButtonTextUnderIcon)
            tile.setIcon(tile_icon(i))
            tile.setIconSize(C.QSize(56,56))
            tile.setFixedSize(116,112)
            tile.clicked.connect(lambda checked=False,func=slot:func())
            tiles.addWidget(tile,i//2,i%2)
            self.tiles.append(tile)
        left.addStretch()
        header=W.QHBoxLayout()
        header.addWidget(heading("Saved macro"))
        self.recent=W.QComboBox()
        self.recent.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.recent.activated.connect(self.load_recent)
        self.history()
        header.addWidget(self.recent,1)
        center.addLayout(header)
        self.source=note("Source: none")
        center.addWidget(self.source)
        center.addWidget(heading("Loaded Macro"))
        self.code=W.QPlainTextEdit()
        self.code.setReadOnly(True)
        self.code.setPlaceholderText("Build, record or load a macro to see its Python commands here.")
        center.addWidget(self.code,1)
        right.addWidget(heading("Loaded Macro"))
        self.actions=[]
        for label,slot in [("Save Macro...",self.save),("Run as batch...",self.batch),
                           ("Save as batch macro...",self.save_batch),("Edit Macro...",self.build),
                           ("Create Macro Variations...",self.vary),("Test Counts...",self.counts)]:
            b=button(label,slot)
            b.setMinimumSize(204,49)
            self.actions.append(b)
            right.addWidget(b)
        right.addStretch()
        self.status=note("")
        root.addWidget(self.status)
        self.progress=W.QProgressBar()
        self.progress.setValue(0)
        self.progress.setFormat("Idle")
        root.addWidget(self.progress)
        self.select(image)
        if not hasattr(self,"image"):
            self.current=None
            self.select(None)
        self.update_actions()
        if self.settings.contains("recipe"):
            try:
                self.accept_recipe(Macro.from_dict(json.loads(self.settings.value("recipe"))),"previous session")
            except (ValueError,KeyError,TypeError) as exc:
                self.status.setText(f"Could not restore macro. {exc}")

    def history(self,path=None):
        files=self.settings.value("recent",[],type=list)
        if path:
            files=([path]+[p for p in files if p!=path])[:12]
            self.settings.setValue("recent",files)
        self.recent.clear()
        self.recent.addItem("Load saved macro...")
        for f in files:
            self.recent.addItem(Path(f).name,f)
        self.recent.addItem("Browse for JSON or ImageJ macro...")
        self.recent.setCurrentIndex(1 if path else 0)

    def load_recent(self,index):
        path=self.recent.itemData(index) or W.QFileDialog.getOpenFileName(
            self,"Load macro","","Recipes (*.json *.ijm)")[0]
        self.recent.setCurrentIndex(0)
        if not path:
            return
        try:
            f=Path(path)
            recipe=Macro.from_imagej(f.read_text(encoding="utf-8-sig")) if f.suffix.lower()==".ijm" else Macro.load(f)
            self.accept_recipe(recipe,f.name)
            self.history(path)
        except Exception as exc:
            self.status.setText(str(exc))

    def accept_recipe(self,recipe,source):
        recipe.validate_graph()
        self.settings.setValue("recipe",json.dumps(recipe.to_dict(resolved=True)))
        self.recipe=recipe
        self.source.setText("Source: "+source)
        self.code.setPlainText(recipe.to_python() if recipe.steps else "")
        self.recent.setCurrentIndex(0)
        self.status.setText("Loaded 1 step." if len(recipe.steps)==1 else f"Loaded {len(recipe.steps)} steps.")
        self.update_actions()

    def update_actions(self):
        for action in self.actions:
            action.setEnabled(bool(self.recipe.steps))
        self.tiles[-1].setEnabled(self.settings.contains("last"))

    def read_series(self,path):
        from .containers import read_container
        shapes=read_container(path)
        ix=0
        if len(shapes)>1:
            choices=[f"{i+1}   {x} × {y}   C {c}   Z {z}   T {t}" for i,(t,z,c,y,x) in enumerate(shapes)]
            choice,ok=W.QInputDialog.getItem(self,"Select image","Series",choices,0,False)
            if not ok:
                return
            ix=choices.index(choice)
        frame=1
        if shapes[ix][0]>1:
            frame,ok=W.QInputDialog.getInt(self,"Select time point","Frame",1,1,shapes[ix][0])
            if not ok:
                return
        stack=read_container(path,ix,frame-1)
        channels={f"C{i}":read_image(a[0] if len(a)==1 else a) for i,a in enumerate(stack,1)}
        return channels,f"{path.name}   Series {ix+1}   T {frame}"

    def select(self,image):
        channels={}
        name="Practice stack" if image is None else "Current image"
        if isinstance(image,(str,Path)):
            path=Path(image)
            if path.is_dir():
                files=sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in [".tif",".tiff",*CONTAINERS])
                if not files:
                    raise ValueError("No supported images in this folder.")
                choice,ok=W.QInputDialog.getItem(self,"Select image","File",[p.name for p in files],0,False)
                if not ok:
                    return
                path=path/choice
            if path.suffix.lower() in CONTAINERS:
                selected=self.read_series(path)
                if selected is None:
                    return
                channels,name=selected
                array=channels["C1"]
            else:
                selected=self.read_tiff(path)
                if selected is None:
                    return
                array,channels,name=selected
            self.settings.setValue("last",str(image))
        else:
            array=demo_data() if image is None else read_image(image)
        from .display import read_luts
        self.palettes=read_luts(path) if isinstance(image,(str,Path)) else []
        self.practice=image is None
        self.image=array
        self.channels=channels
        preferred=self.settings.value("primary","C1")
        self.primary=(preferred if preferred in channels else "C1") if channels else "@input"
        self.name.setText(name+"  ·  "+" × ".join(map(str,array.shape)))
        self.status.setText("Select a workflow or load a saved macro.")
        self.progress.setValue(0)
        self.progress.setFormat("Idle")
        self.update_actions()

    def read_tiff(self,path):
        name=path.name
        channels={}
        with tifffile.TiffFile(path) as tif:
            series=tif.series[0]
            if len(tif.series)>1:
                items=[f"{i+1}   {s.name}   {s.shape}" for i,s in enumerate(tif.series)]
                choice,ok=W.QInputDialog.getItem(self,"Select image","Series",items,0,False)
                if not ok:
                    return
                series=tif.series[items.index(choice)]
                name+=f" / {items.index(choice)+1}"
            axes=series.axes
            if "T" in axes:
                t=axes.index("T")
                frame,ok=W.QInputDialog.getInt(self,"Select time point","Frame",1,1,series.shape[t])
                if not ok:
                    return
                name+=f"   T {frame}"
                pixels=np.take(series.asarray(),frame-1,axis=t)
                axes=axes.replace("T","")
            else:
                pixels=series.asarray()
            if axes in ("CYX","CZYX","ZCYX"):
                data=np.moveaxis(pixels,axes.index("C"),0)
                channels={f"C{i}":read_image(a) for i,a in enumerate(data,1)}
                array=channels["C1"]
            elif axes in ("YX","ZYX","QYX","IYX"):
                array=read_image(pixels)
            else:
                raise ValueError(f"Choose a grayscale TIFF or channel stack. Found {axes}.")
        return array,channels,name

    def open_folder(self):
        path=W.QFileDialog.getExistingDirectory(self,"Select a folder of images")
        if path:
            self.try_select(path)

    def open_image(self):
        patterns=" ".join("*"+ext for ext in CONTAINERS)
        path=W.QFileDialog.getOpenFileName(self,"Open image or container","",
                                           f"Images (*.tif *.tiff {patterns})")[0]
        if path:
            self.try_select(path)

    def try_select(self,path):
        try:
            self.select(path)
        except Exception as exc:
            self.status.setText(str(exc))

    def reopen(self):
        self.try_select(self.settings.value("last"))

    def prepare(self,recorder=False):
        if recorder:
            from .recorder import Recorder
            window=Recorder(self.channels.get(self.primary,self.image),self.recipe)
        else:
            window=Studio(self.image,managed=True)
            if self.recipe.steps or not self.practice:
                window.editor.set_recipe(self.recipe,reset=True)
        window.practice=self.practice
        window.name.setText(self.name.text())
        window.channels=dict(self.channels)
        window.palettes=self.palettes
        window.primary.addItems(list(self.channels))
        window.primary.setCurrentText(self.primary)
        window.editor.set_channels(window.channels)
        window.process()
        if recorder:
            window.recorded()
        return window

    def build(self):
        self.show_child(False)

    def record(self):
        self.show_child(True)

    def vary(self):
        self.show_child(False)
        self.child.variations()

    def show_child(self,recorder):
        window=self.prepare(recorder)
        window.setParent(self,C.Qt.Window)
        window.setWindowModality(C.Qt.WindowModal)
        window.setAttribute(C.Qt.WA_DeleteOnClose)
        def commit():
            if not recorder:
                self.practice=window.practice
                self.image=window.original
                self.name.setText(window.name.text())
                self.channels=dict(window.channels)
                self.palettes=window.palettes
                self.primary=window.primary.currentText()
                if self.primary in self.channels:
                    self.settings.setValue("primary",self.primary)
            self.accept_recipe(window.editor.recipe,"recorder" if recorder else "visual builder")
        window.applied.connect(commit)
        self.child=window
        window.show()

    def counts(self):
        from .counts import Counts
        studio=self.prepare()
        if not self.recipe.steps:
            studio.editor.set_recipe(self.recipe,reset=True)
            studio.process()
        if studio.output is None:
            self.status.setText(studio.status.text())
            studio.deleteLater()
            return
        dialog=Counts(studio)
        dialog.setParent(self,C.Qt.Dialog)
        dialog.setWindowModality(C.Qt.WindowModal)
        dialog.setAttribute(C.Qt.WA_DeleteOnClose)
        studio.editor.changed.connect(lambda:self.accept_recipe(studio.editor.recipe,"Test Counts"))
        dialog.destroyed.connect(studio.deleteLater)
        self.child=dialog
        dialog.show()

    def batch(self):
        if needs_channels(self.recipe):
            self.status.setText("Use run_pipeline with a channel mapping for each field.")
            return
        paths=W.QFileDialog.getOpenFileNames(self,"Select grayscale inputs","","TIFF (*.tif *.tiff)")[0]
        if not paths:
            return
        folder=W.QFileDialog.getExistingDirectory(self,"Choose a parent folder")
        if not folder:
            return
        name,ok=W.QInputDialog.getText(self,"New output folder","Name",text="Processed images")
        if not ok:
            return
        if not name.strip() or name in (".","..") or Path(name).name!=name:
            self.status.setText("Enter a new folder name")
            return

        def progress(done,total):
            self.progress.setValue(done)
            self.progress.setFormat("Writing TIFFs..." if done==total else "%v / %m images")
            self.progress.repaint()

        self.progress.setRange(0,len(paths))
        progress(0,len(paths))
        try:
            source={f"{i}-{Path(p).stem}":p for i,p in enumerate(paths,1)}
            run_pipeline(source,self.recipe,output=Path(folder)/name,progress=progress)
            self.status.setText(f"Saved TIFFs and both recipes in {name}")
            self.progress.setFormat("Complete")
        except Exception as exc:
            self.status.setText(str(exc))
            self.progress.setFormat("Batch failed")

    def save_batch(self):
        self.save(True)

    def save(self,batch=False):
        path=W.QFileDialog.getSaveFileName(self,"Save new macro","batch.py" if batch else "recipe.json",
                                         "Python (*.py)" if batch else "JSON recipe (*.json)")[0]
        if not path:
            return
        try:
            if batch:
                if needs_channels(self.recipe):
                    raise ValueError("Use run_pipeline with a channel mapping for each field.")
                with Path(path).open("x",encoding="utf8") as stream:
                    stream.write(batch_program(self.recipe))
            else:
                self.recipe.save(path)
                self.history(path)
            self.status.setText("Saved "+Path(path).name)
        except Exception as exc:
            self.status.setText(str(exc))

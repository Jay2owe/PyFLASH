"""Compare filter parameters using the same recipe executor as the editor."""
import numpy as np
from qtpy import QtCore as C, QtGui as G, QtWidgets as W

from .commands import COMMANDS
from .editor import button, combo, row, note
from .macro import Macro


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
        layout.addWidget(row(W.QLabel("Node"),self.node,W.QLabel("Parameter"),self.parameter))
        layout.addWidget(row(W.QLabel("Values"),self.values,button("Generate",self.generate,True)))
        self.grid=W.QListWidget()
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
        self.use=button("Apply selected",self.apply,True)
        layout.addWidget(row(self.save_button,self.use,button("Cancel",self.reject)))
        self.paths=[]
        self.filters=[]
        def collect(recipe,location):
            for i,step in enumerate(recipe.steps):
                path=location+(i,)
                if step.branch is not None:
                    collect(step.branch,path)
                elif COMMANDS[step.name].defaults():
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

    def clear(self):
        self.grid.clear()
        self.variants.clear()
        self.save_button.setEnabled(False)
        self.use.setEnabled(False)
        self.info.setText("Each variant runs the whole filter on this image.")

    def parameters(self):
        self.clear()
        self.parameter.clear()
        if self.node.currentIndex()<0:
            self.info.setText("Add a filter with a numeric setting first.")
            return
        step=self.filters[self.node.currentIndex()]
        self.parameter.addItems(list(COMMANDS[step.name].defaults()))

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
        self.values.setText(", ".join(f"{v:g}" for v in (value,value+delta,value+2*delta)))

    def generate(self):
        self.clear()
        key=self.parameter.currentText()
        if not key:
            self.info.setText("Choose a filter with numeric settings.")
            return
        try:
            values=[float(v) for v in self.values.text().split(",")]
            if not 2<=len(values)<=48 or not np.isfinite(values).all() or len(set(values))!=len(values):
                raise ValueError("Supply 2 to 48 different finite values.")
            for value in values:
                doc=self.studio.editor.recipe.to_dict()
                chain=doc
                path=self.paths[self.node.currentIndex()]
                for i in path[:-1]:
                    chain=chain["steps"][i]["branch"]
                step=chain["steps"][path[-1]]
                step["parameters"][key]=int(value) if value.is_integer() else value
                variant=Macro.from_dict(doc)
                image=variant.run(self.studio.input,channels=self.studio.channels)
                plane=image if image.ndim==2 else image[self.studio.slice.value()-1]
                plane=plane.astype(float)
                pixels=np.ascontiguousarray((plane-plane.min())*255/(np.ptp(plane) or 1),dtype=np.uint8)
                if not np.ptp(plane) and plane.min()>0:
                    pixels.fill(255)
                h,w=pixels.shape
                q=G.QImage(pixels.data,w,h,w,G.QImage.Format_Grayscale8)
                icon=G.QIcon(G.QPixmap.fromImage(q).scaled(200,160,C.Qt.KeepAspectRatio))
                self.grid.addItem(W.QListWidgetItem(icon,f"{key} = {value:g}"))
                self.variants.append(variant)
            self.grid.setCurrentRow(0)
            self.save_button.setEnabled(True)
            self.use.setEnabled(True)
            self.info.setText(f"Slice {self.studio.slice.value()}. Each tile uses its own display range.")
            self.studio.variation_log.append(f"{self.node.currentText()} / {key}: {self.values.text()}")
        except Exception as exc:
            self.clear()
            self.info.setText(str(exc))

    def save(self):
        if self.grid.currentRow()>=0:
            path=W.QFileDialog.getSaveFileName(self,"Save a new recipe","variant.json","JSON recipe (*.json)")[0]
            if path:
                try:
                    self.variants[self.grid.currentRow()].save(path)
                except Exception as exc:
                    self.info.setText(str(exc))

    def apply(self,*_):
        index=self.grid.currentRow()
        if index>=0:
            self.studio.editor.set_recipe(self.variants[index])
            self.studio.editor.canvas.select(self.paths[self.node.currentIndex()])
            self.studio.process()
            self.accept()

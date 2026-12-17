"""FLASH presentation image controls. Measurements always use the original fields."""
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .display_export import COLORS, export, projections
from .editor import heading, row, button, combo, note
from .setup_dialog import number


def check(text,on=False):
    widget=W.QCheckBox(text)
    widget.setChecked(on)
    return widget


def spin(value,lo,hi):
    s=W.QSpinBox()
    s.setRange(lo,hi)
    s.setValue(value)
    return s


class Presentation(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.setWindowTitle("Make Presentation Images")
        self.resize(860,650)
        self.fields=w.fields
        self.path=None
        names=list(self.fields[0].channels)
        self.undo=[]
        self.restored={}
        history=w.provenance
        while isinstance(history,dict):
            op=history.get("operation","")
            if op in ("Rotate left","Mirror horizontally"):
                self.undo.append(op)
            if op.startswith("Restore"):
                key=history["detection"]
                if key+" restored" in names and key in names:
                    self.restored[key]=key+" restored"
            history=history.get("previous")
        self.names=[n for n in names if n not in self.restored.values()]
        layout=W.QVBoxLayout(self)
        layout.addWidget(heading("Make Presentation Images"))
        layout.addWidget(note("Maximum projections for display only. Measurements use the original pixels."))
        self.scroll=W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        body=W.QWidget()
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll,1)
        content=W.QVBoxLayout(body)
        self.restore=check("Use deconvolved stacks if available",True)
        content.addWidget(self.restore)
        content.addWidget(heading("Channel Processing"))
        grid=W.QGridLayout()
        content.addLayout(grid)
        self.controls={}
        for j,title in enumerate(["Channel","Method","Saturation (%)","Minimum","Maximum","Colour"]):
            grid.addWidget(W.QLabel(title),0,j)
        for i,key in enumerate(self.names):
            label=W.QLabel(f"{i+1}   {key}")
            label.setWordWrap(True)
            label.setMinimumWidth(94)
            label.setMaximumWidth(175)
            method=combo(["Automatic","Custom"])
            method.setMinimumWidth(109)
            sat=number(.35,0,99.99)
            sat.setDecimals(2)
            sat.setSingleStep(.05)
            low,high=number(0),number(255)
            color=combo(COLORS)
            color.setCurrentIndex(i%len(COLORS))
            for j,rgb in enumerate(COLORS.values()):
                icon=G.QPixmap(12,12)
                icon.fill(G.QColor(rgb))
                color.setItemIcon(j,G.QIcon(icon))
            color.setMinimumWidth(106)
            self.controls[key]=method,sat,low,high,color
            for j,control in enumerate([label,method,sat,low,high,color]):
                if isinstance(control,W.QDoubleSpinBox):
                    control.setMinimumWidth(78)
                    control.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Fixed)
                grid.addWidget(control,i+1,j)
            method.currentIndexChanged.connect(self.enable)
        content.addWidget(heading("Merge Options"))
        self.merge=check("Create merge of all channels",True)
        self.ome=check("Save OME-TIFF composites")
        content.addWidget(row(self.merge,self.ome))
        self.advanced=check("Advanced")
        content.addWidget(self.advanced)
        self.more=W.QWidget()
        content.addWidget(self.more)
        self.more.hide()
        self.advanced.toggled.connect(self.more.setVisible)
        form=W.QVBoxLayout(self.more)
        form.setContentsMargins(0,0,0,0)
        self.extra=W.QLineEdit()
        self.extra.setPlaceholderText("1-2 3-4")
        form.addWidget(row(W.QLabel("Additional merges"),self.extra))
        self.orient=check("Apply saved orientation transforms",True)
        self.orient.setEnabled(bool(self.undo))
        form.addWidget(self.orient)
        form.addWidget(heading("Overview Tile"))
        self.tile=check("Create overview tile")
        self.annotate=check("Annotate tile",True)
        self.individual=check("Annotate individual images")
        form.addWidget(row(self.tile,self.annotate,self.individual))
        self.group=combo(["Animal","Condition"])
        self.cell=spin(260,32,4096)
        form.addWidget(row(W.QLabel("Group rows by"),self.group,W.QLabel("Cell size (px)"),self.cell))
        self.order=W.QListWidget()
        self.order.addItems(self.names+["Merge"])
        self.order.setDragDropMode(W.QAbstractItemView.InternalMove)
        self.order.setFixedHeight(86)
        form.addWidget(row(note("Drag to order the columns. Extra merges follow these columns."),self.order))
        self.bar=check("Scale bar (µm)",True)
        self.length=number(100,.00001,1e6)
        self.thickness=spin(6,1,100)
        corners=["Bottom right","Bottom left","Top left","Top right"]
        self.corner=combo(corners)
        self.corner.setMinimumWidth(124)
        form.addWidget(row(self.bar,self.length,W.QLabel("Thickness (px)"),self.thickness,self.corner))
        self.label=combo(["None","Stain name","Image name","Condition + image","Custom text"])
        self.label.setMinimumWidth(162)
        self.text=W.QLineEdit("{stain}")
        self.size=spin(18,5,180)
        self.place=combo(corners)
        self.place.setMinimumWidth(124)
        self.place.setCurrentIndex(2)
        self.ink=combo(["White","Black"])
        form.addWidget(row(self.label,self.text,W.QLabel("Size"),self.size,self.place,self.ink))
        form.addWidget(heading("Background subtraction"))
        self.background=combo(["Off",*self.names])
        form.addWidget(row(W.QLabel("Background channel"),self.background))
        self.subtract={key:check(key,True) for key in self.names}
        for control in self.subtract.values():
            form.addWidget(control)
        self.preview=W.QLabel()
        self.preview.setAlignment(Q.Qt.AlignCenter)
        self.preview.hide()
        content.addWidget(self.preview)
        content.addStretch()
        self.status=note("")
        layout.addWidget(self.status)
        self.which=combo(["  /  ".join(map(str,f.key)) for f in self.fields])
        self.which.setMinimumWidth(170)
        layout.addWidget(row(self.which,button("Preview",self.show_preview),button("Cancel",self.reject),
                             button("Make images...",self.save,True)))
        for c in (self.tile,self.individual,self.annotate,self.bar):
            c.toggled.connect(self.enable)
        for c in (self.background,self.label):
            c.currentIndexChanged.connect(self.enable)
        self.enable()
        for c in self.findChildren(W.QComboBox):
            c.currentIndexChanged.connect(self.invalidate)
        for c in self.findChildren(W.QCheckBox):
            c.toggled.connect(self.invalidate)
        for c in self.findChildren(W.QAbstractSpinBox):
            c.valueChanged.connect(self.invalidate)
        for c in (self.extra,self.text):
            c.textChanged.connect(self.invalidate)

    def invalidate(self):
        self.status.clear()
        self.preview.hide()

    def enable(self):
        for method,sat,low,high,_ in self.controls.values():
            custom=bool(method.currentIndex())
            sat.setEnabled(not custom)
            low.setEnabled(custom)
            high.setEnabled(custom)
        for c in (self.group,self.cell,self.order,self.annotate):
            c.setEnabled(self.tile.isChecked())
        annotate=self.individual.isChecked() or (self.tile.isChecked() and self.annotate.isChecked())
        self.bar.setEnabled(annotate)
        for c in (self.corner,self.thickness,self.length):
            c.setEnabled(annotate and self.bar.isChecked())
        self.label.setEnabled(annotate)
        self.ink.setEnabled(annotate)
        for c in (self.size,self.place):
            c.setEnabled(annotate and self.label.currentIndex()>0)
        self.text.setEnabled(annotate and self.label.currentIndex()==4)
        for key,c in self.subtract.items():
            c.setEnabled(self.background.currentIndex()>0 and key!=self.background.currentText())

    def options(self):
        channels={key:dict(automatic=not method.currentIndex(),saturation=sat.value(),
                           range=[low.value(),high.value()],color=color.currentText())
                  for key,(method,sat,low,high,color) in self.controls.items()}
        return dict(channels=channels,restored=self.restored,deconvolved=self.restore.isChecked(),
                    merge=self.merge.isChecked(),ome=self.ome.isChecked(),extra=self.extra.text(),
                    undo=[] if self.orient.isChecked() else self.undo,
                    background=self.background.currentText() if self.background.currentIndex() else None,
                    subtract=[k for k,c in self.subtract.items() if c.isChecked()],
                    tile=self.tile.isChecked(),annotate=self.annotate.isChecked(),individual=self.individual.isChecked(),
                    cell=self.cell.value(),group=self.group.currentText(),
                    order=[self.order.item(i).text() for i in range(self.order.count())],
                    bar=self.bar.isChecked(),length=self.length.value(),thickness=self.thickness.value(),
                    bar_position=self.corner.currentText(),ink=self.ink.currentText(),
                    label=["","{stain}","{image}","{condition} {image}",self.text.text()][self.label.currentIndex()],
                    size=self.size.value(),label_position=self.place.currentText())

    def show_preview(self):
        try:
            images,_,_=projections(self.fields[self.which.currentIndex()],self.options())
            key="Merge" if "Merge" in images else next(reversed(images))
            data=images[key].copy(order="C")
            h,w,_=data.shape
            image=G.QImage(data.data,w,h,3*w,G.QImage.Format_RGB888)
            self.preview.setPixmap(G.QPixmap.fromImage(image).scaled(400,200,Q.Qt.KeepAspectRatio))
            self.preview.show()
            self.status.setText(f"{key}  /  {self.which.currentText()}  /  preview before annotations")
            Q.QTimer.singleShot(0,lambda:self.scroll.ensureWidgetVisible(self.preview))
        except (KeyError,ValueError) as exc:
            self.preview.hide()
            self.status.setText(str(exc))

    def save(self):
        path=W.QFileDialog.getSaveFileName(self,"Choose a new output folder name","Presentation",
                                           "Folders (*)",options=W.QFileDialog.DontConfirmOverwrite)[0]
        if path:
            try:
                from pathlib import Path
                from .recipes import check_destination
                check_destination(Path(path).parent)
                self.path=export(self.fields,self.options(),path)
            except (ValueError,OSError,KeyError,ImportError) as exc:
                self.status.setText(str(exc))
                return
            self.parent().status.setText(f"Presentation images saved in {self.path}")
            self.accept()

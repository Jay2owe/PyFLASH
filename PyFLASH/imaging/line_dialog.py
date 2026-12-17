"""Choose reference landmarks or draw a new polyline on each field projection."""
from copy import deepcopy
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile
import numpy as np
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .desktop import Canvas, _scaled
from .editor import button,heading,row,combo,note
from .region_dialog import check_path


LANDMARKS=("Ventricle wall","Cortical pial surface","White-matter boundary","Wound margin",
           "Tissue edge","Axon tract","Custom")


def import_lines(path,fields,*,by_region=True):
    """Read FLASH archive order, resolving one-based Region suffixes before measurement."""
    from roifile import ImagejRoi, ROI_TYPE
    with ZipFile(path) as archive:
        entries=[e for e in archive.infolist() if e.filename.lower().endswith(".roi")]
        if not entries or (not by_region and len(entries)!=len(fields)):
            raise ValueError("Image order needs exactly one ImageJ line per image.")
        paths=[]
        numbers=[]
        for i,field in enumerate(fields,1):
            if by_region:
                match=re.search(r"(\d+)$",field.region.strip())
                if not match or not 1<=int(match[1])<=len(entries):
                    raise ValueError(f"{field.image}: {field.region} needs a region number from 1 to "
                                     f"{len(entries)}. Check the archive or choose Image order.")
                i=int(match[1])
            entry=entries[i-1]
            try:
                roi=ImagejRoi.frombytes(archive.read(entry))
                if roi.roitype==ROI_TYPE.LINE:
                    points=[[roi.x1,roi.y1],[roi.x2,roi.y2]]
                elif roi.roitype in (ROI_TYPE.POLYLINE,ROI_TYPE.FREELINE):
                    points=roi.coordinates().tolist()
                else:
                    raise ValueError("Expected a straight, segmented or freehand line.")
                points=[p for j,p in enumerate(points) if not j or p!=points[j-1]]
                check_path(field,points,2)
            except Exception as exc:
                raise ValueError(f"Cannot use {entry.filename}: {exc}") from exc
            paths.append(points)
            numbers.append(i)
    return paths,numbers


class LineDialog(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.setWindowTitle("Line Distance Analysis")
        self.resize(800,570)
        self.library=deepcopy(w.landmarks)
        for name,group in w.region_sets.items():
            key=group.get("line_name")
            if key and key not in self.library:
                self.library[key]=deepcopy(group["lines"])
        if all(len(w.lines.get(i,[]))>=2 for i in range(len(w.fields))):
            current=[w.lines[i] for i in range(len(w.fields))]
            if current not in self.library.values():
                self.library["Current line"]=deepcopy(current)
        layout=W.QVBoxLayout(self)
        self.title=heading("")
        layout.addWidget(self.title)
        self.pages=W.QStackedWidget()
        layout.addWidget(self.pages,1)
        settings=W.QWidget()
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(settings)
        self.pages.addWidget(scroll)
        body=W.QVBoxLayout(settings)
        body.addWidget(heading("Line Set Selection"))
        self.assignments={}
        self.saved=W.QVBoxLayout()
        body.addLayout(self.saved)
        self.checks={}
        for key in self.library:
            box=W.QCheckBox(key)
            box.setChecked(not w.selected_landmarks or key in w.selected_landmarks)
            self.saved.addWidget(box)
            self.checks[key]=box
        self.mapping=combo(["Region number","Image order"])
        body.addWidget(row(button("Import FLASH lines...",self.load_archive),W.QLabel("Match by"),self.mapping))
        body.addWidget(note("Region number uses the final digits of each region name. "
                            "Image order pairs each image with the next line in the ZIP."))
        self.new=W.QCheckBox("Draw New Line Set")
        self.new.setChecked(not self.library)
        self.new.setEnabled(bool(self.library))
        body.addWidget(self.new)
        body.addWidget(heading("New Line Set Name"))
        self.landmark=combo(LANDMARKS)
        self.landmark.setMinimumContentsLength(22)
        self.custom=W.QLineEdit("Ventricle")
        self.channel=combo(w.fields[0].channels)
        self.channel.setCurrentIndex(w.detection.currentIndex())
        self.source=combo(["Full image","Selected z-slices"])
        self.windows=(w.configuration or {}).get("windows") or (
            [w.z_range]*len(w.fields) if w.z_range else None)
        form=W.QFormLayout()
        form.addRow("Landmark",self.landmark)
        form.addRow("Custom name",self.custom)
        form.addRow("Drawing channel",self.channel)
        if self.windows:
            form.addRow("Draw lines on",self.source)
        body.addLayout(form)
        body.addWidget(note("Draw on the maximum intensity projection. Distances use the nearest point "
                            "on each line from the object's centre in the image plane."))
        body.addStretch()
        editor=W.QWidget()
        self.pages.addWidget(editor)
        tools=W.QVBoxLayout(editor)
        self.info=note("")
        tools.addWidget(self.info)
        self.canvas=Canvas()
        self.canvas.clicked.connect(self.point)
        tools.addWidget(self.canvas,1)
        tools.addWidget(row(button("Undo point",self.undo),button("Clear",self.clear),
                            button("Fit",self.canvas.fit)))
        self.review=W.QListWidget()
        self.review.setWordWrap(True)
        self.pages.addWidget(self.review)
        self.error=note("")
        layout.addWidget(self.error)
        self.back=button("Back",self.previous)
        self.next=button("Next",self.advance,True)
        layout.addWidget(row(button("Cancel",self.reject),self.back,self.next))
        self.new.toggled.connect(self.update_inputs)
        self.landmark.currentIndexChanged.connect(self.update_inputs)
        self.points=[[] for f in w.fields]
        self.i=0
        self.update_inputs()
        self.step(0)

    def load_archive(self):
        path,_=W.QFileDialog.getOpenFileName(self,"Import FLASH lines","","ImageJ line sets (*.zip)")
        if not path:
            return
        key=Path(path).stem.strip()
        if not key or (key in self.library and key not in self.assignments):
            self.error.setText("Choose a ZIP with a unique landmark name.")
            return
        try:
            paths,numbers=import_lines(path,self.w.fields,by_region=self.mapping.currentIndex()==0)
        except (OSError,ValueError,BadZipFile) as exc:
            self.error.setText(str(exc))
            return
        self.error.clear()
        self.assignments[key]=numbers
        self.library[key]=paths
        if key not in self.checks:
            self.checks[key]=W.QCheckBox(key)
            self.saved.addWidget(self.checks[key])
        self.checks[key].setChecked(True)
        self.new.setEnabled(True)
        self.new.setChecked(False)

    def update_inputs(self,*_):
        enabled=self.new.isChecked()
        for box in (self.landmark,self.channel,self.source):
            box.setEnabled(enabled)
        self.custom.setEnabled(enabled and self.landmark.currentText()=="Custom")

    def step(self,index):
        self.error.clear()
        self.pages.setCurrentIndex(index)
        self.back.setEnabled(index>0)
        self.next.setText("Apply" if index==2 else "Next")
        self.next.setDefault(True)
        self.title.setText(("1    Setup","2    Draw Line","3    Measure")[index])
        if index==1:
            self.render()
            self.canvas.fit()
        elif index==2:
            self.review.clear()
            for key in self.selected:
                paths=self.points if self.new.isChecked() and key==self.key else self.library[key]
                self.review.addItem(f"{key}     {len(paths)} images     {sum(map(len,paths))} points")
                if key in self.assignments:
                    for i,n in enumerate(self.assignments[key]):
                        region=self.w.fields[i].region
                        self.review.addItem(f"    {self.w.field.itemText(i)} / {region}    →    archive line {n}")
            self.error.setText("Apply the selected lines, then choose Run in the pipeline to measure distances.")

    def render(self):
        self.error.clear()
        f=self.w.fields[self.i]
        a=f.channels[self.channel.currentText()]
        start,end=1,len(a) if a.ndim==3 else 1
        if self.source.currentIndex():
            start,end=self.windows[self.i]
        image=a[start-1:end].max(axis=0) if a.ndim==3 else a
        self.canvas.display(np.repeat((_scaled(image)*255)[...,None],3,axis=2))
        pen=G.QPen(G.QColor("#41e5ff"))
        pen.setWidth(2)
        pen.setCosmetic(True)
        scene=self.canvas.scene()
        for j,(x,y) in enumerate(self.points[self.i]):
            scene.addEllipse(x+.2,y+.2,.6,.6,pen)
            if j:
                ax,ay=self.points[self.i][j-1]
                scene.addLine(ax+.5,ay+.5,x+.5,y+.5,pen)
        self.info.setText(f"{self.key}     {self.i+1} of {len(self.points)}     {self.w.field.itemText(self.i)}"
                          f"     Z {start} – {end}     Click to add points. Drag to pan.")

    def point(self,x,y):
        h,w=self.canvas.sceneRect().height(),self.canvas.sceneRect().width()
        path=self.points[self.i]
        if 0<=x<w and 0<=y<h and (not path or path[-1]!=[x,y]):
            path.append([x,y])
            self.render()

    def undo(self):
        if self.points[self.i]:
            self.points[self.i].pop()
            self.render()

    def clear(self):
        self.points[self.i].clear()
        self.render()

    def previous(self):
        if self.pages.currentIndex()==2:
            self.step(1 if self.new.isChecked() else 0)
        elif self.i:
            self.i-=1
            self.step(1)
        else:
            self.step(0)

    def advance(self):
        step=self.pages.currentIndex()
        if step==0:
            self.selected=[k for k,b in self.checks.items() if b.isChecked()]
            if self.new.isChecked():
                self.key=self.custom.text().strip() if self.custom.isEnabled() else self.landmark.currentText()
                if not self.key or self.key in self.library:
                    self.error.setText("Choose a new landmark or enter a unique custom name.")
                    return
                self.selected.append(self.key)
                self.i=0
                self.step(1)
            elif self.selected:
                self.step(2)
            else:
                self.error.setText("Select a line set or draw a new one.")
        elif step==1:
            try:
                check_path(self.w.fields[self.i],self.points[self.i],2)
            except ValueError as exc:
                self.error.setText(str(exc))
                return
            if self.i+1<len(self.points):
                self.i+=1
                self.step(1)
            else:
                self.step(2)
        else:
            if self.new.isChecked():
                self.library[self.key]=self.points
            w=self.w
            w.landmarks=self.library
            w.selected_landmarks=self.selected
            w.lines=deepcopy(dict(enumerate(self.library[self.selected[0]])))
            w.pipeline.checks[4].setChecked(True)
            w.pipeline.change_focus(4)
            w.invalidate()
            w.message(f"Selected {len(self.selected)} line sets. Choose Run to measure distances.")
            self.accept()

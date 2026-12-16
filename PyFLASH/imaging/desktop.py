"""Guided PyFLASH imaging workspace."""
from dataclasses import replace
from pathlib import Path
from functools import partial
import sys

import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .model_controls import MODELS, TITLES, ModelOptions, measure_project
from .editor import MacroEditor, button, combo, heading, note, row
from .fields import Field, demo_data, read_tiff, read_manifest
from .macro import Macro
from .project import Project

STYLE = """
QWidget { color:#1b3441; font-family:'Segoe UI'; font-size:13px; }
QMainWindow, QWidget#root { background:#f2f5f7; }
QWidget#section, QWidget#editor { background:#ffffff; }
QFrame#panel { background:#ffffff; border:1px solid #d3dfe5; border-radius:9px; }
QLabel[heading="true"] { color:#133948; font-size:18px; font-weight:650; }
QLabel[hint="true"] { color:#506976; }
QLabel#status {color:#2b5d65; padding:4px 0;}
QLabel#status[error="true"] { color:#a33e24; }
QLabel#brand {font-size:21px; font-weight:700; color:#0c4556;}
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {
  background:white; border:1px solid #c5d4dd; border-radius:5px; padding:5px 9px; min-height:20px; }
QPushButton:hover {background:#edf7f7; border-color:#6abbba;}
QPushButton:checked {color:#08675f; background:#d8efeb; border:1px solid #389c97; font-weight:600;}
QPushButton[primary="true"] {color:white; background:#086962; border-color:#086962;font-weight:600;}
QPushButton[primary="true"]:hover {background:#085750;}
QPushButton:disabled {color:#738995; background:#edf2f4; border-color:#d8e1e5;}
QListWidget,QTableWidget {background:white;border:1px solid #d8e3ea; border-radius:4px;}
QListWidget::item {padding:5px;}
QListWidget::item:selected {background:#def3f0;color:#084e52;}
QHeaderView::section {background:#edf3f6; border:0; padding:6px;}
QScrollArea {border:none;background:white;}
QGroupBox { border:1px solid #dae4e8; border-radius:5px; margin-top:10px; padding-top:8px;}
QGroupBox::title {subcontrol-origin:margin; left:6px;}
QSlider::groove:horizontal {height:4px;background:#cbdce2;}
QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#0d7972;border-radius:7px;}
"""


class Canvas(W.QGraphicsView):
    clicked=Q.Signal(int,int)

    def __init__(self):
        super().__init__()
        self.setScene(W.QGraphicsScene(self))
        self.setFrameShape(W.QFrame.NoFrame)
        self.setBackgroundBrush(G.QColor("#101c26"))
        self.setDragMode(W.QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(W.QGraphicsView.AnchorUnderMouse)
        self.setMinimumSize(240,185)
        self.zoom=1.
        self.down=None

    def display(self,rgb):
        data=np.ascontiguousarray(rgb,dtype=np.uint8)
        h,w,_=data.shape
        img=G.QImage(data.data,w,h,3*w,G.QImage.Format_RGB888).copy()
        self.scene().clear()
        self.scene().addPixmap(G.QPixmap.fromImage(img))
        self.setSceneRect(0,0,w,h)
        if self.zoom==1:
            self.fit()

    def fit(self):
        self.zoom=1.
        self.fitInView(self.sceneRect(),Q.Qt.KeepAspectRatio)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.zoom==1:
            self.fit()

    def wheelEvent(self,event):
        new=max(1.,min(50.,self.zoom*(1.2 if event.angleDelta().y()>0 else 1/1.2)))
        if new==1:
            self.fit()
        else:
            self.scale(new/self.zoom,new/self.zoom)
            self.zoom=new

    def mousePressEvent(self,event):
        self.down=event.pos()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self,event):
        super().mouseReleaseEvent(event)
        if self.down is not None and (event.pos()-self.down).manhattanLength()<4:
            p=self.mapToScene(event.pos())
            if p.x()>=0 and p.y()>=0:
                self.clicked.emit(int(p.x()),int(p.y()))
        self.down=None


def _plane(a,index):
    return a[index] if a.ndim==3 else a


def _scaled(a):
    a=a.astype(float)
    lo,hi=np.percentile(a,[.2,99.9])
    if hi<=lo:
        lo,hi=a.min(),a.max()
    return np.clip((a-lo)/max(hi-lo,1e-10),0,1)


from .tasks import Tasks


class Workspace(Tasks,W.QMainWindow):
    stages=("Images","Macro Builder","Objects","Review","Results")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PyFLASH · Microscopy")
        self.resize(1200,790)
        self.setMinimumSize(790,550)
        self.setStyleSheet(STYLE)
        self.busy=True
        self.stage=0
        self.fields=[]
        self.run_result=None
        self.processed=None
        self.excluded={}
        root=W.QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer=W.QVBoxLayout(root)
        outer.setContentsMargins(18,14,18,10)
        outer.setSpacing(10)
        brand=W.QLabel("PyFLASH")
        brand.setObjectName("brand")
        self.origin=note("")
        bar=W.QHBoxLayout()
        for w in (brand,self.origin):
            bar.addWidget(w)
        bar.addStretch()
        self.save_button=button("Save project",self.save)
        bar.addWidget(button("Open project",self.open_project))
        bar.addWidget(self.save_button)
        outer.addLayout(bar)
        nav=W.QHBoxLayout()
        self.nav=[]
        for i,name in enumerate(self.stages):
            w=button(f"{i+1}   {name}",partial(self.goto,i))
            w.setCheckable(True)
            nav.addWidget(w,1)
            self.nav.append(w)
        outer.addLayout(nav)
        main=W.QHBoxLayout()
        outer.addLayout(main,1)
        left=self.preview_panel=W.QFrame()
        left.setObjectName("panel")
        preview=W.QVBoxLayout(left)
        preview.setContentsMargins(12,12,12,12)
        main.addWidget(left,1)
        self.field=combo([])
        self.field.setMinimumContentsLength(12)
        self.field.currentIndexChanged.connect(self.select_field)
        self.view=combo(["Original","Processed","Signal","Overlay"])
        self.view.currentIndexChanged.connect(self.render)
        self.canvas=Canvas()
        self.canvas.clicked.connect(self.draw_point)
        preview.addWidget(row(self.field,self.view,button("Fit",self.canvas.fit)))
        preview.addWidget(self.canvas,1)
        self.slice=W.QSlider(Q.Qt.Horizontal)
        self.slice.valueChanged.connect(self.render)
        self.slice_text=W.QLabel("")
        preview.addWidget(row(self.slice_text,self.slice))
        self.info=note("")
        preview.addWidget(self.info)
        self.pages=W.QStackedWidget()
        self.pages.setFixedWidth(340)
        main.addWidget(self.pages)
        self.make_inputs()
        self.editor=MacroEditor()
        self.editor.setObjectName("editor")
        self.editor.changed.connect(self.invalidate)
        self.editor.error.connect(self.fail)
        self.editor.layout().insertWidget(self.editor.layout().count()-1,button("Export processed TIFFs",self.process_images))
        self.add_page(self.editor)
        self.make_objects()
        self.make_review()
        self.make_results()
        bottom=W.QHBoxLayout()
        self.status=note("")
        self.status.setObjectName("status")
        bottom.addWidget(self.status,1)
        self.back=button("Back",lambda:self.goto(self.next_stage(self.stage,-1)))
        self.next=button("Continue",self.advance,True)
        bottom.addWidget(self.back)
        bottom.addWidget(self.next)
        outer.addLayout(bottom)
        self.load_demo()

    def add_page(self,content):
        panel=W.QFrame()
        panel.setObjectName("panel")
        layout=W.QVBoxLayout(panel)
        layout.setContentsMargins(15,12,12,12)
        area=W.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(content)
        area.setHorizontalScrollBarPolicy(Q.Qt.ScrollBarAlwaysOff)
        layout.addWidget(area)
        self.pages.addWidget(panel)

    def section(self,title,hint):
        content=W.QWidget()
        content.setObjectName("section")
        layout=W.QVBoxLayout(content)
        layout.setContentsMargins(1,4,5,8)
        layout.setSpacing(10)
        layout.addWidget(heading(title))
        layout.addWidget(note(hint))
        self.add_page(content)
        return layout

    def make_inputs(self):
        layout=self.section("Choose images","Use a two-channel TIFF or a sample table. The practice data are synthetic.")
        layout.addWidget(row(button("Open TIFF",self.open_image),button("Open CSV",self.open_manifest)))
        layout.addWidget(button("Load practice data",self.load_demo))
        self.choose_task(layout)
        self.detection=combo([])
        self.signal=combo([])
        for title,w in (("Detect objects in",self.detection),("Measure intensity in",self.signal)):
            layout.addWidget(W.QLabel(title))
            layout.addWidget(w)
            w.currentTextChanged.connect(self.invalidate)
        self.geometry(layout)
        self.sample=note("")
        layout.addWidget(self.sample)
        layout.addWidget(note("CSV columns: path, subject, condition. Optional labels, roi, image and region. Paths start at the CSV folder."))
        layout.addStretch()

    def make_objects(self):
        layout=self.section("Detect objects","Apply the same settings to every field. Review the boundaries before using the measurements.")
        self.method=combo(["3D Objects Counter+","Otsu","Li","Yen","Triangle","IsoData","Saved labels","Watershed",*TITLES])
        self.model_settings=ModelOptions()
        self.model_settings.changed.connect(self.invalidate)
        self.method.currentIndexChanged.connect(lambda i:self.model_settings.configure(self.methods[i]))
        self.method.currentIndexChanged.connect(self.invalidate)
        layout.addWidget(self.method)
        layout.addWidget(self.model_settings)
        self.threshold=W.QDoubleSpinBox()
        self.threshold.setRange(-1e9,1e9)
        self.threshold.setDecimals(3)
        self.min_size=W.QSpinBox()
        self.min_size.setRange(1,2147483647)
        self.max_size=W.QSpinBox()
        self.max_size.setRange(0,2147483647)
        self.max_size.setSpecialValueText("No upper limit")
        for title,w in (("Threshold · image units",self.threshold),("Minimum size · voxels",self.min_size),
                        ("Maximum size · voxels",self.max_size)):
            layout.addWidget(W.QLabel(title))
            layout.addWidget(w)
            w.valueChanged.connect(self.invalidate)
        self.edges=W.QCheckBox("Exclude objects on XY edges")
        self.edges.toggled.connect(self.invalidate)
        layout.addWidget(self.edges)
        self.sweep_button=button("Compare thresholds on this field",self.sweep_dialog)
        layout.addWidget(self.sweep_button)
        self.calculate=button("Measure all fields",self.measure,True)
        layout.addWidget(self.calculate)
        self.count=heading("")
        layout.addWidget(self.count)
        layout.addStretch()

    def process_images(self):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose parent for a new processed images folder")
        if not folder:
            return
        try:
            rows=self.editor.recipe.run_batch(self.fields,Path(folder)/"PyFLASH processed",
                                              channel=self.detection.currentText())
            self.message(f"Saved {len(rows)} whole-channel images and recipe in PyFLASH processed.")
        except Exception as exc:
            self.fail(exc)

    def thresholds(self,values):
        from ObjectSegmentation import sweep
        cfg=self.project().settings.copy()
        f=self.current()
        data=cfg.pop("macro").run(f.channels[cfg.pop("detection")],channels=f.channels)
        cfg.pop("threshold")
        cfg.pop("measurements",None)
        cfg.pop("signal")
        if f.roi is not None:
            data=np.where(f.roi,data,0)
        return sweep(data,values,spacing_um=f.spacing_um,**cfg)

    def sweep_dialog(self):
        values,ok=W.QInputDialog.getText(self,"Compare thresholds","Comma-separated values in image units")
        if not ok:
            return
        try:
            result=self.thresholds([float(v) for v in values.split(",")])
            dialog=W.QDialog(self)
            dialog.setWindowTitle("Threshold comparison")
            layout=W.QVBoxLayout(dialog)
            layout.addWidget(note(f"Count curve bend · {result.knee if result.knee is not None else result.reason}     "
                                  f"Most stable foreground · {result.stable if result.stable is not None else 'none'}"))
            layout.addWidget(note("Stability compares foreground overlap at adjacent thresholds. Inspect the labels before deciding."))
            table=W.QTableWidget(len(result.table),4)
            table.setHorizontalHeaderLabels(["Threshold","Objects","Pixels / voxels","Stability"])
            table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
            table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
            for i,values in enumerate(result.table.itertuples(index=False,name=None)):
                for j,value in enumerate(values):
                    table.setItem(i,j,W.QTableWidgetItem(f"{value:.6g}"))
            layout.addWidget(table)
            layout.addWidget(button("Use selected threshold",dialog.accept))
            dialog.resize(520,410)
            if dialog.exec() and table.currentRow()>=0:
                self.threshold.setValue(result.table.threshold.iloc[table.currentRow()])
        except Exception as exc:
            self.fail(str(exc))

    def make_review(self):
        layout=self.section("Review objects","Click inside an object to exclude it. Click again to restore it. Amber outlines show exclusions.")
        self.review_count=heading("")
        layout.addWidget(self.review_count)
        layout.addWidget(button("Restore all objects",self.restore))
        self.review_info=note("")
        layout.addWidget(self.review_info)
        layout.addStretch()

    def make_results(self):
        layout=self.section("Results","Read the tables or save the full results. Each subject contributes once per condition.")
        self.table_name=combo(["Summary","Fields","Objects"])
        self.table_name.currentTextChanged.connect(self.show_table)
        layout.addWidget(self.table_name)
        self.table=W.QTableWidget()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setMinimumHeight(165)
        layout.addWidget(self.table,1)
        layout.addWidget(note("The preview shows up to 500 rows. Export includes every row, label map and analysis setting."))
        layout.addWidget(row(button("Compare groups",self.statistics),button("Build image panels",self.panels)))
        layout.addWidget(button("Open FigurePanelBuilder editor",self.panel_editor))
        layout.addWidget(button("Save project and Python replay",self.replay))

    def message(self,text,error=False):
        self.status.setText(text)
        self.status.setProperty("error",error)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def fail(self,text):
        self.message(str(text),True)

    def load_demo(self):
        self.load(Project(demo_data(),dict(threshold=100)),"Synthetic practice data")

    def load(self,project,origin):
        if not project.fields:
            raise ValueError("No fields were loaded")
        fields=project.fields
        channels=list(fields[0].channels)
        if any(list(f.channels)!=channels for f in fields):
            raise ValueError("Use the same channels and order in every field")
        cfg=project.settings
        if cfg.get("method",self.methods[0]) not in (*self.methods,"intensity"):
            raise ValueError("This desktop does not support the selected method")
        if any(cfg.get(key) and cfg[key] not in channels for key in ("detection","signal")):
            raise ValueError("The saved channel selection is missing")
        if any(f.labels is not None for f in fields) and not all(f.labels is not None for f in fields):
            raise ValueError("Use saved labels for every field or raw channels throughout")
        if cfg.get("method")=="labels" and not all(f.labels is not None for f in fields):
            raise ValueError("This project is missing label maps")
        self.busy=True
        self.restore_task(cfg)
        self.provenance=project.provenance
        self.fields=fields
        self.origin.setText(origin)
        self.excluded={}
        self.run_result=None
        self.processed=None
        self.field.clear()
        for f in self.fields:
            self.field.addItem(f"{f.condition}  /  {f.subject}  /  {f.image}")
        cfg=project.settings
        for w,k,idx in ((self.detection,"detection",0),(self.signal,"signal",min(1,len(channels)-1))):
            w.clear()
            w.addItems(channels)
            w.setCurrentText(cfg.get(k) or channels[idx])
        self.editor.set_channels(channels)
        self.editor.set_recipe(cfg.get("macro",Macro()),reset=True)
        labelled=all(f.labels is not None for f in fields)
        self.method.model().item(6).setEnabled(labelled)
        self.method.setEnabled(not labelled)
        self.method.setCurrentIndex(6 if labelled else 1 if cfg.get("method")=="intensity" else self.methods.index(cfg.get("method",self.methods[0])))
        self.model_settings.configure(self.methods[self.method.currentIndex()],cfg.get("model_options"))
        self.threshold.setValue(cfg.get("threshold") or 0)
        self.min_size.setValue(cfg.get("min_size",1))
        self.max_size.setValue(cfg.get("max_size") or 0)
        self.edges.setChecked(cfg.get("exclude_xy_edges",False))
        self.connectivity=cfg.get("connectivity")
        self.editor.setEnabled(not labelled)
        self.nav[1].setEnabled(not labelled)
        self.detection.setEnabled(not labelled or self.task.currentIndex()==3)
        self.busy=False
        self.goto(0)
        self.select_field()
        self.invalidate()
        self.message("Choose a field and check its channels." if not labelled else "Using saved labels. Detection is skipped.")

    methods=("3d_objects_counter_plus","otsu","li","yen","triangle","isodata","labels","watershed",*MODELS)

    def current(self):
        return self.fields[self.field.currentIndex()]

    def select_field(self,*_):
        if self.busy or not self.fields:
            return
        f=self.current()
        self.processed=None
        shape=next(iter(f.channels.values())).shape
        z=shape[0] if len(shape)==3 else 1
        self.slice.setRange(1,z)
        self.slice.setValue((z+1)//2)
        self.slice.setEnabled(z>1)
        self.canvas.fit()
        self.sample.setText(f"{len(self.fields)} fields · {len({(a.condition,a.subject) for a in self.fields})} subjects\n"
                            +("Spacing (µm): "+", ".join(map(str,f.spacing_um)) if f.spacing_um else "Pixel units · no physical calibration"))
        self.render()

    def invalidate(self,*_):
        if self.busy:
            return
        self.processed=None
        self.run_result=None
        self.detection.setEnabled(self.task.currentIndex()!=1 and (self.method.currentIndex()!=6 or self.task.currentIndex()==3))
        self.nav[1].setEnabled(self.task.currentIndex()!=1 and self.method.currentIndex()!=6)
        self.nav[2].setEnabled(self.task.currentIndex()!=1)
        self.excluded={}
        self.count.setText("")
        self.nav[3].setEnabled(False)
        self.nav[4].setEnabled(False)
        self.threshold.setEnabled(self.method.currentIndex() in (0,7))
        self.sweep_button.setEnabled(self.threshold.isEnabled())
        for w in (self.min_size,self.max_size,self.edges):
            w.setEnabled(self.method.currentIndex()!=6)
        self.message("Settings changed. Measure all fields to update the results.")
        self.render()

    def project(self):
        if self.task.currentIndex()==1:
            return Project(self.fields,dict(method="intensity",signal=self.signal.currentText(),
                                            z_range=self.z_range),self.provenance)
        measurements=self.measurement_options()
        if self.method.currentIndex()==6:
            return Project(self.fields,dict(method="labels",measurements=measurements,signal=self.signal.currentText(),detection=self.detection.currentText()),self.provenance)
        settings=dict(detection=self.detection.currentText(),signal=self.signal.currentText(),
                      method=self.methods[self.method.currentIndex()],macro=self.editor.recipe,
                      min_size=self.min_size.value(),max_size=self.max_size.value() or None,
                      exclude_xy_edges=self.edges.isChecked(),connectivity=self.connectivity)
        if self.method.currentIndex() in (0,7):
            settings["threshold"]=self.threshold.value()
        if settings["method"] in MODELS:
            settings["model_options"]=self.model_settings.options()
        return Project(self.fields,dict(settings,measurements=measurements),self.provenance)

    def reviewed(self):
        project=self.project()
        if not any(self.excluded.values()):
            return project
        changes={}
        for key,ids in self.excluded.items():
            if ids:
                labels=self.run_result.segmentation[key].labels
                changes[key]=np.where(np.isin(labels,list(ids)),0,labels)
        return project.review(self.run_result,changes)

    def render(self,*_):
        if self.busy or not self.fields:
            return
        f=self.current()
        z=self.slice.value()-1
        raw=f.channels[self.detection.currentText()]
        signal=f.channels[self.signal.currentText()]
        self.slice_text.setText(f"Z  {z+1} / {self.slice.maximum()}")
        mode=self.view.currentText()
        try:
            if self.processed is None:
                self.processed=raw if self.task.currentIndex()==1 else self.editor.recipe.run(raw,channels=f.channels)
            a={"Processed":self.processed,"Signal":signal}.get(mode,raw)
            plane=_scaled(_plane(a,z))
            rgb=np.repeat(plane[...,None],3,axis=2)
            if mode=="Overlay":
                other=_scaled(_plane(signal,z))
                rgb=np.stack([other*.96,plane*.83+other*.21,plane+other*.38],axis=-1)
                if self.run_result is not None and self.run_result.segmentation:
                    labels=_plane(self.run_result.segmentation[f.key].labels,z)
                    edges=(labels!=0)&(ndi.minimum_filter(labels,size=3,mode="constant")!=
                                       ndi.maximum_filter(labels,size=3,mode="constant"))
                    rgb[edges]=[.35,1.,.74]
                    rejected=np.isin(labels,list(self.excluded.get(f.key,set())))
                    rgb[rejected]*=.3
                    rgb[rejected&edges]=[1.,.68,.21]
                elif self.stage==2 and self.method.currentIndex() in (0,7):
                    p=_plane(self.processed,z)
                    mask=(p>=self.threshold.value())&(p!=0)
                    rgb[mask&~ndi.binary_erosion(mask)]=[.35,1.,.74]
                elif f.labels is not None:
                    mask=_plane(f.labels,z)>0
                    rgb[mask&~ndi.binary_erosion(mask)]=[.35,1.,.74]
            if f.roi is not None:
                mask=_plane(f.roi,z)
                rgb[~mask]*=.45
                rgb[mask&~ndi.binary_erosion(mask)]=[.96,.82,.36]
            self.canvas.display(np.clip(255*rgb,0,255))
            self.overlay_geometry()
            self.info.setText(f"{a.shape[-1]} × {a.shape[-2]} px  ·  {a.dtype}  ·  {f.region}  ·  {len(self.editor.recipe.steps)} filter step{'s' if len(self.editor.recipe.steps)!=1 else ''}")
            if self.run_result is not None and self.run_result.segmentation:
                total=self.run_result.segmentation[f.key].count
                removed=len(self.excluded.get(f.key,set()))
                self.count.setText(f"{total} objects in this field")
                self.review_count.setText(f"{total-removed} kept  ·  {removed} excluded")
                self.review_info.setText("Use the field selector above the image to review each sample. Export preserves the edited labels.")
        except Exception as exc:
            self.canvas.scene().clear()
            self.info.setText("Preview unavailable")
            self.fail(exc)

    def toggle_object(self,x,y):
        if self.stage!=3 or self.run_result is None or self.view.currentText()!="Overlay":
            return
        key=self.current().key
        labels=_plane(self.run_result.segmentation[key].labels,self.slice.value()-1)
        if y<labels.shape[0] and x<labels.shape[1] and labels[y,x]:
            ids=self.excluded.setdefault(key,set())
            ids.symmetric_difference_update({int(labels[y,x])})
            self.render()

    def restore(self):
        self.excluded.clear()
        self.render()

    def measure(self):
        if self.busy:
            return
        try:
            self.run_result=measure_project(self,self.project())
            self.excluded.clear()
            self.nav[3].setEnabled(bool(self.run_result.segmentation))
            self.table_name.blockSignals(True)
            self.table_name.clear()
            self.table_name.addItems([name.capitalize() for name in self.run_result.table_names])
            self.table_name.blockSignals(False)
            self.nav[4].setEnabled(True)
            self.view.setCurrentText("Overlay")
            self.render()
            self.message(f"Measured {len(self.run_result.objects)} objects across {len(self.fields)} fields." if self.run_result.segmentation else f"Measured intensity in {len(self.fields)} fields.")
        except Exception as exc:
            self.invalidate()
            self.fail(exc)

    def current_result(self):
        if self.run_result is None:
            raise ValueError("Measure the images first")
        if any(self.excluded.values()):
            return self.reviewed().run()
        return self.run_result

    def show_table(self,*_):
        if self.run_result is None:
            return
        data=self.current_result().to_dataframe(self.table_name.currentText().lower()).head(500)
        self.table.clear()
        self.table.setColumnCount(len(data.columns))
        self.table.setRowCount(len(data))
        self.table.setHorizontalHeaderLabels(data.columns.tolist())
        for i,record in enumerate(data.itertuples(index=False,name=None)):
            for j,v in enumerate(record):
                value=f"{v:.5g}" if isinstance(v,float) else str(v)
                self.table.setItem(i,j,W.QTableWidgetItem(value))
        self.table.resizeColumnsToContents()

    def goto(self,i):
        if not 0<=i<len(self.stages) or (i>=3 and self.run_result is None):
            return
        self.stage=i
        self.preview_panel.setVisible(i!=4)
        self.pages.setMinimumWidth(0 if i==4 else 340)
        self.pages.setMaximumWidth(16777215 if i==4 else 340)
        self.pages.setCurrentIndex(i)
        for k,btn in enumerate(self.nav):
            btn.setChecked(k==i)
        self.back.setEnabled(i>0)
        target=self.next_stage(i,1)
        self.next.setText(("Measure and review" if i==2 else "Next · "+self.stages[target]) if i<4 else "Export results")
        if self.task.currentIndex()==1 and i==0:
            self.next.setText("Measure intensity")
        self.view.setCurrentText(["Original","Processed","Overlay","Overlay","Overlay"][i])
        self.render()
        if i==4:
            self.message("Check the measurement tables before export.")
            self.show_table()
        if i==3:
            self.message("Review each label. Excluded objects are removed from the exported tables.")
        elif i==2:
            self.message("Preview shows the threshold before size filtering. Measure to see final boundaries."
                         if self.method.currentIndex() in (0,7) else "Measure to see the segmented objects.")

    def next_stage(self,i,delta):
        if self.task.currentIndex()==1:
            return 4 if delta==1 else 0
        target=i+delta
        if target==1 and not self.nav[1].isEnabled():
            target+=delta
        return target

    def advance(self):
        if self.stage==4:
            self.export()
            return
        if self.stage==0 and self.drawing:
            self.fail("Finish drawing or select Pan and zoom before continuing.")
            return
        if self.task.currentIndex()==1:
            self.measure()
        if self.stage==2 and self.run_result is None:
            self.measure()
        self.goto(self.next_stage(self.stage,1))

    def open_image(self):
        path=W.QFileDialog.getOpenFileName(self,"Open image","","TIFF (*.tif *.tiff)")[0]
        if not path:
            return
        try:
            subject,ok=W.QInputDialog.getText(self,"Subject","Subject identifier",text=Path(path).stem)
            if not ok:
                return
            condition,ok=W.QInputDialog.getText(self,"Condition","Condition",text="Single field")
            if ok:
                self.load(Project([read_tiff(path,subject=subject,condition=condition)],
                                  {"method":"otsu"}),Path(path).name)
        except Exception as exc:
            self.fail(f"Image not loaded. Previous project retained. {exc}")

    def open_manifest(self):
        path=W.QFileDialog.getOpenFileName(self,"Open image list","","CSV (*.csv)")[0]
        if not path:
            return
        try:
            fields=read_manifest(path,channels=None)
            self.load(Project(fields,{"method":"otsu"}),Path(path).name)
        except Exception as exc:
            self.fail(f"Sample table not loaded. Previous project retained. {exc}")

    def open_project(self):
        path=W.QFileDialog.getOpenFileName(self,"Open saved project","","Project (*.pyflash)")[0]
        if path:
            try:
                self.load(Project.load(path),Path(path).name)
            except Exception as exc:
                self.fail(f"Project not loaded. {exc}")

    def save(self,with_script=False):
        path=W.QFileDialog.getSaveFileName(self,"Save to a new file","analysis.pyflash","Project (*.pyflash)")[0]
        if path:
            try:
                project=self.reviewed()
                project.save(path)
                if with_script:
                    with Path(path).with_suffix(".py").open("x",encoding="utf8") as out:
                        out.write(project.replay_script(path))
                self.message(f"Saved {Path(path).name}"+(" and Python replay" if with_script else ""))
            except Exception as exc:
                self.fail(exc)

    def replay(self):
        self.save(with_script=True)

    def export(self):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose parent folder for a new results directory")
        if folder:
            name,ok=W.QInputDialog.getText(self,"Results","New folder name",text="PyFLASH results")
            if not ok:
                return
            try:
                if not name.strip() or Path(name).name!=name or name in (".",".."):
                    raise ValueError("Supply a new folder name")
                self.current_result().export(Path(folder)/name,excel=True)
                self.message(f"Saved tables, settings and labelled images in {name}")
            except Exception as exc:
                self.fail(exc)


def launch():
    app=W.QApplication.instance()
    if app is not None:
        window=Workspace()
        window.show()
        return window
    app=W.QApplication([])
    window=Workspace()
    window.show()
    return app.exec()

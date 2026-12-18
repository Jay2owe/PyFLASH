"""Guided PyFLASH imaging workspace."""
from dataclasses import replace
from concurrent.futures import CancelledError
from pathlib import Path
from functools import partial
import sys

import numpy as np
import pandas as pd
from scipy import ndimage as ndi
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .model_controls import SizeFilters, MODELS, TITLES, ModelOptions, measure_project
from .editor import MacroEditor, button, combo, heading, note, row
from .fields import Field, demo_data, read_tiff, read_manifest
from .macro import Macro
from .project import Project

STYLE = """
QWidget { color:#212121; font-family:'Segoe UI'; font-size:12px; }
QMainWindow, QWidget#root { background:#f5f5f5; }
QWidget#section, QWidget#editor { background:#ffffff; }
QFrame#panel { background:#ffffff; border:1px solid #e1e4e8; border-radius:3px; }
QLabel[heading="true"] { color:#37474f; font-size:15px; font-weight:650; }
QLabel[hint="true"] { color:#5a5a5a; }
QLabel#status {color:#2b5d65; padding:4px 0;}
QLabel#status[error="true"] { color:#a33e24; }
QLabel#brand {font-size:17px; font-weight:700; color:#37474f;}
QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {
  background:white; border:1px solid #c3c8cd; border-radius:3px; padding:3px 7px; min-height:20px; }
QPushButton:hover {background:#edf7f7; border-color:#6abbba;}
QPushButton:checked {color:#25673e; background:#deefe7; border:1px solid #6fad82; font-weight:600;}
QPushButton[primary="true"] {color:#25673e; background:#ebf8ef; border-color:#6fad82;font-weight:600;}
QPushButton[primary="true"]:hover {background:#deefe7;}
QPushButton:disabled {color:#738995; background:#edf2f4; border-color:#d8e1e5;}
QListWidget,QTableWidget {background:white;border:1px solid #d8e3ea; border-radius:4px;}
QListWidget::item {padding:5px;}
QListWidget::item:selected {background:#def3f0;color:#084e52;}
QHeaderView::section {background:#edf3f6; border:0; padding:6px;}
QScrollArea {border:none;background:white;}
QGroupBox { border:1px solid #dae4e8; border-radius:3px; margin-top:10px; padding-top:8px;}
QGroupBox::title {subcontrol-origin:margin; left:6px;}
QSlider::groove:horizontal {height:4px;background:#cbdce2;}
QSlider::handle:horizontal {width:14px;margin:-5px 0;background:#478ebd;border-radius:7px;}
"""


def _map_points(seg,suffix,z):
    """Locate each table label on its Fiji map plane, rounding halves up."""
    table=seg.measurements
    if table.empty:
        return
    size=np.array((*seg.labels.shape[::-1],1)[:3])
    coords=table[[axis+suffix for axis in "XYZ"]].to_numpy(dtype=float)
    rounded=np.floor(coords+.5)
    valid=np.isfinite(rounded).all(axis=1)&(rounded>=0).all(axis=1)&(rounded<=size).all(axis=1)
    for label,(x,y,depth) in zip(table.Label[valid],np.minimum(rounded[valid],size-1).astype(int)):
        if depth==z and label>0:
            yield int(label),int(x),int(y)


class Canvas(W.QGraphicsView):
    clicked=Q.Signal(int,int)
    preview_box=Q.Signal(object)
    box_enabled=False
    anchor=None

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

    def number_objects(self,points):
        font=G.QFont("Arial")
        font.setPixelSize(14)
        font.setBold(True)
        for label,(x,y) in points.items():
            item=self.scene().addSimpleText(str(label),font)
            item.setBrush(G.QColor("#ff3030"))
            item.setPen(G.QPen(G.QColor("#210000"),.45))
            item.setFlag(W.QGraphicsItem.ItemIgnoresTransformations)
            item.setAcceptedMouseButtons(Q.Qt.NoButton)
            item.setPos(x+.5,y+.5)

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
        if self.box_enabled and event.button()==Q.Qt.LeftButton and event.modifiers() & Q.Qt.ShiftModifier:
            self.anchor=event.pos()
            self.band=W.QRubberBand(W.QRubberBand.Rectangle,self.viewport())
            self.band.setGeometry(Q.QRect(self.anchor,Q.QSize()))
            self.band.show()
            return
        self.down=event.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.anchor is not None:
            self.band.setGeometry(Q.QRect(self.anchor,event.pos()).normalized())
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.anchor is not None:
            rect=Q.QRect(self.anchor,event.pos()).normalized()
            self.anchor=None
            self.band.hide()
            self.band.deleteLater()
            bounds=self.mapToScene(rect).boundingRect().intersected(self.sceneRect()).toAlignedRect()
            if bounds.width()>=2 and bounds.height()>=2:
                self.preview_box.emit((bounds.x(),bounds.y(),bounds.right()+1,bounds.bottom()+1))
            return
        super().mouseReleaseEvent(event)
        if event.button()==Q.Qt.LeftButton and self.down is not None and (event.pos()-self.down).manhattanLength()<4:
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


from .workspace_edits import WorkspaceEdits


class Workspace(WorkspaceEdits,Tasks,W.QMainWindow):
    stages=("Images","Macro Builder","Objects","Review","Results")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PyFLASH · Microscopy")
        self.resize(1200,790)
        self.setMinimumSize(790,550)
        self.setStyleSheet(STYLE)
        from .execution import StageCache
        self.stage_cache=StageCache()
        self.preview_result=None
        self.busy=True
        self.stage=0
        self.fields=[]
        self.source_selection=None
        self.configuration=None
        self.region_sets={}
        self.intensity_settings=None
        self.landmarks={}
        self.aggregation=None
        self.latest_stats=None
        self.selected_landmarks=[]
        self.review_cache=None
        self.run_result=None
        self.trial_image=None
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
        self.project_root=None
        self.origin=note("")
        bar=W.QHBoxLayout()
        for w in (brand,self.origin):
            bar.addWidget(w)
        bar.addStretch()
        self.save_button=button("Save project",self.save)
        self.setup_edits(bar)
        bar.addWidget(button("Open project",self.open_project))
        bar.addWidget(self.save_button)
        outer.addLayout(bar)
        nav=W.QHBoxLayout()
        self.nav=[]
        for i,name in enumerate(self.stages):
            w=button(f"{i+1}   {name}",partial(self.goto,i))
            w.setCheckable(True)
            if i:
                arrow=W.QLabel()
                arrow.setPixmap(self.style().standardIcon(W.QStyle.SP_ArrowRight).pixmap(12,12))
                nav.addWidget(arrow)
            nav.addWidget(w,1)
            self.nav.append(w)
        outer.addLayout(nav)
        outer.addWidget(self.progress_line)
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
        self.canvas.preview_box.connect(self.set_preview_box)
        self.preview_bounds=None
        preview.addWidget(row(self.field,self.view,button("Fit",self.canvas.fit)))
        self.region_view=combo([])
        self.region_view.setAccessibleName("Measured region")
        self.region_view.currentIndexChanged.connect(self.render)
        self.region_row=row(W.QLabel("Measured region"),self.region_view)
        preview.addWidget(self.region_row)
        self.region_row.hide()
        self.measured_regions={}
        preview.addWidget(self.canvas,1)
        self.slice=W.QSlider(Q.Qt.Horizontal)
        self.slice_number=W.QSpinBox()
        self.slice_number.setAccessibleName("Slice")
        self.slice_number.setKeyboardTracking(False)
        self.slice_number.valueChanged.connect(self.slice.setValue)
        self.slice.valueChanged.connect(self.slice_number.setValue)
        self.slice.valueChanged.connect(self.render)
        self.slice_text=W.QLabel("")
        self.numbers=W.QCheckBox("Label numbers")
        self.numbers.setToolTip("Numbers match Label in the Objects table on the slice containing each center.")
        self.numbers.setChecked(True)
        self.numbers.hide()
        self.numbers.toggled.connect(self.render)
        preview.addWidget(row(W.QLabel("Slice"),self.slice,self.slice_number,self.slice_text,self.numbers))
        self.info=note("")
        preview.addWidget(self.info)
        self.pages=W.QStackedWidget()
        self.pages.setFixedWidth(354)
        main.addWidget(self.pages)
        self.make_inputs()
        from .pipeline_panel import Pipeline
        self.pipeline=Pipeline(self)
        main.insertWidget(0,self.pipeline,1)
        self.pipeline_button=button("Pipeline",self.open_pipeline)
        bar.insertWidget(1,self.pipeline_button)
        self.editor=MacroEditor()
        self.editor.setObjectName("editor")
        self.trial_timer=Q.QTimer(self)
        self.trial_timer.setSingleShot(True)
        self.trial_timer.timeout.connect(self.preview_trial)
        self.editor.draft_changed.connect(lambda:self.trial_timer.start(200) if self.stage==1 and not self.busy else None)
        self.editor.command.currentIndexChanged.connect(self.clear_trial)
        if self.editor.canvas is not None:
            self.editor.canvas.pointChanged.connect(self.clear_trial)
        self.editor.changed.connect(self.trial_timer.stop)
        self.editor.changed.connect(self.invalidate)
        self.editor.error.connect(self.fail)
        if hasattr(self.editor,'saved'):
            self.editor.saved.connect(self.message)
        self.editor.layout().insertWidget(1,button("Open Filter Builder...",self.filter_builder))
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
        bottom.addWidget(button("Close",self.close))
        bottom.addWidget(self.next)
        outer.addLayout(bottom)
        self.load_demo()
        self.show_pipeline(True)

    def show_pipeline(self,show):
        self.pipeline.setVisible(show)
        self.preview_panel.setVisible(not show and self.stage!=4)
        self.pipeline_button.setText("View image" if show else "Pipeline")
        if show:
            self.pipeline.update_status()

    def open_pipeline(self):
        if self.pipeline.isVisible():
            self.show_pipeline(False)
        else:
            self.goto(0)
            self.show_pipeline(True)

    def intensity_only(self):
        return self.pipeline.selected()=={1}

    def add_page(self,content,footer=None):
        panel=W.QFrame()
        panel.setObjectName("panel")
        layout=W.QVBoxLayout(panel)
        layout.setContentsMargins(15,12,12,12)
        area=W.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(content)
        area.setHorizontalScrollBarPolicy(Q.Qt.ScrollBarAlwaysOff)
        layout.addWidget(area)
        if footer is not None:
            layout.addWidget(footer)
        self.pages.addWidget(panel)

    def section(self,title,hint,footer=None):
        content=W.QWidget()
        content.setObjectName("section")
        layout=W.QVBoxLayout(content)
        layout.setContentsMargins(1,4,5,8)
        layout.setSpacing(10)
        if title:
            layout.addWidget(heading(title))
        if hint:
            layout.addWidget(note(hint))
        self.add_page(content,footer)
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
        self.preview_button=button("Preview",self.preview_field)
        self.calculate=button("Measure all fields",self.measure,True)
        footer=W.QWidget()
        actions=W.QVBoxLayout(footer)
        actions.setContentsMargins(0,0,0,0)
        self.count=heading("")
        actions.addWidget(self.count)
        self.preview_area=button("Shift + drag on image to preview an area",lambda:self.set_preview_box(None))
        self.preview_area.setToolTip("Test settings on a rectangle across all slices. Measure all fields uses the original regions.")
        actions.addWidget(self.preview_area)
        actions.addWidget(row(self.preview_button,self.calculate))
        self.preview_button.setToolTip("Count objects in this field before measuring the full set.")
        layout=self.section("Object segmentation","",footer)
        layout.setSpacing(5)
        self.method=combo(["3D Objects Counter+","Otsu","Li","Yen","Triangle","IsoData","Saved labels","Watershed",*TITLES])
        self.model_settings=ModelOptions(self.detection)
        self.model_settings.field_source=self.current
        self.model_settings.changed.connect(self.invalidate)
        self.method.currentIndexChanged.connect(lambda i:self.model_settings.configure(self.methods[i]))
        self.method.currentIndexChanged.connect(self.invalidate)
        layout.addWidget(self.method)
        layout.addWidget(self.model_settings)
        self.threshold=W.QDoubleSpinBox()
        self.threshold.setRange(-1e9,1e9)
        self.threshold.setDecimals(3)
        self.threshold_slider=W.QSlider(Q.Qt.Horizontal)
        self.threshold_slider.setAccessibleName("Threshold")
        self.threshold.setAccessibleName("Threshold value")
        self.threshold_slider.valueChanged.connect(self.slide_threshold)
        self.area_timer=Q.QTimer(self)
        self.area_timer.setSingleShot(True)
        self.area_timer.timeout.connect(self.refresh_area)
        self.threshold.valueChanged.connect(self.invalidate)
        self.cutoff=row(W.QLabel("Threshold"),self.threshold_slider,self.threshold)
        layout.addWidget(self.cutoff)
        self.filters=SizeFilters()
        self.filters.layout().setVerticalSpacing(4)
        self.min_size,self.max_size,self.edges=self.filters.min_size,self.filters.max_size,self.filters.edges
        self.filters.changed.connect(self.invalidate)
        layout.addWidget(self.filters)
        self.extended_button=button("Extended measurements...",self.extended_dialog)
        layout.addWidget(self.extended_button)
        self.maps=W.QGroupBox("Preview output")
        maps=W.QGridLayout(self.maps)
        maps.setVerticalSpacing(3)
        self.outputs=[]
        for i,title in enumerate(("Objects","Surfaces","Centroids","Centers of mass")):
            check=W.QCheckBox(title)
            check.setChecked(i==1)
            check.toggled.connect(self.render)
            maps.addWidget(check,i//2,i%2)
            self.outputs.append(check)
        layout.addWidget(self.maps)
        self.sweep_button=button("Object Segmentation Sweep...",self.sweep_dialog)
        layout.addWidget(self.sweep_button)
        layout.addStretch()

    def filter_builder(self):
        from MacroBuilder.desktop import Studio
        channels=self.current().channels
        name=self.detection.currentText()
        builder=Studio(channels[name],embedded=True)
        builder.setParent(self,Q.Qt.Window)
        builder.setAttribute(Q.Qt.WA_DeleteOnClose)
        builder.setWindowModality(Q.Qt.WindowModal)
        builder.name.setText(name)
        builder.channels=dict(channels)
        builder.editor.set_spacing(self.current().spacing_um)
        builder.editor.set_channels(channels)
        builder.editor.set_recipe(self.editor.recipe,reset=True)
        builder.process()
        builder.applied.connect(lambda:self.editor.set_recipe(builder.editor.recipe))
        builder.show()
        self.builder=builder

    def slide_threshold(self,value):
        if self.processed is not None:
            self.threshold.setValue(self.threshold_origin+value*self.threshold_step)

    def sync_threshold(self):
        lo,hi=float(self.processed.min()),float(self.processed.max())
        # Keep every integer level reachable, including 16-bit image data.
        # Normalised floating-point inputs still need fractional steps.
        integer=self.processed.dtype.kind in "uib" or hi-lo>=1000
        if integer and -1e9<=lo<=hi<=1e9:
            first,last=int(np.floor(lo)),int(np.ceil(hi))
            self.threshold_origin,self.threshold_step=0.,1.
        else:
            first,last=0,1000
            self.threshold_origin,self.threshold_step=lo,(hi-lo)/1000
        with Q.QSignalBlocker(self.threshold_slider):
            self.threshold_slider.setRange(first,last)
            self.threshold_slider.setEnabled(hi>lo)
            tick=round((self.threshold.value()-self.threshold_origin)/self.threshold_step) if hi>lo else first
            self.threshold_slider.setValue(max(first,min(last,tick)))

    def extended_dialog(self):
        from .extended_dialog import ExtendedMeasurements
        dialog=ExtendedMeasurements(self,self.advanced.get("extended",{}))
        if dialog.exec():
            if dialog.settings["features"]:
                self.advanced["extended"]=dialog.settings
            else:
                self.advanced.pop("extended",None)
            self.invalidate()

    def refresh_area(self):
        if self.stage==2 and self.preview_bounds and not self.busy and self.method.currentIndex() in (0,7):
            self.preview_field()

    def set_preview_box(self,bounds):
        self.preview_bounds=bounds
        self.preview_result=None
        self.preview_area.setText("Clear preview area" if bounds else "Shift + drag on image to preview an area")
        if bounds:
            self.preview_field()
        else:
            self.render()

    def preview_field(self):
        self.area_timer.stop()
        try:
            project=self.project()
            field=self.object_preview(project.scoped_fields()[self.field.currentIndex()])
            bounds=self.preview_bounds
            if bounds:
                x,y,r,b=bounds
                cut=(...,slice(y,b),slice(x,r))
                shape=next(iter(field.channels.values())).shape
                field=replace(field,channels={k:a[cut] for k,a in field.channels.items()},
                              roi=field.roi[cut] if field.roi is not None else None,
                              labels=field.labels[cut] if field.labels is not None else None)
            opts=dict(project.settings)
            extended=(opts.pop("measurements",None) or {}).get("extended")
            if extended:
                opts["measurements"]={"extended":extended}
            preview=measure_project(self,Project([field],opts)).segmentation[field.key]
            if bounds:
                labels=np.zeros(shape,dtype=preview.labels.dtype)
                labels[cut]=preview.labels
                table=preview.measurements.copy()
                for column in ("X","XM"):
                    if column in table:
                        table[column]+=x
                for column in ("Y","YM"):
                    if column in table:
                        table[column]+=y
                preview=replace(preview,labels=labels,measurements=table)
            self.preview_result=preview
            self.view.setCurrentText("Overlay")
            self.render()
            scope="preview area" if bounds else "field"
            n=self.preview_result.count
            self.count.setText(f"{n} object{'s' if n!=1 else ''} in this {scope}")
            self.workflow_status()
            self.message("Preview only. Measure all fields to review and export.")
        except Exception as exc:
            self.preview_result=None
            self.render()
            self.fail(exc)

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

    def sweep_input(self):
        project=self.project()
        cfg=project.settings.copy()
        f=self.object_preview(project.scoped_fields()[self.field.currentIndex()])
        data=cfg.pop("macro").run(f.channels[cfg.pop("detection")],channels=f.channels)
        cfg.pop("measurements",None)
        cfg["intensity"]=f.channels[cfg.pop("signal")]
        from .region_filter import split_region
        crop,_=split_region(f.roi,cfg.pop("centroid_roi",False) and cfg["method"] not in MODELS)
        if crop is not None:
            data=np.where(crop,data,0)
        if cfg["method"] in MODELS:
            from .workflow import model_inputs
            cfg.update(model_inputs(f,self.detection.currentText(),cfg.pop("model_options")))
            cfg["roi"]=f.roi
        return data,dict(spacing_um=f.spacing_um,**cfg)

    def thresholds(self,values):
        from ObjectSegmentation.experiments import _series
        data,cfg=self.sweep_input()
        cfg.pop("threshold")
        return _series(data,values,"threshold",cfg.pop("method"),cfg,self.sweep_filter())

    def sweep_filter(self):
        from .region_filter import retain_centers,split_region
        field=self.project().scoped_fields()[self.field.currentIndex()]
        _,area=split_region(field.roi,self.centroid_roi and self.methods[self.method.currentIndex()] not in MODELS)
        extended=self.advanced.get("extended")
        def retain(result):
            retain_centers(result,area)
            if extended:
                from ObjectSegmentation.extended import apply_extended
                apply_extended(result,**extended)
        return retain

    def sweep_dialog(self):
        from .sweep_dialog import SweepDialog
        try:
            SweepDialog(self).exec()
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
        layout=self.section("Results","")
        self.table_help=note("")
        layout.addWidget(self.table_help)
        self.table_name=combo(["Summary","Fields","Objects"])
        self.table_name.currentTextChanged.connect(self.show_table)
        self.linked_button=button("Inspect objects",self.inspect_objects)
        self.linked_button.hide()
        layout.addWidget(row(self.table_name,self.linked_button))
        from .result_table import ResultTable
        self.table=ResultTable()
        self.table.setMinimumHeight(165)
        layout.addWidget(self.table,1)
        layout.addWidget(note("Select cells and press Ctrl+C to copy their full values. Export includes all rows, label maps and settings."))
        self.profile_plots=button("Aggregate figures",self.show_profile_figures)
        self.profile_plots.hide()
        layout.addWidget(row(button("Compare groups",self.statistics),self.profile_plots,
                             button("Build image panels",self.panels)))
        layout.addWidget(button("Open FigurePanelBuilder editor",self.choose_figure))
        layout.addWidget(button("Save project and Python replay",self.replay))

    def message(self,text,error=False):
        self.status.setText(text)
        self.status.setProperty("error",error)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def fail(self,text):
        self.message(str(text),True)

    def load_demo(self):
        self.load(Project(demo_data(),dict(threshold=100,centroid_roi=True)),"Synthetic practice data")

    def load(self,project,origin,*,root=None):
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
        regional_labels=any(f.reviewed_regions for f in fields)
        if cfg.get("method")=="labels" and not regional_labels and not all(f.labels is not None for f in fields):
            raise ValueError("This project is missing label maps")
        profile=(cfg.get("measurements") or {}).get("profiles") or {}
        raw=profile.get("channels")
        if raw is not None and (not isinstance(raw,(list,tuple)) or not 1<=len(raw)<=4 or
                                len(set(raw))!=len(raw) or any(k not in channels for k in raw) or
                                raw[0]!=(cfg.get("signal") or channels[min(1,len(channels)-1)])):
            raise ValueError("Select up to four distinct raw channels, starting with the signal channel")
        self.busy=True
        self.pipeline.reset_recipes()
        if not self.restoring:
            self.history.clear()
            self.cursor=-1
            self.stale=False
            self.discard_draft()
        self.fields=fields
        self.configuration=project.configuration
        self.source_selection=project.selection
        self.region_sets=project.region_sets or {}
        self.intensity_settings=project.intensity
        self.landmarks=dict(project.landmarks or {})
        self.centroid_roi=cfg.get("centroid_roi",False)
        self.aggregation=project.aggregation
        self.restore_task(cfg)
        self.provenance=project.provenance
        self.project_root=root
        self.setup_draft=None
        self.setup_source=Path(root)/origin if root and Path(origin).name==origin else None
        self.origin.setText(origin)
        self.excluded={}
        self.review_cache=None
        self.run_result=None
        self.trial_image=None
        self.processed=None
        self.measured_regions={}
        self.region_row.hide()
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
        labelled=regional_labels or all(f.labels is not None for f in fields)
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
        self.detection.setEnabled(not labelled or 3 in self.pipeline.selected())
        self.busy=False
        self.goto(0)
        self.select_field()
        self.invalidate()
        self.message("Choose a field and check its channels." if not labelled else "Using saved labels. Detection is skipped.")

    methods=("3d_objects_counter_plus","otsu","li","yen","triangle","isodata","labels","watershed",*MODELS)

    def current(self):
        return self.fields[self.field.currentIndex()]

    def refresh_regions(self):
        self.measured_regions={}
        if self.run_result is not None and self.run_result.settings.get("object_regions"):
            fields,indices=self.project().object_scope()
            for f,i in zip(fields,indices):
                self.measured_regions.setdefault(i,{})[f.region]=f
        self.select_region_view()

    def select_region_view(self):
        choices=self.measured_regions.get(self.field.currentIndex(),{})
        with Q.QSignalBlocker(self.region_view):
            previous=self.region_view.currentText()
            self.region_view.clear()
            self.region_view.addItems(list(choices) or ["No measured region on this image"])
            if previous in choices:
                self.region_view.setCurrentText(previous)
        self.region_view.setEnabled(len(choices)>1)
        self.region_row.setVisible(bool(self.measured_regions))

    def displayed_field(self):
        choices=self.measured_regions.get(self.field.currentIndex(),{})
        return choices.get(self.region_view.currentText(),self.current())

    def select_field(self,*_):
        if self.busy or not self.fields:
            return
        self.trial_timer.stop()
        self.area_timer.stop()
        self.select_region_view()
        self.model_settings.describe_model()
        self.preview_bounds=None
        self.preview_area.setText("Shift + drag on image to preview an area")
        f=self.current()
        if self.editor.spacing!=f.spacing_um:
            self.editor.set_spacing(f.spacing_um)
        self.preview_result=None
        self.count.clear()
        self.trial_image=None
        self.processed=None
        shape=next(iter(f.channels.values())).shape
        z=shape[0] if len(shape)==3 else 1
        with Q.QSignalBlocker(self.slice),Q.QSignalBlocker(self.slice_number):
            for control in (self.slice,self.slice_number):
                control.setRange(1,z)
                control.setValue((z+1)//2)
                control.setEnabled(z>1)
        self.canvas.fit()
        self.sample.setText(f"{len(self.fields)} fields · {len({(a.condition,a.subject) for a in self.fields})} subjects\n"
                            +("Spacing (µm): "+", ".join(map(str,f.spacing_um)) if f.spacing_um else "Pixel units · no physical calibration"))
        self.render()

    def invalidate(self,*_):
        if self.busy:
            return
        self.stale=self.stale or self.run_result is not None
        self.trial_image=None
        self.processed=None
        self.preview_result=None
        self.review_cache=None
        self.run_result=None
        self.measured_regions={}
        self.region_row.hide()
        self.latest_stats=None
        self.pipeline.update_status()
        self.next.setEnabled(bool(self.pipeline.selected()))
        self.detection.setEnabled(not self.intensity_only() and (self.method.currentIndex()!=6 or 3 in self.pipeline.selected()))
        self.nav[1].setEnabled(0 in self.pipeline.selected() and self.method.currentIndex()!=6)
        self.nav[2].setEnabled(0 in self.pipeline.selected())
        self.excluded={}
        self.count.setText("")
        self.nav[3].setEnabled(False)
        self.nav[4].setEnabled(False)
        self.threshold.setEnabled(self.method.currentIndex() in (0,7))
        self.cutoff.setVisible(self.threshold.isEnabled())
        can_sweep=self.method.currentIndex()!=6
        self.sweep_button.setVisible(can_sweep)
        self.sweep_button.setEnabled(can_sweep)
        for w in (self.min_size,self.max_size,self.edges):
            w.setEnabled(self.method.currentIndex()!=6)
        if self.stage==2 and self.sender() is self.threshold:
            if self.preview_bounds:
                self.area_timer.start(350)
                self.message("Updating preview area…")
            else:
                self.message("Threshold changed. Choose Preview to update object maps and counts.")
        else:
            self.message("Settings changed. Measure all fields to update the results.")
        self.render()
        self.remember_edit()

    def project(self,*,preparing=False):
        aggregation=self.aggregation
        if self.intensity_only() and aggregation:
            aggregation=dict(aggregation,output="raw")
        intensity=self.intensity_settings if 1 in self.pipeline.selected() else None
        if self.intensity_only():
            return Project(self.fields,dict(method="intensity",signal=self.signal.currentText(),
                                            z_range=self.z_range),self.provenance,self.configuration,self.region_sets,intensity,self.landmarks,aggregation,self.source_selection)
        measurements=self.measurement_options(preparing=preparing)
        if self.method.currentIndex()==6:
            return Project(self.fields,dict(method="labels",centroid_roi=self.centroid_roi,measurements=measurements,signal=self.signal.currentText(),detection=self.detection.currentText()),self.provenance,self.configuration,self.region_sets,intensity,self.landmarks,aggregation,self.source_selection)
        settings=dict(detection=self.detection.currentText(),signal=self.signal.currentText(),
                      method=self.methods[self.method.currentIndex()],macro=self.editor.recipe,
                      **self.filters.options(),connectivity=self.connectivity)
        if self.method.currentIndex() in (0,7):
            settings["threshold"]=self.threshold.value()
        if settings["method"] in MODELS:
            settings["model_options"]=self.model_settings.options()
        return Project(self.fields,dict(settings,centroid_roi=self.centroid_roi,measurements=measurements),self.provenance,self.configuration,self.region_sets,intensity,self.landmarks,aggregation,self.source_selection)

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

    def clear_trial(self,*_):
        self.trial_timer.stop()
        if self.trial_image is not None:
            self.trial_image=None
            if not self.busy and self.stage==1:
                self.render()
                self.message("Previewing saved steps.")

    def preview_trial(self):
        if self.stage!=1 or self.busy or not self.fields:
            return
        try:
            source=self.object_preview(self.displayed_field())
            self.trial_image=self.stage_cache.filtered(self.editor.draft_recipe(),source.channels,self.detection.currentText())
            self.view.setCurrentText("Processed")
            self.render()
            self.message("Trial preview · Add or replace the step to use it for measurement.")
        except Exception as exc:
            self.trial_image=None
            self.render()
            self.message(str(exc),True)

    def render(self,*_):
        if self.busy or not self.fields:
            return
        f=self.displayed_field()
        z=self.slice.value()-1
        raw=f.channels[self.detection.currentText()]
        signal=f.channels[self.signal.currentText()]
        self.slice_text.setText(f"of {self.slice.maximum()}")
        mode=self.view.currentText()
        points={}
        self.numbers.setVisible(self.stage in (2,3) and mode=="Overlay")
        self.numbers.setEnabled(False)
        try:
            if self.processed is None:
                source=self.object_preview(f)
                self.processed=raw if self.intensity_only() else self.stage_cache.filtered(
                    self.editor.recipe,source.channels,self.detection.currentText())
            if self.stage==2 and self.threshold.isEnabled():
                self.sync_threshold()
            a={"Processed":self.trial_image if self.stage==1 and self.trial_image is not None else self.processed,"Signal":signal}.get(mode,raw)
            plane=_scaled(_plane(a,z))
            rgb=np.repeat(plane[...,None],3,axis=2)
            if mode=="Overlay":
                other=_scaled(_plane(signal,z))
                rgb=np.stack([other*.96,plane*.83+other*.21,plane+other*.38],axis=-1)
            if self.configuration and mode!="Processed":
                from .setup_dialog import tinted
                palette=self.configuration["channels"]
                primary,secondary=self.detection.currentText(),self.signal.currentText()
                rgb=tinted(_plane(a,z),palette[secondary if mode=="Signal" else primary])
                if mode=="Overlay" and primary!=secondary:
                    rgb=np.minimum(1,rgb+tinted(_plane(signal,z),palette[secondary]))
            if mode=="Overlay":
                seg=(self.preview_result if self.stage==2 and self.preview_result is not None else
                     self.run_result.segmentation.get(f.key) if self.run_result is not None else None)
                if seg is not None:
                    labels=_plane(seg.labels,z)
                    edges=(labels!=0)&(ndi.minimum_filter(labels,size=3,mode="constant")!=
                                       ndi.maximum_filter(labels,size=3,mode="constant"))
                    if self.stage==2 and self.outputs[0].isChecked():
                        ids=labels[labels>0].astype(float)
                        rgb[labels>0]=.25+.75*((ids[:,None]*[.17,.41,.63])%1)
                    if self.stage!=2 or self.outputs[1].isChecked():
                        rgb[edges]=[.35,1.,.74]
                    if self.stage in (2,3):
                        maps=[c.isChecked() for c in self.outputs] if self.stage==2 else [False,True,False,False]
                        self.numbers.setEnabled(any(maps))
                        annotate=self.numbers.isChecked()
                        for suffix,mark,color in (("",maps[2],[1,1,0]),("M",maps[3],[1,0,1])):
                            if not mark and not (annotate and not suffix and any(maps[:2])):
                                continue
                            for label,x,y in _map_points(seg,suffix,z):
                                if annotate:
                                    points.setdefault(label,(x,y))
                                if mark:
                                    rgb[y,max(0,x-2):x+3]=color
                                    rgb[max(0,y-2):y+3,x]=color
                    if self.run_result is not None and f.key in self.run_result.partners:
                        other_labels=_plane(self.run_result.partners[f.key].labels,z)
                        boundary=(other_labels!=0)&(ndi.minimum_filter(other_labels,size=3,mode="constant")!=
                                                     ndi.maximum_filter(other_labels,size=3,mode="constant"))
                        rgb[boundary]=[1.,.25,.75]
                        rgb[boundary&edges]=[1.,1.,1.]
                    rejected=np.isin(labels,list(self.excluded.get(f.key,set())))
                    rgb[rejected]*=.3
                    rgb[rejected&edges]=[1.,.68,.21]
                elif self.run_result is None and self.stage==2 and self.method.currentIndex() in (0,7):
                    p=_plane(self.processed,z)
                    mask=(p>=self.threshold.value())&(p!=0)
                    if f.roi is not None and not self.centroid_roi:
                        mask&=_plane(f.roi,z)
                    windows=(self.configuration or {}).get("windows")
                    if windows:
                        first,last=windows[self.field.currentIndex()]
                        if not first<=z+1<=last:
                            mask[:]=False
                    rgb[mask]=[1.,0.,0.]
                elif f.labels is not None:
                    mask=_plane(f.labels,z)>0
                    rgb[mask&~ndi.binary_erosion(mask)]=[.35,1.,.74]
            if f.roi is not None:
                mask=_plane(f.roi,z)
                rgb[~mask]*=.45
                rgb[mask&~ndi.binary_erosion(mask)]=[.96,.82,.36]
            self.canvas.display(np.clip(255*rgb,0,255))
            self.canvas.number_objects(points)
            if self.stage==2 and self.preview_bounds:
                x,y,r,b=self.preview_bounds
                self.canvas.scene().addRect(x,y,r-x,b-y,G.QPen(G.QColor("#ffbf47"),0))
            self.overlay_geometry()
            self.info.setText(f"{a.shape[-1]} × {a.shape[-2]} px  ·  {a.dtype}  ·  {f.region}  ·  {len(self.editor.recipe.steps)} filter step{'s' if len(self.editor.recipe.steps)!=1 else ''}")
            if self.run_result is not None and self.run_result.segmentation:
                if f.key not in self.run_result.segmentation:
                    self.count.setText("Skipped for the selected regions")
                    self.review_count.clear()
                    self.review_info.setText("Select an image with a drawing in a measured region.")
                    return
                total=self.run_result.segmentation[f.key].count
                removed=len(self.excluded.get(f.key,set()))
                self.count.setText(f"{total} objects in this field")
                self.review_count.setText(f"{total-removed} kept  ·  {removed} excluded")
                self.review_info.setText("Review each measured region separately. Excluding an object affects this region only." if self.measured_regions else "Use the field selector above the image to review each sample. Export preserves the edited labels.")
        except Exception as exc:
            self.canvas.scene().clear()
            self.info.setText("Preview unavailable")
            self.fail(exc)

    def toggle_object(self,x,y):
        if self.stage!=3 or self.run_result is None or self.view.currentText()!="Overlay":
            return
        key=self.displayed_field().key
        if key not in self.run_result.segmentation:
            return
        labels=_plane(self.run_result.segmentation[key].labels,self.slice.value()-1)
        if 0<=y<labels.shape[0] and 0<=x<labels.shape[1] and labels[y,x]:
            ids=self.excluded.setdefault(key,set())
            ids.symmetric_difference_update({int(labels[y,x])})
            self.latest_stats=None
            self.render()
            self.remember_edit()

    def restore(self):
        self.latest_stats=None
        self.excluded.clear()
        self.render()
        self.remember_edit()

    def measure(self):
        if self.busy:
            return
        self.area_timer.stop()
        try:
            self.run_result=measure_project(self,self.project())
            self.review_cache=None
            self.stale=False
            self.workflow_status()
            self.pipeline.update_status()
            self.preview_result=None
            self.preview_bounds=None
            self.preview_area.setText("Shift + drag on image to preview an area")
            self.refresh_regions()
            self.latest_stats=None
            self.excluded.clear()
            self.nav[3].setEnabled(bool(self.run_result.segmentation))
            means=self.run_result.tables.get("profile_means")
            self.profile_plots.setVisible(means is not None and not means.empty)
            self.table_name.blockSignals(True)
            self.table_name.clear()
            self.table_name.addItems([name.capitalize() for name in self.run_result.table_names])
            self.table_name.blockSignals(False)
            self.nav[4].setEnabled(True)
            self.view.setCurrentText("Overlay")
            self.render()
            self.message(f"Measured {len(self.run_result.objects)} object records across {len(self.run_result.fields)} image and region pairs." if self.run_result.segmentation else f"Measured intensity in {len(self.fields)} fields.")
        except CancelledError:
            self.message("Measurement stopped. No new results were applied.")
        except Exception as exc:
            self.invalidate()
            self.fail(exc)

    def current_result(self):
        if self.run_result is None:
            raise ValueError("Measure the images first")
        if any(self.excluded.values()):
            key=tuple((k,frozenset(ids)) for k,ids in self.excluded.items() if ids)
            if self.review_cache is None or self.review_cache[0]!=key:
                self.review_cache=(key,measure_project(self,self.reviewed()))
            return self.review_cache[1]
        return self.run_result

    def show_profile_figures(self):
        from .profile_figure_dialog import ProfileFigures
        self.figure_dialog=ProfileFigures(self,self.current_result())
        self.figure_dialog.show()

    def inspect_objects(self):
        from .linked_objects import ObjectView
        result=self.current_result()
        frame=result.to_dataframe(self.table_name.currentText().lower())
        self.linked=ObjectView(self,frame,result=result,start=max(0,self.table.currentIndex().row()))
        self.linked.show()

    def show_table(self,*_):
        if self.run_result is None:
            return
        key=self.table_name.currentText().lower()
        data=self.current_result().to_dataframe(key)
        self.table_help.setText({
            "morphology":"One row per field and region. Means use retained objects. Scroll right for units and settings.",
            "summary":"One row per subject in each condition and region.",
            "fields":"One row per image and region, including fields with no objects.",
            "objects":"One row per retained object. Label identifies the object in its image and region."
        }.get(key,"Read the table or save the full results."))
        self.linked_button.setVisible(key in ("profiles","objects","spatial","pairs") and "Label" in data and not data.empty)
        self.linked_button.setText("Explore profiles" if key=="profiles" else "Inspect objects")
        self.table.show_frame(data)

    def goto(self,i):
        if not 0<=i<len(self.stages) or (i>=3 and self.run_result is None):
            return
        self.trial_timer.stop()
        self.area_timer.stop()
        self.trial_image=None
        self.stage=i
        self.workflow_status()
        self.canvas.box_enabled=i==2
        self.show_pipeline(False)
        self.pages.setMinimumWidth(0 if i==4 else 354)
        self.pages.setMaximumWidth(16777215 if i==4 else 354)
        self.pages.setCurrentIndex(i)
        if i==2:
            self.model_settings.sync_height()
        for k,btn in enumerate(self.nav):
            btn.setChecked(k==i)
        self.back.setEnabled(i>0)
        target=self.next_stage(i,1)
        self.next.setText(("Measure and review" if i==2 else "Next · "+self.stages[target]) if i<4 else "Export results")
        if self.intensity_only() and i==0:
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
        if self.intensity_only():
            return 4 if delta==1 else 0
        target=i+delta
        if target==1 and not self.nav[1].isEnabled():
            target+=delta
        return target

    def advance(self):
        if self.stage==4:
            self.export()
            return
        if not self.pipeline.selected():
            self.fail("Choose an analysis to run.")
            return
        if self.stage==0 and self.drawing:
            self.fail("Finish drawing or select Pan and zoom before continuing.")
            return
        if self.intensity_only():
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
                                  {"method":"otsu","centroid_roi":True}),Path(path).name,root=Path(path).resolve().parent)
        except Exception as exc:
            self.fail(f"Image not loaded. Previous project retained. {exc}")

    def open_manifest(self):
        path=W.QFileDialog.getOpenFileName(self,"Open image list","","CSV (*.csv)")[0]
        if not path:
            return
        try:
            fields=read_manifest(path,channels=None)
            self.load(Project(fields,{"method":"otsu","centroid_roi":True}),Path(path).name,root=Path(path).resolve().parent)
        except Exception as exc:
            self.fail(f"Sample table not loaded. Previous project retained. {exc}")

    def open_project(self):
        path=W.QFileDialog.getOpenFileName(self,"Open saved project","","Project (*.pyflash)")[0]
        if path:
            try:
                project=Project.load(path)
                self.load(project,Path(path).name,root=Path(path).resolve().parent)
                from .home import remember
                remember(path,project)
            except Exception as exc:
                self.fail(f"Project not loaded. {exc}")

    def save(self,with_script=False):
        path=W.QFileDialog.getSaveFileName(self,"Save to a new file","analysis.pyflash","Project (*.pyflash)")[0]
        if path:
            try:
                project=self.reviewed()
                project.save(path)
                self.discard_draft()
                self.project_root=Path(path).resolve().parent
                self.setup_source=Path(path).resolve()
                from .home import remember
                remember(path,project)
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
                from .recipes import check_destination
                check_destination(folder)
                self.current_result().export(Path(folder)/name,excel=True)
                self.message(f"Saved tables, settings and labelled images in {name}")
            except Exception as exc:
                self.fail(exc)


def launch(*,home=None):
    app=W.QApplication.instance()
    own=app is None
    app=app or W.QApplication([])
    if home is None:
        home=own
    if home:
        from .home import Home
        window=Home()
    else:
        window=Workspace()
    window.show()
    return app.exec() if own else window

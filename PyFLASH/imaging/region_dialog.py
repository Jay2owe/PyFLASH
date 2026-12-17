"""Draw or import a named set of regions across a FLASH project."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import numpy as np
from qtpy import QtWidgets as W, QtGui as G, QtCore as Q

from .desktop import Canvas, _scaled, _plane
from .editor import button, combo, heading, note, row
from .measurement import select_region
from .setup_dialog import number


def dimensions(f):
    return next(iter(f.channels.values())).shape[-2:]


def transform_lines(lines,fields,rotate):
    paths=[]
    for field,line in zip(fields,lines,strict=True):
        width=dimensions(field)[1]
        paths.append([[y,width-1-x] if rotate else [width-1-x,y] for x,y in line])
    return paths


def transform_sets(sets,fields,rotate):
    result=deepcopy(sets)
    for group in result.values():
        for field,polygons,line in zip(fields,group["polygons"],group["lines"]):
            width=dimensions(field)[1]
            for path in [*polygons,line]:
                path[:]=[[y,width-1-x] if rotate else [width-1-x,y] for x,y in path]
    return result


def import_polygons(path,fields):
    from roifile import roiread, ROI_TYPE
    rois=roiread(path)
    if not isinstance(rois,list):
        rois=[rois]
    if len(rois)!=len(fields):
        raise ValueError(f"Expected {len(fields)} regions in image order. Found {len(rois)}.")
    result=[]
    for r,f in zip(rois,fields):
        if r.position or r.z_position or r.t_position or r.shape_roi_size:
            raise ValueError("Use unpositioned ImageJ polygons or rectangles.")
        if r.roitype==ROI_TYPE.RECT:
            a,b,c,d=r.left,r.top,r.right-1,r.bottom-1
            points=[[a,b],[c,b],[c,d],[a,d]]
        elif r.roitype in (ROI_TYPE.POLYGON,ROI_TYPE.FREEHAND,ROI_TYPE.TRACED):
            points=r.coordinates().tolist()
        else:
            raise ValueError("Use ImageJ polygons, freehand regions or rectangles.")
        check_path(f,points,3)
        result.append([points])
    return result


def check_path(field,points,minimum):
    h,w=dimensions(field)
    if len({tuple(point) for point in points})<minimum:
        raise ValueError(f"{field.image} needs {minimum} distinct points.")
    if any(not (0<=x<w and 0<=y<h) for x,y in points):
        raise ValueError(f"Selection outside {field.image}. Check image order and dimensions.")


def selected_field(field,name,polygons):
    if not polygons:
        raise ValueError(f"Draw a region on {field.image}.")
    mask=np.zeros(dimensions(field),bool)
    for points in polygons:
        check_path(field,points,3)
        roi=select_region(field,name,points).roi
        mask |= _plane(roi,0)
    return replace(field,roi=mask,region=name)


class Regions(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.previous_region=w.fields[0].region
        self.setWindowTitle("Draw ROIs and Orientate Images")
        self.resize(810,600)
        box=W.QVBoxLayout(self)
        self.title=heading("Create ROIs")
        box.addWidget(self.title)
        self.pages=W.QStackedWidget()
        box.addWidget(self.pages,1)
        setup=W.QWidget()
        self.pages.addWidget(setup)
        options=W.QVBoxLayout(setup)
        options.addWidget(note("How do you want to create regions of interest (ROIs)?"))
        self.choices=[]
        buttons=W.QHBoxLayout()
        for j,text in enumerate(("Create new","Append to existing","Import ROI zip")):
            choice=W.QRadioButton(text)
            choice.setEnabled(j!=1 or bool(w.region_sets))
            buttons.addWidget(choice)
            self.choices.append(choice)
        options.addLayout(buttons)
        self.existing=combo(w.region_sets)
        self.existing.currentIndexChanged.connect(self.restore_channel)
        self.path=W.QLineEdit()
        self.path.setPlaceholderText("ImageJ archive with one ROI per image, in field order")
        self.source=row(self.path,button("Browse",self.browse))
        self.preview=W.QCheckBox("Preview ROIs before saving")
        self.preview.setChecked(True)
        options.addWidget(self.source)
        options.addWidget(self.preview)
        options.addWidget(heading("Drawing Settings"))
        form=W.QFormLayout()
        options.addLayout(form)
        self.table=W.QTableWidget(0,2)
        self.table.setHorizontalHeaderLabels(["Region","Channel"])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setMinimumHeight(108)
        self.add_region_row()
        form.addRow(self.table)
        self.row_buttons=row(button("Add region",self.add_region_row),
                             button("Remove selected",self.remove_region_row))
        form.addRow(self.row_buttons)
        self.adjust=combo(["Automatic","None","Manual"])
        form.addRow("Image Adjustment",self.adjust)
        self.subset=combo(["Full image","Selected z-slices"])
        self.windows=(w.configuration or {}).get("windows") or (
            [w.z_range]*len(w.fields) if w.z_range else None)
        if self.windows:
            form.addRow("Draw ROIs on",self.subset)
        self.draw_line=W.QCheckBox("Draw Line Set")
        self.line_name=W.QLineEdit("Ventricle")
        self.line_name.setEnabled(False)
        self.draw_line.toggled.connect(self.line_name.setEnabled)
        form.addRow(self.draw_line,self.line_name)
        options.addStretch()
        options.addWidget(note("Apply saves all drawn regions and activates the first for analysis. Save the project to keep all sets. "
                               "Use Prepare images to rotate or mirror the fields before drawing."))
        self.error=note("")
        box.addWidget(self.error)
        self.back=button("Back",self.previous)
        self.next=button("Next",self.advance,True)
        box.addWidget(row(button("Cancel",self.reject),self.back,self.next))
        self.back.setEnabled(False)
        for choice in self.choices:
            choice.toggled.connect(self.mode_changed)
        self.choices[0].setChecked(True)
        self.build_canvas()
        self.i=0

    def add_region_row(self):
        i=self.table.rowCount()
        self.table.insertRow(i)
        name=W.QLineEdit()
        name.setPlaceholderText("Name this set of regions")
        channel=combo(self.w.fields[0].channels)
        channel.setCurrentIndex(self.w.detection.currentIndex())
        if i==0:
            self.name=name
            self.channel=channel
            self.names=W.QStackedWidget()
            self.names.addWidget(name)
            self.names.addWidget(self.existing)
        name.installEventFilter(self)
        channel.installEventFilter(self)
        self.table.setCellWidget(i,0,self.names if i==0 else name)
        self.table.setCellWidget(i,1,channel)
        self.table.setRowHeight(i,34)
        self.table.setCurrentCell(i,0)
        self.table.scrollToBottom()
        name.setFocus()

    def eventFilter(self,widget,event):
        if event.type()==Q.QEvent.FocusIn:
            for i in range(self.table.rowCount()):
                if widget in (self.name if not i else self.table.cellWidget(i,0),self.table.cellWidget(i,1)):
                    self.table.setCurrentCell(i,0)
                    break
        return super().eventFilter(widget,event)

    def remove_region_row(self):
        i=self.table.currentRow()
        if i<0:
            return
        if i==0:
            if self.table.rowCount()==1:
                self.name.clear()
                return
            self.name.setText(self.table.cellWidget(1,0).text())
            self.channel.setCurrentText(self.table.cellWidget(1,1).currentText())
            i=1
        self.table.removeRow(i)

    def restore_channel(self,*_):
        if self.choices[1].isChecked():
            channel=self.w.region_sets.get(self.existing.currentText(),{}).get("channel")
            if channel:
                self.channel.setCurrentText(channel)

    def region_specs(self):
        if self.choices[1].isChecked():
            return [(self.existing.currentText(),self.channel.currentText())]
        specs=[]
        seen=set()
        taken={key.casefold() for key in self.w.region_sets}
        for i in range(self.table.rowCount()):
            if self.table.isRowHidden(i):
                continue
            name=(self.name if not i else self.table.cellWidget(i,0)).text().strip()
            if not name or name.casefold() in seen:
                continue
            if name.casefold() in taken:
                raise ValueError(f"{name} already exists. Choose Append to existing or a new name.")
            seen.add(name.casefold())
            specs.append((name,self.table.cellWidget(i,1).currentText()))
        if not specs:
            raise ValueError("Give the new ROI set a unique name.")
        return specs

    def select_group(self,index):
        self.group_index=index
        self.key,self.drawing_channel=self.specs[index]
        self.polygons,self.lines=self.drafts[index]

    def mode_changed(self,*_):
        importing=self.choices[2].isChecked()
        self.names.setCurrentIndex(int(self.choices[1].isChecked()))
        new=self.choices[0].isChecked()
        self.row_buttons.setVisible(new)
        for i in range(1,self.table.rowCount()):
            self.table.setRowHidden(i,not new)
        self.restore_channel()
        self.source.setVisible(importing)
        self.preview.setVisible(importing)
        self.error.clear()

    def browse(self):
        path=W.QFileDialog.getOpenFileName(self,"Import ROI zip","","ImageJ (*.zip)")[0]
        if path:
            self.path.setText(path)
            if not self.name.text():
                self.name.setText(Path(path).stem)

    def build_canvas(self):
        editor=W.QWidget()
        self.pages.addWidget(editor)
        layout=W.QVBoxLayout(editor)
        self.info=note("")
        layout.addWidget(self.info)
        self.canvas=Canvas()
        self.canvas.clicked.connect(self.add_point)
        layout.addWidget(self.canvas,1)
        self.slice=W.QSlider(Q.Qt.Horizontal)
        self.slice.valueChanged.connect(self.render)
        self.position=W.QLabel()
        layout.addWidget(row(self.position,self.slice,button("Fit",self.canvas.fit)))
        self.low=number(0)
        self.high=number(255)
        self.levels=row(W.QLabel("Display min"),self.low,W.QLabel("Display max"),self.high)
        for spin in (self.low,self.high):
            spin.valueChanged.connect(self.render)
        layout.addWidget(self.levels)
        self.tool=combo(["Region","Reference line"])
        self.tool.currentIndexChanged.connect(self.render)
        layout.addWidget(row(self.tool,button("Undo point",self.undo),
                             button("Clear",self.clear),button("Add region",self.another)))

    def start(self):
        fields=self.w.fields
        append=self.choices[1].isChecked()
        self.specs=self.region_specs()
        if self.draw_line.isChecked() and not self.line_name.text().strip():
            raise ValueError("Give the line set a name.")
        signature=(append,tuple(name for name,_ in self.specs),
                   self.path.text() if self.choices[2].isChecked() else None)
        if getattr(self,"draft_key",None)==signature:
            self.select_group(0)
            self.enter()
            return
        self.draft_key=None
        self.drafts=[([[[]] for _ in fields],[[] for _ in fields]) for _ in self.specs]
        self.select_group(0)
        self.polygons=[[] for _ in fields]
        if append:
            group=deepcopy(self.w.region_sets[self.key])
            self.polygons=group["polygons"]
            self.lines=group["lines"]
            if group.get("line_name"):
                self.draw_line.setChecked(True)
                self.line_name.setText(group["line_name"])
        if self.choices[2].isChecked():
            self.polygons=import_polygons(self.path.text(),fields)
            if not self.preview.isChecked() and not self.draw_line.isChecked():
                self.commit()
                return
        for group in self.polygons:
            group.append([])
        self.drafts[0]=(self.polygons,self.lines)
        self.draft_key=signature
        self.enter()

    def enter(self):
        self.pages.setCurrentIndex(1)
        self.tool.setVisible(self.draw_line.isChecked())
        self.levels.setVisible(self.adjust.currentIndex()==2)
        self.show_field(0)

    def show_field(self,i):
        self.i=i
        self.title.setText(f"{self.key}    {i+1} of {len(self.w.fields)}     {self.w.field.itemText(i)}")
        self.back.setEnabled(True)
        self.next.setText("Apply" if i==len(self.w.fields)-1 and self.group_index==len(self.specs)-1 else "Next")
        self.tool.setCurrentIndex(0)
        raw=self.raw()
        first,last=self.windows[i] if self.subset.currentIndex() else (1,len(raw) if raw.ndim==3 else 1)
        self.slice.setRange(first,last)
        self.slice.setValue((first+last)//2)
        self.render()
        self.canvas.fit()

    def raw(self):
        return self.w.fields[self.i].channels[self.drawing_channel]

    def points(self):
        return self.lines[self.i] if self.tool.currentIndex() else self.polygons[self.i][-1]

    def add_point(self,x,y):
        h,w=dimensions(self.w.fields[self.i])
        if 0<=x<w and 0<=y<h:
            self.points().append([x,y])
            self.render()

    def clear(self):
        if not self.tool.currentIndex() and not self.points() and len(self.polygons[self.i])>1:
            self.polygons[self.i].pop()
        self.points().clear()
        self.render()

    def undo(self):
        if self.points():
            self.points().pop()
            self.render()

    def another(self):
        self.tool.setCurrentIndex(0)
        try:
            check_path(self.w.fields[self.i],self.points(),3)
            self.polygons[self.i].append([])
            self.render()
        except ValueError as exc:
            self.error.setText(str(exc))

    def render(self,*_):
        if not self.pages.currentIndex():
            return
        self.error.clear()
        z=self.slice.value()
        self.position.setText(f"Z  {z} / {self.slice.maximum()}")
        a=_plane(self.raw(),z-1)
        if self.adjust.currentIndex()==0:
            display=_scaled(a)
        elif self.adjust.currentIndex()==1:
            display=np.clip(a.astype(float)/(np.iinfo(a.dtype).max if a.dtype.kind in "ui" else 1),0,1)
        else:
            lo,hi=self.low.value(),self.high.value()
            if lo>=hi:
                self.error.setText("Display maximum must exceed minimum.")
                return
            display=np.clip((a.astype(float)-lo)/(hi-lo),0,1)
        self.canvas.display(np.repeat((display*255)[...,None],3,axis=2))
        scene=self.canvas.scene()
        for is_line,paths in enumerate((self.polygons[self.i],[self.lines[self.i]])):
            pen=G.QPen(G.QColor("#4adfff" if is_line else "#ffd450"))
            pen.setCosmetic(True)
            pen.setWidth(2)
            for points in paths:
                for j,(x,y) in enumerate(points):
                    scene.addEllipse(x+.35,y+.35,.3,.3,pen)
                    if j or (not is_line and len(points)>=3):
                        a,b=points[j-1]
                        scene.addLine(a+.5,b+.5,x+.5,y+.5,pen)
        self.info.setText(f"{self.drawing_channel}    Click to add points. Drag to pan. "
                          "Yellow regions are combined. Blue marks the reference line.")

    def validate_field(self,i):
        field=self.w.fields[i]
        if self.draw_line.isChecked():
            check_path(field,self.lines[i],2)
        return selected_field(field,self.key,[p for p in self.polygons[i] if p])

    def previous(self):
        if self.i:
            self.show_field(self.i-1)
        elif self.group_index:
            self.select_group(self.group_index-1)
            self.show_field(len(self.w.fields)-1)
        else:
            self.pages.setCurrentIndex(0)
            self.title.setText("Create ROIs")
            self.back.setEnabled(False)
            self.next.setText("Next")
            self.error.clear()

    def advance(self):
        try:
            if not self.pages.currentIndex():
                self.start()
            elif self.i==len(self.w.fields)-1:
                if self.group_index+1<len(self.specs):
                    self.validate_field(self.i)
                    self.select_group(self.group_index+1)
                    self.show_field(0)
                else:
                    self.commit()
            else:
                self.validate_field(self.i)
                self.show_field(self.i+1)
        except Exception as exc:
            self.error.setText(str(exc))

    def commit(self):
        w=self.w
        self.drafts[self.group_index]=(self.polygons,self.lines)
        groups={}
        for j,(name,channel) in enumerate(self.specs):
            self.select_group(j)
            checked=[self.validate_field(i) for i in range(len(w.fields))]
            if j==0:
                fields=checked
            groups[name]=dict(channel=channel,polygons=[[p for p in group if p] for group in self.polygons],
                              lines=self.lines,line_name=self.line_name.text().strip() if self.draw_line.isChecked() else "")
        self.select_group(0)
        group=groups[self.key]
        w.region_sets={**w.region_sets,**groups}
        w.fields=fields
        w.polygons={i:p[0] for i,p in enumerate(group["polygons"]) if len(p)==1}
        if self.draw_line.isChecked():
            w.selected_landmarks=[]
            w.lines=deepcopy(dict(enumerate(self.lines)))
        elif not w.selected_landmarks and w.region_sets.get(self.previous_region,{}).get("line_name"):
            w.lines={}
        w.invalidate()
        w.message(f"Using {self.key} across {len(fields)} images. Save the project to keep the set.")
        self.accept()

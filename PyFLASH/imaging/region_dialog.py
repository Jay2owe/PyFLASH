"""Draw or import a named set of regions across a FLASH project."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import numpy as np
from qtpy import QtWidgets as W, QtGui as G, QtCore as Q

from .desktop import Canvas, _plane
from .editor import button, combo, heading, note, row
from .measurement import select_region
from .region_orientation import OrientationControls
from .setup_dialog import number


def region_preview(plane,*,automatic=True):
    """ImageJ Enhance Contrast saturated=1, without normalising source pixels."""
    byte=plane.dtype.kind=="u" and plane.itemsize==1
    short=plane.dtype.kind=="u" and plane.itemsize==2
    data=plane if byte or short else plane.astype(np.float32,copy=False)
    pixels=data.ravel() if byte or short else data[np.isfinite(data)]
    if not pixels.size:
        return np.zeros_like(plane,dtype=float)
    # Trim whole pixel counts from each tail, without interpolating ranks.
    if automatic:
        trim=pixels.size//200
        end=pixels.size-1-trim
        ranks=np.partition(pixels,(trim,end))
        low,high=float(ranks[trim]),float(ranks[end])
    if automatic and not byte and not short:
        # FloatStatistics records the lower edge of each of 256 histogram bins.
        start,stop=float(pixels.min()),float(pixels.max())
        if stop>start:
            scale=256/(stop-start)
            width=(stop-start)/256
            low,high=(float(np.float32(start+min(255,int((v-start)*scale))*width))
                      for v in (low,high))
    if not automatic or high<=low:
        # ContrastEnhancer leaves the original display range in place.
        low,high=(0,255) if byte else (float(pixels.min()),float(pixels.max()))
    delta=data.astype(float)-low
    if short:
        levels=np.floor(delta*(256/(high-low+1))+.5)
    elif high<=low:
        return np.zeros_like(plane,dtype=float)
    elif byte:
        levels=np.floor(256*delta/(high-low))
    else:
        levels=np.floor(delta*(255/(high-low))+.5)
    return np.nan_to_num(levels.clip(0,255),nan=0)/255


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


class Regions(OrientationControls,W.QDialog):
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
        self.choose_images=W.QCheckBox("Choose images for each region")
        self.choose_images.setChecked(len(w.fields)>1)
        form.addRow(self.choose_images)
        self.draw_line=W.QCheckBox("Draw Line Set")
        self.line_name=W.QLineEdit("Ventricle")
        self.line_name.setEnabled(False)
        self.draw_line.toggled.connect(self.line_name.setEnabled)
        form.addRow(self.draw_line,self.line_name)
        options.addStretch()
        options.addWidget(note("Apply saves all regions. Choose which to count in 3D Object Analysis settings. "
                               "Rotate or flip individual images while drawing. Cancel leaves the project unchanged."))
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
        self.build_picker()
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
        self.choose_images.setVisible(not importing)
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
        self.orientation_controls(layout)
        self.canvas=Canvas()
        self.canvas.clicked.connect(self.add_point)
        layout.addWidget(self.canvas,1)
        self.slice=W.QSlider(Q.Qt.Horizontal)
        self.slice.valueChanged.connect(self.render)
        self.position=W.QLabel()
        self.maximum=W.QCheckBox("Max projection")
        self.maximum.setChecked(True)
        self.maximum.toggled.connect(self.render)
        self.manual={}
        self.grey=W.QPushButton("Grey LUT")
        self.grey.setToolTip("Switch between the configured channel colour and grey.")
        self.grey.setCheckable(True)
        self.grey.toggled.connect(self.render)
        self.contrast=W.QPushButton("Adjust Brightness/Contrast")
        self.contrast.setCheckable(True)
        self.contrast.toggled.connect(self.adjust_levels)
        layout.addWidget(row(self.maximum,self.position,self.slice,button("Fit",self.canvas.fit),
                             self.grey,self.contrast))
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

    def build_picker(self):
        picker=W.QWidget()
        self.pages.addWidget(picker)
        box=W.QVBoxLayout(picker)
        box.addWidget(note("Edit Region to save an anatomical label. Tick each image to draw on. "
                           "Object counts are separate for each selected region. "
                           "Unticked images keep their existing masks."))
        self.picker=W.QTableWidget()
        self.picker.setAlternatingRowColors(True)
        self.picker.itemChanged.connect(lambda *_:self.error.clear())
        self.picker.setHorizontalScrollMode(W.QAbstractItemView.ScrollPerPixel)
        box.addWidget(self.picker)
        box.addWidget(row(button("Reset to matches",self.reset_matches),
                          button("Select all",lambda:self.tick_all(True)),
                          button("Clear all",lambda:self.tick_all(False))))
        self.picker_names=[]

    def choose(self):
        self.specs=self.region_specs()
        names=[name for name,_ in self.specs]
        if names!=self.picker_names:
            self.picker_names=names
            t=self.picker
            t.clear()
            t.setRowCount(len(self.w.fields))
            t.setColumnCount(2+len(names))
            t.setHorizontalHeaderLabels(["Condition / Animal / Image","Region",*names])
            for i,field in enumerate(self.w.fields):
                label=field.anatomy if field.anatomy is not None else field.region
                image=W.QTableWidgetItem(f"{field.condition} / {field.subject} / {field.image}")
                image.setToolTip(image.text())
                image.setFlags(Q.Qt.ItemIsSelectable|Q.Qt.ItemIsEnabled)
                t.setItem(i,0,image)
                t.setItem(i,1,W.QTableWidgetItem(label))
                for j in range(2,t.columnCount()):
                    item=W.QTableWidgetItem()
                    item.setFlags(Q.Qt.ItemIsUserCheckable|Q.Qt.ItemIsEnabled|Q.Qt.ItemIsSelectable)
                    t.setItem(i,j,item)
            t.resizeColumnsToContents()
            for j in range(t.columnCount()):
                t.setColumnWidth(j,min(300,max(145,t.columnWidth(j))))
            self.reset_matches()
            if self.choices[1].isChecked():
                group=self.w.region_sets[names[0]]
                for i,use in enumerate(group.get("included",[True]*len(self.w.fields))):
                    t.item(i,2).setCheckState(Q.Qt.Checked if use else Q.Qt.Unchecked)
        self.pages.setCurrentIndex(2)
        self.title.setText("Choose images for each region")
        self.next.setText("Draw")
        self.back.setEnabled(True)
        self.error.clear()

    def tick_all(self,value=None):
        for i in range(self.picker.rowCount()):
            label=self.picker.item(i,1).text().strip().casefold()
            for j,name in enumerate(self.picker_names,2):
                selected=name.casefold()==label if value is None else value
                self.picker.item(i,j).setCheckState(Q.Qt.Checked if selected else Q.Qt.Unchecked)

    def reset_matches(self):
        self.tick_all()

    def start(self):
        fields=self.w.fields
        append=self.choices[1].isChecked()
        self.specs=self.region_specs()
        if self.draw_line.isChecked() and not self.line_name.text().strip():
            raise ValueError("Give the line set a name.")
        self.anatomy=[f.anatomy if f.anatomy is not None else f.region for f in fields]
        self.indices=[list(range(len(fields))) for _ in self.specs]
        if self.pages.currentIndex()==2:
            self.anatomy=[self.picker.item(i,1).text().strip() for i in range(len(fields))]
            for j,(name,_) in enumerate(self.specs):
                self.indices[j]=[i for i in range(len(fields))
                                 if self.picker.item(i,j+2).checkState()==Q.Qt.Checked]
                if not self.indices[j]:
                    raise ValueError(f"Choose at least one image for {name} or remove the region.")
        elif append:
            use=self.w.region_sets[self.specs[0][0]].get("included")
            if use is not None:
                self.indices[0]=[i for i,flag in enumerate(use) if flag]
        self.route=[(j,i) for j,indices in enumerate(self.indices) for i in indices]
        signature=(append,tuple(name for name,_ in self.specs),
                   self.path.text() if self.choices[2].isChecked() else None)
        if getattr(self,"draft_key",None)==signature:
            self.select_group(0)
            self.enter()
            return
        self.draft_key=None
        self.reset_session()
        self.projection_key=None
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
        with Q.QSignalBlocker(self.contrast):
            self.contrast.setChecked(self.adjust.currentIndex()==2)
        self.visit(0)

    def visit(self,step):
        self.step=step
        group,i=self.route[step]
        self.select_group(group)
        self.show_field(i)

    def show_field(self,i):
        self.i=i
        self.title.setText(f"{self.key}    {self.step+1} of {len(self.route)}     {self.w.field.itemText(i)}")
        self.back.setEnabled(True)
        self.next.setText("Apply" if self.step==len(self.route)-1 else "Next")
        with Q.QSignalBlocker(self.tool):
            self.tool.setCurrentIndex(0)
        raw=self.raw()
        first,last=self.windows[i] if self.subset.currentIndex() else (1,len(raw) if raw.ndim==3 else 1)
        with Q.QSignalBlocker(self.slice):
            self.slice.setRange(first,last)
            self.slice.setValue((first+last)//2)
        self.maximum.setEnabled(last>first)
        self.adjust_levels(self.contrast.isChecked())
        self.visit_orientation()
        self.render()
        self.canvas.fit()

    def raw(self):
        return self.oriented[self.i].channels[self.drawing_channel]

    def points(self):
        return self.lines[self.i] if self.tool.currentIndex() else self.polygons[self.i][-1]

    def add_point(self,x,y):
        h,w=dimensions(self.oriented[self.i])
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
            check_path(self.oriented[self.i],self.points(),3)
            self.polygons[self.i].append([])
            self.render()
        except ValueError as exc:
            self.error.setText(str(exc))

    def display_plane(self):
        raw=self.raw()
        if raw.ndim==3 and self.maximum.isChecked():
            key=(self.i,self.drawing_channel,self.states[self.i],self.slice.minimum(),self.slice.maximum())
            if key!=getattr(self,"projection_key",None):
                self.projection=raw[self.slice.minimum()-1:self.slice.maximum()].max(axis=0)
                self.projection_key=key
            return self.projection
        return _plane(raw,self.slice.value()-1)

    def adjust_levels(self,checked):
        self.levels.setVisible(checked)
        if checked:
            a=self.display_plane()
            lo,hi=self.manual.get(self.drawing_channel,(a.min(),a.max()))
            with Q.QSignalBlocker(self.low),Q.QSignalBlocker(self.high):
                self.low.setValue(float(lo))
                self.high.setValue(float(hi) if hi>lo else float(lo)+1)
        self.render()

    def render(self,*_):
        if self.pages.currentIndex()!=1:
            return
        self.error.clear()
        self.slice.setEnabled(not self.maximum.isChecked() and self.slice.maximum()>self.slice.minimum())
        self.position.setText(f"Z  {self.slice.minimum()}–{self.slice.maximum()}" if self.maximum.isChecked()
                              else f"Z  {self.slice.value()} / {self.slice.maximum()}")
        a=self.display_plane()
        display=None
        if self.contrast.isChecked():
            lo,hi=self.low.value(),self.high.value()
            if lo>=hi:
                self.error.setText("Display maximum must exceed minimum.")
                lo,hi=self.manual.get(self.drawing_channel,(a.min(),a.max()))
            else:
                self.manual[self.drawing_channel]=(lo,hi)
        else:
            display=region_preview(a,automatic=self.adjust.currentIndex()==0)
        if display is None:
            display=np.clip((a.astype(float)-lo)/max(float(hi)-float(lo),1e-10),0,1)
        from .setup_dialog import COLORS
        style=(self.w.configuration or {}).get("channels",{}).get(self.drawing_channel,{})
        color=style.get("color","Gray")
        self.grey.setEnabled(color!="Gray")
        self.grey.setText(f"{color} LUT" if self.grey.isChecked() else "Grey LUT")
        tint=G.QColor(COLORS["Gray" if self.grey.isChecked() else color]).getRgb()[:3]
        self.canvas.display(display[...,None]*tint)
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
        field=self.oriented[i]
        if self.draw_line.isChecked():
            check_path(field,self.lines[i],2)
        return selected_field(field,self.key,[p for p in self.polygons[i] if p])

    def previous(self):
        if self.pages.currentIndex()==1 and self.step:
            self.visit(self.step-1)
        elif self.pages.currentIndex()==1 and not self.choices[2].isChecked() and self.choose_images.isChecked():
            self.choose()
        else:
            self.pages.setCurrentIndex(0)
            self.title.setText("Create ROIs")
            self.back.setEnabled(False)
            self.next.setText("Next")
            self.error.clear()

    def advance(self):
        try:
            self.error.clear()
            if self.pages.currentIndex()==0 and not self.choices[2].isChecked() and self.choose_images.isChecked():
                self.choose()
            elif self.pages.currentIndex()!=1:
                self.start()
            elif self.contrast.isChecked() and self.low.value()>=self.high.value():
                raise ValueError("Display maximum must exceed minimum.")
            elif self.step==len(self.route)-1:
                self.commit()
            else:
                self.validate_field(self.i)
                self.visit(self.step+1)
        except Exception as exc:
            self.error.setText(str(exc))

    def commit(self):
        w=self.w
        self.drafts[self.group_index]=(self.polygons,self.lines)
        groups={}
        active={}
        fields=[replace(f,anatomy=label) for f,label in zip(w.fields,self.anatomy)]
        for j,(name,channel) in enumerate(self.specs):
            self.select_group(j)
            selected=set(self.indices[j])
            for i in self.indices[j]:
                checked=self.validate_field(i)
                if i not in active:
                    active[i]=name
                    fields[i]=replace(checked,anatomy=self.anatomy[i])
            if self.choices[1].isChecked():
                # Unchecked rows in an append session retain their existing drawings.
                original=w.region_sets[name]
                for i,paths in enumerate(original["polygons"]):
                    if i not in selected and paths:
                        self.polygons[i]=deepcopy(paths)
                        self.lines[i]=deepcopy(original["lines"][i])
                        selected.add(i)
            groups[name]=dict(channel=channel,included=[i in selected for i in range(len(fields))],
                              polygons=[[p for p in group if p] if i in selected else []
                                        for i,group in enumerate(self.polygons)],
                              lines=[line if i in selected else [] for i,line in enumerate(self.lines)],
                              line_name=self.line_name.text().strip() if self.draw_line.isChecked() else "")
        self.select_group(0)
        changed=self.oriented_history(active)
        if not self.choices[1].isChecked():
            prior=w.advanced.get("object_regions",list(w.region_sets))
            w.advanced["object_regions"]=list(dict.fromkeys([*prior,*groups]))
        w.region_sets={**w.region_sets,**groups}
        w.fields=fields
        w.polygons={i:p for i,p in w.polygons.items() if i not in active}
        for i,key in active.items():
            paths=groups[key]["polygons"][i]
            if len(paths)==1:
                w.polygons[i]=paths[0]
        if self.draw_line.isChecked():
            w.selected_landmarks=[]
            w.lines={i:deepcopy(groups[key]["lines"][i]) for i,key in active.items()}
        elif not w.selected_landmarks and w.region_sets.get(self.previous_region,{}).get("line_name"):
            w.lines={}
        w.invalidate()
        if changed:
            w.select_field()
        w.message(f"Applied {', '.join(groups)} to {len(active)} of {len(fields)} images. Save the project to keep the sets.")
        self.accept()

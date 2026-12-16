"""Task and region controls for the guided desktop."""
from dataclasses import replace
from pathlib import Path

import numpy as np
from qtpy import QtWidgets as W, QtGui as G
from .editor import button, combo, note, row
from .measurement import select_region, read_regions, save_region, orient
from .preparation import build_panels, gaussian_psf, deconvolve, unmix
from .project import Project


class Tasks:
    def choose_task(self,layout):
        layout.addWidget(W.QLabel("What do you want to measure?"))
        self.task=combo(["Count and measure objects","Intensity only","Object intensity profiles",
                         "Compare two object channels","Distance to a line"])
        self.task.currentIndexChanged.connect(self.task_changed)
        layout.addWidget(self.task)
        self.params=W.QStackedWidget()
        self.params.addWidget(note("Review objects and compare subjects."))
        self.params.addWidget(note("Measure raw planes in the selected channel and region. Detection is skipped."))
        self.bins=W.QSpinBox()
        self.bins.setRange(1,512)
        self.bins.setValue(20)
        self.bins.valueChanged.connect(self.invalidate)
        self.params.addWidget(row(note("Radial bins"),self.bins))
        spatial=W.QWidget()
        form=W.QFormLayout(spatial)
        form.setContentsMargins(0,0,0,0)
        self.partner_cut=W.QDoubleSpinBox()
        self.partner_cut.setRange(-1e9,1e9)
        self.partner_cut.setDecimals(4)
        self.partner_cut.setValue(10)
        self.partner_cut.valueChanged.connect(self.invalidate)
        self.radii=W.QLineEdit()
        self.radii.setPlaceholderText("Optional, e.g. 1, 2, 5")
        self.radii.textChanged.connect(self.invalidate)
        form.addRow("Second threshold",self.partner_cut)
        form.addRow("XY radii",self.radii)
        form.addRow(note("The second channel is measured raw. Radii use µm when calibrated, otherwise pixels."))
        self.params.addWidget(spatial)
        self.params.addWidget(note("Pick two or more points per field to trace the reference line."))
        layout.addWidget(self.params)
        self.lines={}
        self.polygons={}
        self.drawing=None
        self.advanced={}

    def geometry(self,layout):
        self.draw=combo(["Pan and zoom","Draw region","Draw line"])
        self.draw.currentIndexChanged.connect(self.drawing_mode)
        layout.addWidget(self.draw)
        layout.addWidget(row(button("Finish",self.finish_shape),button("Undo point",self.undo_point),
                             button("Clear",self.clear_shape)))
        layout.addWidget(row(button("Open ROI",self.open_roi),button("Save ROI",self.save_roi)))
        layout.addWidget(button("Orient, calibrate or prepare images",self.prepare))

    def task_changed(self,*_):
        idx=self.task.currentIndex()
        self.params.setCurrentIndex(idx)
        self.params.setFixedHeight(self.params.currentWidget().sizeHint().height()+10)
        if self.busy:
            return
        self.advanced={}
        self.invalidate()
        self.goto(0)

    def restore_task(self,settings):
        opts=settings.get("measurements") or {}
        kind=(1 if settings.get("method")=="intensity" else 3 if opts.get("spatial") is not None else
              2 if opts.get("profiles") is not None else 4 if opts.get("lines") is not None else 0)
        self.advanced=opts.copy()
        self.z_range=settings.get("z_range")
        self.lines=dict(enumerate(opts.get("lines") or []))
        self.polygons={}
        self.draw.setCurrentIndex(0)
        self.task.setCurrentIndex(kind)
        self.task_changed()
        self.bins.setValue((opts.get("profiles") or {}).get("bins",20))
        spatial=opts.get("spatial") or {}
        self.partner_cut.setValue(spatial.get("segmentation",{}).get("threshold",10))
        self.radii.setText(", ".join(map(str,spatial.get("radii") or [])))

    def measurement_options(self):
        idx=self.task.currentIndex()
        opts=self.advanced.copy()
        if idx==2:
            opts["profiles"]={**(opts.get("profiles") or {}),"bins":self.bins.value()}
        if idx==3:
            if self.detection.currentText()==self.signal.currentText():
                raise ValueError("Choose different channels to compare")
            r=self.radii.text().strip()
            opts["spatial"]={**(opts.get("spatial") or {}),"primary":self.detection.currentText(),
                             "channel":self.signal.currentText(),"segmentation":{"threshold":self.partner_cut.value()},
                             "radii":[float(v) for v in r.split(",")] if r else None}
        if idx==4:
            if any(len(self.lines.get(i,[]))<2 for i in range(len(self.fields))):
                raise ValueError("Draw a reference line for each field first")
            opts["lines"]=[self.lines[i] for i in range(len(self.fields))]
        return opts

    def drawing_mode(self,*_):
        self.drawing=self.draw.currentIndex()
        if not self.busy:
            if self.drawing:
                self.message("Click on the image to place vertices. Finish the selection before measuring.")
            self.render()

    def vertices(self):
        store=self.polygons if self.drawing==1 else self.lines
        return store.setdefault(self.field.currentIndex(),[])

    def draw_point(self,x,y):
        if self.stage==0 and self.drawing:
            h,w=next(iter(self.current().channels.values())).shape[-2:]
            if 0<=x<w and 0<=y<h:
                self.vertices().append([x,y])
                self.invalidate()
        else:
            self.toggle_object(x,y)

    def overlay_geometry(self):
        if self.stage!=0:
            return
        points=self.vertices() if self.drawing else self.lines.get(self.field.currentIndex(),[])
        pen=G.QPen(G.QColor("#FFBD4A"))
        pen.setCosmetic(True)
        pen.setWidth(2)
        scene=self.canvas.scene()
        for i,(x,y) in enumerate(points):
            scene.addEllipse(x,y,1,1,pen)
            if i:
                x0,y0=points[i-1]
                scene.addLine(x0+.5,y0+.5,x+.5,y+.5,pen)

    def undo_point(self):
        if self.drawing and self.vertices():
            self.vertices().pop()
            self.invalidate()

    def clear_shape(self):
        if not self.drawing:
            return
        self.vertices().clear()
        if self.drawing==1:
            self.fields[self.field.currentIndex()]=replace(self.current(),roi=None)
        self.invalidate()

    def finish_shape(self):
        if not self.drawing:
            return
        try:
            points=self.vertices()
            if self.drawing==1:
                self.fields[self.field.currentIndex()]=select_region(self.current(),self.current().region,points)
            elif len(points)<2:
                raise ValueError("Pick at least two points")
            self.draw.setCurrentIndex(0)
            self.invalidate()
            self.message("Selection saved for this field. Check the other fields before measuring.")
        except Exception as e:
            self.fail(e)

    def open_roi(self):
        path=W.QFileDialog.getOpenFileName(self,"ImageJ polygon or rectangle","","Region (*.roi *.zip)")[0]
        if path:
            try:
                choices=read_regions(self.current(),path)
                name,ok=W.QInputDialog.getItem(self,"Select region","Region",list(choices),0,False)
                if ok:
                    self.fields[self.field.currentIndex()]=choices[name]
                    self.polygons.pop(self.field.currentIndex(),None)
                    self.invalidate()
            except Exception as e:
                self.fail(e)

    def save_roi(self):
        try:
            points=self.polygons.get(self.field.currentIndex())
            if not points:
                raise ValueError("Draw a polygon to save first")
            path=W.QFileDialog.getSaveFileName(self,"Save new polygon","","ImageJ region (*.roi)")[0]
            if path:
                save_region(path,self.current().region,points)
        except Exception as e:
            self.fail(e)

    def prepare(self):
        choice,ok=W.QInputDialog.getItem(self,"Prepare all fields","Operation",
              ["Set pixel spacing","Rotate left","Mirror horizontally","Restore detection channel",
               "Unmix two channels (experimental)"],0,False)
        if not ok:
            return
        try:
            detection=self.detection.currentText()
            signal=self.signal.currentText()
            options={}
            if choice.startswith(("Set","Restore","Unmix")):
                prompt=("Spacing in µm, Z Y X or Y X" if choice.startswith("Set") else
                        "Gaussian blur sigma in µm, Z Y X or Y X" if choice.startswith("Restore") else
                        "Response matrix, detector rows, four numbers in row order")
                text,ok=W.QInputDialog.getText(self,choice,prompt)
                if not ok:
                    return
                values=[float(t) for t in text.replace(","," ").split()]
                options["values"]=values
            if choice.startswith("Restore"):
                n,ok=W.QInputDialog.getInt(self,choice,"Richardson-Lucy iterations",10,1,1000)
                if not ok:
                    return
                options["iterations"]=n
            def apply(f):
                if choice.startswith("Set"):
                    return replace(f,spacing_um=values)
                if choice.startswith("Restore"):
                    if not f.spacing_um:
                        raise ValueError("Set pixel spacing first")
                    return deconvolve(f,detection,gaussian_psf(values,f.spacing_um),iterations=n)
                if choice.startswith("Unmix"):
                    return unmix(f,[detection,signal],np.array(values).reshape(2,2))
                if any(self.lines.values()):
                    raise ValueError("Orient images before drawing reference lines")
                return orient(f,turns=int(choice=="Rotate left"),flip_x=choice.startswith("Mirror"))
            prepared=[apply(f) for f in self.fields]
            history=dict(previous=self.provenance,operation=choice,detection=detection,signal=signal,**options)
            cfg=self.project().settings
            self.load(Project(prepared,cfg,history),"Prepared fields")
            self.message("Inspect the channels and choose which to measure.")
        except Exception as e:
            self.fail(e)

    def panel_editor(self):
        """Hand off aligned whole fields to the separately installed editor."""
        try:
            import FigurePanelBuilder as panels
            from qtpy.QtCore import QTimer
            from .preparation import _panel_inputs
            channels=list(dict.fromkeys((self.detection.currentText(),self.signal.currentText())))
            images,pitch=_panel_inputs(self.fields,channels)
            identities=[(f.condition,f.subject) for f in self.fields]
            window=panels.launch(images)
            # The standalone editor reads the collection on its own worker.
            timer=QTimer(window)
            def initialise():
                if window.base is None and window.job is not None:
                    return
                timer.stop()
                if window.base is None or window.source is not images:
                    return
                for i,name in enumerate(channels):
                    window.channels.item(i,0).setText(name)
                for i,(condition,subject) in enumerate(identities):
                    window.meta.item(i,1).setText(condition)
                    window.meta.item(i,2).setText(subject)
                if pitch is not None:
                    window.pixel.setText(str(pitch))
                window.source_label.setToolTip("PyFLASH whole fields")
            timer.timeout.connect(initialise)
            timer.start(50)
            return window
        except Exception as e:
            self.fail(e)

    def panels(self):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose parent for new image panels")
        if folder:
            try:
                channels=list(dict.fromkeys((self.detection.currentText(),self.signal.currentText())))
                build_panels(self.fields,Path(folder)/"PyFLASH panels",channels=channels)
                self.message("Saved whole-field panels in PyFLASH panels.")
            except Exception as e:
                self.fail(e)

    def statistics(self):
        try:
            result=self.current_result()
            names=[k for k in result.summary if k.startswith("Mean")]
            metric,ok=W.QInputDialog.getItem(self,"Compare independent groups","Subject mean",names,0,False)
            if not ok:
                return
            stats=result.compare_groups(metric)
            from pprint import pformat
            dialog=W.QDialog(self)
            dialog.setWindowTitle("Group comparison")
            layout=W.QVBoxLayout(dialog)
            layout.addWidget(note(f"{metric} · {stats['n_rows']} subjects · {stats['n_tests']} tests"))
            view=W.QPlainTextEdit()
            view.setReadOnly(True)
            view.setPlainText(pformat(stats.get("comparisons",[])))
            layout.addWidget(view)
            dialog.resize(640,480)
            dialog.exec()
        except Exception as e:
            self.fail(e)

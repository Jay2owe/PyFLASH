"""Task and region controls for the guided desktop."""
from dataclasses import replace
from pathlib import Path

import numpy as np
from qtpy import QtWidgets as W, QtGui as G
from .editor import button, combo, note, row
from .measurement import select_region, read_regions, save_region, orient
from .preparation import build_panels, unmix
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
        self.params.addWidget(note("Choose Settings for per-channel filters, thresholds and regions. By default only the selected signal is measured in intensity-only mode."))
        self.bins=W.QSpinBox()
        self.bins.setRange(1,512)
        self.bins.setValue(20)
        self.bins.valueChanged.connect(self.invalidate)
        self.extra={}
        self.defaults={}
        from inspect import signature
        from ObjectIntensityProfiling import profile
        from ObjectColocalizationSuite import compare
        def options(action,group,fields):
            box=W.QGroupBox(group)
            form=W.QFormLayout(box)
            for key,label,low,high in fields:
                default=32 if key=="texture_levels" else signature(action).parameters[key].default
                self.defaults[key]=default
                spin=W.QDoubleSpinBox() if low==0 else W.QSpinBox()
                if low==0:
                    spin.setDecimals(5)
                spin.setRange(max(0,low),high)
                spin.setValue(default)
                spin.valueChanged.connect(self.invalidate)
                self.extra[key]=spin
                form.addRow(label,spin)
            return box
        profiles=W.QWidget()
        profile_layout=W.QVBoxLayout(profiles)
        profile_layout.setContentsMargins(0,0,0,0)
        self.raw_channels=[combo([]) for _ in range(3)]
        profile_layout.addWidget(note("Raw 1 uses the measurement channel."))
        for i,box in enumerate(self.raw_channels,2):
            box.currentIndexChanged.connect(self.invalidate)
            profile_layout.addWidget(row(W.QLabel(f"Raw {i}"),box))
        self.region_mode=combo(["Object mask","Bounding box"])
        profile_layout.addWidget(row(note("Region"),self.region_mode))
        profile_layout.addWidget(row(note("Radial bins"),self.bins))
        profile_layout.addWidget(options(profile,"Object Intensity Profiling",[
            ("angular_bins","Angular bins",1,512),("shells","Shells",1,512),
            ("ring_percent","Ring threshold (%)",0,100),("texture_levels","Texture levels",1,512),
            ("margin","Box margin (px)",-1,100000)]))
        self.profile_keys=tuple(self.extra)
        self.extra["margin"].setEnabled(False)
        self.region_mode.currentIndexChanged.connect(lambda i:self.extra["margin"].setEnabled(bool(i)))
        self.region_mode.currentIndexChanged.connect(self.invalidate)
        self.params.addWidget(profiles)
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
        form.addRow(options(compare,"Object Colocalization Suite",[
            ("tolerance","Distance tolerance",0,1e9),("overlap","Volume overlap (%)",0,100),
            ("jaccard","Jaccard index",0,1),("containment","Containment (%)",0,100)]))
        self.territory=W.QCheckBox("Object territories")
        self.territory.setChecked(signature(compare).parameters["territory"].default)
        self.territory.toggled.connect(self.invalidate)
        form.addRow(self.territory)
        form.addRow(options(compare,"Volumetric colocalization",[
            ("permutations","Permutations",-1,100000),("block","Block size",1,100000),
            ("seed","Seed",-1,2147483647)]))
        self.spatial_methods=None
        self.spatial_checks=None
        self.edge_mode=combo(["translation","none"])
        self.intensity_mode=combo(["Costes","Manual"])
        self.intensity_cuts=[W.QDoubleSpinBox() for _ in range(2)]
        for value in self.intensity_cuts:
            value.setRange(-1e12,1e12)
            value.setDecimals(8)
        self.params.addWidget(spatial)
        self.params.addWidget(note("Pick two or more points per field to trace the reference line."))
        self.details=button("Settings...",self.measurement_dialog)
        layout.addWidget(self.details)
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

    def measurement_dialog(self):
        if self.task.currentIndex() in (1,4):
            return self.pipeline.focus(self.task.currentIndex())
        from .measurement_settings import MeasurementSettings
        return MeasurementSettings(self,self.task.currentIndex()).exec()

    def task_changed(self,*_):
        idx=self.task.currentIndex()
        self.details.setVisible(idx in (1,2,3,4))
        self.params.setCurrentIndex(idx)
        self.params.setFixedHeight(self.params.currentWidget().sizeHint().height()+10)
        if self.busy:
            return
        self.advanced={}
        self.pipeline.custom_selection()
        self.pipeline.restore(idx,{})
        self.invalidate()
        self.goto(0)

    def restore_task(self,settings):
        opts=settings.get("measurements") or {}
        kind=(1 if settings.get("method")=="intensity" else 3 if opts.get("spatial") is not None else
              2 if opts.get("profiles") is not None else 4 if opts.get("lines") is not None else 0)
        self.advanced=opts.copy()
        self.z_range=settings.get("z_range")
        from copy import deepcopy
        saved={}
        self.polygons={}
        for i,field in enumerate(self.fields):
            active=self.region_sets.get(field.region,{})
            if active.get("line_name") and active["lines"][i]:
                saved[i]=active["lines"][i]
            if active and len(active["polygons"][i])==1:
                self.polygons[i]=deepcopy(active["polygons"][i][0])
        lines=opts.get("lines")
        self.selected_landmarks=[]
        if isinstance(lines,dict) and lines:
            self.landmarks.update(deepcopy(lines))
            self.selected_landmarks=list(lines)
            lines=lines[self.selected_landmarks[0]]
        self.lines=deepcopy(dict(enumerate(lines)) if lines else saved)
        self.draw.setCurrentIndex(0)
        self.task.setCurrentIndex(kind)
        self.task_changed()
        self.pipeline.restore(kind,opts)
        self.bins.setValue((opts.get("profiles") or {}).get("bins",20))
        spatial=opts.get("spatial") or {}
        profile=opts.get("profiles") or {}
        names=profile.get("channels") or []
        for i,box in enumerate(self.raw_channels,1):
            box.clear()
            box.addItem("<none>")
            box.addItems(self.fields[0].channels.keys())
            if i<len(names):
                box.setCurrentText(names[i])
        self.region_mode.setCurrentIndex(int(profile.get("region")=="box"))
        self.territory.setChecked(spatial.get("territory",True))
        self.spatial_methods=spatial.get("methods")
        self.spatial_checks=spatial.get("checks")
        self.edge_mode.setCurrentText(spatial.get("edge","translation"))
        thresholds=spatial.get("thresholds")
        self.intensity_mode.setCurrentIndex(int(thresholds is not None))
        for box,value in zip(self.intensity_cuts,thresholds if thresholds is not None else (0,0)):
            box.setValue(value)
        for key,spin in self.extra.items():
            value=(profile if key in self.profile_keys else spatial).get(key,self.defaults[key])
            spin.setValue(value)
            if spin.value()!=value:
                raise ValueError(f"Desktop cannot represent {key}={value}")
        detection=spatial.get("segmentation",{})
        self.partner_cut.setEnabled(detection.get("method","3d_objects_counter_plus") in ("3d_objects_counter_plus","watershed"))
        self.partner_cut.setValue(detection.get("threshold",10))
        self.radii.setText(", ".join(map(str,spatial.get("radii") or [])))

    def object_input(self):
        from .object_comparison import object_sources
        return object_sources(self.fields[0].channels,self.provenance,self.advanced.get("object_input",{}))

    def object_preview(self,field):
        if 0 not in self.pipeline.selected():
            return field
        from .object_comparison import object_field
        return object_field(field,self.object_input())

    def measurement_options(self,*,preparing=False):
        active=self.pipeline.selected()
        opts=self.advanced.copy()
        if 0 not in active:
            opts.pop('object_comparison',None)
            opts.pop('object_input',None)
        else:
            inputs=self.object_input()
            if inputs["restored"] or "object_input" in opts:
                opts["object_input"]=inputs
        for index,key in self.pipeline.keys.items():
            if index not in active:
                opts.pop(key,None)
        if 1 in active:
            opts["planes"]=True
        else:
            opts.pop("planes",None)
        if 2 in active:
            opts["profiles"]={**(opts.get("profiles") or {}),"bins":self.bins.value()}
            group=opts["profiles"]
            group.setdefault("glcm",False)
            group.setdefault("curve_bins",50)
            channels=[self.signal.currentText()]+[w.currentText() for w in self.raw_channels if w.currentIndex()>0]
            if len(set(channels))!=len(channels):
                raise ValueError("Choose each raw channel once")
            if len(channels)>1:
                group["channels"]=channels
            else:
                group.pop("channels",None)
            group.update({k:self.extra[k].value() for k in self.profile_keys})
            group["region"]="box" if self.region_mode.currentIndex() else "object"
            if group["region"]=="object":
                group["margin"]=0
            if group["region"]=="object" or group["margin"]:
                group.pop("padding_percent",None)
        if 3 in active:
            if self.detection.currentText()==self.signal.currentText():
                raise ValueError("Choose different channels to compare")
            r=self.radii.text().strip()
            previous=opts.get("spatial") or {}
            detection=dict(previous.get("segmentation") or {})
            if detection.get("method","3d_objects_counter_plus") in ("3d_objects_counter_plus","watershed"):
                detection["threshold"]=self.partner_cut.value()
            opts["spatial"]={**previous,"primary":self.detection.currentText(),
                             **{k:w.value() for k,w in self.extra.items() if k not in self.profile_keys},
                             "territory":self.territory.isChecked(),"edge":self.edge_mode.currentText(),
                             "thresholds":[box.value() for box in self.intensity_cuts] if self.intensity_mode.currentIndex() else None,
                             "channel":self.signal.currentText(),"segmentation":detection,
                             "radii":[float(v) for v in r.split(",")] if r else None}
            if self.spatial_methods is not None:
                methods=[key for key in self.spatial_methods if key!="territory-occupancy"]
                if self.territory.isChecked():
                    methods.append("territory-occupancy")
                opts["spatial"]["methods"]=methods
                if self.spatial_checks:
                    opts["spatial"]["checks"]={**self.spatial_checks,
                        "discovery":self.spatial_checks["discovery"] and len(methods)==13}
        if 4 in active:
            if any(len(self.lines.get(i,[]))<2 for i in range(len(self.fields))):
                if preparing:
                    opts.pop("lines",None)
                    return opts
                raise ValueError("Draw a reference line for each field first")
            current=[self.lines[i] for i in range(len(self.fields))]
            if self.selected_landmarks:
                opts["lines"]={key:self.landmarks[key] for key in self.selected_landmarks}
                opts["lines"][self.selected_landmarks[0]]=current
            else:
                opts["lines"]=current
        return opts

    def drawing_mode(self,*_):
        self.drawing=self.draw.currentIndex()
        if not self.busy:
            if self.drawing:
                self.show_pipeline(False)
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
            self.advanced.pop("object_regions",None)
            self.fields[self.field.currentIndex()]=replace(self.current(),roi=None)
        self.invalidate()

    def finish_shape(self):
        if not self.drawing:
            return
        try:
            points=self.vertices()
            if self.drawing==1:
                self.fields[self.field.currentIndex()]=select_region(self.current(),self.current().region,points)
                self.advanced.pop("object_regions",None)
            elif len(points)<2:
                raise ValueError("Pick at least two points")
            if self.drawing==2 and self.selected_landmarks:
                from copy import deepcopy
                self.landmarks[self.selected_landmarks[0]]=deepcopy([self.lines[i] for i in range(len(self.fields))])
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
                    self.advanced.pop("object_regions",None)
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
               "Unmix two channels (experimental)","Spectral Decontamination (Experimental)"],0,False)
        if ok:
            return self.prepare_stage(choice)

    def prepare_stage(self,choice):
        try:
            detection=self.detection.currentText()
            signal=self.signal.currentText()
            options={}
            prepared=None
            if choice.startswith(("Set","Unmix")):
                prompt=("Spacing in µm, Z Y X or Y X" if choice.startswith("Set") else
                        "Response matrix, detector rows, four numbers in row order")
                text,ok=W.QInputDialog.getText(self,choice,prompt)
                if not ok:
                    return
                values=[float(t) for t in text.replace(","," ").split()]
                options["values"]=values
            if choice.startswith("Spectral"):
                from .spectral_dialog import SpectralDialog
                dialog=SpectralDialog(self)
                try:
                    if not dialog.exec_():
                        return
                    prepared=dialog.prepared
                    options["spectral"]=dialog.settings
                finally:
                    dialog.deleteLater()
            if choice.startswith("Restore"):
                from .restoration_dialog import RestoreDialog
                dialog=RestoreDialog(self)
                try:
                    if not dialog.exec_():
                        return
                    prepared=dialog.prepared
                    detection=dialog.name
                    options=dialog.settings
                finally:
                    dialog.deleteLater()
            def apply(f):
                if choice.startswith("Set"):
                    return replace(f,spacing_um=values)
                if choice.startswith("Unmix"):
                    return unmix(f,[detection,signal],np.array(values).reshape(2,2))
                return orient(f,turns=int(choice=="Rotate left"),flip_x=choice.startswith("Mirror"))
            if prepared is None:
                prepared=[apply(f) for f in self.fields]
            history=dict(previous=self.provenance,operation=choice,detection=detection,signal=signal,**options)
            cfg=self.project().settings
            sets=self.region_sets
            from copy import deepcopy
            landmarks=self.landmarks
            lines=deepcopy(self.lines)
            if choice.startswith(("Rotate","Mirror")):
                from .region_dialog import transform_sets,transform_lines
                rotate=choice.startswith("Rotate")
                sets=transform_sets(sets,self.fields,rotate)
                landmarks={k:transform_lines(paths,self.fields,rotate) for k,paths in landmarks.items()}
                current=transform_lines([lines.get(i,[]) for i in range(len(self.fields))],self.fields,rotate)
                lines={i:points for i,points in enumerate(current) if points}
                selected=cfg.get("measurements",{}).get("lines")
                if selected:
                    cfg["measurements"]["lines"]=({k:transform_lines(paths,self.fields,rotate)
                                                  for k,paths in selected.items()} if isinstance(selected,dict)
                                                 else current)
            config=deepcopy(self.configuration)
            intensity=deepcopy(self.intensity_settings)
            added=[k for k in prepared[0].channels if k not in self.fields[0].channels]
            for name in added:
                if config:
                    lo,hi=np.percentile(prepared[0].channels[name],[.2,99.9])
                    config["channels"][name]=dict(color="Gray",range=[float(lo),float(hi if hi>lo else lo+1)])
                if intensity:
                    from .intensity_dialog import default_channel
                    intensity["channels"].append(default_channel())
            if intensity and choice.startswith("Restore"):
                from .intensity_dialog import restoration_map
                intensity.setdefault("restored",{}).update(restoration_map(list(prepared[0].channels),history))
            self.load(Project(prepared,cfg,history,config,sets,intensity,landmarks,self.aggregation,self.source_selection),"Prepared fields",root=self.project_root)
            self.lines=lines
            self.render()
            if choice.startswith("Spectral"):
                output=options["spectral"]["output"]
                self.message((f"Added {output}. " if output else "")+
                             "Measure all fields to see the spectral tables in Results.")
            else:
                self.message("Inspect the channels and choose which to measure.")
            return True
        except Exception as e:
            self.fail(e)

    def choose_figure(self):
        from .figure_choice import FigureChoice
        try:
            self.figure_choice=FigureChoice(self)
            if self.figure_choice.exec_():
                self.figure_window=self.panel_editor(choice=self.figure_choice.selection())
                return self.figure_window
        except Exception as exc:
            self.fail(exc)

    def panel_editor(self,*,check=False,choice=None):
        """Hand off aligned whole fields to the separately installed editor."""
        try:
            from qtpy import API_NAME
            from .panel_handoff import open_editor,separate_editor
            from qtpy.QtCore import QTimer
            from .preparation import _panel_inputs
            channels=list(dict.fromkeys((self.detection.currentText(),self.signal.currentText())))
            images,pitch=_panel_inputs(self.fields,channels)
            identities=[(f.condition,f.subject,f.image) for f in self.fields]
            if API_NAME=="PySide6":
                return open_editor(images,channels,identities,pitch,choice=choice)
            process=separate_editor(images,channels,identities,pitch,check=check,choice=choice)
            timer=QTimer(self)
            def watch():
                if process.poll() is not None:
                    timer.stop()
                    timer.deleteLater()
                    if process.returncode:
                        self.fail("The panel editor could not open the fields. Check the PySide6 installation.")
            timer.timeout.connect(watch)
            timer.start(500)
            return process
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

    def apply_conditions(self,assignments,*,aggregation=None):
        """Refresh identities and grouped tables while retaining original segmentations."""
        from qtpy.QtCore import QSignalBlocker
        from .aggregation import combine,relabel
        cfg=self.aggregation if aggregation is None else aggregation
        if self.run_result is None:
            raise ValueError("Measure fields before assigning conditions.")
        fields,result=relabel(self.run_result,self.fields,assignments)
        if cfg:
            result=replace(self.project(),fields=fields).aggregate(result,cfg)
        mapping={old.key[:3]:new.key[:3] for old,new in zip(self.fields,fields)}
        exclusions={(*mapping[k[:3]],k[3]):ids for k,ids in self.excluded.items()}
        self.run_result=result
        self.fields=fields
        self.aggregation=cfg
        self.refresh_regions()
        self.latest_stats=None
        self.excluded=exclusions
        with QSignalBlocker(self.field):
            for i,f in enumerate(fields):
                self.field.setItemText(i,f"{f.condition}  /  {f.subject}  /  {f.image}")
        with QSignalBlocker(self.table_name):
            self.table_name.clear()
            self.table_name.addItems([k.capitalize() for k in result.table_names])
            self.table_name.setCurrentText("Combined" if cfg else "Summary")
        if self.stage==4:
            self.show_table()

    def statistics(self):
        from .statistics_dialog import Statistics
        try:
            self.statistics_dialog=Statistics(self)
            self.statistics_dialog.open()
        except Exception as exc:
            self.fail(exc)

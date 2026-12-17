"""Transactional FLASH fluorescence settings, including per-channel mask previews."""
from copy import deepcopy
from pathlib import Path
import numpy as np
from qtpy import QtCore as Q, QtWidgets as W, QtGui as G

from MacroBuilder.presets import PRESETS
from .editor import heading,button,combo,note,row
from .macro import Macro
from .setup_dialog import number
from .intensity import prepare,source_channels


WHOLE="Whole ROI mean (all pixels, including background)"
BRIGHT="Only bright pixels above threshold (puncta / cells)"
STOCK={
    "ROI mean - all channels":dict(strategy="roi_mean"),
    "Threshold puncta only":dict(strategy="threshold_puncta"),
    "Area fraction (% positive)":dict(strategy="area_fraction"),
    "Hemisphere-LH-only ROI measurement":dict(strategy="lh_only",roiSetNameHints=["LH","left"]),
    "NeuN-restricted signal":dict(strategy="neun_restricted",maskChannelHint="neun"),
}


def default_channel():
    return dict(source="No filter",recipe=Macro().to_dict(),binarize=False,threshold=0.)


def restoration_map(keys,history):
    mapping={}
    while isinstance(history,dict):
        if str(history.get("operation","")).startswith("Restore"):
            for key in history.get("restoration_channels") or [history.get("detection")]:
                if key in keys and key+" restored" in keys:
                    mapping[str(keys.index(key))]=keys.index(key+" restored")
        history=history.get("previous")
    return mapping


class IntensityDialog(W.QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.setWindowTitle("Fluorescence Intensity Analysis")
        self.resize(790,580)
        self.keys=list(w.fields[0].channels)
        previous=deepcopy(w.intensity_settings or {})
        self.spatial=previous.get("spatial")
        self.restored=previous.get("restored",{})
        self.restored.update(restoration_map(self.keys,w.provenance))
        outer=W.QVBoxLayout(self)
        self.title=heading("Analysis Options")
        outer.addWidget(self.title)
        self.pages=W.QStackedWidget()
        outer.addWidget(self.pages,1)
        options=self.page()
        self.preset=combo(["Choose preset..."])
        self.preset.setMinimumContentsLength(23)
        for label,preset in STOCK.items():
            self.preset.addItem(label,preset)
        self.preset.activated.connect(self.choose_preset)
        options.addWidget(row(W.QLabel("Preset"),self.preset,
                              button("Open preset...",self.import_preset),
                              button("Save as preset...",self.save_preset)))
        self.deconvolved=W.QCheckBox("Use deconvolved stacks if available")
        self.deconvolved.setChecked(bool(self.restored) and previous.get("deconvolved",True))
        if not self.restored:
            self.deconvolved.setText("Use deconvolved stacks if available (none prepared)")
        self.deconvolved.setEnabled(bool(self.restored))
        self.deconvolved.setToolTip("Restored channels from Prepare images replace their raw inputs for this measurement only.")
        self.roi=W.QCheckBox("ROI Analysis")
        self.use_spatial=W.QCheckBox("Intensity-spatial analysis")
        self.use_spatial.setChecked(bool(self.spatial))
        for box in (self.deconvolved,self.roi,self.use_spatial):
            options.addWidget(box)
        options.addWidget(heading("Filter & Binarise"))
        options.addWidget(note("Choose a filter for each channel. Binarise adds measurements of the "
                               "original signal inside the threshold mask. The project keeps your filter settings."))
        grid=W.QGridLayout()
        options.addLayout(grid)
        for col,name in enumerate(("Channel","Filter source","","Binarise")):
            grid.addWidget(W.QLabel(name),0,col)
        self.filters=[]
        self.binary=[]
        self.thresholds=[]
        self.labels=[]
        details=self.page()
        details.addWidget(heading("Channel thresholds"))
        cuts=W.QGridLayout()
        details.addLayout(cuts)
        for i,name in enumerate(self.keys):
            source=combo([])
            source.setMinimumContentsLength(28)
            choices={"No filter":Macro(),"Basic background and noise removal":PRESETS["Intensity"]}
            if w.editor.recipe.steps:
                choices["Current macro"]=w.editor.recipe
            for title,recipe in choices.items():
                source.addItem(title,recipe.to_dict(resolved=True))
            binary=W.QCheckBox("Binarise")
            binary.setAccessibleName("Binarise "+name)
            cut=number(w.threshold.value() if i==w.detection.currentIndex() else 0)
            if previous:
                spec=previous["channels"][i]
                idx=source.findText(spec["source"])
                if idx<0 or source.itemData(idx)!=spec["recipe"]:
                    source.addItem("Saved filter",spec["recipe"])
                    idx=source.count()-1
                source.setCurrentIndex(idx)
                binary.setChecked(spec["binarize"])
                cut.setValue(spec["threshold"])
            elif i==w.detection.currentIndex() and w.editor.recipe.steps:
                source.setCurrentText("Current macro")
            self.filters.append(source)
            self.binary.append(binary)
            self.thresholds.append(cut)
            self.labels.append(W.QLabel(name))
            for j,widget in enumerate((W.QLabel(name),source,button("Load filter...",lambda k=i:self.load_filter(k)),binary)):
                grid.addWidget(widget,i+1,j)
            cuts.addWidget(self.labels[-1],i,0)
            cuts.addWidget(cut,i,1)
            cut.valueChanged.connect(self.preview)
        options.addStretch()
        self.preview_channel=combo(self.keys)
        self.preview_channel.setCurrentIndex(w.detection.currentIndex())
        self.preview_channel.currentIndexChanged.connect(self.preview)
        self.image=W.QLabel()
        self.image.setAlignment(Q.Qt.AlignCenter)
        details.addWidget(row(W.QLabel("Preview channel"),self.preview_channel))
        details.addWidget(self.image)
        self.legend=note("")
        details.addWidget(self.legend)
        self.region_box=W.QGroupBox("Regions")
        layout=W.QVBoxLayout(self.region_box)
        self.regions={}
        current=w.fields[0].region
        candidates=list(w.region_sets)
        if any(f.roi is not None for f in w.fields) and current not in candidates:
            candidates.insert(0,None)
        selected=previous.get("regions",candidates)
        for key in candidates:
            label=W.QCheckBox(key if key is not None else "Current region")
            label.setChecked(key in selected)
            layout.addWidget(label)
            self.regions[key]=label
        layout.addWidget(row(button("Select all",lambda:self.select_all(True)),button("Clear",lambda:self.select_all(False))))
        details.addWidget(self.region_box)
        self.roi.setEnabled(bool(candidates))
        self.roi.setChecked(bool(selected and candidates))
        self.mask=combo(["None",*self.keys])
        self.mask.currentIndexChanged.connect(self.preview)
        self.shared=row(W.QLabel("Channel ROI"),self.mask)
        details.addWidget(self.shared)
        if previous.get("mask") is not None:
            self.mask.setCurrentIndex(previous["mask"]+1)
        details.addStretch()
        self.error=note("")
        outer.addWidget(self.error)
        self.back=button("Back",self.previous)
        self.back.setEnabled(False)
        self.next=button("Next",self.advance,True)
        outer.addWidget(row(button("Cancel",self.reject),self.back,self.next))
        self.next.setDefault(True)
        for box in [*self.binary,self.roi,self.use_spatial]:
            box.toggled.connect(self.caption)
        self.caption()

    def page(self):
        page=W.QWidget()
        scroll=W.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        return W.QVBoxLayout(page)

    def select_all(self,state):
        for check in self.regions.values():
            check.setChecked(state)

    def apply_preset(self,preset):
        from .intensity_spatial import spatial_settings
        cuts=[]
        hint=preset.get("maskChannelHint","").casefold()
        mask=next((i for i,k in enumerate(self.keys) if hint and hint in k.casefold()),None)
        if hint and mask is None:
            raise ValueError(f"No matching channel for {hint}. Check channel names in setup.")
        hints=[name.casefold() for name in preset.get("roiSetNameHints",[])]
        matched=[key for key in self.regions if not hints or
                 any(h in (key or self.w.current().region).casefold() for h in hints)]
        if hints and not matched:
            raise ValueError("No matching region set. Check the region names.")
        spatial=preset.get("spatial")
        if spatial:
            spatial=spatial_settings(spatial)
        for i,key in enumerate(self.keys):
            def get(group,fallback):
                choices=preset.get(group,{})
                return choices.get(str(i+1),choices.get(key,fallback))
            mode=get("channelModes",None)
            if not mode and preset.get("strategy")=="threshold_puncta":
                binary=any(t in key.casefold() for t in ("synapse","synaptic","synaptophysin",
                                                         "amyloid","abeta","plaque","puncta"))
            else:
                binary=(mode or preset.get("defaultMode","")).startswith(("Only bright","Fraction of"))
                binary|=not mode and preset.get("strategy")=="area_fraction"
            threshold=get("thresholds","default")
            if threshold=="default":
                threshold=self.w.threshold.value() if i==self.w.detection.currentIndex() else 0
            threshold=float(threshold)
            if not np.isfinite(threshold) or abs(threshold)>1e12:
                raise ValueError(f"Invalid threshold for {key}.")
            basic=get("filterSources","")=="Basic background and noise removal"
            saved=preset.get("pythonFilters",{}).get(key)
            if saved:
                Macro.from_dict(saved)
            cuts.append((binary or mask==i,threshold,basic,saved))
        for i,(binary,threshold,basic,saved) in enumerate(cuts):
            self.binary[i].setChecked(binary)
            self.thresholds[i].setValue(threshold)
            source=self.filters[i]
            if basic:
                source.setCurrentIndex(1)
            elif saved:
                index=next((j for j in range(source.count()) if source.itemData(j)==saved),None)
                if index is None:
                    source.addItem("Preset filter",saved)
                    index=source.count()-1
                source.setCurrentIndex(index)
            elif source.currentIndex()==1:
                source.setCurrentIndex(2 if source.count()>2 else 0)
        for k,box in self.regions.items():
            box.setChecked(k in matched)
        self.roi.setChecked(bool(matched) and preset.get("useRegions",True))
        self.mask.setCurrentIndex(0 if mask is None else mask+1)
        if self.restored:
            self.deconvolved.setChecked(preset.get("deconvolved",True))
        self.use_spatial.setChecked(bool(spatial and spatial["enabled"]))
        self.spatial=spatial
        self.error.clear()

    def choose_preset(self,i):
        if i<=0:
            return
        try:
            self.apply_preset(self.preset.itemData(i))
        except (AttributeError,TypeError,ValueError,KeyError) as exc:
            self.error.setText(str(exc))
            self.preset.setCurrentIndex(0)

    def import_preset(self):
        import json
        path=W.QFileDialog.getOpenFileName(self,"Open intensity preset","","Intensity preset (*.json)")[0]
        if path:
            try:
                preset=json.loads(Path(path).read_text(encoding="utf-8-sig"))
                if not isinstance(preset,dict) or not preset.get("name") or not preset.get("strategy"):
                    raise ValueError("Choose a FLASH intensity preset.")
                self.apply_preset(preset)
                self.preset.addItem(preset["name"],preset)
                self.preset.setCurrentIndex(self.preset.count()-1)
            except (OSError,AttributeError,TypeError,ValueError,KeyError) as exc:
                self.error.setText(str(exc))

    def save_preset(self):
        import json
        cfg=self.options()
        if cfg["mask"] is not None and not cfg["channels"][cfg["mask"]]["binarize"]:
            self.error.setText("Enable Binarise on the Channel ROI channel.")
            return
        path=W.QFileDialog.getSaveFileName(self,"Save new intensity preset","intensity.json","Intensity preset (*.json)")[0]
        if not path:
            return
        preset=dict(name=Path(path).stem,libraryVersion="2",strategy="custom",defaultMode=WHOLE,
                    channelModes={},thresholds={},filterSources={},pythonFilters={},
                    roiSetNameHints=[k for k in cfg["regions"] if k is not None],
                    useRegions=self.roi.isChecked(),deconvolved=cfg["deconvolved"])
        if cfg["mask"] is not None:
            preset["maskChannelHint"]=self.keys[cfg["mask"]]
        if cfg["spatial"]:
            preset["spatial"]=cfg["spatial"]
        for k,spec in zip(self.keys,cfg["channels"]):
            preset["channelModes"][k]=BRIGHT if spec["binarize"] else WHOLE
            preset["thresholds"][k]=str(spec["threshold"])
            preset["filterSources"][k]=spec["source"] if spec["source"].startswith("Basic ") else "Bin filter"
            preset["pythonFilters"][k]=spec["recipe"]
        try:
            with Path(path).open("x",encoding="utf8") as f:
                json.dump(preset,f,indent=2,allow_nan=False)
            self.error.setText(f"Saved {Path(path).name}")
        except OSError as exc:
            self.error.setText(str(exc))

    def load_filter(self,i):
        path=W.QFileDialog.getOpenFileName(self,"Open channel filter","","Macro (*.json *.ijm)")[0]
        if not path:
            return
        try:
            file=Path(path)
            recipe=Macro.from_imagej(file.read_text(encoding="utf8")) if file.suffix.lower()==".ijm" else Macro.load(file)
            source=self.filters[i]
            source.addItem(file.name,recipe.to_dict(resolved=True))
            source.setCurrentIndex(source.count()-1)
            self.error.clear()
        except Exception as exc:
            self.error.setText(str(exc))

    def options(self):
        channels=[dict(source=f.currentText(),recipe=f.currentData(),binarize=b.isChecked(),threshold=t.value())
                  for f,b,t in zip(self.filters,self.binary,self.thresholds)]
        regions=[key for key,box in self.regions.items() if box.isChecked()] if self.roi.isChecked() else []
        index=self.mask.currentIndex()-1
        return dict(channels=channels,regions=regions,deconvolved=self.deconvolved.isChecked(),
                    restored=self.restored,mask=index if self.roi.isChecked() and index>=0 else None,
                    spatial=self.spatial if self.use_spatial.isChecked() else None)

    def depth(self,i):
        windows=(self.w.configuration or {}).get("windows")
        if windows or self.w.z_range:
            a,b=windows[i] if windows else self.w.z_range
            return a,b
        image=self.w.fields[i].channels[self.keys[0]]
        return 1,len(image) if image.ndim==3 else 1

    def preview(self,*_):
        if self.pages.currentIndex()!=1:
            return
        try:
            cfg=self.options()
            raw=source_channels(self.w.current(),cfg)
            name=self.preview_channel.currentText()
            first,last=self.depth(self.w.field.currentIndex())
            data={k:a[first-1:last] if a.ndim==3 else a for k,a in raw.items()}
            filtered,masks,_=prepare(data,cfg)
            z=min(last,max(first,self.w.slice.value()))
            plane=filtered[name][z-first]
            from .desktop import _scaled
            rgb=np.repeat(_scaled(plane)[...,None],3,axis=2)
            active=name if name in masks else self.keys[cfg["mask"]] if cfg["mask"] is not None else None
            if active is not None:
                mask=masks[active][z-first]
                rgb[mask]=rgb[mask]*.4+[.6,0,0]
            pixels=np.ascontiguousarray(rgb*255,dtype=np.uint8)
            h,w=pixels.shape[:2]
            img=G.QImage(pixels.data,w,h,3*w,G.QImage.Format_RGB888)
            self.image.setPixmap(G.QPixmap.fromImage(img).scaled(590,164,Q.Qt.KeepAspectRatio))
            detail=f"Red shows the {active} mask." if active else "No threshold mask."
            self.legend.setText(f"{self.w.current().image}    Z {z}    Filtered image before region clipping. {detail}")
            self.error.clear()
            return True
        except Exception as exc:
            self.image.clear()
            self.error.setText(str(exc))
            return False

    def details_needed(self):
        return self.roi.isChecked() or any(b.isChecked() for b in self.binary)

    def caption(self,*_):
        step=self.pages.currentIndex()
        more=self.use_spatial.isChecked() or (not step and self.details_needed())
        self.next.setText("Next" if more else "Apply")
        self.back.setEnabled(bool(step))
        self.title.setText("ROI and Threshold Settings" if step else "Analysis Options")

    def previous(self):
        self.pages.setCurrentIndex(0)
        self.caption()
        self.error.clear()

    def advance(self):
        self.error.clear()
        if self.pages.currentIndex()==0 and self.details_needed():
            self.pages.setCurrentIndex(1)
            for label,threshold,binary in zip(self.labels,self.thresholds,self.binary):
                label.setVisible(binary.isChecked())
                threshold.setVisible(binary.isChecked())
            self.region_box.setVisible(self.roi.isChecked())
            self.shared.setVisible(self.roi.isChecked())
            self.caption()
            self.preview()
            return
        if self.roi.isChecked() and not self.options()["regions"]:
            self.error.setText("Choose at least one region or turn off ROI Analysis.")
            return
        if self.pages.currentIndex() and not self.preview():
            return
        if self.use_spatial.isChecked():
            from .intensity_spatial_dialog import SpatialDialog
            depth=min(b-a+1 for a,b in map(self.depth,range(len(self.w.fields))))
            keys=[name for name,check in zip(self.keys,self.binary) if check.isChecked()]
            self.spatial_dialog=SpatialDialog(self,self.keys,deepcopy(self.spatial),
                                              slice_count=depth,binarised=keys)
            self.spatial_dialog.run.setText("Apply")
            self.spatial_dialog.accepted.connect(self.with_spatial)
            self.spatial_dialog.open()
            return
        self.finish()

    def with_spatial(self):
        self.spatial=self.spatial_dialog.settings
        self.finish()

    def finish(self):
        self.settings=self.options()
        self.accept()

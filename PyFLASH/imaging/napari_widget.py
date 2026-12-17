"""Optional napari dock. All measurements use the same Field and Project as the desktop."""
import numpy as np
from qtpy import QtWidgets as W
import napari
from napari.layers import Image, Labels
from .model_controls import SizeFilters, MODELS, TITLES, ModelOptions, measure_project
from .editor import MacroEditor, button, combo, note, row
from .fields import Field
from .project import Project


def _aligned(base, layer):
    if layer.data.shape != base.data.shape or layer.multiscale or getattr(layer,"rgb",False):
        raise ValueError("Choose aligned, single-scale grayscale images and labels")
    if any(not np.allclose(base.data_to_world(p),layer.data_to_world(p)) for p in
           [np.zeros(base.ndim),*np.eye(base.ndim)]) or layer.units != base.units:
        raise ValueError("The selected layers have different positions, units or scales")


class ImagingDock(W.QWidget):
    """Select source layers and measure current labels, including napari brush edits."""
    def __init__(self, napari_viewer: napari.Viewer):
        super().__init__()
        self.viewer=napari_viewer
        form=W.QVBoxLayout(self)
        form.setContentsMargins(4,4,4,4)
        self.detect,self.signal,self.labels=(combo([]) for _ in range(3))
        self.subject=W.QLineEdit()
        self.condition=W.QLineEdit()
        self.subject.setPlaceholderText("Subject ID")
        self.condition.setPlaceholderText("Condition")
        self.calibration=W.QCheckBox("Layer scale is in µm")
        self.threshold=W.QDoubleSpinBox()
        self.threshold.setRange(-1e12,1e12)
        self.threshold.setDecimals(5)
        self.threshold.setValue(100)
        self.method=combo(["3D Objects Counter+",*TITLES])
        self.model_settings=ModelOptions(self.detect)
        def configure(index):
            self.threshold.setEnabled(index==0)
            self.model_settings.configure((None,*MODELS)[index])
        self.method.currentIndexChanged.connect(configure)
        self.filters=SizeFilters()
        self.editor=MacroEditor()
        self.status=note("Select grayscale layers. Refresh after adding or renaming layers.")
        self.editor.error.connect(self.status.setText)
        self.tabs=W.QTabWidget()
        form.addWidget(self.tabs,1)
        for title,widgets in (
            ("Images",[button("Refresh layers",self.refresh),note("Image"),self.detect,
                       note("Redirect measurements to"),self.signal,row(self.subject,self.condition),self.calibration]),
            ("Macro Builder",[self.editor,button("Preview as new layer",self.preview)]),
            ("Objects",[self.method,self.model_settings,row(note("Threshold"),self.threshold),
                        self.filters,button("Count into new labels",self.count)]),
            ("Review",[note("Edit labels in napari, then measure again."),self.labels,
                       button("Measure labels",self.measure),row(button("Export tables",self.export),
                       button("Save project",self.save))])):
            page=W.QWidget()
            layout=W.QVBoxLayout(page)
            for widget in widgets:
                layout.addWidget(widget)
            layout.addStretch()
            scroll=W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            scroll.setFrameShape(W.QFrame.NoFrame)
            self.tabs.addTab(scroll,title)
        self.editor.setStyleSheet("QPushButton { min-width:0px; padding:4px 5px; }")
        form.addWidget(self.status)
        self.refresh()

    def refresh(self):
        images=[l.name for l in self.viewer.layers if isinstance(l,Image)]
        labels=[l.name for l in self.viewer.layers if isinstance(l,Labels)]
        for box,names,default in ((self.detect,images,0),(self.signal,images,1),(self.labels,labels,0)):
            old=box.currentText()
            blocked=box.blockSignals(True)
            box.clear()
            box.addItems(names)
            if names:
                box.setCurrentText(old if old in names else names[min(default,len(names)-1)])
            box.blockSignals(blocked)
        self.editor.set_channels(images)
        self.model_settings.refresh_channels()

    def source(self):
        if not self.detect.currentText() or not self.signal.currentText():
            raise ValueError("Load images and refresh layers")
        layer=self.viewer.layers[self.detect.currentText()]
        if layer.ndim not in (2,3):
            raise ValueError("Use YX or ZYX")
        _aligned(layer,layer)
        if (not np.allclose(layer.rotate,np.eye(layer.ndim)) or np.any(layer.shear)
                or not np.allclose(layer.affine.affine_matrix,np.eye(layer.ndim+1))):
            raise ValueError("Resample rotated or transformed layers to a common grid first")
        return layer

    def inputs(self,base):
        data={}
        for layer in self.viewer.layers:
            if isinstance(layer,Image):
                try:
                    _aligned(base,layer)
                except ValueError:
                    if layer.name==self.signal.currentText():
                        raise
                    continue
                data[layer.name]=np.asarray(layer.data)
        return data

    def project(self,review=False):
        base=self.source()
        labels=None
        history=None
        if review:
            if not self.labels.currentText():
                raise ValueError("Select a labels layer")
            layer=self.viewer.layers[self.labels.currentText()]
            _aligned(base,layer)
            labels=np.asarray(layer.data).copy()
            history=layer.metadata.get("pyflash")
        field=Field(base.name,self.subject.text(),self.condition.text(),self.inputs(base),
                    spacing_um=tuple(base.scale) if self.calibration.isChecked() else None,
                    labels=labels)
        settings=dict(detection=base.name,signal=self.signal.currentText())
        if review:
            settings.update(method="labels")
        elif self.method.currentIndex():
            settings.update(macro=self.editor.recipe,method=self.model_settings.method,model_options=self.model_settings.options())
        else:
            settings.update(macro=self.editor.recipe,threshold=self.threshold.value())
        if not review:
            settings.update(self.filters.options())
        return Project([field],settings,history)

    def add(self,data,*,history=None):
        base=self.source()
        options=dict(scale=base.scale,translate=base.translate,units=base.units)
        if history is None:
            layer=self.viewer.add_image(data,name="Processed "+base.name,**options)
        else:
            layer=self.viewer.add_labels(data.copy(),name="Objects "+base.name,
                                         metadata={"pyflash":history},**options)
        self.refresh()
        if history is not None:
            self.labels.setCurrentText(layer.name)
        return layer

    def preview(self):
        try:
            base=self.source()
            return self.add(self.editor.recipe.run(base.data,channels=self.inputs(base)))
        except Exception as e:
            self.status.setText(str(e))

    def count(self):
        try:
            result=measure_project(self,self.project())
            seg=next(iter(result.segmentation.values()))
            layer=self.add(seg.labels,history=result.settings)
            self.tabs.setCurrentIndex(3)
            self.status.setText(f"{seg.count} objects. Edit the labels or measure now.")
            return layer
        except Exception as e:
            self.status.setText(str(e))

    def measure(self):
        try:
            result=self.project(True).run()
            self.status.setText(f"{len(result.objects)} objects · mean signal per object "
                                f"{result.objects.Mean.mean():.5g}")
            return result
        except Exception as e:
            self.status.setText(str(e))

    def save(self):
        path=W.QFileDialog.getSaveFileName(self,"Save new project","","Project (*.zip)")[0]
        if path:
            try:
                self.project(True).save(path)
                self.status.setText("Saved "+path)
            except Exception as e:
                self.status.setText(str(e))

    def export(self):
        path=W.QFileDialog.getExistingDirectory(self,"Choose parent for new PyFLASH results folder")
        if path:
            from pathlib import Path
            try:
                folder=self.project(True).run().export(Path(path)/"PyFLASH results")
                self.status.setText("Saved "+str(folder))
            except Exception as e:
                self.status.setText(str(e))

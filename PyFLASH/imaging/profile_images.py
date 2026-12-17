"""Open one labelled sample or ImageJ object set for measurement."""
from pathlib import Path
from qtpy import QtWidgets as W

from .editor import button, combo, heading, note, row
from .profile_batch import ProfileSummary, profile_field, profile_project, run_profiles


class ProfileImages(W.QDialog):
    def __init__(self,home):
        super().__init__(home)
        self.setWindowTitle("Object Intensity Profiling")
        self.resize(720,515)
        outer=W.QVBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        self.inputs=W.QWidget()
        outer.addWidget(self.inputs)
        self.summary=ProfileSummary(self)
        layout=W.QVBoxLayout(self.inputs)
        from .fiji_inputs import connect_button
        def fields():
            return [(key,field,"objects" if key=="Object ROI set" else
                     "region" if "Region" in key else "image")
                    for key,field in self.paths.items() if field.isEnabled()]
        layout.addWidget(row(heading("Object Intensity Profiling"),connect_button(self,fields)))
        layout.addWidget(note("Choose a label image or an ImageJ region of interest (ROI) set to define "
                              "objects. Choose one to four matching single-channel TIFF images to measure."))
        grid=W.QFormLayout()
        layout.addLayout(grid)
        self.source=combo(["Label image","ROI set file"])
        grid.addRow("Objects from",self.source)
        self.paths={}
        for name in ("Label image","Object ROI set","Region ROI set (optional)","Raw 1","Raw 2","Raw 3","Raw 4"):
            path=W.QLineEdit()
            choose=button("Browse...",lambda checked=False,n=name:self.browse(n))
            controls=row(path,choose)
            self.paths[name]=path
            grid.addRow(name,controls)
            if name=="Label image":
                self.label_row=controls
            elif name=="Object ROI set":
                self.roi_row=controls
        self.source.currentIndexChanged.connect(self.switch)
        self.switch(0)
        layout.addWidget(note("A region keeps whole objects whose centres fall inside it. "
                              "An outline without a slice number applies to every slice."))
        self.save=W.QCheckBox("Auto-save")
        self.output=W.QLineEdit()
        self.output.setPlaceholderText("New output directory")
        self.destination=row(self.output,button("Choose parent...",self.folder))
        self.destination.setEnabled(False)
        self.save.toggled.connect(self.destination.setEnabled)
        self.hide_tables=W.QCheckBox("Hide result tables")
        self.hide_tables.setToolTip("Show a completion summary instead of opening tables and figures.")
        layout.addWidget(row(self.save,self.destination,self.hide_tables))
        layout.addStretch()
        self.message=note("")
        for path in [*self.paths.values(),self.output]:
            path.textChanged.connect(self.message.clear)
        self.source.currentIndexChanged.connect(self.message.clear)
        self.save.toggled.connect(self.message.clear)
        layout.addWidget(self.message)
        layout.addWidget(row(button("Cancel",self.reject),button("Profile settings...",self.configure,True)))

    def previous(self):
        if self.summary.isVisible():
            self.inputs.show()
            self.summary.restore()
        if getattr(self,"workspace",None) is not None:
            self.workspace.deleteLater()
            self.workspace=None

    def reject(self):
        self.previous()
        super().reject()

    def switch(self,index):
        self.label_row.setEnabled(index==0)
        self.roi_row.setEnabled(index==1)

    def browse(self,name):
        filters="ImageJ areas (*.roi *.zip)" if "ROI" in name else "TIFF images (*.tif *.tiff)"
        path,_=W.QFileDialog.getOpenFileName(self,name,self.paths[name].text(),filters)
        if path:
            self.paths[name].setText(path)

    def folder(self):
        path=W.QFileDialog.getExistingDirectory(self,"Choose parent for new results")
        if path:
            self.output.setText(str(Path(path)/"Object Intensity Profiling Results"))

    def configure(self):
        from .desktop import Workspace
        from .recipes import check_destination
        self.message.clear()
        w=None
        try:
            out=None
            if self.save.isChecked():
                if not self.output.text().strip():
                    self.folder()
                    if not self.output.text().strip():
                        return
                out=Path(self.output.text().strip())
                if out.exists():
                    raise ValueError("Enter a new output directory. Existing files are protected.")
                check_destination(out.parent)
            roi=bool(self.source.currentIndex())
            paths={k:v.text().strip() for k,v in self.paths.items()}
            objects=paths["Object ROI set" if roi else "Label image"]
            if not objects or not paths["Raw 1"]:
                raise ValueError("Choose an object source and Raw 1.")
            raw=[Path(paths[f"Raw {i}"]) for i in range(1,5) if paths[f"Raw {i}"]]
            names=[path.stem for path in raw]
            if len(set(n.casefold() for n in names))!=len(names):
                raise ValueError("Choose raw images with distinct names.")
            key=Path(objects).stem
            field=profile_field(key,[Path(objects),*raw],names,"Single image",roi,
                                paths["Region ROI set (optional)"])
            w=Workspace()
            w.load(profile_project([field],names),key)
            if run_profiles(self,w,out,"Measure"):
                self.workspace=w
                if self.hide_tables.isChecked():
                    self.inputs.hide()
                    self.summary.update_result(w,out)
                else:
                    self.accept()
                return
        except Exception as exc:
            self.message.setText(str(exc))
        if w is not None:
            w.deleteLater()

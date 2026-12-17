"""Pair single-channel microscopy images for the Fiji profiling folder workflow."""
from pathlib import Path
import numpy as np
import regex
from qtpy import QtCore as Q, QtWidgets as W

from .editor import button, heading, note, row
from .fields import Field, read_tiff
from .project import Project


LABEL=r"(?i)(.*)_labels?\.tif{1,2}"
RAW=r"(?i)(.*)_raw1\.tif{1,2}"


def pair_files(specs,recursive=False):
    """Return ordered label and channel paths. Never pair by directory listing order."""
    indexes=[]
    for name,folder,pattern in specs:
        if not folder or not Path(folder).is_dir():
            raise ValueError(f"{name}: choose an existing folder.")
        try:
            rule=regex.compile(pattern)
        except regex.error as exc:
            raise ValueError(f"{name}: check the filename pattern. {exc}") from exc
        index={}
        for path in Path(folder).glob("**/*" if recursive else "*"):
            if not path.is_file():
                continue
            match=rule.fullmatch(path.name,timeout=.2)
            if not match:
                continue
            key=match[1] if rule.groups else path.stem
            if not key or not key.strip() or key!=key.strip():
                raise ValueError(f"{path.name}: give the sample a nonempty key without outer spaces.")
            if key in index:
                raise ValueError(f"{name}: two files match sample {key}. Check folders and patterns.")
            index[key]=path
        if not indexes and not index:
            raise ValueError("No matching label images. Check the folder and pattern.")
        if indexes:
            missing=sorted(indexes[0].keys()-index.keys())
            extra=sorted(index.keys()-indexes[0].keys())
            if missing:
                raise ValueError(f"{name}: missing raw image for {missing[0]}.")
            if extra:
                raise ValueError(f"{name}: no label image for {extra[0]}.")
        indexes.append(index)
    return {key:[index[key] for index in indexes] for key in sorted(indexes[0])}


def profile_field(key,paths,names,condition,object_rois=False,region=None):
    from .profile_roi import roi_map,select_centres
    channels={}
    spacing=None
    for i,path in enumerate(paths):
        if i==0 and object_rois:
            continue
        try:
            field=read_tiff(path,subject=key,condition=condition,channels=["image"])
        except Exception as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        if field.spacing_um:
            if spacing and (len(spacing)!=len(field.spacing_um) or not np.allclose(spacing,field.spacing_um)):
                raise ValueError(f"{key}: pixel spacing differs across images.")
            spacing=field.spacing_um
        pixels=field.channels["image"]
        if i==0:
            labels=pixels
            if pixels.dtype.kind=="f":
                if pixels.min()<0 or pixels.max()>2147483647 or np.any(pixels!=np.floor(pixels)):
                    raise ValueError(f"{path.name}: use whole nonnegative object identifiers.")
                labels=pixels.astype(np.int32)
        else:
            channels[names[i-1]]=pixels
    if object_rois:
        labels=roi_map(paths[0],channels[names[0]].shape)
    if region:
        labels=select_centres(labels,region)
        if not np.any(labels):
            raise ValueError("No object centres fall inside the selected region. Check its slice and position.")
    try:
        return Field(key,key,condition,channels,labels=labels,spacing_um=spacing,
                     region=Path(region).name if region else "Whole image")
    except ValueError as exc:
        raise ValueError(f"{key}: {exc}") from exc


def profile_project(fields,names):
    return Project(fields,dict(method="labels",signal=names[0],
                               measurements=dict(profiles=dict(channels=names,curve_bins=50,glcm=False))))


def batch_project(pairs,names):
    return profile_project([profile_field(key,paths,names,"Folder batch") for key,paths in pairs.items()],names)


def run_profiles(dialog,w,out,caption):
    from .measurement_settings import MeasurementSettings
    settings=MeasurementSettings(w,2)
    settings.setParent(dialog,settings.windowFlags())
    settings.confirm.setText(caption)
    if not settings.exec():
        return False
    w.measure()
    if w.run_result is None:
        raise ValueError(w.status.text())
    if out is not None:
        w.run_result.export(out)
    w.table_name.setCurrentText("Profiles")
    w.goto(4)
    if out is not None:
        w.message(f"Saved results in {out.name}")
        w.status.setToolTip(str(out))
    return True


class ProfileSummary(W.QWidget):
    """Keep the completed workspace available without opening any result windows."""
    def __init__(self, dialog):
        super().__init__(dialog)
        self.hide()
        dialog.layout().addWidget(self)
        box=W.QVBoxLayout(self)
        box.addStretch()
        self.title=heading("")
        box.addWidget(self.title)
        self.counts=W.QLabel()
        box.addWidget(self.counts)
        self.location=note("")
        self.location.setTextFormat(Q.Qt.PlainText)
        self.location.setTextInteractionFlags(Q.Qt.TextSelectableByMouse|Q.Qt.TextSelectableByKeyboard)
        box.addWidget(self.location)
        box.addStretch()
        self.view=button("View results",dialog.accept,True)
        box.addWidget(row(button("Close",dialog.reject),button("Back to inputs",dialog.previous),self.view))

    def update_result(self,workspace,out,batch=False):
        self.title.setText("Batch complete" if batch else "Measurement complete")
        samples=len(workspace.fields)
        objects=len(workspace.run_result.objects)
        self.counts.setText(f"{samples} sample{'s' if samples!=1 else ''}   ·   "
                            f"{objects} object{'s' if objects!=1 else ''}")
        self.location.setText(f"Saved to {out.resolve()}" if out is not None else
                              "Not saved. Choose View results to inspect or export this run. "
                              "Closing or going back discards these measurements.")
        dialog=self.parentWidget()
        self.original=dialog.geometry()
        self.show()
        dialog.layout().activate()
        dialog.resize(540,max(180,dialog.layout().totalHeightForWidth(540)))
        dialog.move(self.original.center()-dialog.rect().center())
        self.view.setFocus()

    def restore(self):
        self.hide()
        dialog=self.parentWidget()
        dialog.layout().activate()
        dialog.setGeometry(self.original)


class FolderBatch(W.QDialog):
    def __init__(self,home):
        super().__init__(home)
        self.setWindowTitle("Object Intensity Profiling - Folder batch")
        self.resize(840,530)
        layout=W.QVBoxLayout(self)
        self.pages=W.QStackedWidget()
        layout.addWidget(self.pages,1)
        setup=W.QWidget()
        self.pages.addWidget(setup)
        body=W.QVBoxLayout(setup)
        body.addWidget(heading("Folder batch"))
        body.addWidget(note("The first capture group in each pattern identifies the sample. "
                            "For example, pair A_labels.tif with A_raw1.tif. Leave unused rows blank."))
        grid=W.QGridLayout()
        body.addLayout(grid)
        self.rows=[]
        for i,text in enumerate(("Input","Name","Filename regex","Folder")):
            grid.addWidget(W.QLabel(text),0,i)
        for i in range(5):
            grid.addWidget(W.QLabel(f"Raw {i}" if i else "Objects"),i+1,0)
            name=W.QLineEdit(["Labels","Raw1","","",""][i])
            name.setReadOnly(i==0)
            name.setMaximumWidth(100)
            pattern=W.QLineEdit([LABEL,RAW,"","",""][i])
            folder=W.QLineEdit()
            if i:
                folder.setPlaceholderText("Same as labels")
            for j,widget in enumerate((name,pattern,folder),1):
                grid.addWidget(widget,i+1,j)
            grid.addWidget(button("Browse...",lambda checked=False,target=folder:self.browse(target)),i+1,4)
            self.rows.append((name,pattern,folder))
        grid.setColumnStretch(2,4)
        grid.setColumnStretch(3,5)
        self.recursive=W.QCheckBox("Include subfolders")
        body.addWidget(self.recursive)
        self.output=W.QLineEdit()
        self.output.setPlaceholderText("New results folder")
        self.rows[0][2].textChanged.connect(self.default_output)
        body.addWidget(row(W.QLabel("Output directory"),self.output,button("Choose parent...",self.browse_output)))
        body.addStretch()
        self.table=W.QTableWidget()
        self.table.horizontalHeader().setMinimumSectionSize(110)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.pages.addWidget(self.table)
        self.message=note("")
        layout.addWidget(self.message)
        self.back=button("Back",self.previous)
        self.back.hide()
        self.next=button("Preview pairing",self.advance,True)
        self.controls=row(button("Cancel",self.reject),self.back,self.next)
        layout.addWidget(self.controls)
        self.summary=ProfileSummary(self)
        self.workspace=None
        self.last_default=""

    def default_output(self,folder):
        if self.output.text() in ("",self.last_default):
            self.last_default=str(Path(folder)/"Object Intensity Profiling Results") if folder else ""
            self.output.setText(self.last_default)

    def browse(self,target):
        path=W.QFileDialog.getExistingDirectory(self,"Choose image folder",target.text())
        if path:
            target.setText(path)

    def browse_output(self):
        path=W.QFileDialog.getExistingDirectory(self,"Choose parent for new results")
        if path:
            self.output.setText(str(Path(path)/"Object Intensity Profiling Results"))

    def previous(self):
        self.pages.setCurrentIndex(0)
        if self.summary.isVisible():
            self.controls.show()
            self.message.show()
            self.pages.show()
            self.summary.restore()
        self.back.hide()
        self.next.setText("Preview pairing")
        self.message.clear()
        if self.workspace:
            self.workspace.deleteLater()
            self.workspace=None

    def preview(self):
        specs=[]
        for i,(name,pattern,folder) in enumerate(self.rows):
            key=name.text().strip()
            rule=pattern.text().strip()
            root=folder.text().strip()
            if i>1 and not any((key,rule,root)):
                continue
            if not key or not rule or any(key.casefold()==s[0].casefold() for s in specs):
                raise ValueError(f"Raw {i}: give each channel a unique name and a pattern.")
            specs.append((key,root or (specs[0][1] if i else ''),rule))
        self.names=[s[0] for s in specs[1:]]
        self.pairs=pair_files(specs,self.recursive.isChecked())
        self.table.clear()
        self.table.setColumnCount(len(specs)+1)
        self.table.setHorizontalHeaderLabels(["Sample","Labels",*self.names])
        self.table.setRowCount(len(self.pairs))
        for r,(key,paths) in enumerate(self.pairs.items()):
            self.table.setItem(r,0,W.QTableWidgetItem(key))
            for c,path in enumerate(paths,1):
                item=W.QTableWidgetItem(str(path.relative_to(specs[c-1][1])))
                item.setToolTip(str(path))
                self.table.setItem(r,c,item)
        self.table.resizeColumnsToContents()
        for c in range(self.table.columnCount()):
            self.table.setColumnWidth(c,max(self.table.columnWidth(c)+20,
                                           (self.table.viewport().width()-46)//self.table.columnCount()))
        self.pages.setCurrentIndex(1)
        self.back.show()
        self.next.setText("Profile settings...")
        self.message.setText(f"Confirm batch pairing for {len(self.pairs)} samples. "
                             "Hover over a filename to check its full path.")

    def advance(self):
        from .desktop import Workspace
        from .recipes import check_destination
        try:
            if not self.pages.currentIndex():
                self.preview()
                return
            out=Path(self.output.text().strip())
            if out.exists():
                raise ValueError("Choose Back and enter a new output directory. Existing files are protected.")
            check_destination(out.parent)
            if self.workspace is None:
                project=batch_project(self.pairs,self.names)
                self.workspace=Workspace()
                try:
                    self.workspace.load(project,"Folder batch")
                except Exception:
                    self.workspace.deleteLater()
                    self.workspace=None
                    raise
            if run_profiles(self,self.workspace,out,"Run batch"):
                self.controls.hide()
                self.message.hide()
                self.pages.hide()
                self.summary.update_result(self.workspace,out,batch=True)
        except Exception as exc:
            self.message.setText(str(exc))

    def reject(self):
        if self.workspace:
            self.workspace.deleteLater()
            self.workspace=None
        super().reject()

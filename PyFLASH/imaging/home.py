"""FLASH project chooser for desktop launches."""
import json
import time
from pathlib import Path

from qtpy import QtCore as Q, QtWidgets as W

from .desktop import STYLE, Workspace
from .editor import button, heading, note
from .fields import read_manifest, read_tiff
from .project import Project


def settings():
    return Q.QSettings("PyFLASH","Imaging")


def recent():
    try:
        rows=json.loads(settings().value("recent","[]"))
        return [r for r in rows if isinstance(r,dict) and isinstance(r.get("path"),str)
                and isinstance(r.get("label"),str)]
    except (TypeError,ValueError):
        return []


def last_opened(timestamp, now):
    """Use the elapsed time intervals shown in FLASH RecentProjectCard."""
    if type(timestamp) is not int or timestamp <= 0:
        return "unknown"
    elapsed = max(0, now - timestamp)
    for seconds, unit in ((2592000, "mo"), (604800, "w"), (86400, "d"), (3600, "h"), (60, "m")):
        if elapsed >= seconds:
            return f"{elapsed // seconds}{unit} ago"
    return "now"


def snapshot_summary(project):
    """Report embedded evidence only. Recipes alone do not prove a stage ran."""
    fields=project.fields
    stages=[]
    if project.configuration:
        stages.append("Configuration")
    if project.region_sets or any(f.roi is not None for f in fields):
        stages.append("Regions")
    history=project.provenance
    operations=set()
    while isinstance(history,dict):
        operations.add(str(history.get("operation","")))
        history=history.get("previous",history.get("before_review"))
    if any(op.startswith("Restore") for op in operations):
        stages.append("Deconvolution")
    if any(op.startswith("Spectral") for op in operations):
        stages.append("Spectral decontamination")
    if any(f.labels is not None or f.reviewed_regions for f in fields):
        stages.append("Object labels")
    images="1 image" if len(fields)==1 else f"{len(fields)} images"
    return "   ·   ".join([images,*stages])


def remember(path,project=None,*,previous=None):
    path=Path(path).resolve()
    rows=recent()
    match=next((r for r in rows if Path(r["path"])==path),None)
    if previous is not None:
        moved=next((r for r in rows if Path(r["path"])==previous),None)
        rows=[r for r in rows if r is not moved]
        if moved:
            match=dict(moved,path=str(path))
    if match is None:
        match=dict(path=str(path),label=path.stem)
    match['opened_at']=int(time.time())
    match.pop("summary",None)
    if project is not None and path.suffix.lower()==".pyflash":
        try:
            info=path.stat()
        except OSError:
            pass
        else:
            match.update(summary=snapshot_summary(project),stamp=[info.st_size,info.st_mtime_ns])
    rows=[match]+[r for r in rows if Path(r["path"])!=path]
    settings().setValue("recent",json.dumps(rows[:20]))


class CardBackground(W.QStyledItemDelegate):
    """Keep the full list text accessible. The card draws the visible labels."""
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        if index.data(Q.Qt.UserRole):
            option.text=""


class CardLabel(W.QLabel):
    def __init__(self,value):
        super().__init__()
        self.value=value
        self.setTextFormat(Q.Qt.PlainText)
        self.setToolTip(value)
        self.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        self.setAttribute(Q.Qt.WA_TransparentForMouseEvents)

    def resizeEvent(self,event):
        self.setText(self.fontMetrics().elidedText(self.value,Q.Qt.ElideMiddle,event.size().width()))
        super().resizeEvent(event)


class Home(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FLASH Home")
        self.setObjectName("root")
        self.setAcceptDrops(True)
        self.setMinimumSize(820,500)
        self.resize(880,530)
        self.setStyleSheet(STYLE+"""
          QListWidget {background:white;border:1px solid #d7dbdd;}
          QListWidget::item {padding:4px 10px;border-bottom:1px solid #e2e5e5;}
          QListWidget::item:selected {background:#e6f1ff;color:#203342;}
          QFrame#drop {background:#fff;border:1px dashed #8293a1;border-radius:5px;}
          QPushButton {min-height:24px;}
        """)
        root=W.QVBoxLayout(self)
        root.setContentsMargins(18,18,18,12)
        columns=W.QHBoxLayout()
        columns.setSpacing(18)
        root.addLayout(columns,1)
        left,right=W.QVBoxLayout(),W.QVBoxLayout()
        columns.addLayout(left,5)
        columns.addLayout(right,3)
        left.addWidget(heading("RECENT PROJECTS"))
        self.list=W.QListWidget()
        self.list.setItemDelegate(CardBackground(self.list))
        self.list.setContextMenuPolicy(Q.Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        self.list.itemActivated.connect(lambda item:self.action(item,"Open"))
        left.addWidget(self.list,1)
        left.addWidget(note("Double-click to open. Right-click to edit, locate or remove."))
        right.addWidget(heading("START SOMETHING"))
        box=W.QFrame()
        box.setObjectName("drop")
        right.addWidget(box,1)
        start=W.QVBoxLayout(box)
        start.setContentsMargins(18,18,18,18)
        start.addStretch()
        text=note("Drop a project folder here, or...")
        text.setAlignment(Q.Qt.AlignCenter)
        start.addWidget(text)
        start.addWidget(button("Browse for folder",self.folder))
        start.addWidget(button("Open project...",self.browse))
        start.addSpacing(16)
        start.addWidget(button("+ New project",self.create,True))
        start.addWidget(button("Use practice images",lambda:self.enter(None,None)))
        start.addWidget(button("Profile individual images...",self.profile_images))
        start.addWidget(button("Profile a folder batch...",self.profile_folder))
        start.addWidget(button("Object Colocalization Suite...",self.compare_maps))
        start.addStretch()
        self.status=note("")
        bottom=W.QHBoxLayout()
        bottom.addWidget(self.status,1)
        bottom.addWidget(button("Settings",self.configure))
        bottom.addWidget(button("Help",self.help))
        root.addLayout(bottom)
        self.refresh()

    def compare_maps(self):
        from .colocalization_dialog import Colocalization
        self.suite=Colocalization(self)
        self.suite.open()

    def profile_images(self):
        from .profile_images import ProfileImages
        self.images=ProfileImages(self)
        self.open_profiles(self.images)

    def profile_folder(self):
        from .profile_batch import FolderBatch
        self.batch=FolderBatch(self)
        self.open_profiles(self.batch)

    def open_profiles(self,dialog):
        def show_results():
            self.workspace=dialog.workspace
            self.workspace.show()
            self.hide()
            if self.workspace.profile_plots.isVisible():
                self.workspace.show_profile_figures()
        dialog.accepted.connect(show_results)
        dialog.open()

    def showEvent(self,event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        self.list.clear()
        now=int(time.time())
        for index,r in enumerate(recent()):
            path=Path(r["path"])
            try:
                info=path.stat()
            except OSError:
                status="Missing"
            else:
                status="Available" if path.is_file() else "Missing"
            title=("> Continue  " if index==0 else "") + r["label"]
            when=last_opened(r.get("opened_at"),now)
            text=f"{title}\n{status}   ·   Last opened {when}\n{path.parent.name}/{path.name}"
            if status=="Available" and r.get("summary") and r.get("stamp")==[info.st_size,info.st_mtime_ns]:
                text+=f"\nSaved: {r['summary']}"
            item=W.QListWidgetItem(text)
            item.setToolTip(str(path))
            item.setData(Q.Qt.UserRole,str(path))
            card=W.QWidget()
            layout=W.QGridLayout(card)
            layout.setContentsMargins(12,8,12,8)
            layout.setSpacing(3)
            layout.setColumnStretch(0,1)
            name=CardLabel(title)
            name.setStyleSheet("font-size:14px;color:#354752;"+("font-weight:bold;" if index==0 else ""))
            layout.addWidget(name,0,0)
            time_label=W.QLabel(when)
            time_label.setToolTip(f"Last opened {when}")
            layout.addWidget(time_label,0,1,Q.Qt.AlignRight)
            detail=CardLabel(f"{path.parent.name}/{path.name}")
            layout.addWidget(detail,1,0)
            summary=CardLabel(text.splitlines()[-1] if "\nSaved:" in text else status)
            layout.addWidget(summary,2,0,1,2 if status=="Available" else 1)
            if status=="Missing":
                summary.setStyleSheet("color:#a43b19;")
                locate=button("Locate...",lambda checked=False,it=item:self.action(it,"Locate..."))
                layout.addWidget(locate,1,1,2,1)
            item.setSizeHint(Q.QSize(0,max(88,layout.sizeHint().height()+10)))
            self.list.addItem(item)
            self.list.setItemWidget(item,card)
        if not self.list.count():
            item=W.QListWidgetItem("No recent projects. Open a project or try the practice images.")
            item.setFlags(Q.Qt.NoItemFlags)
            self.list.addItem(item)

    def menu(self,point):
        item=self.list.itemAt(point)
        if not item or not item.data(Q.Qt.UserRole):
            return
        menu=W.QMenu(self)
        for action in ("Open","Edit project","Edit name","Locate...","Remove from list"):
            menu.addAction(action)
        choice=menu.exec(self.list.viewport().mapToGlobal(point))
        if choice:
            self.action(item,choice.text())

    def action(self,item,action):
        path=item.data(Q.Qt.UserRole)
        rows=recent()
        record=next((r for r in rows if r["path"]==path),None)
        if record is None:
            self.refresh()
            return
        previous=None
        if action in ("Open","Edit project","Locate...") and Path(path).suffix.lower()==".pyflash":
            from .reconnect import locate_project
            original=Path(path)
            path=locate_project(self,original,manual=action=="Locate...")
            if path is None:
                return
            if path!=original:
                previous=original
            if action=="Locate...":
                action="Open"
        if action=="Open":
            self.open_path(path,previous=previous)
            return
        if action=="Edit project":
            from .project_builder import Builder
            try:
                path=Path(path)
                if not path.is_file():
                    raise ValueError("Choose Locate... to find the missing file.")
                project=Project.load(path) if path.suffix.lower()==".pyflash" else None
                if path.suffix.lower()==".csv":
                    project=Project(read_manifest(path,channels=None),{"method":"otsu","centroid_roi":True})
                self.builder=Builder(self)
                if project is None:
                    self.builder.add([path])
                else:
                    self.builder.restore(project,path)
                self.builder.open()
                if previous is not None:
                    remember(path,project,previous=previous)
                    self.refresh()
            except Exception as exc:
                self.status.setText(f"Cannot edit project. {exc}")
            return
        if action=="Remove from list":
            rows.remove(record)
        elif action=="Edit name":
            name,ok=W.QInputDialog.getText(self,"Edit name","Name in recent projects",text=record["label"])
            if ok and name.strip():
                record["label"]=name.strip()
        elif action=="Locate...":
            new=W.QFileDialog.getOpenFileName(self,"Locate project","","Project or image (*.pyflash *.csv *.tif *.tiff)")[0]
            if not new:
                return
            record["path"]=new
            record.pop("summary",None)
            rows=[r for r in rows if r is record or Path(r["path"])!=Path(new)]
        settings().setValue("recent",json.dumps(rows))
        self.refresh()

    def configure(self):
        W.QMessageBox.information(self,"FLASH Settings","Open a project and select Pipeline to configure analysis settings.")

    def help(self):
        W.QMessageBox.information(self,"FLASH Help",
            "Open a saved .pyflash project or choose New project to review folders, files or a sample sheet. "
            "Include path, subject and condition columns in a sample sheet. Save project writes a new file.")

    def folder(self):
        path=W.QFileDialog.getExistingDirectory(self,"Browse for folder")
        if path:
            self.open_path(path)

    def browse(self):
        path=W.QFileDialog.getOpenFileName(self,"Open saved project","","Project (*.pyflash)")[0]
        if path:
            self.open_path(path)

    def create(self):
        from .project_builder import Builder
        self.builder=Builder(self)
        self.builder.open()

    def dragEnterEvent(self,event):
        urls=event.mimeData().urls()
        if len(urls)==1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self,event):
        urls=event.mimeData().urls()
        if len(urls)==1 and urls[0].isLocalFile():
            event.acceptProposedAction()
            self.open_path(urls[0].toLocalFile())

    def open_path(self,path,*,previous=None):
        try:
            path=Path(path)
            if path.is_dir():
                if not any(p.is_file() and p.suffix.lower()==".pyflash" for p in path.iterdir()):
                    from .project_builder import Builder
                    if not any(p.suffix.lower()==".csv" for p in path.iterdir()) or any(
                            p.suffix.lower() in (".tif",".tiff") for p in path.rglob("*")):
                        self.builder=Builder(self)
                        self.builder.open()
                        self.builder.add([path])
                        return
                candidates=sorted(p.name for p in path.iterdir() if p.is_file()
                                  and p.suffix.lower() in (".pyflash",".csv",".tif",".tiff"))
                if not candidates:
                    raise ValueError("Choose a folder containing a .pyflash project, CSV sample sheet or TIFF.")
                candidates.sort(key=lambda f:Path(f).suffix.lower()!=".pyflash")
                name=candidates[0]
                if len(candidates)>1:
                    name,ok=W.QInputDialog.getItem(self,"Open project","Choose a file",candidates,0,False)
                    if not ok:
                        return
                path=path/name
            ext=path.suffix.lower()
            if ext==".pyflash":
                project=Project.load(path)
            elif ext==".csv":
                project=Project(read_manifest(path,channels=None),{"method":"otsu","centroid_roi":True})
            elif ext in (".tif",".tiff"):
                subject,ok=W.QInputDialog.getText(self,"Subject","Subject identifier",text=path.stem)
                if not ok:
                    return
                condition,ok=W.QInputDialog.getText(self,"Condition","Condition",text="Single field")
                if not ok:
                    return
                project=Project([read_tiff(path,subject=subject,condition=condition)],{"method":"otsu","centroid_roi":True})
            else:
                raise ValueError("Open a .pyflash project, CSV sample sheet or TIFF.")
            self.enter(project,path,previous=previous)
        except Exception as exc:
            self.status.setText(f"Project not loaded. {exc}")

    def enter(self,project,path,*,previous=None):
        window=Workspace()
        if project is not None:
            try:
                window.load(project,path.name,root=path.resolve().parent)
                remember(path,project,previous=previous)
                if previous is not None:
                    self.refresh()
            except Exception:
                window.deleteLater()
                raise
        self.workspace=window
        window.show()
        self.hide()

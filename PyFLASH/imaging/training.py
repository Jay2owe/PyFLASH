"""Registry-driven front end to the installed Fiji StarDist3D training workflow."""
import json
import os
from pathlib import Path
import threading

import numpy as np
from qtpy import QtCore as C, QtWidgets as W
from ObjectSegmentation import stardist_bridge as backend
from .editor import button, row, note


class Job(C.QThread):
    progress=C.Signal(str)
    result=C.Signal(object)
    failed=C.Signal(str)

    def __init__(self,action,params,parent):
        super().__init__(parent)
        self.action=action
        self.params=params
        self.cancelled=threading.Event()

    def run(self):
        try:
            self.result.emit(backend.run(self.action,self.params,self.progress.emit,self.cancelled.is_set))
        except Exception as exc:
            self.failed.emit(str(exc))


class Training(W.QDialog):
    selected=C.Signal(str,dict)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.resize(825,730)
        self.setWindowTitle("StarDist3D - train and manage models")
        self.job=None
        self.inputs={}
        self.output_files=None
        root=W.QVBoxLayout(self)
        root.addWidget(note("Paired 3D TIFFs with image, labels, specimen_id and split (train / validation / test)."))
        self.scroll=W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        root.addWidget(self.scroll,1)
        panel=W.QWidget()
        self.form=W.QFormLayout(panel)
        self.scroll.setWidget(panel)
        self.config_path=self.path_row("Configuration JSON","config")
        self.output=self.path_row("Training / evaluation output","folder")
        self.model=self.path_row("3D model folder (load / fine-tune)","folder")
        buttons=W.QGridLayout()
        root.addLayout(buttons)
        self.actions=[]
        for i,(label,action) in enumerate([
            ("Load settings","load"),("Save settings","save"),("Create example","example"),
            ("Validate data","validate"),("Train","train"),("Resume","resume"),
            ("Fine-tune","fine_tune"),("Evaluate test","evaluate"),("Review TIFFs","review"),
            ("Use model","model_info"),("Download demo","demo_model"),("Locate plugin...","locate")]):
            control=button(label,lambda a=action:self.start(a),action=="train")
            buttons.addWidget(control,i//4,i%4)
            self.actions.append(control)
        self.stop=button("Cancel running action",self.cancel)
        self.stop.setEnabled(False)
        root.addWidget(self.stop)
        self.log=W.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(200)
        self.log.setMaximumHeight(125)
        root.addWidget(self.log)
        self.populate()

    def populate(self):
        try:
            options=backend.registry()["options"]
        except Exception as exc:
            self.log.appendPlainText(str(exc))
            return
        while self.form.rowCount()>3:
            self.form.removeRow(3)
        self.inputs.clear()
        for item in options:
            key=item["key"]
            box=self.path_row(item["label"],"manifest" if key=="data.manifest" else None)
            box.setToolTip(item["help"])
            self.inputs[key]=box,item
        self.fill({})

    def path_row(self,title,kind):
        field=W.QLineEdit()
        def browse():
            if kind=="folder":
                value=W.QFileDialog.getExistingDirectory(self,title,field.text())
            else:
                ext="Settings (*.json)" if kind=="config" else "Annotated pairs (*.csv)"
                value=W.QFileDialog.getOpenFileName(self,title,field.text(),ext)[0]
            if value:
                field.setText(value)
        self.form.addRow(title,row(field,button("Browse",browse)) if kind else field)
        return field

    def fill(self,config):
        for key,(box,item) in self.inputs.items():
            section,name=key.split(".")
            value=config.get(section,{}).get(name,item["default"])
            box.setText(value if item["kind"]=="text" else json.dumps(value))

    def config(self):
        config={"schema_version":1}
        for key,(box,item) in self.inputs.items():
            group,name=key.split(".")
            text=box.text().strip()
            try:
                value=text if item["kind"]=="text" else json.loads(text)
            except ValueError:
                raise ValueError(f"Check {item['label']}") from None
            if key=="data.manifest" and value and not Path(value).is_absolute():
                value=str((Path(self.config_path.text()).parent/value).resolve())
            config.setdefault(group,{})[name]=value
        return config

    def start(self,action):
        try:
            if self.job is not None:
                return
            if action=="locate":
                path=W.QFileDialog.getOpenFileName(self,"Choose a trusted plugin JAR or oc3d_stardist3d registry",
                                                 "","StarDist3D (*.jar registry.json)")[0]
                if path:
                    source=Path(path)
                    os.environ["PYFLASH_STARDIST3D_HOME"]=str(source if source.suffix==".jar" else source.parent.parent)
                    self.populate()
                return
            if not self.inputs:
                raise ValueError("Locate the installed StarDist3D plugin first.")
            if action=="load":
                config=json.loads(Path(self.config_path.text()).read_text(encoding="utf-8-sig"))
                if config.get("schema_version",1)!=1:
                    raise ValueError("Unsupported settings version")
                self.fill(config)
                return
            if action=="save":
                name=W.QFileDialog.getSaveFileName(self,"Save new settings","training.json","Settings (*.json)")[0]
                if name:
                    data=json.dumps(self.config(),indent=2,allow_nan=False)
                    with Path(name).open("x",encoding="utf8") as out:
                        out.write(data)
                    self.config_path.setText(name)
                return
            if action=="review":
                self.review()
                return
            params={}
            if action not in ("model_info","demo_model","example"):
                params["config"]=self.config()
            if action not in ("model_info","validate"):
                if not self.output.text().strip():
                    raise ValueError("Choose a new output folder.")
                params["output"]=str(Path(self.output.text()).resolve())
            if action in ("model_info","evaluate","fine_tune"):
                if not self.model.text().strip():
                    raise ValueError("Choose a StarDist3D model folder.")
                params["fine_tune" if action=="fine_tune" else "model"]=str(Path(self.model.text()).resolve())
            if action=="evaluate":
                params["split"]="test"
            if action=="resume":
                params["resume"]=True
            worker=Job("train" if action in ("fine_tune","resume") else action,params,self)
            worker.progress.connect(self.log.appendPlainText)
            worker.failed.connect(self.log.appendPlainText)
            worker.result.connect(self.finished_action)
            worker.finished.connect(self.unlock)
            self.job=worker
            self.scroll.setEnabled(False)
            self.stop.setEnabled(True)
            for control in self.actions:
                control.setEnabled(False)
            self.log.appendPlainText(f"Starting {action}")
            worker.start()
        except Exception as exc:
            self.log.appendPlainText(str(exc))

    def finished_action(self,result):
        try:
            if "model" in result:
                self.model.setText(result["model"])
            if self.job.action=="model_info":
                self.selected.emit(result["model"],result.get("metadata") or {})
            if self.job.action=="example":
                self.config_path.setText(result["config"])
                self.fill(json.loads(Path(result["config"]).read_text(encoding="utf8")))
            if "output" in result:
                self.output_files=Path(result["output"])
            self.log.appendPlainText(result.get("answer","Model selected."))
        except Exception as exc:
            self.log.appendPlainText(str(exc))

    def unlock(self):
        self.job.deleteLater()
        self.job=None
        self.scroll.setEnabled(True)
        self.stop.setEnabled(False)
        for control in self.actions:
            control.setEnabled(True)

    def cancel(self):
        if self.job is not None:
            self.job.cancelled.set()
            self.log.appendPlainText("Cancelling after the current pass. Completed checkpoints are retained.")

    def reject(self):
        if self.job is None:
            super().reject()
        else:
            self.cancel()

    def closeEvent(self,event):
        if self.job is not None:
            self.cancel()
            event.ignore()
        else:
            super().closeEvent(event)

    def review(self):
        import tifffile
        from .desktop import Canvas, _scaled
        if not self.output_files and not self.output.text().strip():
            raise ValueError("Choose a training or evaluation output folder.")
        folder=self.output_files or Path(self.output.text())
        paths=sorted(folder.glob("*.tif"))
        if not paths:
            raise ValueError("Train or evaluate first to create review TIFFs.")
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Review TIFFs")
        layout=W.QVBoxLayout(dialog)
        group=W.QHBoxLayout()
        layout.addLayout(group,1)
        planes=[]
        for path in paths:
            stack=tifffile.imread(path)
            if stack.ndim!=3:
                continue
            box=W.QVBoxLayout()
            box.addWidget(note(path.name))
            view=Canvas()
            planes.append((stack,view))
            box.addWidget(view,1)
            group.addLayout(box)
        if not planes:
            raise ValueError("No 3D review stacks found.")
        slider=W.QSlider(C.Qt.Horizontal)
        slider.setRange(1,min(len(stack) for stack,_ in planes))
        def display(z):
            for stack,view in planes:
                view.display(255*np.repeat(_scaled(stack[z-1])[...,None],3,axis=2))
        slider.valueChanged.connect(display)
        layout.addWidget(slider)
        display(1)
        dialog.resize(940,560)
        dialog.exec()

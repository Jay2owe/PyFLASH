"""Unapplied Set Up Configuration values, separate from the saved project."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

from qtpy import QtCore as Q, QtWidgets as W
from .editor import button, heading, note


def draft_file(window):
    """A user-local draft for this exact input revision. No source pixels are stored."""
    source=getattr(window,"setup_source",None)
    if not source or not source.is_file():
        return None
    stat=source.stat()
    identity=[str(source.resolve()),stat.st_size,stat.st_mtime_ns,
              [[f.condition,f.subject,f.image,[(k,list(v.shape)) for k,v in f.channels.items()]]
               for f in window.fields]]
    key=hashlib.sha256(json.dumps(identity,default=str).encode()).hexdigest()
    root=Q.QStandardPaths.writableLocation(Q.QStandardPaths.GenericDataLocation)
    return Path(root)/"PyFLASH"/"Setup drafts"/(key+".json") if root else None


def write_draft(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    target=Q.QSaveFile(str(path))
    raw=text.encode("utf8")
    if not target.open(Q.QIODevice.WriteOnly):
        raise OSError(target.errorString())
    if target.write(raw)!=len(raw) or not target.commit():
        target.cancelWriting()
        raise OSError(target.errorString())
    if path.read_bytes()!=raw:
        raise OSError("The saved draft could not be verified.")


class SetupDraft:
    def init_draft(self):
        self.prompt=None
        self.saved_text=None
        self.review_picks=None
        self.draft_path=None
        try:
            self.draft_path=draft_file(self.w)
            self.saved_text=self.read_draft()
            if self.saved_text:
                data=json.loads(self.saved_text)
                if data.get("version")!=1 or data["step"] not in range(len(self.titles)):
                    raise ValueError("Unsupported setup draft.")
                self.saved_data=data
                Q.QTimer.singleShot(0,self.offer_resume)
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
            self.saved_text=None
            self.error.setText(f"Could not open the setup draft. {exc}")

    def read_draft(self):
        if self.draft_path is None:
            return getattr(self.w,"setup_draft",None)
        try:
            return self.draft_path.read_text("utf8")
        except FileNotFoundError:
            return None

    def persist(self,text):
        if self.draft_path and draft_file(self.w)!=self.draft_path:
            raise ValueError('The source changed. Reopen the project before saving setup.')
        if self.read_draft()!=self.saved_text:
            raise ValueError("Another window changed this draft. Reopen setup to see the current version.")
        if self.draft_path is None:
            self.w.setup_draft=text
        elif text is not None:
            write_draft(self.draft_path,text)
        elif self.saved_text:
            self.draft_path.unlink()
        self.saved_text=text

    def checkpoint(self):
        self.mapping()
        step=self.pages.currentIndex()
        if step>=2 and self.mode.currentIndex()==0 and not self.images.selectedIndexes() and (
                self.contrast.isChecked() or self.detect.isChecked()):
            raise ValueError("Select at least one image for quality control.")
        if any(self.bounds(j)[0]>self.bounds(j)[1] for j in range(len(self.fields))):
            raise ValueError("First slice must be at or before the last slice.")
        if step>=4:
            self.draft()
        return dict(version=1,step=step,updated=datetime.now().strftime("%Y-%m-%d %H:%M"),
                    names=[box.text() for box in self.names],colors=[box.currentText() for box in self.colors],
                    ranges=[[a.value(),b.value()] for a,b in self.ranges],
                    windows=[[a.value(),b.value()] for a,b in self.windows],
                    limit=self.limit.isChecked(),contrast=self.contrast.isChecked(),detect=self.detect.isChecked(),
                    mode=self.mode.currentIndex(),count=self.count.value(),
                    manual=[idx.row() for idx in self.images.selectedIndexes()],
                    stack=self.stack.currentIndex(),slice=self.slice.value(),
                    picks=self.review_picks or [self.image.itemData(i) for i in range(self.image.count())],
                    image=self.image.currentIndex(),channel=self.channel.currentIndex(),z=self.z.value(),
                    cut=self.cut.value(),size=self.size.value(),
                    method=self.w.method.currentText(),detection=self.w.detection.currentText())

    def restore_checkpoint(self,data):
        if (data["method"]!=self.w.method.currentText() or data["detection"]!=self.w.detection.currentText()
                or len(data["windows"])!=len(self.fields) or len(data["names"])!=len(self.keys)):
            raise ValueError("Restore the original detection method and channel before resuming.")
        for box,value in zip(self.names,data["names"],strict=True):
            box.setText(value)
        for box,value in zip(self.colors,data["colors"],strict=True):
            box.setCurrentText(value)
        for key,controls in (("windows",self.windows),("ranges",self.ranges)):
            for (a,b),(lo,hi) in zip(controls,data[key],strict=True):
                a.setValue(lo)
                b.setValue(hi)
        for key in ("contrast","detect","limit"):
            getattr(self,key).setChecked(data[key])
        self.images.clearSelection()
        for i in data["manual"]:
            self.images.item(i).setSelected(True)
        self.mode.setCurrentIndex(data["mode"])
        self.count.setValue(data["count"])
        self.stack.setCurrentIndex(data["stack"])
        self.cut.setValue(data["cut"])
        self.size.setValue(data["size"])
        self.show_step(data["step"],picks=data["picks"])
        if data["step"]==3:
            self.slice.setValue(data["slice"])
        elif data["step"]==4:
            self.image.setCurrentIndex(data["image"])
            self.channel.setCurrentIndex(data["channel"])
            self.z.setValue(data["z"])

    def ask(self,title,body,choices,default):
        dialog=W.QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setMinimumWidth(480)
        box=W.QVBoxLayout(dialog)
        box.addWidget(heading(title))
        box.addWidget(note(body))
        actions=W.QHBoxLayout()
        box.addLayout(actions)
        def choose(action):
            dialog.accept()
            try:
                action()
            except (OSError,TypeError,KeyError,IndexError,AttributeError,ValueError) as exc:
                self.error.setText(str(exc))
        for label,action in choices:
            b=button(label,lambda checked=False,fn=action:choose(fn),label==default)
            b.setAutoDefault(False)
            actions.addWidget(b)
            if label==default:
                b.setDefault(True)
                b.setFocus()
        self.prompt=dialog
        dialog.open()
        return dialog

    def offer_resume(self):
        if not self.isVisible():
            return
        data=self.saved_data
        text=f"Unfinished setup   ·   {self.titles[data['step']]}\nLast update   {data.get('updated','Unknown')}"
        def confirm():
            prompt=self.ask("Start over?",text+"\nDiscard these unapplied settings?",
                            [("Keep Draft",self.offer_resume),("Start Over",lambda:self.persist(None))],"Keep Draft")
            prompt.rejected.connect(self.offer_resume)
        dialog=self.ask("Resume previous Set Up Configuration?",text,
                        [("Start Over",confirm),("Cancel",self.exit_setup),
                         ("Resume",lambda:self.restore_checkpoint(data))],"Resume")
        dialog.rejected.connect(self.exit_setup)

    def exit_setup(self):
        super().reject()

    def closeEvent(self,event):
        event.ignore()
        self.reject()

    def reject(self):
        if self.prompt and self.prompt.isVisible():
            return
        def save():
            self.persist(json.dumps(self.checkpoint(),allow_nan=False))
            self.exit_setup()
        def discard():
            self.persist(None)
            self.exit_setup()
        location=("Reopen setup for this project to resume on this computer." if self.draft_path else
                  "This draft lasts until you close this workspace or load another project.")
        self.ask("Leave Set Up Configuration?",self.titles[self.pages.currentIndex()]+"\n"+location,
                 [("Discard Draft && Exit",discard),("Keep Working",lambda:None),
                  ("Save && Exit",save)],"Keep Working")

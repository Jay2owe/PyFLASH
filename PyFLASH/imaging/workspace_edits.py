"""Keep project edits separate from transient previews and view navigation."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor

_writer=ThreadPoolExecutor(max_workers=1,thread_name_prefix='project-recovery')
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from qtpy import QtCore as Q, QtGui as G, QtWidgets as W

from .execution import signature
from .project import Project


def recovery_folder():
    return Path(Q.QStandardPaths.writableLocation(Q.QStandardPaths.GenericDataLocation))/"PyFLASH"/"Recovery"


class WorkspaceEdits:
    def setup_edits(self,bar):
        self.history=deque(maxlen=32)
        self.cursor=-1
        self.restoring=False
        self.stale=False
        self.recovery_file=None
        self.draft_timer=Q.QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.timeout.connect(self.queue_draft)
        self.pending_draft=None
        self.draft_poll=Q.QTimer(self)
        self.draft_poll.timeout.connect(self.finish_draft)
        self.edit_button=W.QPushButton("Edit")
        self.edit_menu=menu=W.QMenu(self)
        self.edit_button.setMenu(menu)
        bar.addWidget(self.edit_button)
        self.undo_action=menu.addAction("Undo")
        self.redo_action=menu.addAction("Redo")
        for action,shortcut,delta in ((self.undo_action,G.QKeySequence.Undo,-1),
                                      (self.redo_action,G.QKeySequence.Redo,1)):
            action.setShortcuts(shortcut)
            action.triggered.connect(lambda checked=False,d=delta:self.restore_edit(d))
            self.addAction(action)
        menu.addAction("Save snapshot and view Python code…",self.show_python)
        self.recover_menu=menu.addMenu("Recover project")
        menu.aboutToShow.connect(self.find_drafts)
        guide=menu.addAction("Guide for this step",self.step_guide)
        guide.setShortcut("F1")
        self.addAction(guide)
        self.progress_line=W.QLabel()
        self.progress_line.setObjectName("status")
        self.progress_line.setMinimumWidth(1)
        self.progress_line.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)

    def step_guide(self):
        topic=("configure-channels-and-slices","use-the-standalone-macrobuilder",
               "choose-a-trained-detector-in-pyflash" if self.method.currentIndex()>=8 else "prepare-and-count",
               "correct-a-label","read-and-save-results")[self.stage]
        G.QDesktopServices.openUrl(Q.QUrl("https://pyflash.readthedocs.io/en/latest/imaging-desktop/#"+topic))

    def show_python(self):
        filename=W.QFileDialog.getSaveFileName(self,"Save a new snapshot for Python","analysis.pyflash",
                                               "Project (*.pyflash)")[0]
        if not filename:
            return
        try:
            project=self.reviewed()
            project.save(filename)
        except Exception as exc:
            self.fail(exc)
            return
        dialog=self.python_view=W.QDialog(self)
        dialog.setWindowTitle("Run the saved analysis in Python")
        layout=W.QVBoxLayout(dialog)
        code=project.replay_script(str(Path(filename).resolve()))
        text=W.QPlainTextEdit(code)
        text.setReadOnly(True)
        layout.addWidget(text)
        copy=W.QPushButton("Copy Python code")
        copy.clicked.connect(lambda:W.QApplication.clipboard().setText(code))
        layout.addWidget(copy)
        dialog.resize(630,260)
        dialog.show()

    def workflow_status(self):
        n=len(self.fields)
        result=self.run_result
        done=result is not None
        active=self.pipeline.selected()
        pending="Settings changed · measure again" if self.stale else "Ready to measure"
        if not active:
            pending="Choose a measurement in Pipeline"
        elif self.stage==4 and done:
            pending="Results ready"
        elif done:
            pending="Measured · review or export"
        elif self.preview_result is not None:
            pending="Preview only · measure all fields"
        filters=len(self.editor.recipe.steps)
        method="Intensity" if self.intensity_only() else self.method.currentText()
        if self.threshold.isEnabled() and not self.intensity_only():
            method+=f" at {self.threshold.value():g}"
        details=f"{n} fields  /  {filters} filters  /  {method}  /  {self.signal.currentText()}"
        self.workflow_text=f"{pending}    ·    {details}"
        self.progress_line.setToolTip(self.workflow_text)
        self.fit_status()
        for i,btn in enumerate(self.nav):
            state=("No images" if i==0 and not n else
                   "Not selected in Pipeline" if i in (1,2) and not btn.isEnabled() else
                   "Measure first" if i in (3,4) and not done and not self.stale else
                   "Area preview" if i==2 and self.preview_result is not None and self.preview_bounds else
                   "Loaded" if i==0 else
                   "Applied" if i==1 and filters else "Optional" if i==1 else
                   "Current" if done else "Out of date" if self.stale else "Pending")
            btn.setToolTip(f"{self.stages[i]} · {state}\n{details}")

    def fit_status(self):
        if hasattr(self,"workflow_text"):
            self.progress_line.setText(self.progress_line.fontMetrics().elidedText(
                self.workflow_text,Q.Qt.ElideRight,max(100,self.progress_line.width())))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_status()

    def remember_edit(self):
        if self.restoring or self.busy:
            return
        self.workflow_status()
        try:
            project=self.project()
        except (KeyError,ValueError,IndexError):
            return
        # Share source arrays. Only mutable analysis options belong in the undo stack.
        snapshot=replace(project, settings=deepcopy(project.settings),
                         region_sets=deepcopy(project.region_sets),intensity=deepcopy(project.intensity),
                         landmarks=deepcopy(project.landmarks),aggregation=deepcopy(project.aggregation))
        key=signature((snapshot.settings,snapshot.region_sets,snapshot.intensity,snapshot.landmarks,
                       snapshot.aggregation,sorted(self.pipeline.selected()),self.excluded))
        if self.history and self.history[self.cursor][0]==key:
            return
        while len(self.history)>self.cursor+1:
            self.history.pop()
        self.history.append((key,snapshot,deepcopy(self.excluded),self.pipeline.selected()))
        self.cursor=len(self.history)-1
        self.update_edits()
        if self.cursor:
            self.draft_timer.start(1500)

    def update_edits(self):
        self.undo_action.setEnabled(self.cursor>0)
        self.redo_action.setEnabled(self.cursor+1<len(self.history))

    def restore_edit(self,delta):
        index=self.cursor+delta
        if not 0<=index<len(self.history):
            return
        _,project,excluded,active=self.history[index]
        stage=self.stage
        previous=self.run_result
        field=self.field.currentIndex()
        self.restoring=True
        try:
            self.load(project,self.origin.text(),root=self.project_root)
            self.pipeline.set_selection(active)
            self.field.setCurrentIndex(field)
            if previous is not None or excluded:
                self.measure()
                if self.run_result is None:
                    return
                self.excluded=deepcopy(excluded)
            self.goto(stage)
            self.cursor=index
            self.update_edits()
            self.draft_timer.start(1500)
        finally:
            self.restoring=False
            self.workflow_status()

    def queue_draft(self):
        if not self.history:
            return
        if self.pending_draft or self.busy:
            self.draft_timer.start(750)
            return
        try:
            path=recovery_folder()/(uuid4().hex+".pyflash")
            project=self.reviewed() if any(self.excluded.values()) else self.history[self.cursor][1]
            self.pending_draft=(_writer.submit(project.save,path),path)
            self.draft_poll.start(250)
        except Exception as exc:
            self.message(f"Could not save recovery project. {exc}",True)

    def finish_draft(self):
        if not self.pending_draft or not self.pending_draft[0].done():
            return
        job,path=self.pending_draft
        self.pending_draft=None
        self.draft_poll.stop()
        try:
            job.result()
            if self.recovery_file:
                self.recovery_file.unlink(missing_ok=True)
            self.recovery_file=path
        except Exception as exc:
            self.message(f"Could not save recovery project. {exc}",True)

    def save_draft(self):
        if self.busy or not self.history:
            return
        try:
            path=recovery_folder()/(uuid4().hex+".pyflash")
            self.reviewed().save(path)
            self.discard_draft()
            self.recovery_file=path
        except Exception as exc:
            self.message(f"Could not save recovery project. {exc}",True)

    def discard_draft(self):
        self.draft_timer.stop()
        self.draft_poll.stop()
        if self.pending_draft:
            job,path=self.pending_draft
            self.pending_draft=None
            if not job.cancel():
                job.add_done_callback(lambda done:path.unlink(missing_ok=True) if not done.exception() else None)
        if self.recovery_file:
            self.recovery_file.unlink(missing_ok=True)
            self.recovery_file=None

    def find_drafts(self):
        from datetime import datetime
        menu=self.recover_menu
        menu.clear()
        for path in recovery_folder().glob("*.pyflash"):
            if path==self.recovery_file:
                continue
            stamp=datetime.fromtimestamp(path.stat().st_mtime).strftime("%d %b %H:%M:%S")
            action=menu.addAction(stamp)
            action.triggered.connect(lambda checked=False,p=path:self.recover(p))
        if not menu.actions():
            menu.addAction("No interrupted projects").setEnabled(False)

    def recover(self,path):
        try:
            project=Project.load(path)
            other=type(self)()
            other.load(project,"Recovered project")
            other.show()
            self.recovered=other
        except Exception as exc:
            self.fail(exc)

    def closeEvent(self,event):
        self.discard_draft()
        super().closeEvent(event)

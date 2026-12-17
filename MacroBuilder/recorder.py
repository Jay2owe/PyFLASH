"""Record native filter actions against an independent sample."""
from qtpy import QtCore as C, QtWidgets as W
from .live import FijiCapture
from .desktop import Studio
from .commands import COMMANDS
from .editor import button, row, note
from .macro import Macro


class Recorder(Studio):
    def __init__(self, image, seed):
        super().__init__(image, embedded=True, managed=True)
        self.setWindowTitle("Macro Recorder")
        self.chain_scroll.hide()
        self.actions.hide()
        self.prefix.parentWidget().hide()
        self.variation_actions.hide()
        self.full.setChecked(True)
        self.script=W.QPlainTextEdit()
        self.script.setReadOnly(True)
        self.script.setMaximumHeight(108)
        self.summary=note("")
        self.splitter=self.chain_scroll.parentWidget()
        self.filters=self.splitter.widget(2)
        self.incoming=W.QPlainTextEdit()
        self.incoming.setReadOnly(True)
        self.incoming.setPlaceholderText("Waiting for new Fiji commands...")
        self.splitter.addWidget(self.incoming)
        self.incoming.hide()
        self.setStyleSheet(self.styleSheet()+"QPushButton:disabled {background:#eeeeee;color:#777;border-color:#ddd;}")
        self.seed=seed
        self.live=None
        self.problem=False
        self.poller=C.QTimer(self)
        self.poller.setInterval(300)
        self.poller.timeout.connect(self.poll_fiji)
        self.instructions="Apply filters here or connect to Fiji. Preview replays the steps on a copy."
        self.notice=note(self.instructions)
        self.connected=button("Connect Fiji",self.toggle_fiji)
        self.connected.setMaximumWidth(132)
        self.sample=button("Open sample",self.open_sample)
        self.sample.setMaximumWidth(114)
        self.layout().insertWidget(0,row(self.notice,self.sample,self.connected))
        self.path=W.QLineEdit()
        self.path.setReadOnly(True)
        self.link=row(self.path,button("Copy path",lambda:W.QApplication.clipboard().setText(self.path.text())))
        self.link.hide()
        self.layout().insertWidget(2,self.summary)
        self.layout().insertWidget(3,self.script)
        self.use=button("Use this filter",self.apply,True)
        self.layout().insertWidget(1,self.link)
        edits=row(button("Start over",self.reset),button("Clear all",lambda:self.editor.set_recipe(Macro())),
                  button("Undo",self.editor.undo),button("Redo",self.editor.redo))
        self.locked=[edits,self.sample,self.editor,self.undo_key,self.redo_key]
        self.layout().addWidget(row(edits,button("?",self.help),button("Cancel",self.close),
                                    button("Preview",self.process),self.use))
        for control in self.editor.findChildren(W.QPushButton):
            if control.text()=="Add step":
                control.setText("Apply and record")
            elif control.text()=="Replace selected":
                control.hide()
        self.editor.changed.connect(self.recorded)
        self.editor.set_recipe(seed,reset=True)
        self.recorded()
        self.resize(850,765)

    def open_sample(self):
        previous=self.input
        self.open_file()
        if self.input is not previous:
            self.recorded()

    def toggle_fiji(self):
        if self.live is None:
            try:
                self.live=FijiCapture(self.editor.recipe)
            except OSError as exc:
                self.notice.setText(str(exc))
                return
            self.sizes=self.splitter.sizes()
            self.history=self.editor.history.copy()
            self.incoming.clear()
            self.filters.hide()
            self.incoming.show()
            self.splitter.setSizes([self.sizes[0],0,0,self.sizes[2]])
            self.path.setText(str(self.live.script))
            self.connected.setText("Stop Fiji")
            self.link.show()
            self.path.setFocus()
            self.path.selectAll()
            self.notice.setText("Open Fiji's Recorder in Macro mode. Open the file below in Fiji and press Run.")
            self.use.setEnabled(False)
            for widget in self.locked:
                widget.setEnabled(False)
            self.poller.start()
        elif self.live.last is None or self.problem or (self.live.folder/"stop").exists():
            self.disconnect_fiji()
        else:
            (self.live.folder/"stop").touch()
            self.notice.setText("Finishing the recording. Click Stop Fiji again to disconnect immediately.")

    def poll_fiji(self):
        try:
            done=(self.live.folder/"done").exists()
            recipe=self.live.poll()
            if self.live.last is not None:
                self.link.hide()
            if recipe is not None:
                self.incoming.setPlainText(self.live.last)
                self.problem=False
                self.editor.set_recipe(recipe,reset=True)
                self.notice.setText("Connected. Apply filters in Fiji, then choose Stop Fiji before saving.")
            if done:
                self.disconnect_fiji()
        except (ValueError,TypeError,KeyError,OverflowError) as exc:
            self.incoming.setPlainText(self.live.received)
            self.problem=True
            self.notice.setText(f"{exc} Stop Fiji to keep only the last valid preview.")
        except (OSError,RuntimeError) as exc:
            self.disconnect_fiji()
            self.notice.setText(str(exc))

    def disconnect_fiji(self):
        self.poller.stop()
        live,self.live=self.live,None
        if live is None:
            return
        message="Disconnected. Review the last valid preview." if self.problem else self.instructions
        try:
            live.close()
        except OSError as exc:
            message=f"Could not remove the temporary connection files: {exc}"
        self.link.hide()
        self.incoming.hide()
        self.filters.show()
        self.splitter.setSizes(self.sizes)
        self.editor.history[:]=self.history
        self.connected.setText("Connect Fiji")
        for widget in self.locked:
            widget.setEnabled(True)
        if self.editor.recipe is not live.base:
            self.editor.history.append(live.base)
        self.notice.setText(message)
        self.problem=False
        self.recorded()

    def closeEvent(self,event):
        self.disconnect_fiji()
        super().closeEvent(event)

    def keyPressEvent(self,event):
        if self.live is None:
            super().keyPressEvent(event)

    def help(self):
        W.QMessageBox.information(self,"Macro Recorder",
            "Start over removes the new steps. Clear all also removes the starting filter from this draft. "
            "Cancel leaves the home screen unchanged.\n\n"
            "Connect Fiji reads only new commands from an open Fiji Recorder. Run the temporary Groovy "
            "script once in Fiji. Use a copy of your sample there. Python previews the commands on its own "
            "image. Stop Fiji ends the connection and keeps the last supported steps.")

    def recorded(self):
        recipe=self.editor.recipe
        self.process()
        self.use.setEnabled(self.live is None and bool(recipe.steps) and self.output is not None
                            and recipe.to_dict()!=self.seed.to_dict())
        previous=self.seed.to_dict()["steps"]
        steps=recipe.to_dict()
        kept=bool(previous) and steps["steps"][:len(previous)]==previous
        if kept:
            steps["steps"]=steps["steps"][len(previous):]
        new=Macro.from_dict(steps)
        names=[COMMANDS[s.name].title if s.branch is None else f"{s.name.title()} {s.channel}"
               for s in new.steps]
        noun="step" if len(previous)==1 else "steps"
        prefix=f"Keeping {len(previous)} starting {noun}. " if kept else ""
        self.summary.setText(prefix+"Recorded so far: "+(" → ".join(names) or "nothing yet."))
        self.script.setPlainText(new.to_python() if new.steps else "")
        self.script.verticalScrollBar().setValue(self.script.verticalScrollBar().maximum())

    def reset(self):
        self.editor.set_recipe(self.seed)

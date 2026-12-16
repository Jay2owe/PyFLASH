"""Record native filter actions against an independent sample."""
from qtpy import QtWidgets as W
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
        self.layout().insertWidget(0,note(
            "Record on a copy of the selected image. Choose a filter, adjust its settings and click Apply and record. "
            "Preview replays the recording from the original image."))
        self.layout().insertWidget(2,self.summary)
        self.layout().insertWidget(3,self.script)
        self.use=button("Use this filter",self.apply,True)
        self.layout().addWidget(row(button("Start over",self.reset),button("Undo",self.editor.undo),
                                    button("Redo",self.editor.redo),button("?",self.help),
                                    button("Cancel",self.close),button("Preview",self.process),self.use))
        for control in self.editor.findChildren(W.QPushButton):
            if control.text()=="Add step":
                control.setText("Apply and record")
            elif control.text()=="Replace selected":
                control.hide()
        self.editor.changed.connect(self.recorded)
        self.editor.set_recipe(seed,reset=True)
        self.recorded()
        self.resize(850,765)

    def help(self):
        W.QMessageBox.information(self,"Macro Recorder",
            "The top image is the original sample. The bottom image shows the recorded steps. "
            "Only actions in this window are captured. To reuse commands recorded in Fiji, "
            "load a supported .ijm file from Macro Builder.")

    def recorded(self):
        recipe=self.editor.recipe
        self.process()
        self.use.setEnabled(bool(recipe.steps) and self.output is not None)
        names=[COMMANDS[s.name].title if s.branch is None else f"{s.name.title()} {s.channel}"
               for s in recipe.steps]
        self.summary.setText("Recorded so far: "+(" → ".join(names) or "nothing yet."))
        self.script.setPlainText(recipe.to_python() if recipe.steps else "")
        self.script.verticalScrollBar().setValue(self.script.verticalScrollBar().maximum())

    def reset(self):
        self.editor.set_recipe(Macro())

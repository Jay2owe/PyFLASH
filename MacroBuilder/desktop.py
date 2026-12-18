"""Standalone visual image recipe editor."""
from pathlib import Path
from qtpy import QtWidgets as W, QtCore as C, QtGui as G
from . import demo_data, read_image, run_pipeline, Macro
from .editor import MacroEditor, button, row, note
from .operation import perform
from .display import DisplayDialog, LargeView, paint_image, read_luts
from .image_selection import ImageSelection, FILTER

_windows=set()


class Studio(W.QWidget,ImageSelection):
    applied=C.Signal()

    def __init__(self,image=None,*,embedded=False,managed=False):
        super().__init__()
        self.setWindowTitle("Filter Builder")
        self.resize(1220,790)
        self.setMinimumSize(760,510)
        self.setStyleSheet("""
        QWidget { color:#212121; font-family:'Segoe UI'; font-size:12px; }
        Studio { background:#f5f5f5; }
        QPushButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,QListWidget {
          background:white; border:1px solid #c3c8cd; border-radius:3px; padding:4px; }
        QPushButton:hover { background:#f0f5fc; }
        QPushButton[primary=true],QPushButton:checked {
          background:#ebf8ef; color:#25673e; border:1px solid #6fad82; }
        QListWidget::item {padding:6px;}
        QListWidget::item:selected {background:#deefe7;color:#212121;}
        QLabel[heading=true] {font-size:15px;font-weight:600;color:#37474f;}
        QScrollArea { border:none; }""")
        root=W.QVBoxLayout(self)
        outer=W.QSplitter(C.Qt.Horizontal)
        outer.setChildrenCollapsible(False)
        root.addWidget(outer,1)
        previews=W.QWidget()
        left=W.QVBoxLayout(previews)
        left.setContentsMargins(0,0,4,0)
        outer.addWidget(previews)
        self.name=note("")
        if embedded:
            left.addWidget(self.name)
        else:
            left.addWidget(row(self.name,button("Open image",self.open_file),button("Practice",lambda:self.load(None))))
        self.raw,self.result=W.QLabel(),W.QLabel()
        for view in (self.raw,self.result):
            view.setAlignment(C.Qt.AlignCenter)
            view.setMinimumSize(60,60)
            view.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Ignored)
            view.setStyleSheet("background:black;")
        left.addWidget(self.raw,1)
        self.slice=W.QSlider(C.Qt.Horizontal)
        self.depth=note("")
        left.addWidget(row(self.depth,self.slice))
        self.prefix=button("Preview to selected point",lambda:self.preview(True))
        self.prefix.setCheckable(True)
        self.full=button("Preview full filter",lambda:self.preview(False))
        self.full.setCheckable(True)
        self.full.setChecked(True)
        left.addWidget(row(self.prefix,self.full))
        self.prefix.setToolTip("Run through the selected step or merge, including nested branches.")
        self.full.setToolTip("Run the entire filter, including all merges.")
        self.enlarged=None
        self.limits=None
        self.lut=button("Grey LUT",self.toggle_lut)
        left.addWidget(row(button("Large view",self.large_view),button("Brightness/Contrast",self.contrast),self.lut))
        left.addWidget(self.result,1)
        self.variation_log=[]
        self.variation_actions=row(button("Create Variations",self.variations),button("Variation Log",self.log))
        left.addWidget(self.variation_actions)
        self.editor=MacroEditor(split=True)
        header=self.editor.pipeline.layout().takeAt(0).widget()
        help_button=button("?",self.builder_help)
        help_button.setAccessibleName("Filter builder help")
        help_button.setFixedWidth(28)
        self.editor.pipeline.layout().insertWidget(0,row(header,help_button))
        self.primary=W.QComboBox()
        self.primary.currentIndexChanged.connect(self.switch_channel)
        if not embedded:
            self.editor.pipeline.layout().insertWidget(1,row(note("Primary channel"),self.primary,button("Add channel",self.add_channel)))
        for pane in (self.editor.pipeline,self.editor):
            scroll=W.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(pane)
            scroll.setMinimumWidth(215)
            outer.addWidget(scroll)
            if pane is self.editor.pipeline:
                self.chain_scroll=scroll
        outer.setSizes([410,430,350])
        outer.splitterMoved.connect(lambda *_:self.draw())
        self.status=note("")
        root.addWidget(self.status)
        if managed:
            self.actions=row(button("Batch TIFF files",self.batch),button("Export processed TIFF",self.export),
                             button("Save Macro",self.apply,True),button("Cancel",self.close))
            root.addWidget(self.actions)
        elif embedded:
            root.addWidget(row(button("Save Macro",self.apply,True),button("Cancel",self.close)))
        else:
            root.addWidget(row(button("Batch TIFF files",self.batch),button("Export processed TIFF",self.export),
                               button("Save Macro",self.editor.save,True),button("Cancel",self.close)))
        self.timer=C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.process)
        self.draft_timer=C.QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.timeout.connect(self.preview_draft)
        self.editor.draft_changed.connect(self.schedule_trial)
        self.editor.command.currentIndexChanged.connect(self.clear_trial)
        self.editor.canvas.pointChanged.connect(self.clear_trial)
        self.editor.recover_groups=self.recover_groups
        self.draft_path=None
        self.editor.changed.connect(self.save_recovery)
        self.help_key=(getattr(G,"QShortcut",None) or W.QShortcut)(G.QKeySequence("F1"),self)
        self.help_key.activated.connect(self.builder_help)
        self.editor.changed.connect(self.draft_timer.stop)
        self.editor.changed.connect(lambda:self.timer.start(100))
        self.editor.error.connect(self.editor_error)
        self.editor.saved.connect(self.status.setText)
        self.editor.canvas.pointChanged.connect(lambda:self.timer.start(100) if self.prefix.isChecked() else None)
        self.editor.canvas.previewRequested.connect(lambda:self.preview(True))
        shortcut=getattr(G,"QShortcut",None) or W.QShortcut
        self.undo_key=shortcut(G.QKeySequence("Ctrl+Z"),self)
        self.undo_key.activated.connect(self.editor.undo)
        self.redo_key=shortcut(G.QKeySequence("Ctrl+Shift+Z"),self)
        self.redo_key.activated.connect(self.editor.redo)
        self.prefix.toggled.connect(lambda checked:self.full.setChecked(not checked))
        self.prefix.toggled.connect(self.process)
        self.slice.valueChanged.connect(self.draw)
        self.editor.set_recipe(Macro().gaussian(sigma=1).threshold(value=65),reset=True)
        self.load(image)

    def save_recovery(self):
        from uuid import uuid4
        from .groups import library
        if not self.editor.history and not self.editor.future:
            return
        try:
            folder=library().parent/"Recovery"
            folder.mkdir(parents=True,exist_ok=True)
            path=folder/(uuid4().hex+".json")
            self.editor.recipe.save(path)
            if self.draft_path:
                self.draft_path.unlink(missing_ok=True)
            self.draft_path=path
        except (OSError,ValueError) as exc:
            self.status.setText(f"Recovery unavailable. {exc}")

    def recover_groups(self,menu):
        from datetime import datetime
        from .groups import library
        drafts=menu.addMenu("Recover recipe")
        for path in (library().parent/"Recovery").glob("*.json"):
            if path!=self.draft_path:
                stamp=datetime.fromtimestamp(path.stat().st_mtime).strftime("%d %b %H:%M:%S")
                item=drafts.addAction(stamp)
                item.triggered.connect(lambda checked=False,p=path:self.recover_recipe(p))
        if not drafts.actions():
            drafts.addAction("No interrupted recipes").setEnabled(False)

    def recover_recipe(self,path):
        try:
            self.editor.set_recipe(Macro.load(path))
        except (OSError,ValueError) as exc:
            self.status.setText(str(exc))

    def closeEvent(self,event):
        if self.draft_path:
            self.draft_path.unlink(missing_ok=True)
            self.draft_path=None
        super().closeEvent(event)

    def builder_help(self):
        W.QMessageBox.information(self,"Filter Builder",
            "Select a filter and click + Add step at the end of a branch. Double-click a step, "
            "change its values in Filters and click Replace selected. Drag a card to the blue line. Press Esc to cancel a move. "
            "Ctrl+Z undoes the last change.\n\n"
            "+ Add parallel branch starts a line beside the selected branch. Double-click its heading "
            "to rename it or its merge to choose the operation and channel. Edit graph lets you reuse "
            "earlier outputs.\n\n"
            "Right-click any card to preview through that point. Large view compares the source and result "
            "at the same depth. Brightness and colour changes affect the display only. "
            "Saving and exporting always use the whole recipe.")

    def keyPressEvent(self,event):
        if event.matches(G.QKeySequence.Undo):
            self.editor.undo()
        elif event.matches(G.QKeySequence.Redo):
            self.editor.redo()
        else:
            super().keyPressEvent(event)

    def apply(self):
        self.prefix.setChecked(False)
        self.process()
        if self.output is not None:
            self.applied.emit()
            self.close()

    def load(self,image):
        a=demo_data() if image is None else read_image(image)
        self.palettes=read_luts(image) if isinstance(image,(str,Path)) else []
        from .units import pixel_sizes
        self.spacing=pixel_sizes(image)
        self.editor.set_spacing(self.spacing)
        self.grey=False
        self.channels={}
        self.variation_log.clear()
        self.editor.set_channels([])
        self.practice=image is None
        self.original=a
        self.input=a
        self.display_range=self.source_range=None
        self.primary.blockSignals(True)
        self.primary.clear()
        self.primary.addItem("@input")
        self.primary.blockSignals(False)
        self.output=None
        self.name.setText("Practice stack" if image is None else Path(image).name if isinstance(image,(str,Path)) else "Array")
        self.slice.setRange(1,1 if a.ndim==2 else len(a))
        self.slice.setValue((self.slice.maximum()+1)//2)
        self.process()

    def open_file(self):
        p=W.QFileDialog.getOpenFileName(self,"Open image or container","",FILTER)[0]
        if p:
            try:
                selected=self.select_image(p)
                if selected is None:
                    return
                array,channels,name=selected
                palettes=read_luts(p)
                self.load(array)
                self.spacing=self.source_spacing
                self.editor.set_spacing(self.spacing)
                self.palettes=palettes
                self.name.setText(name)
                self.channels=channels
                self.primary.addItems(list(channels))
                self.editor.set_channels(channels)
                self.process()
            except Exception as exc:
                self.status.setText(str(exc))

    def add_channel(self):
        p=W.QFileDialog.getOpenFileName(self,"Open aligned channel","",FILTER)[0]
        if p:
            try:
                selected=self.select_image(p)
                if selected is None:
                    return
                a,channels,name=selected
                if len(channels)>1:
                    label,ok=W.QInputDialog.getItem(self,"Select aligned channel",name,list(channels),0,False)
                    if not ok:
                        return
                    a=channels[label]
                if a.shape!=self.input.shape:
                    raise ValueError("Use a channel with the same dimensions")
                key,ok=W.QInputDialog.getText(self,"Branch channel","Name",text=Path(p).stem)
                if ok:
                    if not key.strip() or key in self.channels or key=="@input":
                        raise ValueError("Use a new channel name")
                    self.channels[key]=a
                    self.primary.addItem(key)
                    self.editor.set_channels(self.channels)
                    self.process()
            except Exception as exc:
                self.status.setText(str(exc))

    def switch_channel(self,*_):
        self.input=self.channels.get(self.primary.currentText(),self.original)
        self.display_range=self.source_range=None
        self.process()

    def preview(self,selected):
        self.prefix.setChecked(selected)
        self.full.setChecked(not selected)
        self.process()

    def large_view(self):
        if self.output is None:
            return
        if self.enlarged is None:
            self.enlarged=LargeView(self)
        self.enlarged.show()
        self.enlarged.raise_()
        self.draw()

    def toggle_lut(self):
        self.grey=not self.grey
        self.draw()

    def variations(self):
        from .variations import Variations
        Variations(self).exec()

    def log(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("Variation Log")
        layout=W.QVBoxLayout(dialog)
        text=W.QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText("\n".join(self.variation_log) or "No variations generated.")
        layout.addWidget(text)
        layout.addWidget(button("Close",dialog.accept))
        dialog.exec()

    def contrast(self):
        if self.output is None:
            return
        if self.limits is None:
            self.limits=DisplayDialog(self)
        self.limits.refresh()
        self.limits.show()
        self.limits.raise_()

    def editor_error(self,text):
        self.timer.stop()
        self.draft_timer.stop()
        self.status.setText(text)

    def schedule_trial(self):
        self.timer.stop()
        self.draft_timer.start(150)

    def clear_trial(self,*_):
        self.draft_timer.stop()
        if getattr(self,"trial",False):
            self.timer.start(0)

    def evaluate(self,fn):
        if self.input.nbytes>4*1024**2:
            return perform(self,"Preview filters",fn)
        return fn()

    def preview_draft(self):
        if not hasattr(self,"input"):
            return
        try:
            draft=self.editor.draft_recipe()
            self.timer.stop()
            self.output=self.evaluate(lambda:draft.run(self.input,channels=self.channels))
            self.trial=True
            self.status.setText("Trial preview · choose Add step or Replace selected to keep it. Exports use saved steps.")
            self.draw()
        except Exception as exc:
            self.status.setText(str(exc))

    def process(self,*_):
        self.trial=False
        self.draft_timer.stop()
        try:
            self.timer.stop()
            recipe=self.editor.recipe
            if self.prefix.isChecked():
                path=self.editor.canvas.key
                self.output=self.evaluate(lambda:recipe.preview(self.input,path,channels=self.channels))
                point=".".join(str(i+1) if i>=0 else "input" for i in path)
                title=f"Preview to {point}"
            else:
                self.output=self.evaluate(lambda:recipe.run(self.input,channels=self.channels))
                title=f"Full filter   \u00b7   {len(recipe.steps)} steps"
            self.status.setText(f"{title}   \u00b7   {self.output.dtype}   \u00b7   Range {self.output.min():.4g} to {self.output.max():.4g}\nDisplay limits affect previews only. Export runs every step.")
        except Exception as exc:
            self.output=None
            self.status.setText(str(exc))
        if self.limits is not None and self.limits.isVisible():
            self.limits.refresh()
        self.draw()

    def draw(self,*_):
        if not hasattr(self,"input"):
            return
        k=self.slice.value()
        self.depth.setText(f"Z  {k} / {self.slice.maximum()}")
        self.lut.setText("User LUT" if self.grey else "Grey LUT")
        index=max(0,self.primary.currentIndex()-1)
        self.lut.setEnabled(index<len(self.palettes))
        self.lut.setToolTip("Toggle the original colour lookup table and grey." if self.lut.isEnabled()
                            else "This image has no colour lookup table.")
        palette=self.palettes[index] if self.lut.isEnabled() and not self.grey else None
        views=[(self.raw,self.result)]
        if self.enlarged is not None and self.enlarged.isVisible():
            self.enlarged.sync()
            views.append((self.enlarged.raw,self.enlarged.result))
        for raw,result in views:
            paint_image(raw,self.input,k-1,self.source_range,palette)
            paint_image(result,self.output,k-1,self.display_range,palette)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.draw()

    def export(self):
        self.write(self.input,self.channels)

    def batch(self):
        paths=W.QFileDialog.getOpenFileNames(self,"Select grayscale inputs","","TIFF (*.tif *.tiff)")[0]
        if paths:
            self.write({str(i)+"-"+Path(p).stem:p for i,p in enumerate(paths,1)},None)

    def write(self,source,channels):
        folder=W.QFileDialog.getExistingDirectory(self,"Choose a parent folder")
        if folder:
            name,ok=W.QInputDialog.getText(self,"New output folder","Name",text="Processed images")
            if not ok:
                return
            try:
                if not name.strip() or name in (".","..") or Path(name).name!=name:
                    raise ValueError("Enter a new folder name")
                recipe=self.editor.recipe
                perform(self,"Export processed images",lambda:run_pipeline(source,recipe,channels=channels,output=Path(folder)/name))
                self.status.setText(f"Saved TIFFs and both recipes in {name}")
            except Exception as exc:
                self.status.setText(str(exc))


def launch(image=None):
    app=W.QApplication.instance()
    own=app is None
    app=app or W.QApplication([])
    from .session import Session
    studio=Session(image)
    _windows.add(studio)
    studio.setAttribute(C.Qt.WA_DeleteOnClose)
    studio.destroyed.connect(lambda *_:_windows.discard(studio))
    studio.show()
    return app.exec() if own else studio

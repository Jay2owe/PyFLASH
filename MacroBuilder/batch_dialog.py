"""Run a session recipe on checked files or container series."""
from pathlib import Path

from qtpy import QtCore as C, QtWidgets as W

from . import batch_jobs as jobs
from .editor import button, row


class Worker(C.QThread):
    progress = C.Signal(int, str)

    def __init__(self, parent, function, *args):
        super().__init__(parent)
        self.function, self.args = function, args
        self.error = ""
        self.stopped = False

    def run(self):
        try:
            kwargs = {"cancelled": self.isInterruptionRequested}
            if self.function is jobs.execute:
                kwargs["progress"] = self.progress.emit
            self.result = self.function(*self.args, **kwargs)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
        self.stopped = self.isInterruptionRequested()


class BatchDialog(W.QDialog):
    def __init__(self, home):
        super().__init__(home)
        self.home = home
        self.recipe = home.recipe
        self.job = None
        self.primary = home.primary
        self.setWindowTitle("Run as Batch")
        home.installEventFilter(self)
        self.setAttribute(C.Qt.WA_DeleteOnClose)
        self.resize(880, 670)
        root = W.QVBoxLayout(self)
        settings = W.QGroupBox("Batch input")
        form = W.QFormLayout(settings)
        form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        self.folder_mode = W.QRadioButton("Folder of loose images")
        self.container_mode = W.QRadioButton("Container file")
        self.folder_mode.setChecked(True)
        form.addRow("Run on", row(self.folder_mode, self.container_mode))
        self.folder, self.container, self.output = (W.QLineEdit() for _ in range(3))
        self.choose_folder = button("Choose...", lambda: self.browse(self.folder))
        self.choose_container = button("Choose...", lambda: self.browse(self.container))
        self.choose_output = button("Choose...", lambda: self.browse(self.output))
        form.addRow("Input folder", row(self.folder, self.choose_folder))
        self.pattern = W.QLineEdit(jobs.DEFAULT_PATTERN)
        form.addRow("Filename regex", self.pattern)
        self.recursive = W.QCheckBox("Include subfolders")
        self.recursive.setChecked(True)
        form.addRow("", self.recursive)
        self.preview = button("Preview", self.scan)
        self.all = button("Select all", lambda: self.tick(True))
        self.none = button("Select none", lambda: self.tick(False))
        form.addRow("", row(self.preview, self.all, self.none))
        form.addRow("Container file", row(self.container, self.choose_container))
        self.series = button("List series", self.scan)
        form.addRow("", self.series)
        self.output.setPlaceholderText("New folder for processed images and run log")
        form.addRow("Output folder", row(self.output, self.choose_output))
        root.addWidget(settings)
        group = W.QGroupBox("Batch inputs")
        box = W.QVBoxLayout(group)
        self.table = W.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Run", "Input", "Location", "Type", "Size"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(max(24, self.fontMetrics().height() + 6))
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        for col in (0, 3, 4):
            header.setSectionResizeMode(col, W.QHeaderView.ResizeToContents)
        for col in (1, 2):
            header.setSectionResizeMode(col, W.QHeaderView.Stretch)
        self.table.sortByColumn(1, C.Qt.AscendingOrder)
        box.addWidget(self.table)
        root.addWidget(group, 1)
        self.status = W.QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(C.Qt.PlainText)
        root.addWidget(self.status)
        self.progress = W.QProgressBar()
        root.addWidget(self.progress)
        self.run_button = button("Run", self.start, True)
        self.cancel_button = button("Cancel batch", self.stop)
        self.close_button = button("Close", self.close)
        root.addWidget(row(self.run_button, self.cancel_button, self.close_button))
        for btn in self.findChildren(W.QPushButton):
            btn.setAutoDefault(False)
        self.table.itemChanged.connect(self.controls)
        for field in (self.folder, self.pattern, self.container):
            field.textChanged.connect(self.clear)
        self.folder_mode.toggled.connect(self.clear)
        self.recursive.toggled.connect(self.clear)
        self.output.textChanged.connect(self.controls)
        self.clear()

    def browse(self, field):
        if field is self.container:
            value = W.QFileDialog.getOpenFileName(self, "Choose container file", field.text(),
                "Containers (*.lif *.czi *.nd2 *.oib *.oif *.lsm *.zvi *.ome *.ims *.vsi *.lei *.mvd2 *.mrxs *.svs *.scn *.tif *.tiff);;All files (*)")[0]
        else:
            output = field is self.output
            value = W.QFileDialog.getExistingDirectory(self, "Choose output parent" if output else "Choose input folder")
            if value and output:
                value = str(Path(value) / "Processed images")
        if value:
            field.setText(value)

    def clear(self):
        self.table.setRowCount(0)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.status.setText("Choose an input folder or container, then preview rows.")
        self.controls()

    def selected(self):
        return [self.inputs[cell.data(C.Qt.UserRole)] for cell in
                (self.table.item(i, 0) for i in range(self.table.rowCount()))
                if cell.checkState() == C.Qt.Checked]

    def tick(self, checked):
        with C.QSignalBlocker(self.table):
            for i in range(self.table.rowCount()):
                self.table.item(i, 0).setCheckState(C.Qt.Checked if checked else C.Qt.Unchecked)
        self.controls()

    def controls(self):
        idle = self.job is None
        folder = self.folder_mode.isChecked()
        for w in (self.folder, self.choose_folder, self.pattern, self.recursive, self.preview):
            w.setEnabled(idle and folder)
        for w in (self.container, self.choose_container, self.series):
            w.setEnabled(idle and not folder)
        for w in (self.output, self.choose_output, self.folder_mode, self.container_mode, self.table, self.close_button):
            w.setEnabled(idle)
        for w in (self.all, self.none):
            w.setEnabled(idle and self.table.rowCount() > 0)
        self.cancel_button.setEnabled(not idle)
        self.run_button.setEnabled(bool(idle and self.output.text().strip() and self.selected()))

    def scan(self):
        self.clear()
        container = self.container_mode.isChecked()
        path = (self.container if container else self.folder).text().strip()
        if not path:
            return
        self.progress.setRange(0, 0)
        self.status.setText("Reading inputs...")
        self.launch(jobs.discover, path, container, self.pattern.text(), self.recursive.isChecked())

    def populate(self, inputs):
        self.inputs = inputs
        with C.QSignalBlocker(self.table):
            self.table.setSortingEnabled(False)
            self.table.setRowCount(len(inputs))
            for i, item in enumerate(inputs):
                if item.shape:
                    t, z, c, h, w = item.shape
                    size = f"{w} × {h}   C{c} Z{z} T{t}"
                    location = item.path.name
                    kind = "TIFF series" if item.path.suffix.lower() in jobs.TIFF else "Bio-Formats"
                else:
                    location = "" if item.relative.parent == Path(".") else str(item.relative.parent)
                    kind = item.path.suffix[1:].upper()
                    size = ""
                    try:
                        size = f"{item.path.stat().st_size:,} B"
                    except OSError:
                        pass
                for j, value in enumerate(("", item.label, location, kind, size)):
                    cell = W.QTableWidgetItem(value)
                    cell.setToolTip(str(item.path))
                    if j == 0:
                        cell.setData(C.Qt.UserRole, i)
                        cell.setCheckState(C.Qt.Checked)
                    self.table.setItem(i, j, cell)
            self.table.setSortingEnabled(True)
        self.status.setText(f"{len(inputs)} inputs found. Check the rows to run.")

    def start(self):
        output = Path(self.output.text().strip())
        if output.exists():
            self.status.setText("Output already exists. Choose a new folder.")
            return
        items = self.selected()
        self.progress.setRange(0, len(items))
        self.progress.setValue(0)
        self.status.setText("Starting batch...")
        self.launch(jobs.execute, items, self.recipe, output, self.primary)

    def launch(self, function, *args):
        self.job = Worker(self, function, *args)
        self.job.progress.connect(self.update_progress)
        self.job.finished.connect(self.worker_finished)
        self.controls()
        self.job.start()

    def update_progress(self, done, name):
        self.progress.setValue(done)
        if self.cancel_button.isEnabled():
            self.status.setText(f"{done} of {self.progress.maximum()} completed.  {name}")

    def worker_finished(self):
        job, self.job = self.job, None
        job.deleteLater()
        if job.function is jobs.discover:
            self.clear()
            if job.stopped:
                self.status.setText("Preview cancelled.")
            elif not job.error:
                self.populate(job.result)
        elif not job.error:
            saved, failed = job.result
            state = "Cancelled" if job.stopped else "Complete"
            self.status.setText(f"{state}. Saved {saved} images. {failed} failed. See {jobs.REPORT}.")
            self.home.status.setText(self.status.text())
            self.home.progress.setRange(0, self.progress.maximum())
            self.home.progress.setValue(self.progress.value())
            self.home.progress.setFormat(state)
        if job.error:
            self.status.setText(job.error)
        self.controls()

    def stop(self):
        if self.job is not None:
            self.job.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.status.setText("Cancelling after the current operation...")

    def reject(self):
        if self.job is None:
            super().reject()
        else:
            self.stop()

    def eventFilter(self, watched, event):
        if watched is self.home and event.type() == C.QEvent.Close and self.job is not None:
            self.stop()
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def closeEvent(self, event):
        if self.job is not None:
            self.stop()
            event.ignore()
        else:
            super().closeEvent(event)

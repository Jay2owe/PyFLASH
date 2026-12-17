"""FLASH Excel Summary Export preset picker, condition review and live sheet preview."""
import hashlib
import json
from pathlib import Path
import re
import unicodedata

from qtpy import QtCore as Q, QtWidgets as W

from .editor import button, combo, heading, note, row
from .excel_summary import CHOICES, PRESETS, export_summary, metrics, preset_settings, summary_table
from .intensity_spatial_dialog import _Switch


SWITCHES = {
    "includeExperimentalConditionsSheet": "Include 'Experimental Conditions' sheet",
    "includeDataSummarySheet": "Include 'Data Summary' sheet",
    "includePerMetricSheets": "Include per-metric sheets",
    "includeStatisticsSheet": "Include 'Statistics' sheet",
    "significanceStars": "Significance stars (e.g. *, **, ***)",
    "includeMethodsAppendix": "Methods appendix sheet",
    "includeTextureFeatures": "Include raw object texture feature-vector columns",
}
DETAILS = ["Prism-ready values from A1", "Summary statistics only",
           "Prism-ready values from A1 with summary statistics to the right"]
FILLS = ["Off", "Yellow", "P-gradient"]
HEADERS = ["Standard", "Figure-ready"]


def _read_preset(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not data["name"].strip():
        raise ValueError("Choose a FLASH Excel export preset.")
    data["name"] = unicodedata.normalize("NFC", data["name"].strip())
    data["description"] = data.get("description") or ""
    return preset_settings(data)


def _preset_stem(name):
    # PresetIO distinguishes its current SHA-256 filenames from legacy aliases.
    stem = []
    letters = 0
    for char in name.lower():
        if char.isalpha() or char.isdecimal():
            stem.append(char)
            letters += 1
            if letters == 40:
                break
        elif stem and stem[-1] != "_":
            stem.append("_")
    readable = "".join(stem).rstrip("_") or "preset"
    digest = hashlib.sha256(name.encode("utf8")).hexdigest()
    return f"user-{readable}--{digest}"


def _current_filename(path, name):
    base = _preset_stem(name)
    return re.fullmatch(re.escape(base) + r"(?:-(?:[2-9]\d*|1\d+))?", path.stem.lower()) is not None


def _project_presets(directory):
    """Read the Java folder without modifying its managed stock files or manifest."""
    records = {}
    current = set()
    hidden = set()
    skipped = []
    try:
        files = sorted(directory.iterdir(), key=lambda p: p.name.lower())
    except FileNotFoundError:
        return list(PRESETS), []
    except OSError as exc:
        return list(PRESETS), [str(exc)]
    for path in files:
        if path.suffix.lower() != ".json" and path.name != ".flash-managed-stock":
            continue
        try:
            if not path.is_file() or path.resolve().parent != directory.resolve():
                continue
            if path.name == ".flash-managed-stock":
                manifest = json.loads(path.read_text(encoding="utf-8-sig"))
                if not isinstance(manifest, dict) or not isinstance(manifest.get("tombstones", []), list):
                    raise ValueError("Invalid preset manifest")
                hidden.update(manifest.get("tombstones", []))
                continue
            cfg = _read_preset(path)
            name = cfg["name"]
            if name in current:
                continue
            if _current_filename(path, name):
                current.add(name)
            elif name in records:
                continue
            records[name] = cfg
        except (ValueError, TypeError, OSError, RuntimeError):
            skipped.append(path.name)
    presets = []
    for stock in PRESETS:
        name = stock["name"]
        if name in records:
            presets.append(records.pop(name))
        elif "excel-export:" + name.lower() + ".json" not in hidden:
            presets.append(stock)
    presets.extend(records.values())
    return presets or list(PRESETS), skipped


class _Conditions(W.QDialog):
    def __init__(self, parent, *, statistics=False):
        super().__init__(parent)
        self.setWindowTitle("Statistical Analysis - Condition Assignment" if statistics else "Excel Summary Export - Condition Assignment")
        self.resize(620, 440)
        layout = W.QVBoxLayout(self)
        layout.addWidget(heading("Assign conditions" if statistics else "Setup   /   Conditions   /   Export"))
        layout.addWidget(note("Edit one condition per animal. Changes update the measured tables and clear "
                              "previous statistics. Run statistics again after changing groups."))
        self.subjects = parent.subjects
        self.table = W.QTableWidget(len(self.subjects), 2)
        self.table.setHorizontalHeaderLabels(["Animal", "Condition"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        for i, (condition, animal) in enumerate(self.subjects):
            item = W.QTableWidgetItem(str(animal))
            item.setFlags(item.flags() & ~Q.Qt.ItemIsEditable)
            self.table.setItem(i, 0, item)
            self.table.setItem(i, 1, W.QTableWidgetItem(str(condition)))
        layout.addWidget(self.table)
        self.error = note("")
        self.error.setTextFormat(Q.Qt.PlainText)
        layout.addWidget(self.error)
        self.save = button("Save conditions", self.apply, True)
        layout.addWidget(row(button("Cancel", self.reject), self.save))

    def apply(self):
        values = {key: self.table.item(i, 1).text().strip() for i, key in enumerate(self.subjects)}
        if not all(values.values()):
            self.error.setText("Every animal needs a condition.")
            return
        if any(str(k[0]) != v for k, v in values.items()):
            try:
                self.parent().assign(values)
            except (KeyError, TypeError, ValueError) as exc:
                self.error.setText(str(exc))
                return
        self.accept()


class ExcelDialog(W.QDialog):
    def __init__(self, workspace):
        super().__init__(workspace)
        self.workspace = workspace
        self.path = None
        self.setWindowTitle("Excel Summary Export")
        self.resize(870, 680)
        self.reload()
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        title = W.QHBoxLayout()
        title.addWidget(heading("Excel Summary Export"))
        title.addStretch()
        title.addWidget(W.QLabel("<b>Setup</b>   /   Conditions   /   Export"))
        title.addWidget(button("Help", self.help))
        layout.addLayout(title)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(W.QFrame.NoFrame)
        body = W.QWidget()
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)
        content = W.QVBoxLayout(body)
        content.setContentsMargins(2, 2, 8, 4)
        preset_row = W.QHBoxLayout()
        preset_row.addWidget(heading("Preset"))
        preset_row.addStretch()
        self.folder = button("Project folder...", self.choose_folder)
        preset_row.addWidget(self.folder)
        preset_row.addWidget(button("Open preset...", self.open_preset))
        self.project_save = button("Save in project...", self.save_in_project)
        preset_row.addWidget(self.project_save)
        preset_row.addWidget(button("Save as preset...", self.save_preset))
        content.addLayout(preset_row)
        root = getattr(workspace, "project_root", None)
        self.root = Path(root or Path.cwd())
        self.project_save.setEnabled(root is not None)
        self.library_status = note("")
        self.library_status.setTextFormat(Q.Qt.PlainText)
        content.addWidget(self.library_status)
        self.cards = W.QListWidget()
        self.cards.setAccessibleName("Excel export presets")
        self.cards.setStyleSheet("""
            QListWidget {border:none; background:transparent;}
            QListWidget::item {padding:6px 10px; background:white; border:1px solid #d1d9dc;
                               border-radius:5px; margin-bottom:2px;}
            QListWidget::item:hover {border-color:#629c98;}
            QListWidget::item:selected {background:#def3f0; color:#084e52; border-color:#559d99;}
        """)
        content.addWidget(self.cards)
        self.description = note("")
        self.description.setTextFormat(Q.Qt.PlainText)
        content.addWidget(self.description)
        self.preview = W.QLabel()
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet("background:#eef5f7; color:#2c4850; border-radius:4px; padding:8px;")
        content.addWidget(self.preview)
        conditions = W.QHBoxLayout()
        self.status = note("")
        conditions.addWidget(self.status, 1)
        self.review = button("Review conditions...", self.conditions)
        conditions.addWidget(self.review)
        content.addLayout(conditions)
        self.advanced = W.QToolButton()
        self.advanced.setText("Advanced")
        self.advanced.setToolButtonStyle(Q.Qt.ToolButtonTextBesideIcon)
        self.advanced.setArrowType(Q.Qt.RightArrow)
        self.advanced.setCheckable(True)
        self.advanced.setAutoRaise(True)
        content.addWidget(self.advanced)
        self.controls = W.QWidget()
        advanced = W.QVBoxLayout(self.controls)
        advanced.setSpacing(3)
        advanced.setContentsMargins(8, 0, 8, 2)
        self.switches = {k: _Switch(label) for k, label in SWITCHES.items()}
        for option in list(self.switches.values())[:4]:
            advanced.addWidget(option)
        advanced.addWidget(heading("Significance highlight"))
        self.fills = W.QButtonGroup(self)
        fill_row = W.QHBoxLayout()
        for i, (label, hint) in enumerate(zip(FILLS, ["Plain cells, no fill", "Flat yellow on hits",
                                                      "Shade by p-value depth"])):
            choice = W.QPushButton(label + "\n" + hint)
            choice.setCheckable(True)
            choice.setMinimumHeight(44)
            self.fills.addButton(choice, i)
            fill_row.addWidget(choice)
            choice.clicked.connect(self.refresh)
        advanced.addLayout(fill_row)
        for option in list(self.switches.values())[4:]:
            advanced.addWidget(option)
        self.detail = combo(DETAILS)
        self.headers = combo(HEADERS)
        form = W.QFormLayout()
        form.addRow("Per-metric sheets", self.detail)
        form.addRow("Header style", self.headers)
        advanced.addLayout(form)
        self.controls.hide()
        content.addWidget(self.controls)
        content.addStretch()
        self.error = note("")
        self.error.setTextFormat(Q.Qt.PlainText)
        self.error.setStyleSheet("color:#a33e24")
        self.error.hide()
        layout.addWidget(self.error)
        self.export = button("Export workbook...", self.save, True)
        footer = W.QHBoxLayout()
        self.total = note("")
        footer.addWidget(self.total, 1)
        footer.addWidget(button("Cancel", self.reject))
        footer.addWidget(self.export)
        layout.addLayout(footer)
        self.advanced.toggled.connect(self.expand)
        for option in self.switches.values():
            option.toggled.connect(self.refresh)
        self.detail.currentIndexChanged.connect(self.refresh)
        self.headers.currentIndexChanged.connect(self.refresh)
        self.cards.currentRowChanged.connect(self.select)
        self.load_library()

    @property
    def directory(self):
        return self.root/"FLASH"/".settings"/"Presets"/"Excel Export"

    def choose_folder(self):
        path = W.QFileDialog.getExistingDirectory(self, "Choose FLASH project folder", str(self.root))
        if path:
            self.root = Path(path)
            self.project_save.setEnabled(True)
            self.load_library()

    def load_library(self):
        self.presets, skipped = _project_presets(self.directory)
        self.folder.setToolTip(str(self.directory))
        self.library_status.setVisible(bool(skipped))
        self.library_status.setText("Skipped unreadable presets: " + ", ".join(skipped))
        with Q.QSignalBlocker(self.cards):
            self.cards.clear()
            for preset in self.presets:
                self.add_card(preset)
        self.cards.setCurrentRow(0)
        if self.isVisible():
            self.size_cards()

    def size_cards(self):
        self.cards.setFixedHeight(self.cards.sizeHintForRow(0)*min(len(self.presets), 8)+4)

    def showEvent(self, event):
        super().showEvent(event)
        self.size_cards()

    def reload(self):
        self.data = self.workspace.current_result()
        self.stats = self.workspace.latest_stats
        self.axis = "Condition"
        if self.stats is not None and "ConditionAxis" in self.stats and len(self.stats):
            self.axis = self.stats["ConditionAxis"].iloc[0]
            if self.axis != "Condition":
                from .aggregation import axis_assignments, relabel
                fields = self.workspace.fields
                _, self.data = relabel(self.data, fields, axis_assignments(fields, self.axis))
        table = summary_table(self.data)
        self.subjects = list(table[["Condition", "AnimalName"]].drop_duplicates().itertuples(index=False, name=None))
        self.counts = {show: len(metrics(self.data, show)) for show in (False, True)}

    def assign(self, assignments):
        self.workspace.apply_conditions(assignments)
        self.reload()
        self.refresh()

    def conditions(self):
        _Conditions(self).exec()

    def expand(self, checked):
        self.advanced.setArrowType(Q.Qt.DownArrow if checked else Q.Qt.RightArrow)
        self.controls.setVisible(checked)
        if checked:
            Q.QTimer.singleShot(0, self.scroll_to_options)

    def scroll_to_options(self):
        self.scroll.verticalScrollBar().setValue(self.preview.y())

    def add_card(self, cfg):
        item = W.QListWidgetItem(cfg["name"])
        item.setToolTip(cfg["description"])
        self.cards.addItem(item)
        if self.isVisible():
            self.size_cards()

    def select(self, i):
        cfg = self.presets[i]
        self.loading = True
        self.description.setText(cfg["description"])
        for key, option in self.switches.items():
            option.setChecked(cfg[key])
        self.detail.setCurrentIndex(CHOICES["metricSheetDetail"].index(cfg["metricSheetDetail"]))
        self.headers.setCurrentIndex(CHOICES["headerStyle"].index(cfg["headerStyle"]))
        self.fills.button(CHOICES["significanceHighlight"].index(cfg["significanceHighlight"])).setChecked(True)
        self.loading = False
        self.refresh()

    def options(self):
        cfg = self.presets[self.cards.currentRow()].copy()
        cfg.update({k: widget.isChecked() for k, widget in self.switches.items()})
        cfg.update(metricSheetDetail=CHOICES["metricSheetDetail"][self.detail.currentIndex()],
                   headerStyle=CHOICES["headerStyle"][self.headers.currentIndex()],
                   significanceHighlight=CHOICES["significanceHighlight"][self.fills.checkedId()])
        return cfg

    def refresh(self, *_):
        if self.loading:
            return
        self.error.hide()
        cfg = self.options()
        sheets = []
        count = 0
        if cfg["includeExperimentalConditionsSheet"]:
            sheets.append("Experimental Conditions")
        if cfg["includeDataSummarySheet"]:
            sheets.append("Data Summary")
        n = self.counts[cfg["includeTextureFeatures"]]
        self.detail.setEnabled(cfg["includePerMetricSheets"])
        if cfg["includePerMetricSheets"] and n:
            sheets.append(f"{n} per-metric ({self.detail.currentText()})")
            count += n-1
        missing = []
        if cfg["includeStatisticsSheet"]:
            if self.stats is None or self.stats.empty:
                missing.append("Statistics unavailable. Run statistics first to include them.")
            else:
                sheets.append("Statistics" + (" [stars]" if cfg["significanceStars"] else ""))
        if cfg["includeMethodsAppendix"]:
            sheets.append("Methods Appendix")
        count += len(sheets)
        texture = "included" if cfg["includeTextureFeatures"] else "hidden"
        self.preview.setText("Sheets: " + (", ".join(sheets) or "None") +
                             f"\nHighlight: {FILLS[self.fills.checkedId()]}   |   Headers: {self.headers.currentText()}"
                             f"   |   Texture vectors: {texture}")
        self.review.setEnabled(self.axis=="Condition")
        self.status.setText(f"{self.axis} — {len(self.subjects)} animal assignments in "
                            f"{len({k[0] for k in self.subjects})} conditions.")
        self.total.setText(f"{count} sheet{'s' if count != 1 else ''}. " + (" ".join(missing) if missing else
                           "Choose a new file. Existing workbooks are protected."))
        self.export.setEnabled(count > 0)

    def fail(self, exc):
        self.error.setText(str(exc))
        self.error.show()

    def open_preset(self):
        start = self.directory if self.directory.is_dir() else self.root
        path = W.QFileDialog.getOpenFileName(self, "Open Excel preset", str(start), "Excel preset (*.json)")[0]
        if not path:
            return
        try:
            cfg = _read_preset(Path(path))
            self.presets.append(cfg)
            self.add_card(cfg)
            self.cards.setCurrentRow(len(self.presets)-1)
        except (OSError, ValueError) as exc:
            self.fail(exc)

    def save_in_project(self):
        name, ok = W.QInputDialog.getText(self, "Save Excel preset in project", "New preset name")
        if not ok:
            return
        name = unicodedata.normalize("NFC", name.strip())
        if not name or any(p["name"] == name for p in self.presets):
            self.fail("Choose a new preset name.")
            return
        cfg = dict(self.options(), name=name, description="Saved Excel export settings.")
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory/(_preset_stem(name)+".json")
            with path.open("x", encoding="utf8") as stream:
                json.dump(cfg, stream, indent=2, ensure_ascii=False)
        except OSError as exc:
            self.fail(exc)
            return
        self.load_library()
        for i, preset in enumerate(self.presets):
            if preset["name"] == name:
                self.cards.setCurrentRow(i)
                return
        self.fail("The new preset could not be loaded. Check the project folder.")

    def save_preset(self):
        start = self.directory if self.directory.is_dir() else self.root
        path = W.QFileDialog.getSaveFileName(self, "Save new Excel preset", str(start/"Excel.json"),
                                             "Excel preset (*.json)")[0]
        if not path:
            return
        cfg = self.options()
        cfg.update(name=Path(path).stem, description="Saved Excel export settings.")
        try:
            with Path(path).open("x", encoding="utf8") as stream:
                json.dump(cfg, stream, indent=2)
            self.presets.append(cfg)
            self.add_card(cfg)
            self.cards.setCurrentRow(len(self.presets)-1)
        except OSError as exc:
            self.fail(exc)

    def help(self):
        W.QMessageBox.information(self, "Excel Summary Export",
            "Choose a preset to reset all options. Advanced changes the sheets, headers and significance marks.\n\n"
            "Per-metric raw values start at A1 for Prism. Summaries show n, mean, standard error of the mean, "
            "median and interquartile range. Each column is a condition and, if selected, a subgroup.\n\n"
            "Statistics uses the primary p-value. Yellow marks p below 0.05. Deeper red indicates smaller "
            "p-values. Stars mark p below 0.05, 0.01, 0.001 and 0.0001. Adjusted values stay in their own column.\n\n"
            "Methods Appendix records the run settings and macro. Select a new filename to protect existing workbooks.")

    def save(self):
        path = W.QFileDialog.getSaveFileName(self, "Export new Excel workbook", "Summary.xlsx",
                                             "Excel workbook (*.xlsx)", options=W.QFileDialog.DontConfirmOverwrite)[0]
        if not path:
            return
        if not Path(path).suffix:
            path += ".xlsx"
        try:
            from .recipes import check_destination
            check_destination(Path(path).parent)
            self.path = export_summary(path, self.data, self.stats, self.options())
        except (OSError, ValueError, ImportError) as exc:
            self.fail(exc)
            return
        self.accept()

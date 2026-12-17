"""Check FLASH export choices against reopened workbooks and offscreen Qt interactions."""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from PyFLASH.imaging.excel_summary import PRESETS, export_summary, metrics
from PyFLASH.imaging.workflow import ImagingResult

openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("xlsxwriter")


@pytest.fixture
def result():
    table = pd.DataFrame(dict(Condition=["A", "A", "B", "B"], AnimalName=["01", "02", "01", "04"],
                              MeanCount=[2, 4, 6, np.nan], MeanIntensity=[10, 20, 30, 40],
                              GFP_MorphTexture_F3D2Mean=[4, 2, 1, 3]))
    return ImagingResult(pd.DataFrame(), pd.DataFrame(), table, {},
                         dict(run_id="practice", detection="GFP", signal="red",
                              macro={"filter": "Gaussian blur", "sigma": 2}, aggregation="equal_field_means"))


@pytest.fixture
def stats():
    return pd.DataFrame(dict(Comparison=["A vs B"]*8, P=[0, .0001, .001, .01, .05, .7, 1.1, np.nan],
                             AdjustedP=[.08]*8, Significant=["*"]*8))


def test_bundled_presets_match_flash():
    if "FLASH_JAR" not in os.environ:
        pytest.skip("Java FLASH reference directory unavailable")
    root = Path(os.environ["FLASH_JAR"]).parent/"checkout/src/main/resources/excel_presets"
    if not root.is_dir():
        pytest.skip("Java FLASH preset resources unavailable")
    assert len(list(root.glob("*.json"))) == len(PRESETS) == 7
    for preset in PRESETS:
        data = json.loads((root/(preset["name"]+".json")).read_text(encoding="utf8"))
        assert preset == dict(includeTextureFeatures=False, **data)


@pytest.mark.parametrize("index,expected", list(enumerate((
    "CDMS", "CS", "CMS", "CDM", "CDA", "M", "CDMSA"
))))
def test_export_preset_sheets(index, expected, result, stats, tmp_path):
    path = export_summary(tmp_path/"export.xlsx", result, stats, PRESETS[index])
    book = openpyxl.load_workbook(path)
    names = {"C": ["Experimental Conditions"], "D": ["Data Summary"], "S": ["Statistics"],
             "A": ["Methods Appendix"], "M": ["MeanCount", "MeanIntensity"]}
    assert book.sheetnames == [name for key in expected for name in names[key]]
    if "C" in expected:
        assert list(book["Experimental Conditions"].values)[1:] == [("A", "01, 02", "practice"),
                                                                    ("B", "01, 04", "practice")]
    if "D" in expected:
        sheet = book["Data Summary"]
        assert sheet["A1"].value.startswith("Tip:")
        assert sheet["A2"].value == "Marker"
        assert "Gaussian blur" in sheet["D3"].value
    if "A" in expected:
        sheet = book["Methods Appendix"]
        assert json.loads(next(r[4] for r in sheet.values if r[3] == "macro"))["sigma"] == 2
    if "M" in expected:
        sheet = book["MeanCount"]
        assert [sheet[k].value for k in ("A1", "B1")] == ["A", "B"]
        if index != 2:
            assert [sheet[k].value for k in ("A2", "A3", "B2", "B3")] == [2, 4, 6, None]
        if index in (2, 6):
            left, right, labels = "ABC" if index == 2 else "DEF"
            assert [sheet[f"{labels}{k}"].value for k in range(2, 7)] == ["n", "mean", "SEM", "median", "IQR"]
            assert [sheet[f"{left}{k}"].value for k in range(2, 7)] == pytest.approx([2, 3, 1, 3, 1])
            assert sheet[right+"4"].value is None
            assert sheet["A1"].border.top.style == "medium"
    if "S" in expected:
        sheet = book["Statistics"]
        assert sheet["B8"].value is None and sheet["B9"].value is None
        assert sheet["D6"].value is None
        if index in (2, 6):
            assert sheet["A2"].fill.fgColor.rgb == "FFFF1E1E"
            assert sheet["A6"].fill.fgColor.rgb != "FFFF1E1E"
        else:
            assert sheet["A2"].fill.fgColor.rgb == "FFFFFF00"
            assert sheet["A6"].fill.patternType is None
        if index:
            assert [sheet[f"E{k}"].value for k in range(1, 10)] == [
                "Stars", "****", "***", "**", "*", "ns", "ns", None, None]
        else:
            assert sheet.max_column == 4


def test_combined_subgroups_and_texture(result, tmp_path):
    data = result.summary.copy()
    data["Hemisphere"] = ["LH", "RH"]*2
    data["GFP_Count_permm3"] = [11, 12, 13, 14]
    data["Sections"] = [2]*4
    result.tables["combined"] = data
    result.tables["combined_intensity"] = data[["Condition", "AnimalName", "Hemisphere", "MeanIntensity"]].assign(
        ChannelName="Red")
    cfg = dict(PRESETS[5], includeTextureFeatures=True)
    book = openpyxl.load_workbook(export_summary(tmp_path/"data.xlsx", result, settings=cfg))
    assert book.sheetnames == ["MeanCount", "MeanIntensity", "MorphTexture_F3D2", "GFP Count per mm\u00b3",
                               "Red MeanIntensity"]
    assert next(book["MeanCount"].values) == ("A / LH", "A / RH", "B / LH", "B / RH")
    assert book["Red MeanIntensity"]["D2"].value == 40


def test_text_safety_names_and_new_file_only(result, tmp_path, monkeypatch):
    result.summary["Condition"] = ["=2+2", "=2+2", "@SUM(A2)", "@SUM(A2)"]
    result.summary["A/:"+"x"*40] = 1
    result.summary["a/:"+"X"*40] = 2
    result.settings["note"] = "https://example.org/"
    names = [i.sheet for i in metrics(result)]
    assert len(set(n.casefold() for n in names)) == len(names)
    assert names[-1].endswith("_1") and max(map(len, names)) <= 31
    path = export_summary(tmp_path/"new.xlsx", result, settings=PRESETS[-1])
    book = openpyxl.load_workbook(path)
    assert book["MeanCount"]["A1"].value == "'=2+2"
    assert all(c.hyperlink is None and c.data_type != "f" for s in book for row in s for c in row)
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        export_summary(path, result)
    assert path.read_bytes() == before

    def race(source, destination):
        destination.write_bytes(b"another export")
        raise FileExistsError()

    monkeypatch.setattr(os, "link", race)
    other = tmp_path/"other.xlsx"
    with pytest.raises(FileExistsError):
        export_summary(other, result)
    assert other.read_bytes() == b"another export"


def test_dialog(result, stats, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] != "offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtCore as Q, QtGui as G
    from qtpy.QtTest import QTest
    from PyFLASH.imaging.desktop import STYLE
    from PyFLASH.imaging.excel_dialog import ExcelDialog

    app = W.QApplication.instance() or W.QApplication([])
    if os.name == "nt":
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))

    class Workspace(W.QWidget):
        latest_stats = stats

        def current_result(self):
            return result

        def apply_conditions(self, values):
            result.summary["Condition"] = [values[(a, b)] for a, b in
                                           zip(result.summary.Condition, result.summary.AnimalName)]
            self.latest_stats = None

    workspace = Workspace()
    workspace.setStyleSheet(STYLE)
    d = ExcelDialog(workspace)
    d.show()

    def click(widget, pos=None):
        if pos is None:
            pos = widget.rect().center()
        QTest.mouseClick(widget, Q.Qt.LeftButton, pos=pos)
        app.processEvents()

    def capture(widget, name):
        app.processEvents()
        out = os.environ.get("BACKGROUND_CHECKS_OUTPUT")
        if out:
            assert widget.grab().save(str(Path(out)/(name+".png")))

    for width, height in ((810, 570), (1200, 790)):
        d.resize(width, height)
        app.processEvents()
        for i, preset in enumerate(PRESETS):
            click(d.cards.viewport(), d.cards.visualItemRect(d.cards.item(i)).center())
            assert d.options() == preset
        assert "Statistics [stars]" in d.preview.text()
        capture(d, f"excel-{width}")
        click(d.advanced)
        app.processEvents()
        assert d.controls.isVisible()
        assert d.scroll.horizontalScrollBar().maximum() == 0
        capture(d, f"advanced-{width}")
        click(d.advanced)
        d.scroll.verticalScrollBar().setValue(0)
    click(d.advanced)
    click(d.switches["includeTextureFeatures"])
    click(d.fills.button(1))
    assert "Yellow" in d.preview.text() and "3 per-metric" in d.preview.text()
    preset = tmp_path/"review.json"
    monkeypatch.setattr(W.QFileDialog, "getSaveFileName", lambda *a, **kw: (str(preset), ""))
    d.save_preset()
    d.cards.setCurrentRow(0)
    monkeypatch.setattr(W.QFileDialog, "getOpenFileName", lambda *a, **kw: (str(preset), ""))
    d.open_preset()
    assert d.options() == json.loads(preset.read_text())
    assert d.options()["includeTextureFeatures"]

    def change():
        modal = app.activeModalWidget()
        try:
            modal.table.item(0, 1).setText("C")
            capture(modal, "conditions")
            click(modal.save)
        finally:
            if modal.isVisible():
                modal.reject()

    Q.QTimer.singleShot(0, change)
    click(d.review)
    assert workspace.latest_stats is None
    assert "Statistics unavailable" in d.total.text()
    path = tmp_path/"result.xlsx"
    monkeypatch.setattr(W.QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    path.write_bytes(b"original")
    click(d.export)
    assert d.error.isVisible() and path.read_bytes() == b"original"
    path = tmp_path/"reviewed.xlsx"
    click(d.export)
    assert d.result() == W.QDialog.Accepted
    assert d.path == path
    workbook = openpyxl.load_workbook(path)
    assert "Statistics" not in workbook.sheetnames
    assert "MorphTexture_F3D2" in workbook.sheetnames
    assert workbook["MeanCount"]["A1"].value == "C"
    workspace.close()


def test_intensity_all_channels_and_empty_groups(result, tmp_path):
    result.settings["task"] = "intensity"
    result.tables["intensity_subjects"] = pd.DataFrame({
        "Condition": ["A", "B", "A", "B"], "AnimalName": ["01", "02", "01", "02"],
        "Region": ["Left"]*4, "ChannelName": ["GFP", "GFP", "Red", "Red"],
        "MeanIntensity": [np.nan, 5, 7, 10]})
    book = openpyxl.load_workbook(export_summary(tmp_path/"all.xlsx", result, settings=PRESETS[2]))
    assert book.sheetnames == ["Experimental Conditions", "GFP MeanIntensity", "Red MeanIntensity"]
    assert book["GFP MeanIntensity"]["A2"].value is None
    assert book["Red MeanIntensity"]["B3"].value == 10


def test_practice_workspace_export(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] != "offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtCore as Q
    from qtpy.QtTest import QTest
    from PyFLASH.imaging.desktop import Workspace
    from PyFLASH.imaging.excel_dialog import ExcelDialog
    app = W.QApplication.instance() or W.QApplication([])
    workspace = Workspace()
    workspace.load_demo()
    workspace.measure()
    workspace.apply_conditions({}, aggregation={"granularity": "animal", "output": "raw"})
    workspace.latest_stats = pd.DataFrame({"P": [.001], "Metric": ["Count"]})
    dialog = ExcelDialog(workspace)
    dialog.show()
    app.processEvents()
    conditions = {key: "Updated" if key == dialog.subjects[0] else key[0] for key in dialog.subjects}
    dialog.assign(conditions)
    assert workspace.latest_stats is None
    path = tmp_path/"practice.xlsx"
    monkeypatch.setattr(W.QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    QTest.mouseClick(dialog.export, Q.Qt.LeftButton)
    app.processEvents()
    assert dialog.result() == W.QDialog.Accepted, dialog.error.text()
    book = openpyxl.load_workbook(path)
    assert book["Experimental Conditions"]["A2"].value == "Updated"
    assert "Statistics" not in book.sheetnames
    assert book["Count"]["A2"].value == workspace.current_result().tables["combined"].Count.iloc[0]
    workspace.close()

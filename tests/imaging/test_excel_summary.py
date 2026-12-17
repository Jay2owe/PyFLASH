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


def test_project_presets_and_descriptions(result, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] != "offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtCore as Q, QtGui as G
    from qtpy.QtTest import QTest
    from PyFLASH.imaging.desktop import STYLE
    from PyFLASH.imaging.excel_dialog import ExcelDialog, _preset_stem

    app = W.QApplication.instance() or W.QApplication([])
    if os.name == "nt":
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    workspace = W.QWidget()
    workspace.project_root = tmp_path
    workspace.current_result = lambda: result
    workspace.latest_stats = None
    workspace.setStyleSheet(STYLE)
    folder = tmp_path/"FLASH"/".settings"/"Presets"/"Excel Export"
    folder.mkdir(parents=True)
    name = "Study A - tissue density"
    saved = dict(PRESETS[-1], name=name, description="Compare tissue densities across all animals.")
    (folder/"01.json").write_text(json.dumps(dict(PRESETS[0], name=name)))
    (folder/(_preset_stem(name)+".json")).write_text(json.dumps(saved))
    (folder/"02.json").write_text("invalid")
    (folder/"03.json").write_text(json.dumps(dict(PRESETS[0], includePerMetricSheets=False)))
    (folder/".flash-managed-stock").write_text(json.dumps({
        "tombstones": ["excel-export:" + PRESETS[3]["name"].lower() + ".json"]}))
    (tmp_path/"invalid.json").write_text(json.dumps(dict(PRESETS[0], name="Outside")))
    d = ExcelDialog(workspace)
    d.show()
    app.processEvents()
    assert "02.json" in d.library_status.text()
    assert not d.options()["includePerMetricSheets"]
    assert len(d.presets) == 7
    assert PRESETS[3] not in d.presets
    d.cards.setCurrentRow(6)
    assert d.options() == saved
    new = "Study B / microscopy"
    monkeypatch.setattr(W.QInputDialog, "getText", lambda *args: (new, True))
    QTest.mouseClick(d.project_save, Q.Qt.LeftButton)
    app.processEvents()
    file = folder/(_preset_stem(new)+".json")
    before = file.read_bytes()
    assert d.options()["name"] == new
    assert d.options()["metricSheetDetail"] == "both"
    QTest.mouseClick(d.project_save, Q.Qt.LeftButton)
    assert d.error.isVisible() and file.read_bytes() == before
    d.reject()
    d = ExcelDialog(workspace)
    d.show()
    app.processEvents()
    d.cards.setCurrentRow(next(i for i, item in enumerate(d.presets) if item["name"] == name))
    for width, height in ((810, 570), (1200, 790)):
        d.resize(width, height)
        app.processEvents()
        assert d.scroll.horizontalScrollBar().maximum() == 0
        dest = os.environ.get("BACKGROUND_CHECKS_OUTPUT")
        if dest:
            assert d.grab().save(str(Path(dest)/f"project-presets-{width}.png"))
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path/"other"))
    QTest.mouseClick(d.folder, Q.Qt.LeftButton)
    assert d.presets == list(PRESETS)
    assert not (tmp_path/"other").exists()
    d.reject()
    workspace.close()

    result.summary["Green_Count_permm3"] = 2
    result.summary["Green_ROI_Intensity_HotspotSeedMean"] = 3
    book = openpyxl.load_workbook(export_summary(tmp_path/"density.xlsx", result, settings=saved))
    desc = book["Green Count per mm\u00b3"]["A8"].value
    assert "number of segmented Green objects was summed." in desc
    assert desc.endswith("normalized per mm\u00b3 of tissue volume.")
    assert "child seed" in book["Green ROI Hotspot Seed"]["A8"].value
    assert "Average" not in desc


def test_specific_roi_description_precedes_object_metric(result, tmp_path):
    result.summary["GFP_ROI_IntDenMean"] = 3
    book = openpyxl.load_workbook(export_summary(tmp_path/"roi.xlsx", result, settings=PRESETS[5]))
    assert "GFP ROI IntDen (A.U.)" in book.sheetnames
    assert "adjusted by the volume of the ROI" in book["GFP ROI IntDen (A.U.)"]["A5"].value


@pytest.mark.skipif(not os.environ.get("FLASH_JAR"), reason="Requires Java FLASH")
def test_released_metric_descriptions_and_project_presets(tmp_path):
    """Compare every Java metric mapping and read a Python preset with Java's project loader."""
    import subprocess
    import sys
    pytest.importorskip("jpype")
    pytest.importorskip("qtpy")
    from PyFLASH.imaging.excel_summary import _NAMES, _label
    from PyFLASH.imaging.excel_dialog import _preset_stem, _project_presets
    columns = [k.replace("<ab>", "GFP").replace("<ab2>", "Red") for k, _, _ in _NAMES]
    columns.extend(["GFP_MorphTexture_ClassLabel_Fraction_2", "GFP_MorphTexture_Class3DLabel_Fraction_2",
                    "GFP_ROI_Intensity_HotspotPMean", "GFP_ROI_Intensity_HotspotSeedMean",
                    "GFP_ROI_Intensity_Variance_binarizedMean", "GFP_ROI_GFP_CostesP3D_RedMean",
                    "GFP_ROI_GFP_CostesSeed_RedMean", "GFP_ROI_GFP_Pearson_RedMean"])
    columns += [c+"_permm3" for c in columns]
    folder = tmp_path/"FLASH"/".settings"/"Presets"/"Excel Export"
    folder.mkdir(parents=True)
    name = "Microscopy / CSV 1"
    saved = dict(PRESETS[5], name=name)
    (folder/(_preset_stem(name)+".json")).write_text(json.dumps(saved))
    (tmp_path/"input.json").write_text(json.dumps(columns))
    code = r"""
import json,os,sys,jpype
from pathlib import Path
root=Path(sys.argv[1])
jars=Path(os.environ["FIJI_HOME"])/"jars"
jpype.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=1",
               classpath=[os.environ["FLASH_JAR"],str(jars/"*")],convertStrings=True)
J=jpype.JClass
convert=J("flash.pipeline.export.ExcelNameMap").convert
values={key:list(convert(key)) for key in json.loads((root/"input.json").read_text())}
loader=J("flash.pipeline.export.ExcelExportPresetIO")(J("java.io.File")(str(root)))
assert loader.load(sys.argv[2]).getName()==sys.argv[2]
assert loader.sanitizeFileToken(sys.argv[2])==sys.argv[3]
(root/"expected.json").write_text(json.dumps(values))
"""
    proc = subprocess.run([sys.executable, "-c", code, str(tmp_path), name, _preset_stem(name)],
                          capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    expected = json.loads((tmp_path/"expected.json").read_text())
    mismatches = {}
    for key, (title, description) in expected.items():
        _, _, actual, desc = _label(key, None, "Objects")
        if actual[:31] != title or desc != description:
            mismatches[key] = (actual[:31], title, desc, description)
    assert not mismatches, json.dumps(mismatches, indent=2)
    discovered, skipped = _project_presets(folder)
    assert not skipped and saved in discovered

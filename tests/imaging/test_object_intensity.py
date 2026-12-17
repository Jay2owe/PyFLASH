"""Exercise the two FLASH 3D object intensity options on known image volumes."""
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from PyFLASH.imaging.fields import Field
from PyFLASH.imaging.object_intensity import intensity_metrics
from PyFLASH.imaging.project import Project


def practice():
    raw = np.zeros((2, 8, 12), dtype=np.float32)
    raw[:, 2:5, 1:4] = np.arange(18).reshape(2, 3, 3)+12
    restored = raw.copy()
    restored[:, 2:5, 7:10] = np.arange(18).reshape(2, 3, 3)+20
    signal = restored.copy()*2
    signal[:, 2:5, 7:10] = 80-signal[:, 2:5, 7:10]
    field = Field("F1", "01", "Control",
                  {"Nuclei": raw, "Signal": signal, "Nuclei restored": restored}, spacing_um=(2, 1, 1))
    return Project([field], dict(threshold=10, detection="Nuclei", signal="Signal"),
                   provenance=dict(operation="Rotate left", previous=dict(
                       operation="Restore detection channel", detection="Nuclei")))


def options(cut=1):
    return dict(object_input=dict(deconvolved=True, restored={"Nuclei": "Nuclei restored"}),
                object_comparison=dict(primary="Nuclei", partners={"Signal": cut},
                                       thresholds={"Nuclei": [30, 30], "Signal": [30, 30]},
                                       methods=["intensity"]))


def test_3d_intensity_without_partner_objects(tmp_path):
    project = practice()
    project.settings["measurements"] = options(cut=1000)
    result = project.run()
    table = result.tables["colocalization_1"]
    assert len(table) == 2
    np.testing.assert_allclose(table.Nuclei_ObjPearson_Signal, [1., -1.])
    assert result.tables["colocalization_2"].empty
    assert table.Nuclei_ROICostesP_Signal.nunique() == 1
    field = project.fields[0]
    expected = intensity_metrics(field.channels["Nuclei restored"], field.channels["Signal"])
    for key in ("CostesTa", "CostesTb", "CostesP"):
        np.testing.assert_allclose(table[f"Nuclei_ROI{key}_Signal"], expected[key])
    saved = project.review(result)
    saved.save(tmp_path/"review.pyflash")
    reviewed = Project.load(tmp_path/"review.pyflash").run()
    assert reviewed.tables["colocalization_1"].equals(table)
    assert project.fields[0].channels["Nuclei"][:, :, 7:].max() == 0


def test_clipped_region_and_unmodified_signal():
    project = practice()
    from dataclasses import replace
    field = project.fields[0]
    area = np.zeros((8, 12), bool)
    area[1:6, 1:7] = True
    area[1:3, 1] = False
    project.fields[0] = replace(field, roi=area)
    project.settings["measurements"] = options()
    for centroid in (False, True):
        project.settings["centroid_roi"] = centroid
        table = project.run().tables["colocalization_1"]
        assert len(table) == 1
        assert table.Nuclei_ObjPearson_Signal.iloc[0] == pytest.approx(1.)
        arrays = []
        for channel in ("Nuclei restored", "Signal"):
            image = field.channels[channel]
            if not centroid:
                image = np.where(area, image, 0)
            arrays.append(image[:, 1:6, 1:7])
        assert table.Nuclei_ROICostesP_Signal.iloc[0] == intensity_metrics(*arrays)["CostesP"]


def test_flat_channel_and_two_voxels():
    measured = intensity_metrics(np.array([1, 2]), np.array([3, 4]))
    assert measured["CostesTa"] == 1
    assert measured["CostesTb"] == 3
    assert measured["CostesP"] == 1
    measured = intensity_metrics(np.zeros((2, 6, 9)), np.ones((2, 6, 9)))
    assert np.isnan(measured["Pearson"]) and np.isnan(measured["CostesP"])
    assert np.isnan(measured["MandersM1"]) and measured["MandersM2"] == 0


def test_object_input_and_intensity_dialog(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] != "offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtCore as Q, QtGui as G
    from qtpy.QtTest import QTest
    from PyFLASH.imaging.desktop import Workspace

    app = W.QApplication.instance() or W.QApplication([])
    if os.name == "nt":
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w = Workspace()
    w.load(practice(), "Practice")
    w.show()
    w.show_pipeline(True)
    app.processEvents()

    def click(widget):
        QTest.mouseClick(widget, Q.Qt.LeftButton, pos=Q.QPoint(8, widget.height()//2))
        app.processEvents()

    def open_dialog():
        click(next(b for b in w.pipeline.findChildren(W.QPushButton)
                   if b.accessibleName() == "3D Object Analysis settings"))
        return w.pipeline.dialog

    def apply(d):
        click(next(b for b in d.findChildren(W.QPushButton) if b.text() == "Apply"))

    d = open_dialog()
    assert d.deconvolved.isChecked() and "Nuclei" in d.sources.text()
    click(d.methods["intensity"])
    apply(d)
    assert "partner" in d.status.text()
    click(d.rows["Signal"][0])
    assert "2 channels selected" in d.status.text()
    d.rows["Signal"][1].setValue(1)
    click(d.methods["volume"])
    click(d.methods["centroid"])
    assert not d.rows["Signal"][2].isEnabled()
    for width, height in ((810, 570), (1200, 790)):
        d.resize(width, height)
        d.scroll.verticalScrollBar().setValue(0)
        app.processEvents()
        assert d.scroll.horizontalScrollBar().maximum() == 0
        output = os.environ.get("BACKGROUND_CHECKS_OUTPUT")
        if output:
            assert d.grab().save(str(Path(output)/f"objects-{width}.png"))
            d.scroll.ensureWidgetVisible(d.rows["Nuclei restored"][0], 0, 80)
            app.processEvents()
            assert d.grab().save(str(Path(output)/f"partners-{width}.png"))
    apply(d)
    w.preview_field()
    assert w.preview_result.count == 2, w.status.text()
    data, _ = w.sweep_input()
    np.testing.assert_array_equal(data, w.fields[0].channels["Nuclei restored"])
    w.measure()
    assert w.run_result is not None, w.status.text()
    assert len(w.run_result.objects) == 2
    table = w.run_result.tables["colocalization_1"]
    np.testing.assert_allclose(table.Nuclei_ObjPearson_Signal, [1., -1.])
    assert len(w.run_result.tables["colocalization_2"]) == 2
    reverse = w.run_result.tables["colocalization_2"]
    np.testing.assert_allclose(reverse.Signal_ObjPearson_Nuclei, [1., -1.])
    d = open_dialog()
    assert d.methods["intensity"].isChecked()
    click(d.deconvolved)
    apply(d)
    w.preview_field()
    assert w.preview_result.count == 1
    w.measure()
    assert len(w.run_result.objects) == 1
    assert not w.run_result.settings["measurements"]["object_input"]["deconvolved"]
    file = tmp_path/"originals.pyflash"
    w.project().save(file)
    w.load(Project.load(file), "Reopened")
    w.show_pipeline(True)
    d = open_dialog()
    assert not d.deconvolved.isChecked()
    d.reject()
    w.close()


@pytest.mark.skipif(not os.environ.get("FLASH_JAR"), reason="Requires Java FLASH")
def test_java_intensity_reference(tmp_path):
    pytest.importorskip("jpype")
    rng = np.random.default_rng(14)
    cases = []
    for shape in [(1,), (2,), (19,), (80,), (4, 13), (3, 8, 11), (2, 15, 20)]:
        a = rng.integers(0, 200, shape).astype(float)
        noise = rng.integers(0, 30, shape)
        cases.extend([(a, a+noise), (a, noise), (a, -a), (a, np.zeros_like(a))])
    data = [[a.shape, a.ravel().tolist(), b.ravel().tolist()] for a, b in cases]
    (tmp_path/"channels.json").write_text(json.dumps(data))
    code = r"""
import json,os,sys,jpype
from pathlib import Path
root=Path(sys.argv[1])
jars=Path(os.environ["FIJI_HOME"])/"jars"
jpype.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=1",
               classpath=[os.environ["FLASH_JAR"],str(jars/"*")])
compute=jpype.JClass("flash.pipeline.intelligence.ColocalizationMetrics").compute
results=[]
for shape,a,b in json.loads((root/"channels.json").read_text()):
    d,h,w=[1]*(3-len(shape))+shape
    v=compute(a,b,w,h,d)
    results.append(dict(Pearson=v.pearson,MandersM1=v.mandersM1,MandersM2=v.mandersM2,
                        CostesTa=v.costesTa,CostesTb=v.costesTb,PearsonT=v.pearsonThresholded,CostesP=v.costesP))
(root/"expected.json").write_text(json.dumps(results))
"""
    proc = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    expected = json.loads((tmp_path/"expected.json").read_text())
    for (a, b), reference in zip(cases, expected, strict=True):
        actual = intensity_metrics(a, b)
        assert actual == pytest.approx(reference, nan_ok=True)

"""Exercise prelabelled channels through FLASH Home and the released suite."""
import os
from pathlib import Path
import numpy as np
import pytest
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
from PyFLASH.imaging.home import Home


def capture(window,name):
    W.QApplication.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert window.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


def click(w,title):
    button=next(b for b in w.findChildren(W.QPushButton) if b.text()==title and b.isVisible())
    QTest.mouseClick(button,Q.Qt.LeftButton)
    W.QApplication.processEvents()


@pytest.fixture
def suite(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("PyFLASH.imaging.home.recent",lambda:[])
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            assert G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))!=-1
    home=Home()
    assert home.fontMetrics().inFont("A")
    home.show()
    app.processEvents()
    click(home,"Object Colocalization Suite...")
    dialog=home.suite
    with ZipFile(Path(__file__).resolve().parents[2]/"docs/wiki/imaging-assets/colocalization-practice.zip") as z:
        z.extractall(tmp_path)
    for i in range(3):
        dialog.labels[i].setText(f"Cells-{i+1}.tif")
    yield dialog
    dialog.close()
    home.close()
    app.processEvents()


def test_compare_maps(suite):
    d=suite
    d.signals[0].setText("Cells-1.tif")
    click(d,"Run")
    assert "every labelled" in d.status.text()
    d.signals[0].clear()
    capture(d,"suite-input")
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    objects=d.data["spatial"]
    assert len(objects)==24 and len(objects.groupby(["Source Channel","Target Channel"]))==6
    assert objects.iloc[0].VolumeOverlap==87.5 and objects.iloc[0].Label==1
    assert objects.iloc[0].Partner==11
    capture(d,"suite-objects")
    d.selection.setCurrentText("summary")
    capture(d,"suite-summary")
    d.selection.setCurrentText("pairs")
    assert d.table.rowCount()==len(d.data["pairs"])
    click(d,"Back")
    for i in (3,4):
        d.labels[i].setText(f"Cells-{i+1}.tif")
    def select():
        menu=W.QApplication.activeModalWidget()
        menu.findChild(W.QComboBox).setCurrentText("Object colocalization")
        capture(menu,"suite-methods")
        click(menu,"OK")
    Q.QTimer.singleShot(50,select)
    d.method_button.click()
    assert "jaccard-dice" in d.methods
    d.output.setText("Results")
    d.show_tables.setChecked(False)
    click(d,"Run")
    assert Path("Results/spatial.csv").is_file(),d.status.text()
    assert len(d.data["spatial"])==80
    assert d.data["spatial"].iloc[0].Jaccard==pytest.approx(7/9)
    click(d,"Run")
    assert "protected" in d.status.text()


@pytest.mark.skipif(not os.getenv("PYFLASH_OCS_JAR"),reason="Use the released Fiji suite")
def test_fiji_maps(suite):
    d=suite
    d.engine.setCurrentIndex(1)
    from PyFLASH.imaging.method_catalog import PRESETS
    d.methods=list(PRESETS["Object colocalization"])
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    table=d.data["per-object"]
    from PyFLASH.imaging.colocalization import read_channels,native_tables
    inputs=read_channels(*d.values())
    python=native_tables(*inputs,d.methods,{"overlap":30})["spatial"]
    keys=["Source Channel","Target Channel","Label"]
    matched=table.merge(python,on=keys,validate="one_to_one")
    assert len(matched)==24
    for actual,ref in (("VolumeOverlap","volume-overlap"),("Partner","volume-overlap Partner"),
                       ("Coincident","cpc Coincident"),("CentroidPartner","cpc Partner"),
                       ("Shared","volume-overlap Overlap Voxels")):
        np.testing.assert_allclose(matched[actual],matched[ref].fillna(0))
    assert set(table.Image)=={"Cells-1"}
    summary=native_tables(*inputs,d.methods,{"overlap":30})["summary"]
    java=d.data["summary"]
    keys=keys[:2]
    for key in summary.columns[2:]:
        np.testing.assert_allclose(summary.set_index(keys).sort_index()[key],
                                   java.set_index(keys).sort_index()[key],err_msg=key,atol=1e-8)
    if os.getenv("IMAGING_CAPTURE"):
        table.to_csv(Path(os.environ["IMAGING_CAPTURE"])/"reference.csv",index=False)
    capture(d,"suite-fiji")
    assert len(table)==24,table.head().to_string()
    assert set(table["Source Channel"])=={"Cells-1","Cells-2","Cells-3"}
    assert len(table.groupby(["Source Channel","Target Channel"]))==6
    click(d,"Back")
    d.region.setText("Tissue.zip")
    for i in range(3):
        d.signals[i].setText(f"Signal-{i+1}.tif")
    d.methods=["per-object-intensity","whole-image-intensity"]
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    assert "whole-direction" in d.data and len(d.data["per-object"])==24


def test_native_maps_intensity(suite):
    d=suite
    for i in range(3):
        d.signals[i].setText(f"Signal-{i+1}.tif")
    d.methods=["per-object-intensity","whole-image-intensity","cross-g"]
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    assert len(d.data["whole"])==6 and len(d.data["curves"])==18
    assert "Pearson" in d.data["spatial"]
    d.selection.setCurrentText("whole")
    capture(d,"suite-whole")

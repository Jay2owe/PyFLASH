import os
from pathlib import Path
import runpy
import sys

import numpy as np
import pytest
import tifffile

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as C, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
import MacroBuilder


@pytest.fixture
def session(tmp_path,monkeypatch):
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","consola.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    monkeypatch.setattr("MacroBuilder.session.session_settings",
                        lambda:C.QSettings(str(tmp_path/"session.ini"),C.QSettings.IniFormat))
    home=MacroBuilder.launch()
    app.processEvents()
    yield home
    home.close()
    app.processEvents()


def click(window,label):
    if isinstance(label,str):
        label=next(b for b in window.findChildren(W.QPushButton) if b.text()==label and b.isVisible())
    assert label.isEnabled() and label.isVisible()
    QTest.mouseClick(label,C.Qt.LeftButton)
    W.QApplication.processEvents()


def capture(window,name):
    W.QApplication.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert window.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


@pytest.mark.skipif(not os.getenv("FIJI_HOME"),reason="Needs installed Fiji")
def test_container(session,tmp_path,monkeypatch):
    pytest.importorskip("jpype")
    data=np.arange(2*2*3*32*40,dtype=np.uint16).reshape(2,2,3,32,40)
    path=tmp_path/"stack.ome.tif"
    tifffile.imwrite(path,data,ome=True,metadata={"axes":"TCZYX"},photometric="minisblack")
    monkeypatch.setattr(W.QInputDialog,"getInt",lambda *_:(2,True))
    channels,name=session.read_series(path)
    assert "T 2" in name
    np.testing.assert_array_equal(channels["C2"],data[1,1])
    session.select(path)
    np.testing.assert_array_equal(session.channels["C2"],data[1,1])


def test_build_record_and_restore(session,tmp_path,monkeypatch):
    h=session
    assert not h.actions[0].isEnabled()
    click(h,h.tiles[0])
    assert h.child.output.dtype.kind=="b"
    click(h.child,"Save Macro")
    assert h.isEnabled() and len(h.recipe.steps)==2
    capture(h,"macro-home")
    seed=h.recipe.to_dict()
    click(h,h.tiles[1])
    r=h.child
    assert r.editor.recipe.to_dict()==seed
    click(r,"Start over")
    assert not r.use.isEnabled()
    np.testing.assert_array_equal(r.output,h.image)
    r.editor.search.setText("Gaussian Blur")
    assert r.editor.command.currentData()=="gaussian"
    click(r,"Apply and record")
    assert not np.array_equal(r.output,h.image)
    capture(r,"macro-record")
    click(r,"Undo")
    assert not r.use.isEnabled()
    click(r,"Redo")
    click(r,"Cancel")
    assert h.recipe.to_dict()==seed
    click(h,h.tiles[1])
    click(h.child,"Start over")
    h.child.editor.search.setText("Gaussian Blur")
    click(h.child,"Apply and record")
    click(h.child,"Use this filter")
    assert [s.name for s in h.recipe.steps]==["gaussian"]
    assert "gaussian" in h.code.toPlainText()
    np.testing.assert_array_equal(h.image,MacroBuilder.demo_data())
    path=tmp_path/"steps.json"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(path),""))
    click(h,"Save Macro...")
    assert MacroBuilder.Macro.load(path).to_dict(resolved=True)==h.recipe.to_dict(resolved=True)
    click(h,"Save Macro...")
    assert "exist" in h.status.text().lower()
    other=MacroBuilder.launch()
    try:
        assert len(other.recipe.steps)==1
        assert other.recent.itemData(1)==str(path)
    finally:
        other.close()


def test_counts_from_home(session):
    h=session
    click(h,h.tiles[2])
    dialog=h.child
    dialog.counting.setCurrentIndex(1)
    click(dialog,"Run")
    QTest.qWait(50)
    assert dialog.winner() is not None,dialog.status.text()
    click(dialog,"Apply to macro")
    expected=dialog.studio.editor.recipe.run(h.image)
    dialog.close()
    W.QApplication.processEvents()
    assert "threshold_range" in h.code.toPlainText()
    click(h,"Edit Macro...")
    np.testing.assert_array_equal(h.child.output,expected)
    click(h.child,"Cancel")


def test_open_reopen_and_batch(session,monkeypatch,tmp_path):
    h=session
    src=tmp_path/"in"
    src.mkdir()
    a=MacroBuilder.demo_data()
    path=src/"stack.tif"
    tifffile.imwrite(path,a,photometric="minisblack")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *_:(str(path),""))
    click(h,"Open Image/Container")
    assert "stack.tif" in h.name.text()
    click(h,"Use current image")
    click(h,h.tiles[-1])
    assert "stack.tif" in h.name.text()
    click(h,h.tiles[1])
    h.child.editor.search.setText("Gaussian Blur")
    click(h.child,"Apply and record")
    click(h.child,"Use this filter")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileNames",lambda *_:([str(path)],""))
    monkeypatch.setattr(W.QFileDialog,"getExistingDirectory",lambda *_:str(tmp_path))
    monkeypatch.setattr(W.QInputDialog,"getText",lambda *a,**kw:("batch",True))
    click(h,"Run as batch...")
    assert h.progress.text()=="Complete"
    np.testing.assert_allclose(tifffile.imread(next((tmp_path/"batch").glob("*.tif"))),h.recipe.run(a))
    click(h,"Run as batch...")
    assert h.progress.text()=="Batch failed"
    script=tmp_path/"batch.py"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(script),""))
    click(h,"Save as batch macro...")
    monkeypatch.setattr(sys,"argv",[str(script),str(src),str(tmp_path/"out")])
    runpy.run_path(str(script),run_name="__main__")
    np.testing.assert_allclose(tifffile.imread(next((tmp_path/"out").glob("*.tif"))),h.recipe.run(a))
    tifffile.imwrite(path,np.stack([a,a//2]),metadata={"axes":"CZYX"},photometric="minisblack")
    click(h,h.tiles[-1])
    click(h,h.tiles[0])
    h.child.primary.setCurrentText("C2")
    click(h.child,"Save Macro")
    click(h,h.tiles[1])
    np.testing.assert_array_equal(h.child.input,a//2)
    click(h.child,"Cancel")
    click(h,h.tiles[-1])
    assert h.primary=="C2"

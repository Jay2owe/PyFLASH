"""Standalone Test Counts, with synthetic fields and real offscreen Qt controls."""
import csv
import os
from pathlib import Path
import time

import numpy as np
import pytest
import tifffile

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen Qt required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as C, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
from MacroBuilder import Macro, demo_data
from MacroBuilder.desktop import Studio
from MacroBuilder.counts import Counts, MODES, METHODS, COUNTERS, VALUE, shootout, _plateau, _load_reference


@pytest.fixture
def dialog():
    app = W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    studio = Studio()
    studio.editor.set_recipe(Macro().gaussian(sigma=1))
    d = Counts(studio)
    d.show()
    QTest.qWait(20)
    try:
        yield d
    finally:
        if d.job is not None:
            d.cancel_batch()
            d.job.wait(10000)
            app.processEvents()
        d.close()
        studio.close()


def capture(widget,name):
    for width,height in ((810,570),(1200,790)):
        widget.resize(width,height)
        QTest.qWait(50)
        assert widget.width()==width
        for button in widget.findChildren(W.QPushButton):
            if button.isVisible() and button.window() is widget:
                pos = button.mapTo(widget,C.QPoint(0,0))
                assert pos.y()+button.height()<=height,button.text()
                assert button.width()>=button.fontMetrics().horizontalAdvance(button.text()),button.text()
        dest = os.environ.get("IMAGING_CAPTURE") or os.environ.get("BACKGROUND_CHECKS_OUTPUT")
        if dest:
            assert widget.grab().save(str(Path(dest)/f"{name}-{width}.png"))


def click(widget,label):
    b = next(b for b in widget.findChildren(W.QPushButton)
             if b.window() is widget and b.text()==label and b.isVisible())
    assert b.isEnabled(),label
    QTest.mouseClick(b,C.Qt.LeftButton)
    QTest.qWait(10)


def config(mode=0,counting=0):
    return dict(counting=COUNTERS[counting],mode=MODES[mode],steps=10,
                bright=True,min_size=0,max_size=float("inf"),auto=METHODS,
                fixed=[2000,2100],fragility=True)


def test_connected_components_and_reference(tmp_path):
    a = np.zeros((2,9,9),np.uint16)
    a[0,2,2] = a[1,3,3] = 2000
    a[1,7,7] = 3000
    rows,_ = shootout(a,config(2))
    assert [r["Count"] for r in rows]==[3,1]
    labels = np.zeros_like(a)
    labels[a==2000] = 7
    labels[a==3000] = 9
    path = tmp_path/"labels.tif"
    tifffile.imwrite(path,labels,photometric="minisblack")
    rows,_ = shootout(a,config(2,1),_load_reference(path,a.shape))
    assert [r["Count"] for r in rows]==[2,1]
    assert rows[0]["f1"]==1 and rows[0]["Status"].startswith("Recommended")
    assert rows[1]["recall"]==.5
    cfg = dict(config(2,1),min_size=2,max_size=2)
    assert shootout(a,cfg)[0][0]["Count"]==1
    assert _plateau([0,3,3,3,5,5,5,5])==5
    assert _plateau([0,0,0]) is None
    assert _plateau([1,4,7]) is None


def test_imagej_threshold_bins():
    from MacroBuilder.counts import _histogram,_auto
    hist = _histogram(Macro().gaussian(sigma=1).run(demo_data()))[0]
    # Measured with ImageJ 1.54p AutoThresholder in the order of the ten default methods.
    expected = [70,71,49,40,46,76,103,103,71,186]
    assert [_auto(method,hist) for method in METHODS]==expected


def test_auto_histogram_and_consensus():
    data = demo_data()
    rows,consensus = shootout(data,config(1))
    assert len(rows)==10
    assert all(r[VALUE] is not None for r in rows if r["Variant"]!="Minimum"),rows
    assert consensus.shape==data.shape
    assert all(0<=r["Agreement"]<=1 for r in rows if "Count" in r)
    dark = dict(config(1),bright=False,auto=["Otsu","Unknown"])
    rows,consensus = shootout(data,dark)
    assert rows[0]["dark"] and not rows[1][VALUE] and consensus is None


def test_grid_interaction(dialog,tmp_path,monkeypatch):
    d = dialog
    d.counting.setCurrentIndex(1)
    click(d,"Run")
    assert len(d.results)==10,d.status.text()
    assert d.table.rowCount()==10
    assert d.winner() is not None
    assert d.selected() is d.winner()
    assert float(d.table.item(2,d.table.columnCount()-1).text())==pytest.approx(d.results[2]["Agreement"],abs=1e-6)
    capture(d,"counts")
    click(d,"Open mask preview")
    assert d.viewer.plane.pixmap() is not None
    capture(d.viewer,"mask")
    d.viewer.close()
    click(d,"Show consensus mask")
    assert d.viewer.consensus.any()
    d.viewer.close()
    d.quality.setChecked(True)
    click(d,"Scrub...")
    d.viewer.slider.setValue(400)
    value = d.viewer.value.value()
    click(d.viewer,"Pin threshold")
    assert d.selected()[VALUE]==value
    click(d,"Click good objects...")
    QTest.mouseClick(d.viewer.plane,C.Qt.LeftButton,pos=d.viewer.plane.rect().center())
    assert len(d.viewer.clicks)==1
    click(d.viewer,"Fit threshold")
    assert d.selected()["Variant"]=="Click-fit"
    click(d,"Apply to macro")
    assert d.studio.editor.recipe.steps[-1].name=="threshold_range"
    assert np.array_equal(d.studio.editor.recipe.run(d.studio.input),d.data>=d.selected()[VALUE])
    path = tmp_path/"counts.csv"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
    click(d,"Export CSV...")
    with path.open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==12 and rows[1]["fragility_score"] and rows[1]["separation"]
    d.mode.setCurrentIndex(2)
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path.with_suffix(".json")),""))
    click(d,"Load sidecar...")
    assert d.mode.currentIndex()==0 and d.results and d.data is None
    assert d.table.rowCount()==len(d.results) and not d.apply_button.isEnabled()
    capture(d,"counts-restored")
    assert d.studio.editor.recipe.steps[-1].name=="gaussian"


def test_fixed_and_auto(dialog,tmp_path,monkeypatch):
    d = dialog
    d.mode.setCurrentIndex(3)
    d.fixed.setText("invalid")
    click(d,"Run")
    assert "numeric" in d.status.text()
    d.fixed.setText("45, 80")
    d.quality.setChecked(True)
    path = tmp_path/"truth.csv"
    path.write_text("x,y\n50,45\n96,50\n")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    click(d,"Load reference...")
    click(d,"Run")
    assert len(d.results)==12,d.status.text()
    assert d.winner()["f1"]>0
    capture(d,"reference")
    d.accessible.setChecked(True)
    click(d,"Open mask preview")
    d.viewer.slice.setValue(1)
    assert "purple missed" in d.viewer.status.text()
    capture(d.viewer,"matches")
    d.viewer.close()
    d.table.sortItems(3,C.Qt.DescendingOrder)
    d.table.selectRow(0)
    assert d.selected()["Count"]==max(r.get("Count",0) for r in d.results)
    click(d,"Clear")
    assert d.reference is None and d.table.rowCount()==0


def test_batch(dialog,tmp_path,monkeypatch):
    d = dialog
    files = [str(tmp_path/f"image-{i}.tif") for i in range(2)]
    for path in files:
        tifffile.imwrite(path,demo_data(),photometric="minisblack")
    output = str(tmp_path/"batch.csv")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileNames",lambda *a:(files,""))
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(output,""))
    click(d,"Run batch...")
    end = time.monotonic()+45
    while d.job is not None and time.monotonic()<end:
        QTest.qWait(20)
    assert len(d.batch_results)==20,d.status.text()
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(output,""))
    click(d,"Open batch heatmap...")
    table = d.viewer.findChild(W.QTableWidget)
    assert table.rowCount()==2 and table.item(0,0).text().isnumeric()
    metric = d.viewer.findChild(W.QComboBox)
    metric.setCurrentText("Agreement")
    assert metric.currentText()=="Agreement"
    assert 0<=float(table.item(1,1).text())<=1
    capture(d.viewer,"batch-heatmap")


def test_channels_and_series(dialog,tmp_path,monkeypatch):
    d=dialog
    data=demo_data()
    d.studio.channels={"C1":data,"C2":data//2}
    d.studio.primary.addItems(["C1","C2"])
    d.studio.primary.setCurrentText("C2")
    path=tmp_path/"two.tif"
    with tifffile.TiffWriter(path) as out:
        for i in (1,2):
            out.write(np.stack([data,data//i]),metadata={"axes":"CZYX"},photometric="minisblack")
    dest=tmp_path/"both.csv"
    monkeypatch.setattr(W.QFileDialog,"getOpenFileNames",lambda *a:([str(path)],""))
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(dest),""))
    checked=[]
    def choose():
        prompt=W.QApplication.activeModalWidget()
        boxes=prompt.findChildren(W.QCheckBox)
        checked.extend(b.text() for b in boxes if b.isChecked())
        for b in boxes:
            b.setChecked(True)
        prompt.accept()
    C.QTimer.singleShot(50,choose)
    click(d,"Run batch...")
    end=time.monotonic()+45
    while d.job is not None and time.monotonic()<end:
        QTest.qWait(20)
    assert checked==["C2"]
    assert len(d.batch_results)==40,d.status.text()
    with dest.open(encoding="utf8") as f:
        assert {(r["series_index"],r["channel_index"]) for r in csv.DictReader(f)}=={
            ("0","1"),("0","2"),("1","1"),("1","2")}
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(dest),""))
    click(d,"Open batch heatmap...")
    table=d.viewer.findChild(W.QTableWidget)
    assert table.rowCount()==4 and table.columnCount()==10
    assert all(table.item(r,i).text().isnumeric() for r in range(4) for i in range(10))
    assert table.item(0,1).toolTip()!=table.item(3,1).toolTip()
    capture(d.viewer,"batch-channels")


def test_java_sidecar(dialog,tmp_path,monkeypatch):
    import json
    path = tmp_path/"parameters.json"
    path.write_text(json.dumps(dict(schemaVersion=1,results=[dict(variant="Saved",thresholdValue=50,count=4,
             coverage=0.25,recommended=True,agreement=0.9)],settings=dict(countingMode="OBJECTS_3D",
           thresholdMode="FIXED_VALUES",fixedThresholds=[50,100],minSize=0,maxSize="Infinity",darkBackground=True))))
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    original = dialog.studio.editor.recipe
    click(dialog,"Load sidecar...")
    assert dialog.studio.editor.recipe is original
    assert dialog.selected()["Coverage %"]==25 and dialog.winner()["Count"]==4
    assert not dialog.preview_button.isEnabled() and dialog.data is None
    click(dialog,"Run")
    assert [r[VALUE] for r in dialog.results]==[50,100]
    assert dialog.results[0]["Count mode"]==COUNTERS[1]


def test_cell_counter_and_region_references(tmp_path):
    from zipfile import ZipFile
    path = tmp_path/"counter.xml"
    path.write_text("<Root><Marker><MarkerX>2</MarkerX><MarkerY>3</MarkerY><MarkerZ>2</MarkerZ></Marker></Root>")
    assert _load_reference(path,(2,8,8))==[(1,3,2)]
    roi = pytest.importorskip("roifile")
    area = roi.ImagejRoi.frompoints(np.array([[1,1],[4,1],[4,4],[1,4]]))
    area.roitype = roi.ROI_TYPE.POLYGON
    path = tmp_path/"regions.zip"
    with ZipFile(path,"w") as out:
        out.writestr("object.roi",area.tobytes())
    labels = _load_reference(path,(8,8))
    assert labels[2,2]==1 and np.count_nonzero(labels)==9


@pytest.mark.skipif(not os.getenv("FIJI_HOME"),reason="Requires ImageJ classes")
def test_live_reference_with_imagej_regions(dialog,monkeypatch):
    from MacroBuilder import counts
    jpype=pytest.importorskip("jpype")
    if not jpype.isJVMStarted():
        jar=next((Path(os.environ["FIJI_HOME"])/"jars").glob("ij-[0-9]*.jar"))
        jpype.startJVM("-Djava.awt.headless=true","-Xmx128m","-XX:ActiveProcessorCount=1",classpath=[str(jar)])
    roi=jpype.JClass("ij.gui.Roi")(2,3,6,8)
    roi.setPosition(2)

    class Manager:
        def getCount(self):
            return 1

        def getRoisAsArray(self):
            return [roi]

    monkeypatch.setattr(counts,"live_manager",Manager)
    monkeypatch.setattr(W.QMessageBox,"question",lambda *_:W.QMessageBox.Yes)
    d=Counts(dialog.studio)
    try:
        assert d.reference is not None,d.status.text()
        assert d.reference.sum()==48 and d.reference[1,3,2]==1
        assert not d.reference[0].any()
    finally:
        d.close()


def test_home_dialog_clicks(tmp_path,monkeypatch,dialog):
    from MacroBuilder.session import Session
    monkeypatch.setattr("MacroBuilder.session.session_settings",
                        lambda:C.QSettings(str(tmp_path/"counts.ini"),C.QSettings.IniFormat))
    home = Session()
    home.show()
    try:
        QTest.mouseClick(home.tiles[2],C.Qt.LeftButton)
        app = W.QApplication.instance()
        app.processEvents()
        d = home.child
        d.counting.setCurrentIndex(1)
        click(d,"Run")
        assert d.winner() is not None,d.status.text()
        capture(d,"counts-home")
        click(d,"Apply to macro")
        assert home.recipe.steps[-1].name=="threshold_range"
        d.close()
        app.processEvents()
    finally:
        home.close()

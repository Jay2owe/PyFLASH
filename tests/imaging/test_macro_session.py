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
    tifffile.imwrite(path,data,ome=True,metadata={"axes":"TCZYX","PhysicalSizeX":500,"PhysicalSizeXUnit":"nm",
                     "PhysicalSizeY":.5,"PhysicalSizeZ":2},photometric="minisblack")
    monkeypatch.setattr(W.QInputDialog,"getInt",lambda *_:(2,True))
    channels,name=session.read_series(path)
    assert "T 2" in name
    assert session.source_spacing==pytest.approx((2,.5,.5))
    np.testing.assert_array_equal(channels["C2"],data[1,1])
    session.select(path)
    np.testing.assert_array_equal(session.channels["C2"],data[1,1])


def test_live_fiji_recorder(session,tmp_path):
    """Use Fiji's real invisible Recorder, including a pending final command."""
    import subprocess
    if not os.getenv("FIJI_HOME") or (sys.platform!="win32" and not os.getenv("DISPLAY")):
        pytest.skip("Needs Fiji and a desktop for the invisible Java Recorder")
    jars=Path(os.environ["FIJI_HOME"])/"jars"
    cp=os.pathsep.join(str(next(jars.glob(p))) for p in ("ij-1*.jar","groovy-[0-9]*.jar"))
    session.accept_recipe(MacroBuilder.Macro().then("multiply",value=2),"starting filter")
    click(session,session.tiles[1])
    w=session.child
    click(w,"Connect Fiji")
    folder=w.live.folder
    script=tmp_path/"exercise.groovy"
    script.write_text(r"""
import ij.plugin.frame.Recorder
def r=new Recorder(false)
assert !r.isVisible()
Recorder.recordString('run("Add...", "value=100");\n')
def bridge=new File(args[0])
new GroovyShell().evaluate(bridge)
Recorder.recordString('run("Add...", "value=3 stack");\n')
def dir=bridge.parentFile
for(int i=0;i<250 && dir.exists();i++) Thread.sleep(100)
assert !dir.exists()
assert Recorder.record
System.exit(0)
""",encoding="utf8")
    proc=subprocess.Popen(["java","-XX:ActiveProcessorCount=2","-Xmx256m","-cp",cp,
                           "groovy.ui.GroovyMain",str(script),str(w.live.script)],
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        for _ in range(200):
            QTest.qWait(100)
            if len(w.editor.recipe.steps)>1 or proc.poll() is not None or w.live is None:
                break
        assert len(w.editor.recipe.steps)==2,w.notice.text()
        assert not w.use.isEnabled()
        np.testing.assert_allclose(w.output,session.image.astype(float)*2+3,rtol=1e-6)
        capture(w,"macro-fiji")
        w.resize(760,540)
        capture(w,"macro-fiji-small")
        click(w,"Stop Fiji")
        for _ in range(50):
            QTest.qWait(100)
            if w.live is None:
                break
        assert not folder.exists() and w.use.isEnabled(),w.notice.text()
        assert proc.wait(timeout=5)==0
        click(w,"Use this filter")
        assert [s.name for s in session.recipe.steps]==["multiply","add"]
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_connector_launch_filter():
    from MacroBuilder.live import FijiCapture
    live=FijiCapture(MacroBuilder.Macro())
    try:
        commands=live.folder/"commands"
        launch=f'run("script:{live.script}");\n'
        commands.write_text(launch+'run("Add...", "value=3 stack");\n',encoding="utf8")
        assert [s.name for s in live.poll().steps]==["add"]
        assert "script:" not in live.received
        commands.write_text(launch+'run("script:other.groovy");\n',encoding="utf8")
        with pytest.raises(ValueError,match="other.groovy"):
            live.poll()
    finally:
        live.close()


def test_recorder_sample(session,tmp_path,monkeypatch):
    image=session.image.copy()
    path=tmp_path/"sample.tif"
    data=np.arange(1200,dtype=np.uint16).reshape(30,40)
    tifffile.imwrite(path,data)
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *_:(str(path),""))
    click(session,session.tiles[1])
    r=session.child
    click(r,"Open sample")
    np.testing.assert_array_equal(r.input,data)
    r.editor.search.setText("Gaussian Blur")
    click(r,"Apply and record")
    np.testing.assert_allclose(r.output,r.editor.recipe.run(data))
    click(r,"Use this filter")
    np.testing.assert_array_equal(session.image,image)
    assert session.recipe.steps[0].name=="gaussian"


def test_live_unsupported(session):
    click(session,session.tiles[1])
    r=session.child
    click(r,"Connect Fiji")
    folder=r.live.folder
    (folder/"commands").write_text('run("Add...", "value=2");')
    r.poll_fiji()
    original=r.output.copy()
    (folder/"commands").write_text('run("Unrecognised plugin");')
    r.poll_fiji()
    assert r.problem and not r.use.isEnabled()
    np.testing.assert_array_equal(original,r.output)
    (folder/"commands").write_text('run("Add...", "value=2");')
    r.poll_fiji()
    assert not r.problem
    np.testing.assert_array_equal(original,r.output)
    click(r,"Cancel")
    assert not folder.exists() and not session.recipe.steps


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
    assert not r.use.isEnabled() and not r.script.toPlainText()
    r.editor.search.setText("Gaussian Blur")
    click(r,"Apply and record")
    click(r,"Start over")
    assert r.editor.recipe.to_dict()==seed
    click(r,"Clear all")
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
    click(h.child,"Clear all")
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
    click(h,"Run as batch...")
    dialog=h.child
    dialog.folder.setText(str(src))
    click(dialog,"Preview")
    wait_batch(dialog)
    dialog.output.setText(str(tmp_path/"batch"))
    click(dialog,"Run")
    wait_batch(dialog)
    assert h.progress.text()=="Complete"
    np.testing.assert_allclose(tifffile.imread(next((tmp_path/"batch").glob("*.tif"))),h.recipe.run(a))
    click(dialog,"Run")
    assert "exists" in dialog.status.text()
    closed=[]
    dialog.finished.connect(closed.append)
    click(dialog,"Close")
    assert closed == [W.QDialog.Rejected]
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


def wait_batch(dialog):
    for _ in range(500):
        QTest.qWait(10)
        if dialog.job is None:
            return
    pytest.fail(dialog.status.text())


def open_batch(home):
    home.accept_recipe(MacroBuilder.Macro().gaussian(sigma=1),"Practice")
    click(home,"Run as batch...")
    return home.child


def report(folder):
    import csv
    with (folder/"Macro_Builder_Batch_Run.csv").open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def test_batch_preview_and_series(session,tmp_path):
    session.primary="C1"
    dialog=open_batch(session)
    root=tmp_path/"examples"
    (root/"day2").mkdir(parents=True)
    a=np.arange(600,dtype=np.uint16).reshape(20,30)
    tifffile.imwrite(root/"control.tif",a)
    tifffile.imwrite(root/"day2"/"control.tif",a)
    (root/"broken.TIF").write_bytes(b"bad")
    (root/"notes.txt").write_text("skip")
    dialog.folder.setText(str(root))
    dialog.pattern.setText("[")
    click(dialog,"Preview")
    wait_batch(dialog)
    assert dialog.table.rowCount()==0 and "unterminated" in dialog.status.text()
    dialog.pattern.setText(r"(?i).*\.tif")
    click(dialog,"Preview")
    wait_batch(dialog)
    assert dialog.table.rowCount()==3
    out=tmp_path/"loose"
    dialog.output.setText(str(out))
    dialog.resize(810,570)
    capture(dialog,"batch-folder")
    click(dialog,"Select none")
    assert not dialog.run_button.isEnabled()
    click(dialog,"Select all")
    click(dialog,"Run")
    wait_batch(dialog)
    assert sorted(row["status"] for row in report(out))==["FAILED","SUCCESS","SUCCESS"]
    assert (out/"day2"/"control_MacroBuilder.tif").is_file()
    dialog.recursive.setChecked(False)
    assert not dialog.run_button.isEnabled()
    click(dialog,"Preview")
    wait_batch(dialog)
    assert dialog.table.rowCount()==2
    click(dialog,"Close")
    session.primary="C2"
    dialog=open_batch(session)
    assert not dialog.isModal()
    session.primary="C1"
    path=tmp_path/"series.tif"
    pixels=np.stack([np.stack([a,a*2]),np.stack([a*3,a*4])])
    with tifffile.TiffWriter(path) as writer:
        writer.write(a,photometric="minisblack")
        writer.write(pixels,photometric="minisblack",metadata={"axes":"TCYX"})
    QTest.mouseClick(dialog.container_mode,C.Qt.LeftButton,pos=C.QPoint(8,dialog.container_mode.height()//2))
    W.QApplication.processEvents()
    assert not dialog.table.rowCount()
    dialog.container.setText(str(path))
    click(dialog,"List series")
    wait_batch(dialog)
    assert dialog.table.rowCount()==2,dialog.status.text()
    out=tmp_path/"selected"
    dialog.output.setText(str(out))
    dialog.table.sortItems(1,C.Qt.DescendingOrder)
    click(dialog,"Select none")
    cell=dialog.table.item(0,0)
    dialog.table.setCurrentItem(cell)
    QTest.keyClick(dialog.table,C.Qt.Key_Space)
    assert [x.index for x in dialog.selected()]==[1]
    dialog.resize(1200,790)
    capture(dialog,"batch-series")
    click(dialog,"Run")
    wait_batch(dialog)
    rows=report(out)
    assert [(r["series_index"],r["frames"],r["status"]) for r in rows]==[("1","2","SUCCESS")]
    np.testing.assert_allclose(tifffile.imread(rows[0]["output"]),
                               np.stack([session.recipe.run(frame[1]) for frame in pixels]))
    click(dialog,"Close")


def test_batch_cancel(session,tmp_path,monkeypatch):
    from threading import Event
    from MacroBuilder import batch_jobs
    dialog=open_batch(session)
    for name in ("a","b","c"):
        tifffile.imwrite(tmp_path/(name+".tif"),np.ones((20,30),dtype=np.uint8))
    dialog.folder.setText(str(tmp_path))
    click(dialog,"Preview")
    wait_batch(dialog)
    started,release=Event(),Event()
    original=batch_jobs.frames

    def paused(item):
        if item.path.stem=="b":
            started.set()
            assert release.wait(5)
        yield from original(item)

    monkeypatch.setattr(batch_jobs,"frames",paused)
    out=tmp_path/"partial"
    dialog.output.setText(str(out))
    click(dialog,"Run")
    try:
        assert started.wait(3)
        click(dialog,"Cancel batch")
        assert not session.close() and session.isVisible()
        assert not dialog.close() and dialog.isVisible()
    finally:
        release.set()
        wait_batch(dialog)
    assert [r["status"] for r in report(out)]==["SUCCESS","CANCELLED"]
    assert [p.name for p in out.glob("*.tif")]==["a_MacroBuilder.tif"]
    assert dialog.status.text().startswith("Cancelled")
    click(dialog,"Close")

def test_batch_bioformats_selected_series(tmp_path,monkeypatch):
    from MacroBuilder import batch_jobs
    path=tmp_path/"sample.czi"
    path.touch()
    calls=[]

    def reader(source,series=-1,frame=0):
        calls.append((series,frame))
        if series<0:
            return [[1,1,1,4,5],[2,3,2,4,5]]
        data=np.empty((2,3,4,5),dtype=np.uint16)
        data[0]=10+frame
        data[1]=2
        return data

    monkeypatch.setattr(batch_jobs,"read_container",reader)
    inputs=batch_jobs.discover(path,container=True)
    recipe=MacroBuilder.Macro().combine("C2",operation="subtract")
    out=tmp_path/"results"
    assert batch_jobs.execute(inputs[1:],recipe,out,"C1",lambda:False,lambda *_:None)==(1,0)
    assert calls==[(-1,0),(1,0),(1,1)]
    pixels=tifffile.imread(report(out)[0]["output"])
    assert pixels.shape==(2,3,4,5)
    np.testing.assert_array_equal(pixels[0],8)
    np.testing.assert_array_equal(pixels[1],9)


def test_editor_image_picker(session,tmp_path,monkeypatch):
    from MacroBuilder.desktop import Studio
    from PIL import Image
    raw=np.arange(48*64,dtype=np.uint8).reshape(48,64)
    bitmap=tmp_path/"input.png"
    Image.fromarray(raw).save(bitmap)
    session.select(bitmap)
    np.testing.assert_array_equal(session.image,raw)
    w=Studio()
    w.show()
    W.QApplication.processEvents()
    try:
        current=bitmap
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(current),""))
        click(w,"Open image")
        np.testing.assert_array_equal(w.input,raw)
        current=tmp_path/"sample.ome.tif"
        data=np.stack([raw,255-raw])
        with tifffile.TiffWriter(current,ome=True) as out:
            out.write(raw[:10],metadata={"axes":"YX"})
            out.write(data,metadata={"axes":"CYX"},photometric="minisblack")
        monkeypatch.setattr(W.QInputDialog,"getItem",lambda *args:(args[3][-1],True))
        monkeypatch.setattr(W.QInputDialog,"getText",lambda *args,**kwargs:("Partner",True))
        click(w,"Add channel")
        np.testing.assert_array_equal(w.channels["Partner"],data[1])
        current=tmp_path/"bad.png"
        Image.fromarray(raw[:12]).save(current)
        click(w,"Add channel")
        assert "same dimensions" in w.status.text()
        np.testing.assert_array_equal(w.input,raw)
        current=tmp_path/"sample.ome.tif"
        monkeypatch.setattr(W.QInputDialog,"getItem",lambda *args:("",False))
        click(w,"Open image")
        assert list(w.channels)==["Partner"]
        monkeypatch.setattr(W.QInputDialog,"getItem",lambda *args:(args[3][-1],True))
        click(w,"Open image")
        assert list(w.channels)==["C1","C2"]
        w.primary.setCurrentText("C2")
        np.testing.assert_array_equal(w.input,data[1])
        capture(w,"editor-series")
    finally:
        w.close()


def test_filter_units(session,tmp_path,monkeypatch):
    from MacroBuilder.units import pixel_sizes
    path=tmp_path/"calibrated.ome.tif"
    data=np.zeros((3,38,62),np.uint16)
    data[:,10:25,16:30]=255
    tifffile.imwrite(path,data,ome=True,photometric="minisblack",
                     metadata={"axes":"ZYX","PhysicalSizeX":500,"PhysicalSizeXUnit":"nm",
                               "PhysicalSizeY":.5,"PhysicalSizeZ":2})
    assert pixel_sizes(path)==(2.,.5,.5)
    session.select(path)
    click(session,session.tiles[0])
    w=session.child
    e=w.editor
    e.search.setText("Gaussian Blur")
    assert e.spacing==(2,.5,.5)
    spin=e.inputs["sigma"]
    assert "µm" in e.form.labelForField(spin).text()
    spin.setValue(2)
    assert spin.text()=="2"
    click(w,"Add step")
    assert e.recipe.steps[-1].params["sigma"]==4
    e.canvas.edit(e.canvas.key)
    assert e.inputs["sigma"].value()==2
    capture(w,"filter-width")
    e.inputs["sigma"].setValue(1.5)
    click(w,"Replace selected")
    assert e.recipe.steps[-1].params["sigma"]==3
    recipe=tmp_path/"calibrated.json"
    e.recipe.save(recipe)
    np.testing.assert_allclose(MacroBuilder.Macro.load(recipe).run(data),
                               MacroBuilder.Macro().gaussian(sigma=3).run(data))
    e.show_parameters("median",{"radius":3})
    assert e.inputs["radius"].value()==1.5
    e.inputs["radius"].setValue(.8)
    old=e.recipe
    click(w,"Add step")
    assert e.recipe is old and "multiples" in w.status.text()
    e.set_spacing((2,.5,.25))
    e.show_parameters("gaussian_3d",{"x":4,"y":4,"z":2})
    assert [e.inputs[k].value() for k in "xyz"]==[1.,2.,4.]
    assert e.pixel_values()==dict(x=4,y=4,z=2)
    e.show_parameters("gaussian",{"sigma":3})
    assert "pixels" in e.form.labelForField(e.inputs["sigma"]).text()
    assert e.inputs["sigma"].value()==3
    e.set_spacing(None)
    e.show_parameters("gaussian_3d",{"x":4,"y":4,"z":2})
    assert [e.inputs[k].value() for k in "xyz"]==[4,4,2]
    click(w,"Cancel")
    click(session,session.tiles[1])
    recorder=session.child
    recorder.editor.search.setText("Gaussian Blur")
    recorder.editor.inputs["sigma"].setValue(2)
    click(recorder,"Apply and record")
    assert recorder.editor.recipe.steps[-1].params["sigma"]==4
    click(recorder,"Cancel")


def test_local_picker(session,tmp_path):
    from MacroBuilder.local_threshold import METHODS
    click(session,session.tiles[0])
    w=session.child
    e=w.editor
    e.set_recipe(MacroBuilder.Macro().to_8bit(),reset=True)
    e.search.setText("Auto Local Threshold")
    picker=e.inputs["method"]
    assert tuple(picker.itemText(i) for i in range(picker.count()))==METHODS
    picker.setCurrentText("Phansalkar")
    e.inputs["parameter_1"].setValue(.35)
    e.inputs["parameter_2"].setValue(.6)
    e.inputs["radius"].setValue(5)
    e.inputs["white"].setChecked(False)
    click(w,"Add step")
    QTest.qWait(250)
    assert e.recipe.steps[-1].params["white"] is False
    assert e.recipe.steps[-1].params["method"]=="Phansalkar"
    expected=e.recipe.run(w.input)
    np.testing.assert_array_equal(w.output,expected)
    assert set(np.unique(expected))=={0,255}
    capture(w,"filter-method")
    for ext in ("ijm","json"):
        path=tmp_path/("method."+ext)
        e.recipe.save(path)
        loaded=MacroBuilder.Macro.load(path)
        np.testing.assert_array_equal(loaded.run(w.input),expected)
        assert loaded.steps[-1].params==e.recipe.steps[-1].params
    e.canvas.edit(e.canvas.key)
    assert e.inputs["parameter_1"].value()==.35
    e.inputs["method"].setCurrentText("Contrast")
    assert not e.inputs["parameter_1"].isEnabled()
    e.inputs["white"].setChecked(True)
    click(w,"Replace selected")
    assert e.recipe.steps[-1].params["method"]=="Contrast"
    assert " white stack" in e.recipe.to_imagej()
    click(w,"Cancel")

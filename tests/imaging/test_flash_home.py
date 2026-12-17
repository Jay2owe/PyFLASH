import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
from PyFLASH import imaging
from PyFLASH.imaging import home


def click(w,text):
    b=next(b for b in w.findChildren(W.QPushButton) if b.text()==text)
    assert b.isVisible() and b.isEnabled()
    QTest.mouseClick(b,Q.Qt.LeftButton)
    W.QApplication.processEvents()


def test_recent_times():
    now=10_000_000
    for delta,label in [(-5,"now"),(59,"now"),(60,"1m ago"),(3599,"59m ago"),(3600,"1h ago"),
                        (86400,"1d ago"),(604800,"1w ago"),(2591999,"4w ago"),(2592000,"1mo ago")]:
        assert home.last_opened(now-delta,now)==label
    for timestamp in [None,0,"invalid"]:
        assert home.last_opened(timestamp,now)=="unknown"


@pytest.fixture(scope="module")
def app():
    instance=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for font in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/font))
        instance.setFont(G.QFont("Segoe UI",10))
        assert G.QFontMetrics(instance.font()).inFont("W")
    return instance


def test_reconnect_project(tmp_path,monkeypatch,app):
    from PyFLASH.imaging.fields import demo_data
    monkeypatch.setattr(home,"settings",lambda:Q.QSettings(str(tmp_path/"recent.ini"),Q.QSettings.IniFormat))
    old=tmp_path/"old"/"Team Dropbox"/"Experiment"/"Animals.pyflash"
    root=tmp_path/"new"/"Team Dropbox"
    monkeypatch.setenv("DROPBOX",str(root))
    moved=root/"Experiment"/old.name
    moved.parent.mkdir(parents=True)
    home.Project(demo_data(),{"method":"otsu","centroid_roi":True}).save(moved)
    home.remember(old)
    h=imaging.launch(home=True)
    app.processEvents()
    prompts=[]
    def respond(answer):
        def choose():
            box=app.activeModalWidget()
            prompts.extend(label.text() for label in box.findChildren(W.QLabel))
            if os.getenv("IMAGING_CAPTURE"):
                box.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/"reconnect-project.png"))
            box.findChild(W.QDialogButtonBox).button(answer).click()
        Q.QTimer.singleShot(75,choose)
        h.list.setCurrentRow(0)
        QTest.keyClick(h.list,Q.Qt.Key_Return)
        app.processEvents()
    respond(W.QDialogButtonBox.Cancel)
    assert str(moved) in prompts[-1] and h.isVisible()
    assert home.recent()[0]["path"]==str(old)
    invalid=tmp_path/"bad.pyflash"
    invalid.write_bytes(b"broken")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(invalid),""))
    click(h.list.itemWidget(h.list.item(0)),"Locate...")
    assert h.isVisible() and "not loaded" in h.status.text()
    assert home.recent()[0]["path"]==str(old)
    respond(W.QDialogButtonBox.Open)
    assert h.workspace.isVisible() and len(h.workspace.fields)==6
    assert [r["path"] for r in home.recent()]==[str(moved)]
    h.workspace.close()
    h.show()
    home.remember(old)
    h.refresh()
    monkeypatch.setattr("PyFLASH.imaging.reconnect.confirm_match",lambda *a:True)
    h.action(h.list.item(0),"Edit project")
    app.processEvents()
    assert h.builder.isVisible() and h.builder.table.rowCount()==6
    assert [r["path"] for r in home.recent()]==[str(moved)]
    h.builder.reject()
    h.close()


def test_multiple_project_matches_require_selection(tmp_path,monkeypatch):
    from PyFLASH.imaging.reconnect import locate_project
    stored=tmp_path/"old"/"OneDrive - Example"/"Mouse.pyflash"
    for variable in ("OneDriveCommercial","OneDriveConsumer"):
        root=tmp_path/variable/stored.parent.name
        root.mkdir(parents=True)
        (root/stored.name).touch()
        monkeypatch.setenv(variable,str(root))
    choices=[]
    monkeypatch.setattr(W.QInputDialog,"getItem",lambda *a:choices.extend(a[3]) or ("",False))
    assert locate_project(None,stored) is None
    assert len(choices)==2
    monkeypatch.setattr(W.QInputDialog,"getItem",lambda *a:(a[3][1],True))
    assert locate_project(None,stored)==root/stored.name


def test_home(tmp_path,monkeypatch,app):
    monkeypatch.setattr(home,"settings",lambda:Q.QSettings(str(tmp_path/"prefs.ini"),Q.QSettings.IniFormat))
    chooser=imaging.launch(home=True)
    app.processEvents()
    click(chooser,"Use practice images")
    w=chooser.workspace
    assert w.isVisible() and not chooser.isVisible() and w.fields
    folder=tmp_path/"Fields"
    folder.mkdir()
    saved=folder/"Practice fields.pyflash"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(saved),""))
    click(w,"Save project")
    assert saved.exists(),w.status.text()
    assert home.recent()[0]["path"]==str(saved)
    w.close()
    h=imaging.launch(home=True)
    app.processEvents()
    assert h.isVisible() and h.list.item(0).text().startswith("> Continue  Practice fields")
    assert "Last opened now" in h.list.item(0).text()
    assert "Saved: 6 images" in h.list.item(0).text()
    # An externally replaced snapshot must not show a stale summary.
    stamp=saved.stat().st_mtime_ns
    os.utime(saved,ns=(stamp,stamp+10_000_000_000))
    h.refresh()
    assert "Saved:" not in h.list.item(0).text()
    import json
    old={"label":"Old project","path":str(folder/"Old.pyflash")}
    home.settings().setValue("recent",json.dumps(home.recent()+[old]))
    h.refresh()
    assert "Continue" not in h.list.item(1).text()
    assert "Missing" in h.list.item(1).text() and "unknown" in h.list.item(1).text()
    app.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert h.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/"locate-project.png"))
    found=tmp_path/"Found.pyflash"
    found.write_bytes(saved.read_bytes())
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(found),""))
    click(h.list.itemWidget(h.list.item(1)),"Locate...")
    assert h.workspace.isVisible() and h.workspace.origin.text()==found.name
    assert home.recent()[0]["path"]==str(found) and home.recent()[0]["label"]=="Old project"
    h.workspace.close()
    h.show()
    app.processEvents()
    assert "Available" in h.list.item(0).text()
    pos=h.list.visualItemRect(h.list.item(0)).center()
    QTest.mouseClick(h.list.viewport(),Q.Qt.LeftButton,pos=pos)
    QTest.mouseDClick(h.list.viewport(),Q.Qt.LeftButton,pos=pos)
    app.processEvents()
    assert h.workspace.isVisible() and h.workspace.origin.text()==found.name
    h.workspace.close()
    h.show()
    h.action(h.list.item(0),"Remove from list")
    monkeypatch.setattr(W.QInputDialog,"getText",lambda *a,**kw:("Practice fields",True))
    h.action(h.list.item(0),"Edit name")
    h.action(h.list.item(0),"Remove from list")
    assert saved.exists() and not home.recent()
    h.open_path(tmp_path/"missing.pyflash")
    assert h.isVisible() and "not loaded" in h.status.text()
    mime=Q.QMimeData()
    mime.setUrls([Q.QUrl.fromLocalFile(str(folder))])
    drop=G.QDropEvent(Q.QPointF(10,10),Q.Qt.CopyAction,mime,Q.Qt.LeftButton,Q.Qt.NoModifier)
    h.dropEvent(drop)
    assert drop.isAccepted() and h.workspace.isVisible()
    assert h.workspace.origin.text()==saved.name
    assert len(h.workspace.fields)==len(w.fields)
    h.workspace.close()
    other=imaging.launch(home=True)
    app.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert other.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/"flash-home.png"))
    QTest.keyClick(other.list,Q.Qt.Key_Home)
    QTest.keyClick(other.list,Q.Qt.Key_Return)
    app.processEvents()
    assert other.workspace.isVisible()
    other.workspace.close()

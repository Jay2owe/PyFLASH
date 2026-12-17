"""Drive FLASH Home through folder import, roster correction, persistence and grouping."""
from pathlib import Path

import numpy as np
import pytest
import tifffile
from test_imaging_parity import app,capture,click,Q,W
from PyFLASH.imaging import home
from PyFLASH.imaging.fields import demo_data
from PyFLASH.imaging.project import Project
from PyFLASH.imaging.project_inputs import inspect_file,read_roster


def test_edit_saved_project(app,tmp_path,monkeypatch):
    from dataclasses import replace
    monkeypatch.setattr(home,"settings",lambda:Q.QSettings(str(tmp_path/"recent.ini"),Q.QSettings.IniFormat))
    fields=[replace(f,frame=3,hemisphere="LH",condition_axes={"Treatment":"Vehicle"},
                    roi=f.labels>0,notes="Reviewed") for f in demo_data(labelled=True)]
    tmp_path=tmp_path/"Fields"
    tmp_path.mkdir()
    source=tmp_path/"Practice fields.pyflash"
    Project(fields,{"method":"labels","centroid_roi":True},
            configuration={"windows":[[1,5]]*6},
            aggregation={"granularity":"hemisphere","output":"raw","hemispheres":["LH"]*6}).save(source)
    original=source.read_bytes()
    home.remember(source,Project.load(source))
    h=home.Home()
    h.show()
    app.processEvents()
    from qtpy.QtTest import QTest
    def choose():
        menu=app.activePopupWidget()
        try:
            action=next(a for a in menu.actions() if a.text()=="Edit project")
            QTest.mouseClick(menu,Q.Qt.LeftButton,pos=menu.actionGeometry(action).center())
        finally:
            menu.close()
    Q.QTimer.singleShot(50,choose)
    h.menu(h.list.visualItemRect(h.list.item(0)).center())
    app.processEvents()
    d=h.builder
    assert d.isVisible() and d.table.rowCount()==6
    assert d.axes==["Treatment"] and d.table.item(0,4).text()=="01"
    assert not (d.table.item(0,3).flags() & Q.Qt.ItemIsEditable)
    d.table.item(0,5).setText("RH")
    d.table.item(0,8).setText("Drug")
    d.root.setText("Practice fields")
    capture(d,"edit-project")
    d.root.setText(str(tmp_path))
    d.name.setText(source.stem)
    click(d,"Save && Open")
    assert "already exists" in d.status.text()
    d.name.setText("Updated")
    d.table.item(1,0).setCheckState(Q.Qt.Unchecked)
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args:W.QMessageBox.No)
    click(d,"Save && Open")
    assert d.isVisible() and not (tmp_path/"Updated.pyflash").exists()
    d.table.item(1,0).setCheckState(Q.Qt.Checked)
    click(d,"Save && Open")
    assert not d.isVisible(),d.status.text()
    assert h.workspace.isVisible()
    h.workspace.close()
    updated=Project.load(tmp_path/"Updated.pyflash")
    assert source.read_bytes()==original
    assert updated.aggregation["hemispheres"]==["RH"]+["LH"]*5
    assert updated.configuration["windows"]==[[1,5]]*6
    assert updated.settings["method"]=="labels"
    assert updated.fields[0].condition_axes["Treatment"]=="Drug"
    for before,after in zip(fields,updated.fields):
        assert after.frame==3 and after.notes=="Reviewed"
        np.testing.assert_array_equal(before.labels,after.labels)
        np.testing.assert_array_equal(before.roi,after.roi)
    h.show()
    assert "Updated.pyflash" in h.list.item(0).text()
    assert "Configuration   ·   Regions   ·   Object labels" in h.list.item(0).text()
    capture(h,"recent-projects",sizes=((880,530),))
    h.action(h.list.item(0),"Edit project")
    app.processEvents()
    d=h.builder
    d.table.item(0,0).setCheckState(Q.Qt.Unchecked)
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args:W.QMessageBox.Yes)
    click(d,"Save && Open")
    assert not d.isVisible(),d.status.text()
    subset=Project.load(tmp_path/"Updated edited.pyflash")
    assert len(subset.fields)==5 and subset.configuration is None
    assert all(f.roi is None and f.labels is None for f in subset.fields)
    h.workspace.close()
    h.close()


def test_builder(app,tmp_path,monkeypatch):
    monkeypatch.setattr(home,"settings",lambda:Q.QSettings(str(tmp_path/"prefs.ini"),Q.QSettings.IniFormat))
    folder=tmp_path/"Practice fields"
    folder.mkdir()
    for f in demo_data():
        directory=folder/f.condition/f.subject
        directory.mkdir(parents=True,exist_ok=True)
        tifffile.imwrite(directory/(f.image+"_LH.tif"),np.stack(list(f.channels.values())),
                         photometric="minisblack",metadata={"axes":"CZYX"})
    h=home.Home()
    h.show()
    app.processEvents()
    monkeypatch.setattr(W.QFileDialog,"getExistingDirectory",lambda *args:str(folder))
    click(h,"+ New project")
    d=h.builder
    click(d,"Add folder...")
    click(d,"Add folder...")
    assert d.table.rowCount()==6
    assert d.table.item(0,4).text()=="01"
    d.table.item(0,7).setText("")
    assert len(d.pending)==1
    click(d,"Save && Open")
    assert "condition" in d.status.text() and not list(folder.glob("*.pyflash"))
    d.table.item(0,7).setText("Wrong")
    roster=tmp_path/"roster.csv"
    roster.write_text("AnimalID,Condition,Treatment\n01,A,Drug\n1,A,Vehicle\n02,B,Drug\n2,B,Vehicle\n")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(roster),""))
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args:W.QMessageBox.No)
    click(d,"Import roster...")
    assert not d.axes and d.table.item(0,7).text()=="Wrong"
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args:W.QMessageBox.Yes)
    click(d,"Import roster...")
    assert d.axes==["Treatment"] and d.table.item(0,7).text()=="A"
    out=tmp_path/"export.tsv"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(out),""))
    click(d,"Export roster...")
    assert read_roster(out)==read_roster(roster)
    d.table.item(0,9).setText("Keep")
    d.root.setText("Practice fields")
    capture(d,"builder")
    d.root.setText(str(tmp_path))
    click(d,"Save && Open")
    assert h.workspace.isVisible(),d.status.text()
    h.workspace.close()
    saved=tmp_path/"Practice fields.pyflash"
    assert saved.is_file()
    h=home.Home()
    h.open_path(saved)
    w=h.workspace
    try:
        assert w.fields[0].hemisphere=="LH" and w.fields[0].notes=="Keep"
        assert w.fields[0].condition_axes["Treatment"]=="Drug"
        w.measure()
        assert w.run_result is not None,w.status.text()
        w.statistics()
        s=w.statistics_dialog
        app.processEvents()
        s.axis.setCurrentText("Treatment")
        preset=tmp_path/"treatment.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(preset),""))
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(preset),""))
        click(s,"Save preset...")
        s.axis.setCurrentIndex(0)
        click(s,"Open preset...")
        assert s.axis.currentText()=="Treatment"
        click(s,"Run")
        assert s.data is not None,s.info.text()
        assert s.data.Subjects.iloc[0]=="Drug (2), Vehicle (2)"
        assert set(w.run_result.summary.Condition)=={"A","B"}
        capture(s,"builder-stats")
        click(s,"Close")
        w.pipeline.export_excel()
        e=w.pipeline.dialog
        assert {k[0] for k in e.subjects}=={"Drug","Vehicle"}
        assert not e.review.isEnabled()
        from openpyxl import load_workbook
        book=tmp_path/"treatment.xlsx"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args,**kwargs:(str(book),""))
        e.export.click()
        assert book.exists(),e.status.text()
        wb=load_workbook(book)
        assert {r[0] for r in list(wb["Experimental Conditions"].values)[1:]}=={"Drug","Vehicle"}
        wb.close()
        e.close()
        assert Project.load(saved).fields[0].condition=="A"
    finally:
        w.close()


def test_series_and_roster(tmp_path):
    file=tmp_path/"set.ome.tif"
    with tifffile.TiffWriter(file,ome=True) as out:
        for i in (1,2):
            data=np.full((2,18,22),i,np.uint16)
            data[1]+=4
            out.write(data,photometric="minisblack",metadata={"axes":"TYX","PhysicalSizeX":i,"PhysicalSizeY":i})
    sources=inspect_file(file)
    assert len(sources)==2
    f=sources[1].field(2,"01","Control","Left")
    assert f.spacing_um==(2,2) and f.frame==2
    assert np.all(f.channels["Channel 1"]==6)
    roster=tmp_path/"animal.csv"
    roster.write_text("Animal,Condition\n01,A\n01,B\n")
    with pytest.raises(ValueError,match="Duplicate"):
        read_roster(roster)


def test_infer_and_review(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project_inference import prefix
    assert prefix("hAPP3Week2")=="hAPPWeek2"
    folder=tmp_path/"Study"
    raw=folder/"Raw"
    raw.mkdir(parents=True)
    for animal in ("01","02","03"):
        tifffile.imwrite(raw/f"Control_{animal}_LH.tif",np.ones((16,16),np.uint8))
    h=home.Home()
    h.show()
    h.open_path(folder)
    app.processEvents()
    d=h.builder
    assert len(d.pending)==3
    d.table.item(0,4).setText("Corrected")
    click(d,"Infer...")
    v=d.dialog
    v.method.setCurrentIndex(2)
    v.target.setCurrentText("Animal")
    assert v.grid.item(0,3).text()=="Confirmed"
    assert len(v.changes)==2
    capture(v,"infer")
    rule=tmp_path/"animal.json"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(rule),""))
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *_:(str(rule),""))
    click(v,"Save as grammar rule...")
    click(v,"Cancel")
    assert d.table.item(1,4).text()!="02"
    click(d,"Infer...")
    v=d.dialog
    click(v,"Open rule...")
    click(v,"Apply")
    assert [d.table.item(i,4).text() for i in range(3)]==["Corrected","02","03"]
    click(d,"Infer...")
    v=d.dialog
    v.method.setCurrentIndex(3)
    v.pattern.setText("^(Control)")
    click(v,"Update preview")
    click(v,"Apply")
    assert not d.pending
    d.table.item(0,7).setText("Vehicle")
    d.table.item(1,7).setText("")
    d.table.selectAll()
    d.fill(7,"Fill blanks (from above)")
    assert [d.table.item(i,7).text() for i in range(3)]==["Vehicle","Vehicle","Control"]
    d.reject()
    h.close()

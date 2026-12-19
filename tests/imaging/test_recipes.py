import json
import os
from zipfile import ZipFile

import pytest
from test_imaging_parity import Workspace,app,click,capture,W,Q,QTest
from PyFLASH.imaging.recipes import BUILTINS,normalize,load_recipe,save_recipe,check_data


def test_flash_resource_recipes():
    if not os.getenv("FLASH_JAR"):
        pytest.skip("Set FLASH_JAR to compare the released selections")
    with ZipFile(os.environ["FLASH_JAR"]) as jar:
        files=[json.loads(jar.read(n)) for n in jar.namelist()
               if n.startswith("pipeline_recipes/") and n.endswith(".json")]
    assert {d["name"]:tuple(d["analyses"]) for d in files}==BUILTINS


def test_recipe_choices(app,tmp_path,monkeypatch):
    w=Workspace()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    p=w.pipeline
    try:
        for name,expected in BUILTINS.items():
            p.recipe.setCurrentText(name)
            p.recipe.activated.emit(p.recipe.currentIndex())
            assert p.stages()==normalize(expected)
        p.pick_recipe(1)
        capture(w,"recipe")
        click(p,"Check my data")
        capture(p.dialog,"preflight")
        assert p.dialog.findChild(W.QTableWidget).rowCount()>=5
        click(p.dialog,"Close")
        path=tmp_path/"selection.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(path),""))
        click(p,"Save selection...")
        assert load_recipe(path)==p.stages()
        with pytest.raises(FileExistsError):
            save_recipe(path,p.stages())
        p.clear()
        assert not p.stages()
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
        click(p,"Open recipe...")
        assert p.stages()==normalize(BUILTINS["Standard 3D + Intensity"])
        path.write_text('{"analyses":["bad"]}',encoding="utf8")
        before=p.stages()
        click(p,"Open recipe...")
        assert p.stages()==before
        calls=[]
        def cancel(d):
            calls.append(type(d).__name__)
            d.reject()
            return False
        monkeypatch.setattr(p,"review_stage",cancel)
        p.run()
        assert calls==["Regions"] and w.run_result is None and not p.last_run
        p.apply_recipe("Measure",["ThreeDObject","Intensity"])
        p.run()
        assert w.run_result is not None,w.status.text()
        assert "planes" in w.run_result.tables
        p.clear()
        p.pick_recipe(p.recipe.findText("Last run"))
        assert p.selected()=={0,1} and len(p.stages())==2
        w.load_demo()
        assert not p.last_run and p.stages()==("ThreeDObject",)
    finally:
        w.close()


def test_check_data(app):
    from dataclasses import replace
    w=Workspace()
    try:
        f=replace(w.fields[0],spacing_um=None)
        w.fields=[f,f]
        rows=check_data(w,["Deconvolution","LineDistance","Statistics"])
        assert {"Calibration","Images"}<={topic for status,topic,_ in rows if status=="Fix"}
        assert {"Lines","Statistics"}<={topic for status,topic,_ in rows if status=="Review"}
        assert w.run_result is None
    finally:
        w.close()


def test_quick_count_dialogs(app):
    w=Workspace()
    w.fields=w.fields[:1]
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    p=w.pipeline
    p.pick_recipe(p.recipe.findText("Quick cell count"))
    seen=[]
    errors=[]
    timer=Q.QTimer()
    def handle():
        d=app.activeModalWidget()
        if d is None or d is not p.dialog:
            return
        timer.stop()
        try:
            seen.append(type(d).__name__)
            if seen==["Regions"]:
                d.name.setText("Left")
                click(d,"Next")
                for x,y in [(5,5),(40,5),(40,38),(5,38)]:
                    pos=d.canvas.mapFromScene(x+.5,y+.5)
                    QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
                click(d,"Apply")
            else:
                assert seen==["Regions","AggregationDialog"]
                click(d,"Combine")
            assert not d.isVisible(),d.error.text()
        except BaseException as exc:
            errors.append(exc)
            d.reject()
        timer.start(30)
    timer.timeout.connect(handle)
    timer.start(30)
    try:
        click(p,"Run")
        if errors:
            raise errors[0]
        assert seen==["Regions","AggregationDialog"],w.status.text()
        assert p.last_run==normalize(BUILTINS["Quick cell count"])
        assert w.run_result.fields.Count.tolist()==[1]
        capture(w,"quick-count")
    finally:
        timer.stop()
        w.close()


def test_export_checks(app,tmp_path,monkeypatch):
    from PyFLASH.imaging import recipes
    from types import SimpleNamespace
    w=Workspace()
    try:
        w.project_root=tmp_path
        recipes.check_destination(tmp_path)
        monkeypatch.setattr(recipes.shutil,"disk_usage",lambda root:SimpleNamespace(free=0))
        assert ("Review","Project folder") in [row[:2] for row in check_data(w,["Intensity"])]
        with pytest.raises(OSError,match="space"):
            recipes.check_destination(tmp_path)
        monkeypatch.setattr(recipes.os,"access",lambda *args:False)
        assert ("Review","Output") in [row[:2] for row in check_data(w,["Intensity"])]
        with pytest.raises(OSError,match="writable"):
            recipes.check_destination(tmp_path)
        assert not list(tmp_path.iterdir())
    finally:
        w.close()


def test_truncated_tiff(tmp_path):
    from PyFLASH.imaging.fields import read_tiff
    import tifffile
    import numpy as np
    path=tmp_path/"incomplete.tif"
    tifffile.imwrite(path,np.ones((32,32),np.uint16))
    assert read_tiff(path,subject="01",condition="A").image==path.name
    with path.open("r+b") as out:
        out.truncate(path.stat().st_size-10)
    with pytest.raises(ValueError,match="Incomplete"):
        read_tiff(path,subject="01",condition="A")


@pytest.mark.parametrize("name",[key for key in BUILTINS if key!="Quick cell count"])
def test_run_bundled(app,tmp_path,monkeypatch,name):
    from qtpy import API_NAME
    if API_NAME!="PySide6":
        pytest.skip("Exercise the integrated figure editor in PySide6")
    w=Workspace()
    w.show()
    w.load_demo()
    w.show_pipeline(True)
    p=w.pipeline
    app.processEvents()
    p.pick_recipe(p.recipe.findText(name))
    selected=normalize(BUILTINS[name])
    if "LineDistance" in selected:
        with pytest.raises(ValueError,match="reference line"):
            w.project()
    seen=[]
    errors=[]
    timer=Q.QTimer()
    def destination(parent,title,*a,**kw):
        return str(tmp_path/("result.xlsx" if "Excel" in title else "images")),""
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",destination)
    def points(dialog,coords):
        for x,y in coords:
            pos=dialog.canvas.mapFromScene(x+.5,y+.5)
            QTest.mouseClick(dialog.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
            app.processEvents()
    def handle():
        d=app.activeModalWidget()
        if not d or isinstance(d,W.QProgressDialog):
            return
        timer.stop()
        kind=type(d).__name__
        seen.append(kind)
        try:
            if kind=="Setup":
                for _ in range(6):
                    if not d.isVisible():
                        break
                    click(d,d.next.text())
            elif kind=="Regions":
                d.name.setText("Tissue")
                click(d,d.next.text())
                assert d.picker.isVisible() and d.picker.rowCount()==len(w.fields),d.error.text()
                click(d,"Select all")
                click(d,d.next.text())
                assert d.canvas.isVisible(),d.error.text()
                for _ in w.fields:
                    points(d,[(1,1),(94,1),(94,78),(1,78)])
                    click(d,d.next.text())
            elif kind=="Presentation":
                click(d,"Make images...")
            elif kind=="LineDialog":
                click(d,d.next.text())
                for _ in w.fields:
                    points(d,[(2,2),(2,75)])
                    click(d,d.next.text())
                click(d,d.next.text())
            elif kind=="AggregationDialog":
                click(d,"Combine")
            elif kind=="Statistics":
                click(d,"Run")
                assert d.data is not None,d.info.text()
                click(d,"Close")
            elif kind=="ExcelDialog":
                click(d,"Export workbook...")
            elif kind=="FigureChoice":
                d.options[2].click()
                click(d,"Assign conditions")
            else:
                raise AssertionError(kind)
            assert not d.isVisible(),[l.text() for l in d.findChildren(W.QLabel)][-5:]
        except BaseException as exc:
            errors.append(exc)
            d.reject()
        timer.start(25)
    timer.timeout.connect(handle)
    timer.start(25)
    try:
        click(p,"Run")
        if errors:
            raise errors[0]
        assert p.last_run==selected,(seen,w.status.text(),p.recipe_help.text())
        assert (tmp_path/"images").is_dir() and any((tmp_path/"images").iterdir())
        if "Excel" in selected:
            from openpyxl import load_workbook
            book=load_workbook(tmp_path/"result.xlsx",read_only=True)
            assert book.sheetnames
            book.close()
        if "Statistics" in selected:
            assert w.latest_stats is not None
        if "RepresentativeFigure" in selected:
            w.figure_window.resize(900,650)
            for _ in range(400):
                QTest.qWait(25)
                if (w.figure_window.meta.rowCount()==6 and w.figure_window.preview.scene().items()
                        and w.figure_window.status.text()=="Ready"):
                    break
            assert w.figure_window.meta.rowCount()==6,w.figure_window.status.text()
            assert w.figure_window.preview.scene().items()
            assert w.figure_window.status.text()=="Ready"
            capture(w.figure_window,"handoff-"+name.split()[0],sizes=((900,650),))
        if "ThreeDObject" in selected:
            assert len(w.run_result.fields)==6
        if "LineDistance" in selected:
            assert "LineDialog" in seen
            assert len(w.run_result.tables["line_distance"])==len(w.run_result.objects)>0
            assert "partners" in w.run_result.tables
        capture(w,"recipe-"+name.split()[0])
    finally:
        timer.stop()
        if getattr(w,"figure_window",None):
            w.figure_window.close()
        w.close()

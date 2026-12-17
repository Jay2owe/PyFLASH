import os
from pathlib import Path
import time
import pytest
import numpy as np
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtWidgets as W,QtGui as G
from PyFLASH import imaging as im
import MacroBuilder


def capture(app,w,name):
    app.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert w.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


def test_editors(tmp_path,monkeypatch):
    pytest.importorskip("FigurePanelBuilder")
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    from qtpy import QtCore as C
    monkeypatch.setattr("MacroBuilder.session.session_settings",
                        lambda:C.QSettings(str(tmp_path/"home.ini"),C.QSettings.IniFormat))
    home=MacroBuilder.launch()
    home.tiles[0].click()
    m=home.child
    app.processEvents()
    m.draw()
    assert m.output.dtype.kind=="b"
    capture(app,m,"studio")
    m.prefix.setChecked(True)
    m.editor.steps.setCurrentRow(0)
    m.process()
    assert m.output.dtype.kind=="f"
    m.editor.search.setText("Scharr")
    assert m.editor.command.currentData()=="scharr"
    m.editor.undo()
    m.editor.set_recipe(im.Macro().mean(radius=2))
    m.editor.undo()
    assert len(m.editor.recipe.steps)==2
    m.editor.redo()
    assert m.editor.recipe.steps[0].name=="mean"
    m.process()
    m.resize(810,570)
    capture(app,m,"studiosmall")
    m.close()
    home.close()
    w=im.launch()
    w.goto(2)
    w.method.setCurrentText("StarDist · 2D + TrackMate")
    cfg=w.model_settings
    cfg.params["gap"].setValue(2)
    app.processEvents()
    capture(app,w,"controls")
    assert cfg.selector.geometry().bottom()<cfg.params["probability"].geometry().top()
    w.resize(810,570)
    capture(app,w,"smallcontrols")
    w.resize(1200,790)
    assert w.project().settings["model_options"]["gap"]==2
    p=w.project().save(tmp_path/"models.zip")
    w.load(im.Project.load(p),"Reopened")
    assert cfg.params["gap"].value()==2
    from ObjectSegmentation import models
    monkeypatch.setattr(models,"_predict",lambda a,s:((a>100).astype("int32"),"test"))
    w.method.setCurrentText("Cellpose · 2D or 3D")
    w.measure()
    assert w.run_result is not None,w.status.text()
    w.goto(4)
    capture(app,w,"newresults")
    from qtpy import API_NAME
    if API_NAME!="PySide6":
        process=w.panel_editor(check=True)
        assert process is not None,w.status.text()
        try:
            assert process.wait(timeout=75)==0
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            w.close()
        return
    panel=w.panel_editor()
    assert panel is not None,w.status.text()
    try:
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            app.processEvents()
            if panel.status.text()=="Ready" and panel.preview.scene().items() and panel.channels.rowCount() and panel.channels.item(0,0).text()=="Nuclei":
                break
            time.sleep(.03)
        assert panel.status.text()=="Ready" and panel.preview.scene().items(),panel.status.text()
        capture(app,panel,"handoff")
        assert panel.meta.rowCount()==6,panel.status.text()
        assert panel.meta.item(0,2).text()=="01"
        if panel.meta.columnCount()>3:
            assert [(panel.meta.item(i,2).text(),panel.meta.item(i,3).text())
                    for i in (1,2)]==[("1","F1"),("1","F2")]
        assert panel.channels.item(1,0).text()=="Signal"
        assert float(panel.pixel.text())==w.fields[0].spacing_um[-1]
    finally:
        panel.close()
        w.close()


def test_section_metadata_compatibility():
    from types import SimpleNamespace
    from PyFLASH.imaging.panel_handoff import metadata_cells
    rows=[("A","01","F1"),("A","01","F2")]
    table=SimpleNamespace(columnCount=lambda:3,item=lambda r,c:(r,c))
    assert list(metadata_cells(table,rows))==[((0,1),"A"),((0,2),"01"),((1,1),"A"),((1,2),"01")]
    table.columnCount=lambda:5
    assert list(metadata_cells(table,rows))[2::3]==[((0,3),"F1"),((1,3),"F2")]


def test_companion(tmp_path,monkeypatch):
    from ObjectSegmentation import models
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=im.launch()
    try:
        w.goto(2)
        w.method.setCurrentIndex(w.methods.index("cellpose"))
        cfg=w.model_settings
        assert cfg.companion.count()==2
        assert "companion_channel" not in cfg.options()
        cfg.companion.setCurrentText("Signal")
        assert cfg.options()["companion_filter"]=="Default"
        cfg.selector.setCurrentText("nuclei")
        assert "companion_channel" not in cfg.options()
        cfg.selector.setCurrentText("cyto3")
        cfg.companion_filter.setCurrentText("Raw")
        project=w.project()
        w.load(im.Project.load(project.save(tmp_path/"paired.zip")),"Replay")
        w.goto(2)
        assert cfg.companion.currentText()=="Signal" and cfg.companion_filter.currentText()=="Raw"
        data,options=w.sweep_input()
        np.testing.assert_array_equal(options["companion"],w.current().channels["Signal"])
        from PyFLASH.imaging.macro import Macro
        path=tmp_path/"second.ijm"
        Macro().then("multiply",value=2).save(path)
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *_:(str(path),""))
        cfg.load_filter.click()
        assert cfg.options()["companion_filter"]=="Custom"
        saved=w.project().save(tmp_path/"custom.zip")
        path.unlink()
        w.load(im.Project.load(saved),"Replay")
        w.goto(2)
        assert cfg.companion_filter.currentText()=="Custom"
        _,options=w.sweep_input()
        np.testing.assert_allclose(options["companion"],w.current().channels["Signal"].astype(float)*2)
        assert "companion_recipe" not in options
        warnings=[]
        monkeypatch.setattr(W.QMessageBox,"warning",lambda *args:warnings.append(args))
        path.write_text('run("Unrecognised command");')
        cfg.load_filter.click()
        assert warnings and cfg.options()["companion_filter"]=="Custom"
        with pytest.raises(ValueError,match="alignment"):
            cfg.set_filter_recipe(Macro().then("flip_horizontal").to_dict())
        assert cfg.options()["companion_recipe"]==Macro().then("multiply",value=2).to_dict()
        def predict(a,params):
            assert params["paired"] and a.shape[-1]==2
            return (a[...,0]>100).astype("int32"),"test"
        monkeypatch.setattr(models,"_predict",predict)
        output=w.project().run()
        assert output.segmentation[w.current().key].settings["companion_channel"]=="Signal"
        w.resize(1200,790)
        capture(app,w,"cellpose-companion")
        w.resize(810,570)
        capture(app,w,"cellpose-companion-small")
        w.detection.setCurrentText("Signal")
        assert "companion_channel" not in cfg.options()
    finally:
        w.close()


def test_extended_dialog(tmp_path,monkeypatch):
    from qtpy import QtCore as C
    from qtpy.QtTest import QTest
    from PyFLASH.imaging.extended_dialog import ExtendedMeasurements
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=im.launch()
    try:
        w.goto(2)
        w.resize(810,570)
        app.processEvents()
        def settings(dialog):
            dialog.show()
            app.processEvents()
            for check in dialog.groups.values():
                check.click()
            low,high=dialog.bounds["skeleton_voxels"][-2:]
            low.setText("10")
            high.setText("1")
            assert not dialog.apply.isEnabled()
            low.setText("1")
            high.clear()
            assert dialog.apply.isEnabled()
            capture(app,dialog,"extended")
            scroll=dialog.findChild(W.QScrollArea)
            scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
            capture(app,dialog,"extended-limits")
            QTest.mouseClick(dialog.apply,C.Qt.LeftButton)
            return dialog.result()
        monkeypatch.setattr(ExtendedMeasurements,"exec",settings)
        w.extended_button.click()
        assert w.project().settings["measurements"]["extended"]["limits"]["skeleton_voxels"]==[1,None]
        w.load(im.Project.load(w.project().save(tmp_path/"shape.zip")),"Reloaded")
        w.goto(2)
        w.preview_field()
        assert w.preview_result is not None,w.status.text()
        results=w.project().run()
        assert len(results.objects)>0
        assert {"ri","lacunarity_mean_xy","skeleton_voxels"}<=set(results.objects)
        assert w.preview_result.count==results.segmentation[w.current().key].count
        assert (results.objects.skeleton_voxels>=1).all()
        w.measure()
        w.goto(4)
        w.table_name.setCurrentText("Morphology")
        w.resize(1200,790)
        capture(app,w,"morphology-table")
        w.goto(2)
        def filter_signal(dialog):
            dialog.show()
            app.processEvents()
            low,high=dialog.bounds["max_intensity"][-2:]
            low.setText("31")
            high.setText("31")
            assert dialog.apply.isEnabled()
            QTest.mouseClick(dialog.apply,C.Qt.LeftButton)
            return dialog.result()
        monkeypatch.setattr(ExtendedMeasurements,"exec",filter_signal)
        w.extended_button.click()
        assert w.advanced["extended"]["limits"]["max_intensity"]==[31,31]
        w.preview_field()
        assert w.preview_result.count==1 and w.preview_result.measurements.Max.item()==31
        filtered=w.project().run()
        assert filtered.segmentation[w.current().key].count==1
        summary=filtered.to_dataframe("morphology")
        assert len(summary)==len(w.fields) and summary.iloc[0].MeanMaxIntensity==31
        assert summary.iloc[0].Threshold==100 and summary.iloc[0].Signal=="Signal"
        assert summary.iloc[0].MeanSphericity==w.preview_result.measurements.sphericity.item()
        assert summary.loc[summary.Count==0,"MeanMaxIntensity"].isna().all()
        w.measure()
        w.goto(4)
        w.table_name.setCurrentText("Morphology")
        assert w.table.model().frame.equals(summary)
        assert "One row per field" in w.table_help.text()
        filtered.export(tmp_path/"measured")
        assert (tmp_path/"measured"/"morphology.csv").is_file()
        w.goto(2)
        assert w.thresholds([50,100]).table.Count.tolist()==[1,1]
        w.advanced["extended"]["limits"]["skeleton_voxels"]=[999999,None]
        w.preview_field()
        assert w.preview_result.count==0 and not w.preview_result.labels.any()
        assert w.project().run().objects.empty
        assert not np.any(w.thresholds([50,100]).table.Count)
    finally:
        w.close()

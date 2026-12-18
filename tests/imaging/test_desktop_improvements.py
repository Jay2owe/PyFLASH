"""User actions across the linked imaging editors."""
import os
from pathlib import Path
import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen Qt required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as C,QtWidgets as W,QtGui as G
from qtpy.QtTest import QTest
from PyFLASH import imaging


@pytest.fixture
def app():
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    yield app
    for widget in app.topLevelWidgets():
        widget.close()


def test_staged_preview_review_history_replay(app,tmp_path,monkeypatch):
    from PyFLASH.imaging import workspace_edits
    monkeypatch.setattr(workspace_edits,"recovery_folder",lambda:tmp_path)
    w=imaging.launch()
    w.goto(2)
    app.processEvents()
    v=w.canvas
    a,b=(v.mapFromScene(C.QPointF(x,x)) for x in (8,38))
    QTest.mousePress(v.viewport(),C.Qt.LeftButton,C.Qt.ShiftModifier,a)
    QTest.mouseMove(v.viewport(),b)
    QTest.mouseRelease(v.viewport(),C.Qt.LeftButton,C.Qt.ShiftModifier,b)
    assert w.preview_result.count==1 and w.run_result is None
    assert "preview area" in w.count.text()
    w.threshold.setValue(255)
    QTest.qWait(600)
    assert w.preview_result.count==0 and w.run_result is None
    w.threshold.setValue(100)
    w.measure()
    assert len(w.run_result.objects)==17,w.status.text()
    assert w.preview_bounds is None
    w.threshold.setValue(125)
    assert w.stale and w.run_result is None
    w.undo_action.trigger()
    assert w.threshold.value()==100
    w.redo_action.trigger()
    assert w.threshold.value()==125
    w.goto(1)
    w.editor.add()
    assert len(w.history[-1][1].settings["macro"].steps)==1
    w.goto(2)
    w.measure()
    w.goto(3)
    w.toggle_object(22,22)
    assert any(w.excluded.values())
    w.undo_action.trigger()
    assert not any(w.excluded.values())
    w.redo_action.trigger()
    assert any(w.excluded.values())
    assert w.current_result() is w.current_result()
    w.queue_draft()
    w.pending_draft[0].result(timeout=10)
    w.finish_draft()
    assert w.recovery_file.is_file()
    other=type(w)()
    other.find_drafts()
    other.recover_menu.actions()[0].trigger()
    assert other.recovered.project().run().fields.Count.tolist()==w.current_result().fields.Count.tolist()
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(tmp_path/"test.pyflash"),""))
    w.show_python()
    code=w.python_view.findChild(W.QPlainTextEdit).toPlainText()
    state={}
    exec(code,state)
    assert state["result"].fields.Count.tolist()==w.current_result().fields.Count.tolist()


def test_profiles_and_spatial_selection(app):
    from PyFLASH.imaging.linked_objects import ObjectView
    from PyFLASH.imaging.spatial_example import EXPLAIN,MethodExample
    from ObjectColocalizationSuite import METHODS
    result=imaging.run_pipeline(imaging.demo_data(),threshold=100,measurements={
        "profiles":{"bins":10},"spatial":{"channel":"Signal","segmentation":{"method":"3d_objects_counter_plus","threshold":20}}})
    for name in ("profiles","spatial"):
        v=ObjectView(None,result.tables[name],result=result)
        v.show()
        app.processEvents()
        v.slice.setValue(3)
        QTest.mouseClick(v.image.viewport(),C.Qt.LeftButton,pos=v.image.mapFromScene(C.QPointF(66,22)))
        assert v.label==2
        if name=="profiles":
            pos=dict(v.curves.segments())[1][3].toPoint()
            QTest.mouseClick(v.curves,C.Qt.LeftButton,pos=pos)
            assert v.label==1
            v.value.setCurrentText("Normalized")
            assert v.curves.current==1
        else:
            assert v.partner==2
            v.table.selectRow(0)
            assert v.label==v.partner==1
            v.scope.setCurrentIndex(1)
            assert v.groups[1][0][-1]=="B to A"
        v.close()
    assert set(EXPLAIN)==set(METHODS)
    dialog=MethodExample(None,"cpc")
    for i,key in enumerate(EXPLAIN):
        dialog.method.setCurrentIndex(i)
        for pos in (0,15,50):
            dialog.distance.setValue(pos)
            dialog.draw()
            assert EXPLAIN[key][0] in dialog.value.text()


def test_group_live_preview_export_and_recovery(app,tmp_path,monkeypatch):
    from MacroBuilder import groups,Macro
    from MacroBuilder.desktop import Studio
    monkeypatch.setattr(groups,"library",lambda:tmp_path/"Groups")
    v=Studio()
    v.show()
    e=v.editor
    original=e.recipe.to_dict()
    e.search.setText("Gaussian blur")
    assert e.command.currentData()=="gaussian"
    path=e.save_group("Two operations",1,2)
    with pytest.raises(FileExistsError):
        e.save_group("Two operations",1,2)
    e.insert_group(path)
    assert len(e.recipe.steps)==4 and v.draft_path.is_file()
    saved=v.draft_path
    other=Studio()
    other.recover_recipe(saved)
    assert other.editor.recipe.to_dict(resolved=True)==e.recipe.to_dict(resolved=True)
    e.undo()
    e.canvas.select((0,))
    e.edit_step(e.steps.item(0))
    e.inputs["sigma"].setValue(3)
    v.preview_draft()
    assert "Trial preview" in v.status.text()
    assert e.recipe.to_dict()==original
    assert not np.array_equal(v.output,Macro.from_dict(original).run(v.input))
    e.replace_step()
    v.process()
    assert e.recipe.steps[0].params["sigma"]==3
    assert np.array_equal(v.output,e.recipe.run(v.input))
    v.close()
    other.close()


def test_hardware_hint_and_weights(app,monkeypatch,tmp_path):
    from ObjectSegmentation.models import weight_file
    monkeypatch.setenv("CELLPOSE_LOCAL_MODELS_PATH",str(tmp_path))
    assert weight_file("cellpose","cyto3") is None
    (tmp_path/"cyto3").write_bytes(b"example")
    w=imaging.launch()
    w.goto(2)
    w.method.setCurrentText("Cellpose · 2D or 3D")
    assert "Weights on disk" in w.model_settings.model_note.text()
    assert "estimate" in w.model_settings.model_note.text()
    w.model_settings.selector.setCurrentText("cpsam")
    assert "not found" in w.model_settings.model_note.text()

def test_trial_is_preview_only_and_stop_keeps_previous(app,monkeypatch):
    from PyFLASH.imaging import desktop
    from concurrent.futures import CancelledError
    w=imaging.launch()
    w.goto(1)
    e=w.editor
    e.search.setText("Gaussian")
    e.inputs["sigma"].setValue(3)
    QTest.qWait(350)
    assert w.trial_image is not None and not e.recipe.steps
    assert not np.array_equal(w.trial_image,w.processed)
    w.goto(2)
    assert w.trial_image is None
    w.measure()
    initial=w.run_result
    def stop(*args):
        raise CancelledError()
    monkeypatch.setattr(desktop,"measure_project",stop)
    w.measure()
    assert w.run_result is initial and initial is not None

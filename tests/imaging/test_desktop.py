"""Exercise the production entry point in an offscreen Qt process."""
import os
from pathlib import Path
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen Qt required for this test",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtWidgets as W, QtGui as G
from PyFLASH.imaging import launch, Project


def test_wizard(tmp_path,monkeypatch):
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for font in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/font))
    win=launch()
    def check(stage):
        app.processEvents()
        assert win.stage==stage
        assert win.canvas.scene().items(),win.status.text()
        dest=os.environ.get("IMAGING_CAPTURE")
        if dest:
            for width,height in [(850,620),(1200,790)]:
                win.resize(width,height)
                app.processEvents()
                assert win.grab().save(str(Path(dest)/f"step-{stage}-{width}.png"))
    try:
        check(0)
        win.next.click()
        win.editor.inputs["sigma"].setValue(.6)
        win.editor.add()
        win.editor.edit_step(win.editor.steps.item(0))
        win.editor.inputs["sigma"].setValue(1.2)
        win.editor.replace_step()
        # The demo uses 0.5 micrometres per pixel. Only the editor shows micrometres.
        assert win.editor.spacing[-1]==.5
        assert win.editor.recipe.steps[0].params["sigma"]==2.4
        win.editor.undo()
        win.editor.edit_step(win.editor.steps.item(0))
        assert win.editor.inputs["sigma"].value()==.6
        check(1)
        win.next.click()
        win.calculate.click()
        assert win.run_result is not None,win.status.text()
        check(2)
        win.next.click()
        assert win.review_count.text().startswith("2 kept")
        win.toggle_object(22,22)
        assert win.review_count.text().startswith("1 kept")
        check(3)
        win.next.click()
        check(4)
        assert win.table.rowCount()==4
        assert win.current_result().summary.MeanCount.iloc[0]==1
        saved=tmp_path/"reviewed.pyflash"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(saved),""))
        win.replay()
        assert saved.with_suffix(".py").is_file(),win.status.text()
        win.load(Project.load(saved),"Saved labels")
        win.next.click()
        assert win.stage==2 and not win.threshold.isEnabled()
        win.next.click()
        assert win.run_result.fields.Count.iloc[0]==1,win.status.text()
        win.load_demo()
        assert win.run_result is None and not win.nav[4].isEnabled()
        win.goto(2)
        win.measure()
        assert win.thresholds([50,100,200,250]).table.Count.tolist()==[2,2,2,0]
        win.method.setCurrentText("Watershed")
        assert win.threshold.isEnabled()
        win.measure()
        assert win.run_result.fields.Count.iloc[0]==2
        win.threshold.setValue(120)
        assert win.run_result is None
        win.load_demo()
        win.task.setCurrentIndex(1)
        win.next.click()
        assert win.stage==4 and win.table_name.count()==3,win.status.text()
        win.back.click()
        assert win.stage==0
        win.task.setCurrentIndex(2)
        win.draw.setCurrentIndex(1)
        for p in [(0,0),(45,0),(45,79),(0,79)]:
            win.draw_point(*p)
        win.finish_shape()
        win.goto(2)
        win.measure()
        assert len(win.run_result.tables["profile_metrics"])==16,win.status.text()
        win.load_demo()
        win.task.setCurrentIndex(3)
        win.radii.setText("1,2,5")
        win.goto(2)
        win.measure()
        assert win.run_result is not None,win.status.text()
        win.goto(4)
        win.table_name.setCurrentText("Spatial")
        assert win.table.rowCount()==34
        win.load_demo()
        win.task.setCurrentIndex(4)
        for i in range(6):
            win.field.setCurrentIndex(i)
            win.draw.setCurrentIndex(2)
            win.draw_point(2,5)
            win.draw_point(80,5)
            win.finish_shape()
        win.goto(2)
        win.measure()
        assert len(win.run_result.tables["line_distance"])==17,win.status.text()
    finally:
        win.close()
        app.processEvents()

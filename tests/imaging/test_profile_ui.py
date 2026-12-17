"""Offscreen interaction checks for object profile settings and results."""
import os
from pathlib import Path
import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest

from PyFLASH.imaging.desktop import Workspace
from PyFLASH.imaging.measurement_settings import MeasurementSettings
from PyFLASH.imaging.project import Project


def click(window,widget):
    if isinstance(widget,str):
        widget=next(b for b in window.findChildren(W.QPushButton) if b.isVisible() and b.text()==widget)
    assert widget.isEnabled() and widget.isVisible()
    QTest.mouseClick(widget,Q.Qt.LeftButton,pos=Q.QPoint(8,widget.height()//2))
    W.QApplication.processEvents()


def capture(window,name):
    W.QApplication.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert window.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


def test_profile_controls(tmp_path):
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=Workspace()
    try:
        w.show()
        w.load_demo()
        w.task.setCurrentIndex(2)
        dialog=MeasurementSettings(w,2)
        dialog.show()
        app.processEvents()
        assert not any(check.isChecked() for check in dialog.flags.values())
        assert not dialog.family.isEnabled()
        click(dialog,dialog.flags["glcm"])
        click(dialog,"Cancel")
        dialog=MeasurementSettings(w,2)
        dialog.show()
        app.processEvents()
        assert not dialog.flags["glcm"].isChecked()
        dialog.raw[0].setCurrentText("Nuclei")
        dialog.reference.setCurrentIndex(1)
        click(dialog,dialog.outputs["correlation"])
        assert dialog.reference.isEnabled() and not dialog.cuts["reference_threshold"].isEnabled()
        for check in dialog.flags.values():
            click(dialog,check)
        dialog.family.setCurrentText("Shell")
        click(dialog,dialog.outputs["concentric"])
        click(dialog,"OK")
        assert dialog.isVisible() and "Shell" in dialog.message.text()
        click(dialog,dialog.outputs["concentric"])
        dialog.values["zernike_degree"].setValue(3)
        dialog.values["minimum_texture_voxels"].setValue(8)
        dialog.values["glcm_distance"].setValue(2)
        dialog.ranges[0][0].setText("0")
        click(dialog,"OK")
        assert dialog.isVisible() and "both GLCM" in dialog.message.text()
        dialog.ranges[0][1].setText("256")
        click(dialog,"OK")
        saved=w.project().save(tmp_path/"classes.zip")
        w.load(Project.load(saved),"Practice profiles")
        restored=MeasurementSettings(w,2)
        restored.show()
        assert restored.family.currentText()=="Shell"
        assert restored.ranges[0][1].text()=="256.0"
        assert restored.reference.currentIndex()==1
        assert restored.values["glcm_distance"].value()==2
        assert restored.values["zernike_degree"].value()==3
        for width,height in ((810,570),(1200,790)):
            restored.resize(width,height)
            capture(restored,f"profile-controls-{width}")
            assert restored.norm.width()>=restored.norm.fontMetrics().horizontalAdvance(restored.norm.currentText())+24
            assert restored.findChild(W.QScrollArea).horizontalScrollBar().maximum()==0
            if width==810:
                area=restored.findChild(W.QScrollArea)
                area.ensureWidgetVisible(restored.values["zernike_degree"])
                capture(restored,"profile-controls-texture")
        click(restored,"OK")
        w.goto(2)
        click(w,"Measure all fields")
        assert w.run_result is not None,w.status.text()
        values=w.run_result.tables["profile_metrics"]
        assert len(values)==34
        assert "Pearson" not in values
        assert values.ProfileClass.notna().any()
        assert {"Zernike_3_1","Gabor45","TextureClass","GLCMReliable"} <= set(values)
        assert values.Contrast.notna().any()
        assert w.run_result.settings["profile_ranges"]["Signal"]==[0,256]
        assert len(w.run_result.tables["profile_class_means"])>0
        w.goto(4)
        w.table_name.setCurrentText("Profile_metrics")
        w.show_table()
        assert w.table.rowCount()==34
        w.table_name.setCurrentText("Profile_classes")
        assert w.table.rowCount()==34 and w.table.columnCount()==10
        capture(w,"profile-class-results")
    finally:
        w.close()
        app.processEvents()


def test_multifield_classes_and_map_export(tmp_path):
    import numpy as np
    import tifffile
    from PyFLASH.imaging.fields import Field
    from PyFLASH.imaging.workflow import run_pipeline

    y,x=np.indices((16,16))
    lab=np.full_like(x,100)
    fields=[Field(f"F{i}","01","Control",{"Signal":a},labels=lab,spacing_um=(.5,.5))
            for i,a in enumerate((x,60-2*x))]
    opts=dict(glcm=True,texture_levels=4,texture_classes=True,profile_classes=True,
              profile_class_type="marginal_x",curve_bins=16)
    result=run_pipeline(fields,measurements={"profiles":opts})
    assert result.settings["profile_ranges"]["Signal"]==[0,60]
    classes=result.tables["profile_classes"]
    assert classes.ProfileClass.tolist()==[1,2]
    assert set(classes.TextureClass)=={1,2}
    assert result.tables["profile_metrics"].Contrast.max()>0
    assert len(result.tables["profile_class_means"])==32
    result.export(tmp_path/"results")
    maps=sorted((tmp_path/"results"/"overlays"/"texture-classes").glob("*.tif"))
    assert len(maps)==2
    for path,expected in zip(maps,classes.TextureClass):
        np.testing.assert_equal(tifffile.imread(path),np.full(lab.shape,expected))
    opts["save_texture_maps"]=False
    assert not run_pipeline(fields,measurements={"profiles":opts}).overlays

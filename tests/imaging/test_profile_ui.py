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
    assert window.fontMetrics().inFont("M")
    if name in ("folder-complete","profile-hidden"):
        label=window.summary.title
        image=label.grab().toImage()
        assert label.isVisible() and any(image.pixelColor(x,y).lightness()<150
            for x in range(image.width()) for y in range(image.height())), "Blank completion title"
    if os.getenv("IMAGING_CAPTURE"):
        assert window.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


@pytest.fixture(scope="module",autouse=True)
def profile_app():
    # Keep the application and its registered fonts alive across Qt 5 dialog tests.
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            assert G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))>=0
        app.setFont(G.QFont("Segoe UI",10))
    return app


def test_profile_controls(tmp_path,profile_app):
    app=profile_app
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
        assert w.table.rowCount()==34 and w.table.model().columnCount()==10
        capture(w,"profile-class-results")
        click(w,"Aggregate figures")
        plots=w.figure_dialog
        plots.scope.setCurrentIndex(plots.scope.count()-1)
        assert "Shape classes" in plots.scope.currentText()
        capture(plots,"profile-figure-classes")
        plots.close()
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


def test_individual_profiles(tmp_path,monkeypatch):
    from zipfile import ZipFile
    from PyFLASH.imaging.home import Home
    from PyFLASH.imaging.project import Project
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("PyFLASH.imaging.home.recent",lambda:[])
    app=W.QApplication.instance() or W.QApplication([])
    with ZipFile(Path(__file__).resolve().parents[2]/"docs/wiki/imaging-assets/profile-regions.zip") as z:
        z.extractall(tmp_path)
    for use_roi in (True,False):
        home=Home()
        home.show()
        app.processEvents()
        click(home,"Profile individual images...")
        d=home.images
        click(d,"Profile settings...")
        assert "Raw 1" in d.message.text()
        d.source.setCurrentIndex(int(use_roi))
        assert d.label_row.isEnabled()!=use_roi and d.roi_row.isEnabled()==use_roi
        for name,path in (("Object ROI set" if use_roi else "Label image","Cells.zip" if use_roi else "Labels.tif"),
                          ("Region ROI set (optional)","Right.roi"),("Raw 1","Signal.tif"),("Raw 2","Nuclei.tif")):
            d.paths[name].setText(path)
        assert not d.message.text()
        if use_roi:
            click(d,d.save)
            d.output.setText("Results")
            capture(d,"profile-rois")
        else:
            capture(d,"profile-labels")
        def apply():
            dialog=app.activeModalWidget()
            if isinstance(dialog,MeasurementSettings):
                dialog.confirm.click()
                if dialog.isVisible():
                    dialog.reject()
        Q.QTimer.singleShot(50,apply)
        click(d,"Profile settings...")
        assert not home.isVisible(),d.message.text()
        w=home.workspace
        assert w.run_result.objects.Label.tolist()==[2]
        assert w.run_result.objects.Voxels.iloc[0]>100
        assert w.run_result.tables["profiles"].Label.unique().tolist()==[2]
        assert w.table_name.currentText()=="Profiles"
        if use_roi:
            assert Path("Results/profiles.csv").is_file()
            assert len(list(Path("Results/Figures").glob("*.png")))==10
            assert len(list(Path("Results/Figures").glob("*.csv")))==10
            plots=w.figure_dialog
            assert plots.isVisible() and plots.axis.count()==10
            capture(plots,"profile-figure-radial")
            click(plots,"Next")
            assert plots.axis.currentText()=="Marginal X"
            plots.axis.setCurrentText("Shell overlap")
            plots.resize(720,500)
            capture(plots,"profile-figure-overlap")
            click(plots,"Close")
            capture(w,"profile-selected")
            saved=w.project().save(tmp_path/"Selected.pyflash")
            records=Project.load(saved).run().objects
            assert records.Label.tolist()==[2] and records.Region.tolist()==["Right.roi"]
            profiles=w.run_result.tables["profiles"]
            assert profiles.Region.unique().tolist()==["Right.roi"] and profiles.iloc[0].Mean==32
        else:
            assert {p.name for p in tmp_path.iterdir() if p.is_dir()}=={"Results"}
        w.close()
        home.close()


def test_hide_tables(tmp_path,monkeypatch):
    from zipfile import ZipFile
    from PyFLASH.imaging.home import Home
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("PyFLASH.imaging.home.recent",lambda:[])
    app=W.QApplication.instance() or W.QApplication([])
    with ZipFile(Path(__file__).resolve().parents[2]/"docs/wiki/imaging-assets/profile-regions.zip") as z:
        z.extractall(tmp_path)
    home=Home()
    home.show()
    app.processEvents()
    click(home,"Profile individual images...")
    d=home.images
    d.paths["Label image"].setText("Labels.tif")
    d.paths["Raw 1"].setText("Signal.tif")
    d.paths["Region ROI set (optional)"].setText("Right.roi")
    click(d,d.hide_tables)
    def measure():
        def apply():
            dialog=app.activeModalWidget()
            if isinstance(dialog,MeasurementSettings):
                dialog.confirm.click()
                if dialog.isVisible():
                    dialog.reject()
        Q.QTimer.singleShot(50,apply)
        click(d,"Profile settings...")
        assert d.summary.isVisible() and home.isVisible(),d.message.text()
        assert not d.workspace.isVisible() and not hasattr(d.workspace,"figure_dialog")
        assert d.summary.counts.text()=="1 sample   ·   1 object"
        assert d.workspace.run_result.tables["profiles"].iloc[0].Mean==32
    original_size=d.size()
    measure()
    assert d.height()<original_size.height()
    assert "Not saved" in d.summary.location.text()
    assert not list(tmp_path.rglob("profiles.csv"))
    capture(d,"profile-hidden")
    click(d,"Back to inputs")
    assert d.size()==original_size
    assert d.paths["Raw 1"].text()=="Signal.tif" and d.hide_tables.isChecked()
    click(d,d.save)
    monkeypatch.setattr(W.QFileDialog,"getExistingDirectory",lambda *args:"")
    click(d,"Profile settings...")
    assert d.inputs.isVisible() and not d.output.text() and not d.message.text()
    monkeypatch.setattr(W.QFileDialog,"getExistingDirectory",lambda *args:str(tmp_path))
    measure()
    saved=tmp_path/"Object Intensity Profiling Results"
    assert str(saved) in d.summary.location.text()
    assert (saved/"profiles.csv").is_file()
    original=d.workspace
    click(d,"View results")
    assert home.workspace is original and original.isVisible()
    assert original.table_name.currentText()=="Profiles"
    assert original.figure_dialog.isVisible()
    original.figure_dialog.close()
    original.close()
    home.close()


def test_folder_download(tmp_path):
    import zipfile
    from PyFLASH.imaging.profile_batch import LABEL,RAW,pair_files,batch_project
    with zipfile.ZipFile(Path(__file__).resolve().parents[2]/"docs/wiki/imaging-assets/profile-practice.zip") as z:
        assert len(z.namelist())==6
        z.extractall(tmp_path)
    pairs=pair_files([("Labels",tmp_path,LABEL),("Raw1",tmp_path,RAW),("Blue",tmp_path,r"(.*)_blue\.tif")])
    project=batch_project(pairs,["Raw1","Blue"])
    project.settings["measurements"]["profiles"]["reference"]="Blue"
    profiles=project.run().tables["profiles"]
    assert set(profiles.Image)=={"A","B"}
    assert profiles.iloc[0].Mean==31 and profiles.iloc[1].Samples==0


def test_folder_profile(tmp_path,monkeypatch):
    monkeypatch.setattr('PyFLASH.imaging.home.recent',lambda:[])
    import tifffile
    from PyFLASH.imaging.home import Home
    from PyFLASH.imaging.fields import demo_data
    app=W.QApplication.instance() or W.QApplication([])
    home=Home()
    home.show()
    app.processEvents()
    f=demo_data(labelled=True)[0]
    def write(name,a):
        tifffile.imwrite(tmp_path/name,a,photometric="minisblack",metadata={"axes":"ZYX"})
    for key in ("B","A"):
        write(key+"_labels.tif",f.labels.astype("float32"))
        write(key+"_raw1.tif",f.channels["Signal"])
    write("A_blue.tif",f.channels["Nuclei"])
    capture(home,"folder-home")
    click(home,"Profile a folder batch...")
    d=home.batch
    d.rows[0][2].setText(str(tmp_path))
    d.rows[2][0].setText("Blue")
    d.rows[2][1].setText(r"(.*)_blue\.tif")
    click(d,d.next)
    assert "missing raw image for B" in d.message.text(),d.message.text()
    write("B_blue.tif",f.channels["Nuclei"])
    write("B_label.tiff",f.labels)
    click(d,d.next)
    assert "two files" in d.message.text()
    d.rows[0][1].setText(r"(.*)_labels\.tif")
    d.output.setText(str(tmp_path))
    click(d,d.next)
    assert d.table.item(0,0).text()=="A"
    assert d.table.item(1,3).text()=="B_blue.tif"
    click(d,d.next)
    assert "protected" in d.message.text()
    click(d,d.back)
    assert d.rows[2][0].text()=="Blue"
    out=tmp_path/"Results"
    d.output.setText(str(out))
    monkeypatch.chdir(tmp_path)
    d.rows[0][2].setText('.')
    d.output.setText('Results')
    capture(d,"folder-settings")
    click(d,d.next)
    capture(d,"folder-pairs")
    seen=[]
    def run():
        dialog=app.activeModalWidget()
        if not isinstance(dialog,MeasurementSettings):
            if dialog:
                dialog.reject()
            return
        seen.append((dialog.signal.currentText(),dialog.raw[0].currentText()))
        dialog.reference.setCurrentIndex(1)
        dialog.figures.setChecked(False)
        dialog.resize(910,770)
        capture(dialog,"folder-analysis")
        dialog.confirm.click()
        if dialog.isVisible():
            seen.append(dialog.message.text())
            dialog.reject()
    Q.QTimer.singleShot(80,run)
    click(d,d.next)
    assert seen==[("Raw1","Blue")],(seen,d.message.text())
    assert d.summary.isVisible() and home.isVisible(),d.message.text()
    assert d.summary.counts.text()==f"2 samples   ·   {len(d.workspace.run_result.objects)} objects"
    assert str(out.resolve()) in d.summary.location.text()
    assert not d.workspace.isVisible() and not hasattr(d.workspace,"figure_dialog")
    assert d.height()<350
    capture(d,"folder-complete")
    click(d,"View results")
    assert not home.isVisible(),d.message.text()
    w=home.workspace
    assert (out/"profiles.csv").exists(),list(out.iterdir())
    assert w.run_result.settings["measurements"]["profiles"]["reference"]=="Blue"
    assert w.pages.currentIndex()==4
    assert w.table_name.currentText()=="Profiles"
    assert w.run_result.settings["measurements"]["profiles"]["curve_bins"]==50
    app.processEvents()
    assert not (out/"Figures").exists()
    plots=w.figure_dialog
    assert plots.scope.count()==2
    plots.scope.setCurrentIndex(1)
    click(plots,"Next")
    assert plots.axis.currentText()=="Marginal X"
    capture(plots,"profile-figure-batch")
    click(plots,"Close")
    capture(w,"folder-results")
    w.close()
    home.close()

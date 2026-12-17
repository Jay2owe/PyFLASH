"""Exercise prelabelled channels through FLASH Home and the released suite."""
import os
import subprocess
from pathlib import Path
import numpy as np
import pytest
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
from PyFLASH.imaging.home import Home


def capture(window,name):
    W.QApplication.processEvents()
    if os.getenv("IMAGING_CAPTURE"):
        assert window.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/(name+".png")))


def click(w,title):
    button=next(b for b in w.findChildren(W.QPushButton) if b.text()==title and b.isVisible())
    QTest.mouseClick(button,Q.Qt.LeftButton)
    W.QApplication.processEvents()


@pytest.fixture
def suite(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("PyFLASH.imaging.home.recent",lambda:[])
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            assert G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))!=-1
    store=Q.QSettings(str(tmp_path/"preferences.ini"),Q.QSettings.IniFormat)
    monkeypatch.setattr("PyFLASH.imaging.colocalization_dialog.preferences",lambda:store)
    home=Home()
    assert home.fontMetrics().inFont("A")
    home.show()
    app.processEvents()
    click(home,"Object Colocalization Suite...")
    dialog=home.suite
    with ZipFile(Path(__file__).resolve().parents[2]/"docs/wiki/imaging-assets/colocalization-practice.zip") as z:
        z.extractall(tmp_path)
    for i in range(3):
        dialog.labels[i].setText(f"Cells-{i+1}.tif")
    yield dialog
    dialog.close()
    home.close()
    app.processEvents()


def test_reconnect_fiji(suite):
    from base64 import b64encode
    from PyFLASH.imaging.colocalization_dialog import preferences
    d=suite
    store=preferences()
    for i,field in enumerate(d.labels[:3]):
        title=f"Cells-{i+1}.tif"
        store.setValue(f"fiji/Labels {i+1}",title)
        field.setText("From Fiji: "+title)
    d.region.setText("From Fiji: ROI Manager (5)")
    d.signals[0].setText("From Fiji: Missing.tif")
    def connect():
        click(d,"From Fiji...")
        p=d.fiji_picker
        catalog=["Cells-2.tif","Cells-1.tif"]
        (p.folder/"catalog").write_text("2 0\n"+"".join(
            f"{i} "+b64encode(name.encode()).decode()+"\n" for i,name in enumerate(catalog,1)))
        p.poll()
        W.QApplication.processEvents()
        return p
    p=connect()
    assert p.boxes["Labels 1"].currentText()=="Cells-2.tif"
    assert p.boxes["Labels 3"].currentText()=="None"
    assert p.boxes["Intensity 1"].currentText()=="None"
    assert p.boxes["Region"].currentText()=="ROI Manager (2)"
    click(p,"Cancel")
    assert d.labels[2].text()=="From Fiji: Cells-3.tif"
    d.labels[0].setText("Cells-1.tif")
    d.labels[2].clear()
    store.remove("fiji/Labels 3")
    p=connect()
    assert p.boxes["Labels 1"].currentText()=="Keep current"
    assert p.boxes["Labels 2"].currentText()=="Cells-2.tif"
    capture(p,"suite-reconnect")
    click(p,"Use selected")
    assert d.signals[0].text()=="From Fiji: Missing.tif"
    assert (p.folder/"request").read_text().splitlines()==["1","manager"]
    (p.folder/"0.tif").write_bytes(Path("Cells-2.tif").read_bytes())
    (p.folder/"1.zip").write_bytes(Path("Left.zip").read_bytes())
    (p.folder/"done").touch()
    p.poll()
    assert p.result() and not d.signals[0].text()
    assert d.labels[0].text()=="Cells-1.tif" and Path(d.labels[1].text()).is_file()
    assert Path(d.region.text()).is_file()
    p=connect()
    p.boxes["Region"].setCurrentText("None")
    click(p,"Use selected")
    assert p.result() and not d.region.text() and not p.folder.exists()
    assert Path(d.labels[1].text()).is_file()


def test_calibration_before_run(suite,monkeypatch):
    import tifffile
    d=suite
    d.labels[2].clear()
    assert "pixels" in d.calibration.text()
    assert d.limits["distance-tolerance"].suffix()==" px"
    volume=np.zeros((3,32,32),dtype=np.uint16)
    volume[:,4:12,4:12]=1
    for key in ("A","B"):
        tifffile.imwrite(key+".ome.tif",volume,photometric="minisblack",
                         metadata={"axes":"ZYX","PhysicalSizeX":250,"PhysicalSizeXUnit":"nm",
                                   "PhysicalSizeY":0.5,"PhysicalSizeZ":2})
    with monkeypatch.context() as patch:
        patch.setattr(tifffile.TiffPageSeries,"asarray",lambda *a,**k:pytest.fail("Decoded pixels for the preview"))
        d.labels[0].setText("A.ome.tif")
        d.labels[1].setText("B.ome.tif")
        assert "X 0.25  Y 0.5  Z 2 µm" in d.calibration.text()
        assert d.limits["distance-tolerance"].suffix()==" µm"
        capture(d,"suite-spacing")
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    assert d.settings["spacing_um"]==(2,.5,.25)
    assert d.calibration.text() in d.status.text()
    click(d,"Back")
    assert "µm" in d.radii_label.text()
    for key in ("A","B"):
        tifffile.imwrite(key+".ome.tif",volume,photometric="minisblack",metadata={"axes":"ZYX"})
    click(d,"Run")
    assert d.pages.currentIndex()==0 and "calibration changed" in d.status.text()
    assert "px" in d.radii_label.text()
    click(d,"Run")
    assert d.pages.currentIndex()==1 and d.settings["spacing_um"] is None
    click(d,"Back")
    d.labels[0].setText("missing.tif")
    assert "Check" in d.calibration.text() and not d.limits["distance-tolerance"].suffix()
    d.labels[0].setText("Cells-1.tif")
    assert "pixels" in d.calibration.text()
    d.labels[0].clear()
    assert "Choose" in d.calibration.text()


def test_browse_late_objects(suite):
    import tifffile
    d=suite
    d.labels[2].clear()
    labels=np.arange(1,290,dtype=np.uint16).reshape(17,17)
    cells=np.pad(np.repeat(np.repeat(labels,3,axis=0),3,axis=1),1)
    for i in (1,2):
        tifffile.imwrite(f"Cells-{i}.tif",np.roll(cells,i,axis=1))
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    d.selection.setCurrentText("spatial")
    table=d.table
    data=d.data["spatial"]
    assert table.rowCount()==len(data)==578
    column=data.columns.get_loc("VolumeOverlap")
    table.setCurrentIndex(table.model().index(576,column))
    table.setFocus()
    QTest.keyClick(table,Q.Qt.Key_Down,Q.Qt.ShiftModifier)
    QTest.keyClick(table,Q.Qt.Key_C,Q.Qt.ControlModifier)
    values=W.QApplication.clipboard().text().splitlines()
    assert values==[str(v) for v in data.VolumeOverlap.iloc[-2:]]
    capture(d,"suite-last-objects")
    assert table.visualRect(table.currentIndex()).intersects(table.viewport().rect())
    d.selection.setCurrentText("summary")
    assert table.rowCount()==len(d.data["summary"])
    assert not table.selectionModel().hasSelection()


def test_compare_maps(suite):
    d=suite
    d.signals[0].setText("Cells-1.tif")
    click(d,"Run")
    assert "every labelled" in d.status.text()
    d.signals[0].clear()
    capture(d,"suite-input")
    scroll=d.pages.currentWidget()
    if os.name=="nt" and d.fontMetrics().height()<=17:
        assert d.radii.mapTo(scroll.viewport(),d.radii.rect().bottomLeft()).y()<scroll.viewport().height()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    objects=d.data["spatial"]
    assert len(objects)==24 and len(objects.groupby(["Source Channel","Target Channel"]))==6
    assert objects.iloc[0].VolumeOverlap==87.5 and objects.iloc[0].Label==1
    assert objects.iloc[0].Partner==11
    capture(d,"suite-objects")
    d.selection.setCurrentText("summary")
    capture(d,"suite-summary")
    d.selection.setCurrentText("pairs")
    assert d.table.rowCount()==len(d.data["pairs"])
    click(d,"Back")
    for i in (3,4):
        d.labels[i].setText(f"Cells-{i+1}.tif")
    def select():
        menu=W.QApplication.activeModalWidget()
        menu.findChild(W.QComboBox).setCurrentText("Object colocalization")
        capture(menu,"suite-methods")
        click(menu,"OK")
    Q.QTimer.singleShot(50,select)
    d.method_button.click()
    assert "jaccard-dice" in d.methods
    d.output.setText("Results")
    d.show_tables.setChecked(False)
    click(d,"Run")
    assert Path("Results/spatial.csv").is_file(),d.status.text()
    assert len(d.data["spatial"])==80
    assert d.data["spatial"].iloc[0].Jaccard==pytest.approx(7/9)
    click(d,"Run")
    assert "protected" in d.status.text()


@pytest.mark.skipif(not os.getenv("PYFLASH_OCS_JAR"),reason="Use the released Fiji suite")
def test_fiji_maps(suite):
    d=suite
    d.engine.setCurrentIndex(1)
    from PyFLASH.imaging.method_catalog import PRESETS
    d.methods=list(PRESETS["Object colocalization"])
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    table=d.data["per-object"]
    from PyFLASH.imaging.colocalization import read_channels,native_tables
    inputs=read_channels(*d.values())
    python=native_tables(*inputs,d.methods,{"overlap":30})["spatial"]
    keys=["Source Channel","Target Channel","Label"]
    matched=table.merge(python,on=keys,validate="one_to_one")
    assert len(matched)==24
    for actual,ref in (("VolumeOverlap","volume-overlap"),("Partner","volume-overlap Partner"),
                       ("Coincident","cpc Coincident"),("CentroidPartner","cpc Partner"),
                       ("Shared","volume-overlap Overlap Voxels")):
        np.testing.assert_allclose(matched[actual],matched[ref].fillna(0))
    assert set(table.Image)=={"Cells-1"}
    summary=native_tables(*inputs,d.methods,{"overlap":30})["summary"]
    java=d.data["summary"]
    keys=keys[:2]
    for key in summary.columns[2:]:
        np.testing.assert_allclose(summary.set_index(keys).sort_index()[key],
                                   java.set_index(keys).sort_index()[key],err_msg=key,atol=1e-8)
    if os.getenv("IMAGING_CAPTURE"):
        table.to_csv(Path(os.environ["IMAGING_CAPTURE"])/"reference.csv",index=False)
    capture(d,"suite-fiji")
    assert len(table)==24,table.head().to_string()
    assert set(table["Source Channel"])=={"Cells-1","Cells-2","Cells-3"}
    assert len(table.groupby(["Source Channel","Target Channel"]))==6
    click(d,"Back")
    d.region.setText("Tissue.zip")
    for i in range(3):
        d.signals[i].setText(f"Signal-{i+1}.tif")
    d.methods=["per-object-intensity","whole-image-intensity"]
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    assert "whole-direction" in d.data and len(d.data["per-object"])==24


def test_native_maps_intensity(suite):
    d=suite
    for i in range(3):
        d.signals[i].setText(f"Signal-{i+1}.tif")
    d.methods=["per-object-intensity","whole-image-intensity","cross-g"]
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    assert len(d.data["whole"])==6 and len(d.data["curves"])==18
    assert "Pearson" in d.data["spatial"]
    d.selection.setCurrentText("whole")
    capture(d,"suite-whole")


@pytest.mark.skipif(not os.getenv("PYFLASH_OCS_JAR"),reason="Use the released Fiji suite")
@pytest.mark.parametrize("depth,notch",[(1,False),(3,False),(1,True),(1,"oval"),(3,"oval"),(1,"wide"),(1,"holes"),(3,"holes"),(1,"curve"),(3,"curve"),(1,"spline"),(3,"spline"),(1,"freehand"),(3,"freehand"),(1,"traced"),(3,"traced")])
def test_regional_maps(suite,depth,notch):
    import tifffile
    from roifile import ImagejRoi,ROI_TYPE
    d=suite
    d.labels[2].clear()
    for i in range(2):
        d.signals[i].setText(f"Signal-{i+1}.tif")
    if depth>1:
        for path in Path(".").glob("*.tif"):
            a=tifffile.imread(path)
            volume=np.stack([a,a,a])
            if path.name.startswith("Signal"):
                volume[1]+=50
            tifffile.imwrite(path,volume,photometric="minisblack",metadata={"axes":"ZYX"})
    # Left column of centroids is inside. Its object footprints extend beyond this rectangle.
    if notch in ("spline","freehand","traced"):
        region=ImagejRoi.frompoints([[4,6],[13,3],[20,9],[19,28],[11,33],[4,29]])
        if notch=="traced":
            region=ImagejRoi.frompoints([[4,5],[18,5],[18,16],[16,16],[16,30],[4,30]])
        region.roitype={"spline":ROI_TYPE.POLYGON,"freehand":ROI_TYPE.FREEHAND,"traced":ROI_TYPE.TRACED}[notch]
        region.options|=1
        with ZipFile("Notch.zip","x") as z:
            z.writestr("Fitted.roi",region.tobytes())
        depth=f"{notch}-{depth}"
    elif notch=="curve":
        path=np.array([0,2,16,2,2,1,12,1,3,20,1,22,9,22,17,2,22,35,12,35,2,2,35,2,16,4],np.float32)
        region=ImagejRoi(roitype=ROI_TYPE.RECT,left=2,top=1,right=22,bottom=35,
                         shape_roi_size=len(path),multi_coordinates=path)
        with ZipFile("Notch.zip","x") as z:
            z.writestr("Curved.roi",region.tobytes())
        depth=f"curve-{depth}"
    elif notch=="holes":
        def box(a,b,c,d):
            return [0,a,b,1,c,b,1,c,d,1,a,d,4]
        path=np.array(box(2,1,20,35)+box(4,14,15,19)+box(23,1,40,35),np.float32)
        region=ImagejRoi(roitype=ROI_TYPE.RECT,left=2,top=1,right=40,bottom=35,
                         shape_roi_size=len(path),multi_coordinates=path)
        with ZipFile("Notch.zip","x") as z:
            z.writestr("Holes.roi",region.tobytes())
        depth=f"holes-{depth}"
    elif notch in ("oval","wide"):
        region=ImagejRoi(roitype=ROI_TYPE.OVAL,left=3,top=1,right=22 if notch=="oval" else 41,bottom=35)
        with ZipFile("Notch.zip","x") as z:
            z.writestr("Oval.roi",region.tobytes())
        depth=f"{notch}-{depth}"
    elif notch:
        region=ImagejRoi.frompoints([[6,3],[19,3],[19,16],[14,16],[14,33],[6,33]])
        region.roitype=ROI_TYPE.POLYGON
        with ZipFile("Notch.zip","x") as z:
            z.writestr("Notch.roi",region.tobytes())
        depth="notch"
    d.region.setText("Notch.zip" if notch else "Left.zip")
    def choose():
        menu=W.QApplication.activeModalWidget()
        wanted={"Volume Overlap","Territory Occupancy","Whole Image Intensity","Per Object Intensity"}
        for box in menu.findChildren(W.QCheckBox):
            if box.isChecked()!=(box.text() in wanted):
                box.click()
        click(menu,"OK")
    Q.QTimer.singleShot(50,choose)
    d.method_button.click()
    assert d.method_button.text()=="Methods... (4)"
    d.engine.setCurrentIndex(1)
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    java=d.data
    if os.getenv("IMAGING_CAPTURE"):
        for name,table in java.items():
            table.to_csv(Path(os.environ["IMAGING_CAPTURE"])/f"region-{depth}-{name}.csv",index=False)
    click(d,"Back")
    d.engine.setCurrentIndex(0)
    d.resize(950,740)
    capture(d,f"suite-region-{depth}")
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    pair=["Source Channel","Target Channel"]
    def compare(left,right,keys,columns):
        a=left.set_index(keys).sort_index()
        b=right.set_index(keys).sort_index()
        assert a.index.tolist()==b.index.tolist()
        for native,reference in columns.items():
            np.testing.assert_allclose(a[native].astype(float),b[reference].astype(float),
                                       atol=1e-6,err_msg=native)
    compare(d.data["spatial"],java["per-object"],pair+["Label"],{
        "VolumeOverlap":"volume-overlap","Pearson":"per-object-intensity",
        "TerritorySize":"territory-occupancy Territory Size","Occupancy":"territory-occupancy",
        "Targets":"territory-occupancy Targets In Territory","Expected":"territory-occupancy Expected Targets In Territory"})
    compare(d.data["whole"],java["whole-direction"],pair,{
        "Pearson":"Pearson r","VoxelsAnalyzed":"Voxels Analyzed","M1":"Manders M1","M2":"Manders M2"})
    d.selection.setCurrentText("whole")
    capture(d,f"suite-region-results-{depth}")


def test_maps_region_bounds(suite):
    from roifile import ImagejRoi,ROI_TYPE
    from PyFLASH.imaging.colocalization_region import Region
    region=ImagejRoi(roitype=ROI_TYPE.RECT,left=100,top=100,right=110,bottom=110)
    region.tofile("Outside.roi")
    d=suite
    d.region.setText("Outside.roi")
    click(d,"Run")
    assert "does not overlap" in d.status.text()
    assert d.pages.currentIndex()==0
    region=ImagejRoi(roitype=ROI_TYPE.RECT,left=6,top=3,right=19,bottom=33,position=2)
    region.tofile("Slice.roi")
    domain=Region("Slice.roi",(3,40,40),None)
    assert domain.mask.sum(axis=(1,2)).tolist()==[0,390,0]
    assert domain.plane.sum()==390
    d.labels[2].clear()
    d.region.setText("Left.zip")
    d.methods=["cross-g"]
    d.refresh()
    click(d,"Run")
    assert d.pages.currentIndex()==1,d.status.text()
    np.testing.assert_allclose(d.data["curves"].CrossG,[.5,.5,1]*2)


def test_maps_reopen(suite):
    d=suite
    home=d.parent()
    d.region.setText("Left.zip")
    d.limits["volume-overlap"].setValue(69)
    d.output.setText("First")
    d.show_tables.setChecked(False)
    click(d,"Run")
    assert Path("First/spatial.csv").exists(),d.status.text()
    d.limits["volume-overlap"].setValue(90)
    d.region.clear()
    click(d,"Close")
    Path("Left.zip").unlink()
    click(home,"Object Colocalization Suite...")
    reopened=home.suite
    assert reopened.limits["volume-overlap"].value()==69
    assert Path(reopened.labels[2].text())==Path("Cells-3.tif").absolute()
    assert Path(reopened.region.text()).name=="Left.zip"
    assert "missing" in reopened.status.text()
    assert not reopened.output.text() and not reopened.show_tables.isChecked()
    reopened.show_tables.setChecked(True)
    click(reopened,"Run")
    assert reopened.pages.currentIndex()==0 and "Left.zip" in reopened.status.text()
    click(reopened,"Close")


@pytest.mark.skipif(not os.getenv("FIJI_HOME"),reason="Requires Fiji")
@pytest.mark.parametrize("profile",[False,True])
def test_live_inputs(suite,profile):
    import tifffile
    jars=Path(os.environ["FIJI_HOME"])/"jars"
    cp=os.pathsep.join(str(next(jars.glob(p))) for p in ("ij-1*.jar","groovy-[0-9]*.jar"))
    script=Path("images.groovy")
    script.write_text(r"""
import ij.IJ
import ij.WindowManager
import ij.gui.Roi
import ij.macro.Interpreter
import ij.plugin.frame.RoiManager
Interpreter.batchMode=true
def rm=new RoiManager(true)
assert !rm.isVisible()
def instance=RoiManager.getDeclaredField('instance')
instance.accessible=true
instance.set(null,rm)
rm.addRoi(new Roi(4,4,8,8))
rm.addRoi(new Roi(4,24,8,8))
def imgs=['Cells-1','Cells-2','Signal-1','Signal-2'].collect {title ->
    def img=IJ.openImage(new File(title+'.tif').absolutePath)
    Interpreter.addBatchModeImage(img)
    img
}
imgs.last().setRoi(new Roi(6,3,13,30))
def dir=new File(args[0]).parentFile
new GroovyShell().evaluate(new File(args[0]))
for(int i=0;i<400 && dir.exists();i++) Thread.sleep(100)
assert !dir.exists()
assert imgs.every {it.window==null && !it.isLocked() && it.stackSize==1}
assert imgs.last().roi.bounds.width==13 && rm.count==2
System.exit(0)
""","utf8")
    d=suite
    if profile:
        home=suite.parent()
        suite.reject()
        click(home,"Profile individual images...")
        d=home.images
        d.source.setCurrentIndex(1)
    else:
        for field in d.labels:
            field.clear()
    click(d,"From Fiji...")
    picker=d.fiji_picker
    proc=subprocess.Popen(["java","-XX:ActiveProcessorCount=2","-Xmx256m","-cp",cp,
                           "groovy.ui.GroovyMain",str(script),str(picker.script)],
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    try:
        def wait(predicate):
            for _ in range(200):
                QTest.qWait(100)
                if predicate() or proc.poll() is not None or not picker.timer.isActive():
                    break
            assert predicate(),picker.message.text()
        wait(lambda:bool(picker.boxes))
        def choose(label,text):
            box=picker.boxes[label]
            assert box.findText(text)>0,[box.itemText(i) for i in range(box.count())]
            box.setCurrentText(text)
        if profile:
            choose("Object ROI set","ROI Manager (2)")
            choose("Raw 1","Signal-1.tif")
            choose("Region ROI set (optional)","Active selection")
        else:
            assert all(picker.boxes[f"Labels {i}"].currentIndex()==i for i in (1,2))
            for i in (1,2):
                choose(f"Labels {i}",f"Cells-{i}.tif")
                choose(f"Intensity {i}",f"Signal-{i}.tif")
            choose("Region","Active selection")
        capture(picker,"profile-live" if profile else "suite-live")
        click(picker,"Use selected")
        wait(lambda:bool(picker.result()))
        if profile:
            from PyFLASH.imaging.profile_roi import roi_map
            shape=tifffile.imread("Signal-1.tif").shape
            assert np.max(roi_map(d.paths["Object ROI set"].text(),shape))==2
            assert roi_map(d.paths["Region ROI set (optional)"].text(),shape).sum()==390
            np.testing.assert_array_equal(tifffile.imread(d.paths["Raw 1"].text()),tifffile.imread("Signal-1.tif"))
        else:
            d.methods=["whole-image-intensity","volume-overlap"]
            d.refresh()
            click(d,"Run")
            assert d.pages.currentIndex()==1,d.status.text()
            assert d.data["whole"].VoxelsAnalyzed.tolist()==[390,390]
            assert d.data["whole"].Pearson.iloc[0]==pytest.approx(.76309424)
        if profile:
            def apply():
                dialog=W.QApplication.activeModalWidget()
                dialog.confirm.click()
                if dialog.isVisible():
                    dialog.reject()
            Q.QTimer.singleShot(60,apply)
            click(d,"Profile settings...")
            assert hasattr(d,"workspace"),d.message.text()
            assert d.workspace.run_result.objects.Label.tolist()==[1,2]
            assert set(d.workspace.run_result.tables["profiles"].Label)=={1,2}
            if hasattr(d.workspace,"figure_dialog"):
                d.workspace.figure_dialog.close()
            d.workspace.close()
        else:
            from PyFLASH.imaging.colocalization_dialog import preferences
            assert preferences().value("fiji/Labels 1")=="Cells-1.tif"
            assert not preferences().value("path0")
            home=d.parent()
            d.reject()
            click(home,"Object Colocalization Suite...")
            assert home.suite.region.text()=="From Fiji: Active selection"
            click(home.suite,"Run")
            assert "Reconnect" in home.suite.status.text()
            home.suite.reject()
        assert not picker.folder.exists()
        assert proc.wait(timeout=5)==0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()

"""Synthetic FLASH spatial measurements, optional Java comparisons and offscreen wizard checks."""
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from PyFLASH.imaging.intensity_spatial import (
    PAIRED, SINGLE, VOLUME, measure_spatial, spatial_settings,
)


def test_physical_tiles_shells_and_roi(tmp_path):
    image=np.tile(np.arange(8.),(6,1))
    roi=np.ones(image.shape,bool)
    roi[:,6:]=False
    partner=image==0
    cfg=dict(perSliceAnalyses=["patchiness","depth","distance_shell"],tileScalesUm=[4],
             depthBinWidthUm=2,rimDepthUm=1,shellWidthUm=2,shellCount=3,overlays=True)
    first,second=measure_spatial({"A":image,"B":image},{"B":partner},(1,2),cfg,roi=roi,overlay_dir=tmp_path)
    assert first["ChannelName"]=="A" and first["z"]==1
    assert first["Intensity_PatchinessCV4"]==pytest.approx(np.std([.5,2.5,4.5])/2.5)
    assert first["Intensity_Lacunarity4"]==pytest.approx(first["Intensity_PatchinessCV4"]**2)
    assert first["Intensity_PatchinessGini"]==pytest.approx(7/18)
    assert first["A_DistShell0to2_B"]==0 and first["A_DistShell4to6_B"]==2
    assert first["A_DistShellSlope_B"]==.5 and first["A_DistShellAUC_B"]==6
    assert not any("DistShell" in key for key in second)
    assert second["Intensity_DepthBin0to2_binarized"]==0
    assert len(list(tmp_path.glob("*.png")))==2
    with Image.open(next(tmp_path.glob("1_*.png"))) as pic:
        assert pic.size==(8,6)
        assert pic.getpixel((0,0))==(72,228,158) and pic.getpixel((7,0))==(0,0,0)


def test_depth_null_and_constant_regions():
    image=np.ones((10,10))
    image[0]=image[-1]=image[:,0]=image[:,-1]=5
    cfg=dict(perSliceAnalyses=["depth","nullmodel","glcm","hotspots","periodicity"],
             depthBinWidthUm=1,rimDepthUm=1,permutations=0)
    row,flat=measure_spatial({"A":image,"B":np.ones_like(image)}, {},None,cfg)
    assert row["Intensity_RimCoreRatio"]==5
    assert row["Intensity_DepthPeak_px"]==.5
    assert row["SpatialUnit"]=="pixel" and "Intensity_DepthPeak_um" not in row
    assert row["Intensity_DepthSlope"]<0
    assert row["Intensity_EdgeCouplingIdx"]==pytest.approx(4/image.mean())
    assert flat["Intensity_NullModelZ"]==pytest.approx(-np.sqrt(99/2))
    assert flat["Intensity_GLCMContrast"]==flat["Intensity_PeriodicityPeakPower"]==0
    assert flat["Intensity_GLCMASM"]==flat["Intensity_HotspotP"]==1


def test_shifted_pair_and_spatial_pattern():
    rng=np.random.default_rng(47)
    image=rng.uniform(1,250,(24,32))
    other=np.roll(image,3,axis=1)
    cfg=dict(perSliceAnalyses=["crosscorr","mi","crossmark"],costesPermutations=5)
    row,reverse=measure_spatial({"A":image,"B":other},{},(1,2),cfg)
    assert row["A_CCFPeakDist_um_B"]==reverse["B_CCFPeakDist_um_A"]==6
    assert row["A_CCFPeakAmp_B"]==pytest.approx(1)
    assert row["A_MIPeakRadius_um_B"]==6 and row["A_MIPeakStrength_B"]==pytest.approx(1)
    assert row["A_CostesSeed_B"]!=reverse["B_CostesSeed_A"] and 0<=row["A_CostesP_B"]<=1
    assert 0<=row["A_MandersM1_B"]<=1
    stripes=np.broadcast_to((np.arange(64)%8<4).astype(float),(64,64))
    row,=measure_spatial({"A":stripes},{},(1,1),dict(perSliceAnalyses=list(SINGLE),permutations=5))
    assert "SpatialWarnings" not in row
    assert row["Intensity_PeriodicityWavelength_um"]==pytest.approx(8)
    assert row["Intensity_PeriodicityAngle_deg"]==pytest.approx(90)
    assert row["Intensity_AnisotropyCoherency"]==pytest.approx(1)
    assert row["Intensity_GranularityPeak_um"]==4
    assert sum(v for k,v in row.items() if "TextureClass" in k)==pytest.approx(1)
    assert row["Intensity_MultifractalDeltaAlpha"]>=0
    assert row["Intensity_HotspotMoransI"]>0


def test_mode_locks_and_volume(tmp_path):
    z,y,x=np.indices((5,12,14))
    mask=(z==2)&(x==6)&(y==5)
    images=dict(A=x,B=2*x+z)
    cfg=dict(perSliceAnalyses=["nullmodel"],mipAnalyses=["glcm"],
             native3dAnalyses=list(VOLUME),shellWidthUm=1,shellCount=6,costesPermutations=3)
    rows=measure_spatial(images,{"B":mask,"A":x>6},(3,1,1),cfg,overlay_dir=tmp_path)
    assert len(rows)==14 and not list(tmp_path.iterdir())
    assert [(r["Mode"],r["z"]) for r in rows if r["ChannelName"]=="A"]==[
        *(("Per-Slice",i) for i in range(1,6)),("MIP",0),("3D",0)]
    three=rows[-2]
    assert three["A_DistShell3D0to1_B"]==6
    assert three["Intensity_Anisotropy3DCoherency"]==pytest.approx(1)
    assert three["Intensity_Anisotropy3DAngle_deg"]==pytest.approx(90)
    assert three["A_Pearson3D_B"]==pytest.approx(np.corrcoef(x.ravel(),images["B"].ravel())[0,1])
    assert "A_MandersM13D_B_binarized" in three
    assert len(measure_spatial(dict(A=x[:4]),{},(1,1),cfg))==5
    assert len(measure_spatial(dict(A=x[0]),{},None,cfg))==1
    assert measure_spatial(images,{},None,dict(enabled=False))==[]
    assert measure_spatial(dict(A=x[0]),{},None,dict(perSliceAnalyses=list(PAIRED)))==[]
    with pytest.raises(ValueError,match="aligned"):
        measure_spatial(dict(A=x,B=x[0]),{},None,cfg)


def test_projection_of_masked_intensity_and_original_shell_targets():
    image=np.ones((2,8,9))
    image[0]=100
    image[1]=7
    keep=np.zeros_like(image,bool)
    keep[1]=True
    original=np.zeros_like(keep)
    original[0,:,2]=True
    cfg=dict(mipAnalyses=["depth","distance_shell"],shellWidthUm=1,shellCount=2,depthBinWidthUm=1)
    a,b=measure_spatial({"A":image,"B":image},{"A":keep,"B":np.zeros_like(keep)},(1,1,1),cfg,
                        shell_masks={"B":original})
    assert a["Intensity_DepthBin0to1"]==100 and a["Intensity_DepthBin0to1_binarized"]==7
    assert a["A_DistShell0to1_B"]==100
    assert b["Intensity_DepthBin0to1_binarized"]==0


def test_legacy_presets():
    legacy=dict(config=dict(analyses=["crossmark","crossmark_3d"],native3d=True,sourceMode="mip"))
    cfg=spatial_settings(legacy)
    assert cfg["native3dAnalyses"]==["crossmark_3d"]
    assert cfg["mipAnalyses"]==["crossmark"] and not cfg["perSliceAnalyses"]
    assert spatial_settings(json.loads(json.dumps(cfg)))==cfg


@pytest.fixture
def ui(monkeypatch,tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    if os.environ["QT_QPA_PLATFORM"]!="offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtCore as Q, QtGui as G
    from qtpy.QtTest import QTest
    import PyFLASH.imaging.intensity_spatial_dialog as module
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    monkeypatch.setattr(module,"_library",lambda:Q.QSettings(str(tmp_path/"settings.ini"),Q.QSettings.IniFormat))
    dialogs=[]
    def create(channels=("A","B"),**kwargs):
        d=module.SpatialDialog(None,list(channels),None,**kwargs)
        dialogs.append(d)
        d.show()
        QTest.qWait(30)
        return d
    yield create,W,Q,QTest
    for dialog in dialogs:
        dialog.close()
    app.processEvents()


def test_dialog_modes_and_output(ui,monkeypatch,tmp_path):
    create,W,Q,test=ui
    d=create(slice_count=5,binarised=["B"])
    def click(widget):
        test.mouseClick(widget,Q.Qt.LeftButton,pos=Q.QPoint(6,widget.height()//2))
        test.qWait(10)
    def choose(i):
        bar=d.tabs.tabBar()
        test.mouseClick(bar,Q.Qt.LeftButton,pos=bar.tabRect(i).center())
        test.qWait(10)
    def capture(name):
        for w,h in ((810,570),(1200,790)):
            d.resize(w,h)
            test.qWait(40)
            if name=="mip":
                scroll=d.tabs.currentWidget()
                scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
                test.qWait(10)
            assert d.size()==Q.QSize(w,h)
            assert d.run.isVisible() and d.run.mapTo(d,Q.QPoint(0,d.run.height())).y()<=h
            scroll=d.tabs.currentWidget()
            assert scroll.horizontalScrollBar().maximum()==0
            dest=os.environ.get("IMAGING_CAPTURE") or os.environ.get("BACKGROUND_CHECKS_OUTPUT")
            if dest:
                assert d.grab().save(str(Path(dest)/f"spatial-{name}-{w}.png"))
    assert d.selected_settings()["perSliceAnalyses"]==["nullmodel","glcm"]
    click(d.boxes["perSliceAnalyses"]["patchiness"])
    field=d.fields["tileScalesUm"][0]
    assert field.isEnabled()
    field.setText("3, 6, 9")
    assert d.fields["tileScalesUm"][1].text()==field.text()
    capture("slice")
    choose(1)
    box=d.boxes["mipAnalyses"]["distance_shell"]
    d.tabs.currentWidget().ensureWidgetVisible(box)
    click(box)
    d.fields["shellCount"][1].setText("4")
    assert d.fields["shellCount"][2].text()=="4"
    d.tabs.currentWidget().verticalScrollBar().setValue(d.tabs.currentWidget().verticalScrollBar().maximum())
    capture("mip")
    choose(2)
    click(d.boxes["native3dAnalyses"]["anisotropy_3d"])
    click(d.overlays)
    capture("3d")
    monkeypatch.setattr(W.QInputDialog,"getText",lambda *a:("Stripe study",True))
    click(next(b for b in d.findChildren(W.QPushButton) if b.text()=="Save as preset..."))
    assert d.preset.currentText()=="Stripe study"
    click(d.run)
    assert d.result()==W.QDialog.Accepted
    cfg=json.loads(json.dumps(d.settings,allow_nan=False))
    assert cfg["tileScalesUm"]==[3,6,9] and cfg["shellCount"]==4 and cfg["overlays"]
    stack=np.indices((5,24,28))[2].astype(float)
    output=measure_spatial({"A":stack,"B":stack+1},{"B":stack>12},(2,1,1),cfg,overlay_dir=tmp_path)
    assert len(output)==14 and len(list(tmp_path.glob("*.png")))==14
    assert np.isfinite(output[0]["Intensity_PatchinessCV3"])
    assert output[10]["A_DistShell0to10_B"]>0
    assert output[12]["Intensity_Anisotropy3DCoherency"]==pytest.approx(1)
    reopened=create()
    reopened.preset.setCurrentText("Stripe study")
    assert reopened.selected_settings()==cfg


def test_unavailable_and_invalid(ui):
    create,W,Q,test=ui
    d=create(channels=("A",),slice_count=1,binarised=[])
    assert not d.boxes["perSliceAnalyses"]["mi"].isEnabled()
    assert not any(b.isEnabled() for b in d.boxes["mipAnalyses"].values())
    assert not any(b.isEnabled() for b in d.boxes["native3dAnalyses"].values())
    page=d.tabs.currentWidget()
    buttons={b.text():b for b in page.findChildren(W.QPushButton)}
    buttons["Clear"].click()
    assert not d.run.isEnabled()
    buttons["Recommended"].click()
    assert d.run.isEnabled()
    d.preset.setCurrentIndex(1)
    d.fields["tileScalesUm"][0].setText("0, 3")
    d.run.click()
    assert "Tile scales" in d.notice.text() and d.settings is None
    d.reject()
    assert d.result()==W.QDialog.Rejected


@pytest.mark.skipif(not os.environ.get("FLASH_JAR"),reason="Requires released FLASH and Fiji jars")
def test_released_flash_reader_and_measurements(tmp_path):
    """Read the native preset and measure the same pixels with the original plugin."""
    pytest.importorskip("jpype")
    keys=[*SINGLE,*PAIRED]
    cfg=spatial_settings(dict(perSliceAnalyses=keys,native3dAnalyses=list(VOLUME),permutations=39,costesPermutations=9,tileScalesUm=[4,8],
                              shellCount=3,shellWidthUm=2,depthBinWidthUm=2,rimDepthUm=2))
    preset=tmp_path/"preset.json"
    preset.write_text(json.dumps(dict(name="Comparison",libraryVersion="1",config=cfg)))
    a=np.random.default_rng(19).integers(1,250,(24,32)).astype(np.float32)
    b=np.roll(a,2,axis=0)
    mask=b>225
    np.save(tmp_path/"pixels.npy",np.stack([a,b,mask.astype(np.float32)]))
    code="""
import json,os,sys,jpype,numpy as np
from pathlib import Path
path=Path(sys.argv[1])
jars=Path(os.environ["FIJI_HOME"])/"jars"
jpype.startJVM("-Djava.awt.headless=true","-Dfiji.dir="+str(jars.parent),"-Xmx320m","-XX:ActiveProcessorCount=1",
               classpath=[os.environ["FLASH_JAR"],str(jars/"*"),str(next((jars.parent/"plugins").glob("Colocalisation_Analysis-*.jar")))])
J=jpype.JClass
base="flash.pipeline.intensity.spatial."
cfg=J("flash.pipeline.analyses.wizard.IntensitySpatialPreset").fromJson((path/"preset.json").read_text()).getConfig()
def plane(data):
    h,w=data.shape
    fp=J("ij.process.FloatProcessor")(w,h,jpype.JArray(jpype.JFloat)(data.ravel()))
    image=J("ij.ImagePlus")("practice",fp)
    image.getCalibration().setUnit("um")
    return image
a,b,mask=map(plane,np.load(path/"pixels.npy"))
mode=J(base+"IntensitySpatialOutputMode").BASE
single=J(base+"IntensitySpatialContext")(cfg,a,None,1,None,mode,"practice","A","all",None)
pair=J(base+"IntensitySpatialPairContext")(cfg,a,None,None,b,b,mask,1,None,mode,"practice","A","B","all",None)
values={}
for name in ("Patchiness","HotspotScan","NullModel","Granularity","DepthProfile","Anisotropy2D",
             "Periodicity","GlcmTexture","TextureClass","ScaleDivergence","FastCrossCorrelation2D","EntropyMi",
             "DistanceShell2D","CrossMark2D"):
    analysis=J(base+name+"Analysis")()
    result=analysis.measure(single if name not in ("FastCrossCorrelation2D","EntropyMi","DistanceShell2D","CrossMark2D") else pair)
    values.update({str(k):float(v) for k,v in result.values().items()})
def volume(plane):
    stack=J("ij.ImageStack")(plane.getWidth(),plane.getHeight())
    for i in range(5):
        stack.addSlice(plane.getProcessor().duplicate())
    image=J("ij.ImagePlus")("volume",stack)
    image.getCalibration().setUnit("um")
    return image
a,b,mask=map(volume,(a,b,mask))
mode=J(base+"IntensitySpatialOutputMode").NATIVE_3D
single=J(base+"IntensitySpatialContext")(cfg,a,None,1,None,mode,"practice","A","all",None)
pair=J(base+"IntensitySpatialPairContext")(cfg,a,None,None,b,b,mask,1,None,mode,"practice","A","B","all",None)
for name in ("Anisotropy3D","DistanceShell3D","CrossMark3D"):
    result=J(base+name+"Analysis")().measure(single if name=="Anisotropy3D" else pair)
    values.update({str(k):float(v) for k,v in result.values().items()})
(path/"java.json").write_text(json.dumps(values))
"""
    proc=subprocess.run([sys.executable,"-c",code,str(tmp_path)],capture_output=True,timeout=60,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert proc.returncode==0,proc.stderr.decode(errors="replace")
    assert "runtime is unavailable" not in proc.stdout.decode(errors="replace")
    expected=json.loads((tmp_path/"java.json").read_text())
    row=measure_spatial(dict(A=a,B=b),dict(B=mask),(1,1,1),cfg,image_id="practice",roi_label="all")[0]
    volume=dict(native3dAnalyses=list(VOLUME),shellCount=3,shellWidthUm=2,costesPermutations=9)
    va,vb,vm=[np.stack([p]*5) for p in (a,b,mask)]
    row.update(measure_spatial(dict(A=va,B=vb),dict(B=vm),(1,1,1),volume,image_id="practice",roi_label="all")[0])
    assert len(expected)>=65
    assert not (expected.keys()-row.keys())
    diffs={}
    for key,target in expected.items():
        if not np.isclose(target,row[key],rtol=1e-6,atol=1e-6,equal_nan=True):
            diffs[key]=(target,row[key])
    assert not diffs,json.dumps(diffs,indent=2)
    dest=os.environ.get("BACKGROUND_CHECKS_OUTPUT")
    if dest:
        from csv import writer
        with (Path(dest)/"spatial-reference.csv").open("w",newline="",encoding="utf8") as stream:
            table=writer(stream)
            table.writerow(["Measurement","Java","Python","Absolute difference"])
            for key,target in expected.items():
                table.writerow([key,target,row[key],abs(target-row[key])])

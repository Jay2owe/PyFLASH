"""Synthetic spectral decontamination comparisons and offscreen dialog checks."""
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest


def sample():
    from PyFLASH.imaging.fields import Field
    z,y,x=np.indices((3,24,30))
    bleed=10+((5*x+3*y+4*z)%173)
    auto=3+(x+y*2+9*z)%60
    target=bleed//3+auto*2+np.where((x-15)**2+(y-12)**2<32,1700,0)
    labels=np.where(target>1000,4,np.where(x<3,7,0))
    return Field("Field 1","01","Control",dict(Target=target.astype("uint16"),
                 Bleed=bleed.astype("uint16"),Auto=auto.astype("uint16")),labels=labels)


def java_check():
    import jpype
    from PyFLASH.imaging import spectral as sp
    ij=next((Path(os.environ["FIJI_HOME"])/"jars").glob("ij-1*.jar"))
    jpype.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=1",
                   classpath=[os.environ["FLASH_JAR"],str(ij)])
    J=jpype.JClass
    base="flash.pipeline.decontamination."
    Cfg=J(base+"SpectralDecontaminationConfig")
    registry=J(base+"CorrectionFeatureRegistry").getDefault()
    f=sample()
    source=J("ij.ImageStack")(30,24)
    for plane in range(3):
        for a in f.channels.values():
            source.addSlice("",jpype.JArray(jpype.JShort)(a[plane].astype("int16").ravel()))
    image=J("ij.ImagePlus")("Test",source)
    image.setDimensions(3,3,1)
    failures=[]
    for name,keys in list(sp.PRESETS.items())+[
            ("Envelope",[sp.LINEAR,sp.ENVELOPE]),
            ("Global",[sp.GLOBAL,sp.THRESHOLD,sp.HARD,sp.VETO]),
            ("Local",[sp.LOCAL,sp.THRESHOLD,sp.CORR,sp.VETO,sp.SIZE])]:
        if sp.ROC in keys:
            continue
        cfg=Cfg()
        cfg.setTargetChannelIndex(0)
        cfg.setBleedThroughChannelIndexes(J("java.util.Collections").singletonList(jpype.JInt(1)))
        cfg.setAutofluorescenceChannelIndexes(J("java.util.Collections").singletonList(jpype.JInt(2)))
        pipeline=J(base+"CorrectionPipeline")()
        pipeline.setExpertMode(True)
        ordered=J("java.util.ArrayList")()
        for key in keys:
            ordered.add(key)
        pipeline.setFeatureIds(ordered)
        cfg.setCorrectionPipeline(pipeline)
        state=pipeline.execute(registry,cfg,image)
        native=sp.run_spectral([f],dict(bleed=["Bleed"],auto=["Auto"],expert=True,stack=keys))[0]
        for kind,expected,actual in (("image",state.getCorrectedImage(),native.corrected),
                                     ("mask",state.getMaskImage(),native.mask)):
            if expected is None:
                assert actual is None
                continue
            dtype="uint16" if kind=="image" else "uint8"
            pixels=np.stack([np.array(expected.getStack().getPixels(i)).view(dtype).reshape(24,30)
                             for i in (1,2,3)])
            if kind=="mask":
                pixels=pixels>0
            if not np.array_equal(pixels,actual):
                failures.append((name,kind,int((pixels!=actual).sum()),float(np.max(abs(
                    pixels.astype(float)-actual)))))
    assert not failures,failures

    def stack(arrays):
        src=J("ij.ImageStack")(30,24)
        for z in range(3):
            for a in arrays:
                src.addSlice("",jpype.JArray(jpype.JShort)(a[z].astype("int16").ravel()))
        out=J("ij.ImagePlus")("Test",src)
        out.setDimensions(len(arrays),3,1)
        return out

    native=sp.run_spectral([f],dict(bleed=["Bleed"],auto=["Auto"],goal="score",stack=keys))[0]
    scored=J(base+"ObjectDecontaminationScorer").score(stack([f.labels]),image,cfg,state.getCorrectedImage(),None)
    assert scored.getScores().size()==len(native.scores)
    for obj,row in zip(scored.getScores(),native.scores):
        assert obj.getObjectId()==row["Label"] and obj.isKeepObject()==row["Keep"]
        assert str(obj.getRejectReason())==row["Reasons"]
        for k,method in dict(TargetMean="TargetMean",TargetP99="TargetP99",Score="ContaminationScore",
                             CorrectedP99="CorrectedTargetP99",BrightTailScore="BrightTailScore",
                             Retention="CorrectedTargetRetentionFraction",HighBleedOverlap="HighBleedThroughOverlapFraction",
                             HighAutofluorescenceOverlap="HighAutofluorescenceOverlapFraction").items():
            assert getattr(obj,"get"+method)()==pytest.approx(row[k]),k

    roc=J(base+"features.RocThresholdSearchFeature")
    for i,title in enumerate(sp.METRICS):
        ordered.clear()
        ordered.add(sp.GLOBAL)
        pipeline.setFeatureIds(ordered)
        cfg.setCorrectionPipeline(pipeline)
        opts=roc.Settings().setMetric(roc.Metric.values()[i]).applyMetricDefaultsIfNeeded()
        grid=roc.buildThresholdGrid(opts)
        measured=J("java.util.ArrayList")()
        for j,field in enumerate(examples()):
            src=stack(list(field.channels.values()))
            corrected=pipeline.execute(registry,cfg,src).getCorrectedImage()
            example=roc.SearchSample(field.image,field.condition,j==0,j==1,src,corrected)
            measured.add(roc.measureSample(example,cfg,opts,grid))
        result=roc.searchMeasured(measured,opts,grid,"batch")
        reference=(result.getSelectedThreshold(),result.getSelectedFalsePositiveRate(),
                   result.getSelectedExperimentalRetention(),result.getSelectedExperimentalMeanMetric())
        m=sp.run_spectral(examples(),dict(bleed=["Bleed"],auto=["Auto"],metric=title,stack=[sp.GLOBAL,sp.ROC]))[0].metrics
        actual=(m["threshold"],m["control_false_positive_rate"],m["experimental_retention"],m["experimental_mean_metric"])
        assert actual==pytest.approx(reference),(title,actual,reference)


@pytest.mark.skipif(not os.getenv("FLASH_JAR") or not os.getenv("FIJI_HOME"),reason="Requires Fiji and FLASH")
def test_spectral_java():
    pytest.importorskip("jpype")
    env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[2]))
    child=subprocess.run([sys.executable,__file__],capture_output=True,timeout=60,env=env,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert child.returncode==0,child.stderr.decode(errors="replace")




def examples():
    from dataclasses import replace
    f=sample()
    channels=dict(f.channels,Target=f.channels["Target"]*2)
    return [f,replace(f,image="Field 2",condition="Experimental",subject="02",channels=channels)]


@pytest.mark.parametrize("goal",["image","mask","score","measure"])
def test_outputs(tmp_path,goal):
    import json
    from tifffile import imread
    from PyFLASH.imaging import spectral as sp, spectral_io as io
    fields=examples()
    cfg=dict(sp.defaults(fields),goal=goal,bleed=["Bleed"],auto=["Auto"],expert=True,
             write_maps=True,stack=[sp.FULL,sp.THRESHOLD,sp.SIZE])
    states=sp.run_spectral(fields,cfg)
    prepared,settings=sp.prepare(states,cfg)
    json.dumps(settings,allow_nan=False)
    assert len(prepared)==2 and all(p.labels is f.labels and p.subject==f.subject for p,f in zip(prepared,fields))
    assert settings["results"][0]["subject"]=="01"
    folder=tmp_path/"run"
    io.export_run(folder,states,settings)
    with pytest.raises(FileExistsError):
        io.export_run(folder,states,settings)
    assert io.load_preset(json.loads((folder/"spectral.json").read_text()),fields)==cfg
    assert (folder/"0001-af-1.tif").exists()
    if goal in ("mask","image"):
        name=settings["output"]
        assert name not in fields[0].channels
        np.testing.assert_array_equal(prepared[0].channels[name],imread(folder/("0001-mask.tif" if goal=="mask" else "0001-cleaned.tif")))
    else:
        assert not settings["output"]
        assert list(prepared[0].channels)==list(fields[0].channels)
    if goal=="score":
        assert (folder/"objects.csv").exists()
        assert [r["Label"] for r in states[0].scores]==[7,4]
        assert not states[0].scores[0]["Keep"] and states[0].scores[1]["Keep"]


def test_conditions(tmp_path):
    from PyFLASH.imaging import spectral as sp,spectral_io as io
    fields=examples()
    assert io.infer("Drug_01_Adult")=="Drug_Adult"
    fn=tmp_path/"conditions.csv"
    fn.write_text("AnimalName,Condition\n01,A\n02,B\n1,C\n")
    assert io.assignments(fn,fields)==["A","B"]
    cfg=dict(sp.defaults(fields),auto=["Auto"],stack=[sp.GLOBAL,sp.ROC])
    with pytest.raises(InterruptedError):
        sp.run_spectral(fields,cfg,cancel=lambda:True)
    with pytest.raises(ValueError,match="distinct"):
        sp.run_spectral(fields,dict(cfg,controls=["Experimental"]))
    for metric in sp.METRICS:
        states=sp.run_spectral(fields,dict(cfg,metric=metric))
        assert states[0].metrics["threshold"]==states[1].metrics["threshold"]
        assert states[1].mask.dtype==bool


def test_java_project_presets(tmp_path):
    import json
    from PyFLASH.imaging import spectral as sp,spectral_io as io
    fields=examples()
    config=dict(sp.defaults(fields),auto=["Auto"],goal="mask",stack=[sp.GLOBAL,sp.ROC,sp.SIZE],
                metric=sp.METRICS[2],size_min=50)
    preset=io.preset(config,list(fields[0].channels),"Calibration")
    del preset["pyflashChannels"],preset["pyflashConditions"]
    flash=tmp_path/"FLASH"
    folder=flash/".settings"/"Presets"/"Spectral Decontamination"
    folder.mkdir(parents=True)
    (folder/"Calibration.json").write_text(json.dumps(preset))
    runs=flash/"Results"/"Run Records"/"runs"
    runs.mkdir(parents=True)
    run=dict(analysis="SpectralDecontaminationAnalysis",parameters=preset)
    (runs/"20250101-123456_SpectralDecontaminationAnalysis_example.jsonl").write_text(json.dumps(dict(run,parameters={}))+"\n"+json.dumps(run)+"\n{")
    (runs/"20250101-123456_OtherAnalysis_example.jsonl").write_text("{}")
    saved=io.saved_settings(tmp_path)
    assert len(saved)==2
    for path in saved.values():
        assert io.read_settings(path,fields)==config


def test_wizard(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    if os.environ["QT_QPA_PLATFORM"]!="offscreen":
        pytest.skip("Offscreen required")
    pytest.importorskip("qtpy")
    from test_profile_ui import click,capture,Workspace,W,G,Project,QTest
    from PyFLASH.imaging.spectral_dialog import SpectralDialog
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=Workspace()
    try:
        w.show()
        w.load(Project(examples(),dict(method="labels",signal="Target")),"Spectral practice")
        d=SpectralDialog(w)
        d.show()
        app.processEvents()
        click(d,d.next)
        assert "Select" in d.status.text()
        click(d,d.roles["bleed","Bleed"])
        click(d,d.roles["auto","Auto"])
        for width,height in ((810,570),(1200,790)):
            d.resize(width,height)
            capture(d,f"spectral-setup-{width}")
        click(d,d.next)
        d.assignments["Experimental"].setCurrentText("Ignore")
        click(d,d.next)
        assert d.page=="Conditions"
        d.assignments["Experimental"].setCurrentText("Experimental")
        click(d,d.next)
        d.preset.setCurrentText("Expert")
        app.processEvents()
        capture(d,"spectral-stack")
        click(d,d.next)
        click(d,d.maps)
        capture(d,"spectral-expert")
        click(d,d.back)
        d.preset.setCurrentText("Basic")
        app.processEvents()
        click(d,d.next)
        d.crop.setCurrentIndex(2)
        d.bounds[2].setValue(31)
        click(d,d.next)
        assert "rectangle" in d.status.text()
        d.crop.setCurrentIndex(1)
        click(d,d.next)
        v=d.variations
        click(v,v.axes["mask_percentile"][0])
        v.axes["mask_percentile"][1].setText("70,90")
        click(v,v.generate)
        for _ in range(100):
            if not v.timer.isActive():
                break
            QTest.qWait(10)
        assert len(v.tiles)==7 and v.failed==0,v.status.text()
        v.slice.setValue(3)
        capture(v,"spectral-grid")
        for i,(tile,_,_) in enumerate(v.tiles):
            assert all(not tile.geometry().intersects(prev.geometry()) for prev,_,_ in v.tiles[:i])
        click(v,v.tiles[1][0])
        assert d.worker.wait(5000)
        QTest.qWait(40)
        assert d.page=="Preview",d.status.text()
        for width,height in ((810,570),(1200,790)):
            d.resize(width,height)
            capture(d,f"spectral-preview-{width}")
        click(d,d.next)
        capture(d,"spectral-results")
        d.path.setText(str(tmp_path/"saved"))
        click(d,d.next)
        assert d.result() and len(d.prepared)==2,d.status.text()
        assert d.settings["strength"]==.5 and d.settings["mask_percentile"]==70
        assert (tmp_path/"saved"/"spectral.json").exists()
        assert "Target cleaned" in d.prepared[0].channels
        assert "Target cleaned" not in w.fields[0].channels
        d=SpectralDialog(w)
        d.show()
        app.processEvents()
        click(d,d.goals["score"])
        click(d,d.roles["auto","Auto"])
        for _ in range(3):
            click(d,d.next)
        assert d.worker.wait(5000)
        QTest.qWait(40)
        click(d,d.next)
        d.tabs.setCurrentIndex(1)
        capture(d,"spectral-objects")
        click(d,d.cancel)
        assert not d.prepared
        d=SpectralDialog(w)
        d.show()
        app.processEvents()
        d.library.setCurrentText("Control-calibrated mask (ROC)")
        app.processEvents()
        click(d,d.roles["auto","Auto"])
        click(d,d.next)
        capture(d,"spectral-conditions")
        click(d,d.next)
        click(d,d.next)
        d.metric.setCurrentIndex(4)
        assert d.numbers["threshold_step"].value()==.25
        capture(d,"spectral-calibration")
        click(d,d.next)
        click(d,d.sweep)
        click(d,d.next)
        assert d.worker.wait(5000)
        QTest.qWait(40)
        click(d,d.next)
        click(d,d.next)
        assert d.settings["output"]=="Target cleaned mask"
    finally:
        w.close()


if __name__=="__main__":
    java_check()

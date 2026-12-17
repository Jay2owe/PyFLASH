"""DeconvolutionLab2 checks on a synthetic stack and optical point source."""
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest


def reference(tmp_path,shape=(6,12,16),strength=.01,kshape=(3,7,7),optical=False):
    jar,home,engine = (os.getenv(k) for k in ("FLASH_JAR","FIJI_HOME","DL2_JAR"))
    if not all((jar,home,engine)):
        pytest.skip("Requires FLASH, Fiji and the DeconvolutionLab2 jar")
    ij=next((Path(home)/"jars").glob("ij-1*.jar"))
    fft=next((Path(home)/"jars").glob("jtransforms-*.jar"))
    probe=tmp_path/"Restored.java"
    probe.write_text("""
import java.io.*;
import flash.pipeline.deconv.engine.*;
import flash.pipeline.deconv.psf.*;
import ij.ImagePlus;
import ij.ImageStack;
class Restored {
    static ImagePlus read(DataInputStream input, int w,int h,int d) throws Exception {
        ImageStack stack=new ImageStack(w,h);
        for(int i=0;i<d;i++) {
            float[] pixels=new float[w*h];
            for(int j=0;j<pixels.length;j++) pixels[j]=input.readFloat();
            stack.addSlice("",pixels);
        }
        return new ImagePlus("synthetic",stack);
    }
    public static void main(String[] args) throws Exception {
        ij.macro.Interpreter.batchMode=true;
        try {
        DeconvolutionLab2Engine engine=new DeconvolutionLab2Engine();
        try(DataInputStream input=new DataInputStream(new FileInputStream("in.bin"))) {
            int w=Integer.parseInt(args[0]),h=Integer.parseInt(args[1]),d=Integer.parseInt(args[2]);
            ImagePlus raw=read(input,w,h,d);
            ImagePlus kernel=read(input,Integer.parseInt(args[4]),Integer.parseInt(args[5]),Integer.parseInt(args[6]));
            if (Boolean.parseBoolean(args[7])) {
                PsfSpec spec=new PsfSpec(1.4,1.515,1.33,525,80,250,19,15,9,ScopeModality.CONFOCAL,1.25);
                kernel=EpflPsfGeneratorAdapter.synthesize(spec,PsfModel.GIBSON_LANNI);
            }
            for(Algorithm algorithm: Algorithm.values()) {
                for(int n=algorithm==Algorithm.RL_TV?1:3;n<=3;n++){

                DeconvParams params=DeconvParams.builder().algorithm(algorithm).iterations(n).regularization(Double.parseDouble(args[3])).build();
                ImagePlus output=engine.deconvolve(raw.duplicate(),kernel.duplicate(),params);
                try(DataOutputStream file=new DataOutputStream(new FileOutputStream(algorithm.name()+(n==3?"":""+n)+".bin"))) {
                    for(int z=1;z<=d;z++) for(int i=0;i<w*h;i++)
                        file.writeFloat(output.getStack().getProcessor(z).getf(i));
                }
            }
        }
        }
        } catch(Throwable e) {e.printStackTrace(); System.exit(1);}
        System.exit(0);
    }
}
""",encoding="utf8")
    z,y,x=np.indices(shape)
    raw=(15+(x+3*y+7*z)%17+125*((x-9)**2+(y-6)**2+(z-3)**2<7)).astype("float32")
    z,y,x=np.indices(kshape)
    a,b,c=np.array(kshape)//2
    shift=0. if kshape==(3,7,7) else .65
    kernel=np.exp(-((x-c-shift)**2+(y-b+shift)**2+(z-a-shift)**2)/2)
    kernel=(kernel/kernel.sum()).astype("float32")
    np.concatenate((raw.ravel(),kernel.ravel())).astype(">f4").tofile(tmp_path/"in.bin")
    child=subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2","-Xmx256m",
                          "-cp",os.pathsep.join([jar,engine,str(ij),str(fft)]),str(probe),*map(str,shape[::-1]),str(strength),*map(str,kshape[::-1]),str(optical)],
                         cwd=tmp_path,capture_output=True,timeout=45,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert child.returncode==0,child.stderr.decode(errors="replace")
    return raw,kernel,{p.stem:np.fromfile(p,dtype=">f4").reshape(raw.shape) for p in tmp_path.glob("*.bin") if p.stem!="in"}


@pytest.mark.parametrize("shape,strength",[((6,12,16),.01),((5,13,17),.1),((4,14,18),.001),((6,12,16),0.),((1,12,16),.01)])
def test_engine(tmp_path,shape,strength):
    raw,kernel,outputs=reference(tmp_path,shape,strength)
    from PyFLASH.imaging.restoration_algorithms import RL,TV,LW,TM,WIENER,fourier_restore
    for mode,key,n in ((RL,"RL",3),(LW,"LANDWEBER",3),(TV,"RL_TV",3),(TV,"RL_TV1",1),(TV,"RL_TV2",2)):
        actual=fourier_restore(raw,kernel,mode,n,strength)
        np.testing.assert_allclose(actual,outputs[key],atol=2e-4,rtol=1e-6,err_msg=key)
    # FLASH 5.4.0 sends WIF and TM with a fractional strength to DL2 2.1.2. The former returns the
    # original, the latter the initial adjoint estimate (zero solver steps).
    np.testing.assert_array_equal(outputs["WIENER"],raw)
    from PyFLASH.imaging.restoration_algorithms import _transfer,replay_flash_540
    for mode,key in ((TM,"TIKHONOV"),(WIENER,"WIENER")):
        result=replay_flash_540(raw,kernel,mode)
        np.testing.assert_allclose(result,outputs[key],atol=2e-4,rtol=1e-6)
        if shape[0]==1:
            np.testing.assert_allclose(replay_flash_540(raw[0],kernel[1],mode),outputs[key][0],
                                       atol=2e-4,rtol=1e-6)
    expected=np.fft.ifftn(np.fft.fftn(raw)*_transfer(kernel,raw.shape).conj()).real
    np.testing.assert_allclose(outputs["TIKHONOV"],expected,atol=2e-4,rtol=1e-6)
    for mode in (WIENER,TM):
        result=fourier_restore(raw,kernel,mode,3,.01)
        assert not np.allclose(result,raw)
        assert not np.allclose(result,fourier_restore(raw,kernel,mode,3,.04))


@pytest.mark.parametrize("kshape",[(9,19,23),(3,5,9)])
def test_asymmetric_replay(tmp_path,kshape):
    from PyFLASH.imaging.restoration_algorithms import replay_flash_540,TM,WIENER
    raw,kernel,outputs=reference(tmp_path,(6,12,16),.007,kshape)
    for mode,key in ((TM,"TIKHONOV"),(WIENER,"WIENER")):
        actual=replay_flash_540(raw,kernel,mode)
        np.testing.assert_allclose(actual,outputs[key],atol=2e-4,rtol=1e-6,err_msg=key)


def test_flash_from_microscope_to_restored_stack(tmp_path):
    from PyFLASH.imaging.fields import Field
    from PyFLASH.imaging.restoration_algorithms import REPLAY,FOURIER,RL,LW,TV,TM,WIENER,output_name
    from PyFLASH.imaging.restoration_dialog import restore
    raw,_,outputs=reference(tmp_path,(10,16,20),optical=True)
    field=Field("F1","S1","A",{"Signal":raw},spacing_um=(.25,.08,.08))
    for algorithm,key in ((RL,"RL"),(TV,"RL_TV"),(LW,"LANDWEBER"),(TM,"TIKHONOV"),(WIENER,"WIENER")):
        cfg=dict(engine=REPLAY if algorithm in (TM,WIENER) else FOURIER,algorithm=algorithm,
                 iterations=3,regularization=.01,model="Gibson & Lanni",scope="Confocal",
                 aperture=1.4,immersion_ri=1.515,sample_ri=1.33,wavelength_nm=525.,
                 match_flash=True,pinhole_airy=1.25)
        result=restore(field,"Signal",cfg).channels[output_name("Signal",cfg)]
        np.testing.assert_allclose(result,outputs[key],atol=2e-4,rtol=1e-6,err_msg=key)


def test_algorithms():
    from PyFLASH.imaging.restoration_algorithms import ALGORITHMS,fourier_restore,sampling
    from PyFLASH.imaging.optics import MODELS,SCOPES
    from PyFLASH.imaging.fields import demo_data
    from PyFLASH.imaging.restoration_dialog import restore
    f=demo_data()[0]
    cfg=dict(model=MODELS[0],scope=SCOPES[0],wavelength_nm=530,aperture=1.2,
             immersion_ri=1.51,sample_ri=1.33,width=9,depth=5,iterations=2)
    assert sampling(f.spacing_um,cfg).startswith("Under")
    with pytest.raises(ValueError,match="Under-sampled"):
        restore(f,"Signal",dict(cfg,strict_nyquist=True))
    image=np.arange(17*19).reshape(17,19)+5
    psf=np.zeros((3,3))
    psf[1,1]=1
    for name in ALGORITHMS:
        np.testing.assert_allclose(fourier_restore(image,psf,name,3,0),image,atol=1e-7)
    with pytest.raises(InterruptedError):
        fourier_restore(image,psf,ALGORITHMS[0],3,0,lambda:True)


def test_replay_dialog(tmp_path):
    from test_imaging_parity import Workspace,W,G,QTest,capture
    from test_profile_ui import click
    from PyFLASH.imaging.restoration_dialog import RestoreDialog
    from PyFLASH.imaging.restoration_algorithms import WIENER,TM,REPLAY,FOURIER,output_name
    from PyFLASH.imaging.restoration_variations import Variations
    from PyFLASH.imaging.intensity_dialog import restoration_map
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=Workspace()
    w.load_demo()
    w.show()
    app.processEvents()
    d=RestoreDialog(w)
    def wait():
        if d.worker is not None:
            assert d.worker.wait(15000)
        QTest.qWait(70)
        assert d.worker is None,d.status.text()
    try:
        d.show()
        d.resize(920,710)
        QTest.qWait(60)
        d.engine.setCurrentText(FOURIER)
        d.algorithm.setCurrentText(WIENER)
        assert d.reg_row.isEnabled()
        d.engine.setCurrentText(REPLAY)
        assert d.algorithm.currentText()==WIENER
        assert not d.reg_row.isEnabled() and not d.iterations.isEnabled()
        assert "unchanged" in d.explanation.text()
        click(d,d.quick)
        wait()
        np.testing.assert_array_equal(d.inline_image,d.field.channels[d.active])
        capture(d,"replay-input")
        v=Variations(d)
        v.show()
        QTest.qWait(40)
        assert not any(control.isEnabled() for control in (v.models,v.iterations,v.regularization))
        assert len(v.plans)==1
        click(v,v.engines)
        click(v,v.engine_choices[1])
        assert v.regularization.isEnabled() and v.models.isEnabled()
        click(v,v.regularization)
        assert len(v.plans)==4
        click(v,v.generate)
        if v.worker is not None:
            assert v.worker.wait(15000)
        QTest.qWait(80)
        assert v.grid.count()==5,v.info.text()
        capture(v,"replay-grid")
        v.choose(v.grid.item(1))
        assert v.selected["engine"]==FOURIER and v.selected["regularization"]==.001
        first=d.active
        click(d,"Select all")
        d.channel.setCurrentIndex(1-d.channel.currentIndex())
        second=d.active
        d.engine.setCurrentText(REPLAY)
        d.algorithm.setCurrentText(TM)
        click(d,d.preview)
        wait()
        assert d.pages.currentIndex()==1,d.status.text()
        assert "Initial estimate" in d.status.text()
        assert len(d.pairs)==2
        capture(d,"replay-pair")
        click(d,d.run_button)
        wait()
        assert len(d.prepared)==len(w.fields)
        for a,b in zip(w.fields,d.prepared):
            identity=output_name(first,d.plans[first])
            estimate=output_name(second,d.plans[second])
            assert "input copy" in identity and "initial estimate" in estimate
            np.testing.assert_array_equal(a.channels[first],b.channels[identity])
            assert not np.shares_memory(b.channels[identity],a.channels[first])
            assert not np.array_equal(a.channels[second],b.channels[estimate])
            assert not restoration_map(list(b.channels),dict(operation="Restore",**d.settings))
    finally:
        d.close()
        w.close()


def test_multi_restore(monkeypatch,tmp_path):
    from dataclasses import replace
    from test_imaging_parity import Workspace,W,G,QTest,Q,capture
    from test_profile_ui import click
    from PyFLASH.imaging.project import Project
    import PyFLASH.imaging.restoration_dialog as rd
    from PyFLASH.imaging.restoration_variations import Variations
    from PyFLASH.imaging.intensity_dialog import restoration_map
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=Workspace()
    w.load_demo()
    w.fields=[replace(f,spacing_um=(.25,.08,.08)) for f in w.fields[:2]]
    originals=w.fields.copy()
    w.show()
    app.processEvents()
    calls=[]
    original=rd.restore
    def record(field,channel,*args,**kwargs):
        calls.append((field.subject,channel))
        return original(field,channel,*args,**kwargs)
    monkeypatch.setattr(rd,"restore",record)
    def wait(d):
        if d.worker is not None:
            assert d.worker.wait(15000)
        QTest.qWait(50)
        assert d.worker is None
    def run(d):
        d.show()
        QTest.qWait(40)
        click(d,d.channels["Nuclei"])
        click(d,d.preview)
        assert "at least one" in d.status.text()
        click(d,"Select all")
        d.images.setCurrentIndex(1)
        d.iterations.setValue(2)
        d.model.setCurrentIndex(1)
        d.match_flash.setChecked(False)
        d.optical["width"].setValue(11)
        d.optical["depth"].setValue(5)
        click(d,"Copy to selected")
        d.channel.setCurrentText("Signal")
        assert d.iterations.value()==2 and d.model.currentIndex()==1
        d.optical["wavelength_nm"].setValue(630.)
        d.engine.setCurrentIndex(1)
        d.algorithm.setCurrentIndex(1)
        d.iterations.setValue(4)
        d.regularization.setValue(.002)
        d.channel.setCurrentText("Nuclei")
        assert d.optical["wavelength_nm"].value()==525. and d.iterations.value()==2
        d.channel.setCurrentText("Signal")
        assert d.engine.currentIndex()==1 and d.strength.value()==2
        click(d,d.quick)
        wait(d)
        assert len(calls)==1 and d.inline_image is not None
        d.plane.setValue(2)
        assert not d.after_thumb.pixmap().isNull()
        capture(d,"restoration-channel")
        v=Variations(d)
        v.show()
        QTest.qWait(20)
        click(v,v.algorithms)
        click(v,v.algorithm_choices[2])
        click(v,v.regularization)
        v.strengths.setText("0.003, 0.01")
        v.values.setText("2, 3")
        assert len(v.plans)==6
        click(v,v.generate)
        wait(v)
        assert v.grid.count()==7,v.info.text()
        assert not np.allclose(v.outputs[0],v.outputs[1])
        capture(v,"restoration-variation")
        click(v,v.cancel)
        click(d,d.preview)
        wait(d)
        assert d.pages.currentIndex()==1,d.status.text()
        assert len(d.pairs)==2 and d.field is originals[1]
        d.slice.setValue(2)
        assert d.preview_channel.currentText()=="Signal"
        click(d,d.previous)
        assert d.preview_name=="Nuclei" and d.slice.value()==2
        assert all(not view.pixmap().isNull() for pair in d.pairs.values() for view in pair)
        capture(d,"restoration-channels")
        click(d,"Large view")
        d.enlarged.slice.setValue(4)
        click(d,d.following)
        assert d.slice.value()==4 and d.preview_name=="Signal"
        d.enlarged.hide()
        assert len(calls)==2
        click(d,d.run_button)
        wait(d)
        assert len(calls)==4
        return d.result()
    try:
        monkeypatch.setattr(rd.RestoreDialog,"exec_",run)
        monkeypatch.setattr(W.QInputDialog,"getItem",lambda *args:("Restore detection channel",True))
        monkeypatch.setattr(w,"fail",lambda message:pytest.fail(str(message)))
        w.prepare()
        assert w.provenance["restoration_channels"]["Signal"]["iterations"]==4
        restored=Project.load(w.project().save(tmp_path/"restored.pyflash"))
        assert restoration_map(list(restored.fields[0].channels),w.provenance)=={"0":2,"1":3}
        for i,field in enumerate(restored.fields):
            for name,cfg in w.provenance["restoration_channels"].items():
                np.testing.assert_array_equal(field.channels[name],originals[i].channels[name])
                expected=original(originals[i],name,cfg).channels[name+" restored"]
                np.testing.assert_allclose(field.channels[name+" restored"],expected)
    finally:
        w.close()

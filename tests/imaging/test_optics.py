"""Compare optical kernels with the released FLASH plugin and drive the desktop."""
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest

from PyFLASH.imaging import optical_psf, demo_data
from PyFLASH.imaging.optics import MODELS, SCOPES, flash_kernel_shape


PARAMS = dict(wavelength_nm=525., aperture=1.4, immersion_ri=1.515, sample_ri=1.33, width=13, depth=7)


def test_optical_settings():
    psf=optical_psf((.08,.08),model=MODELS[0],scope=SCOPES[0],**PARAMS)
    assert psf.shape==(13,13)
    assert np.argmax(psf)==84
    assert psf.sum()==pytest.approx(1)
    for values in (dict(aperture=1.6),dict(depth=0),dict(width=4),dict(wavelength_nm=np.nan)):
        with pytest.raises(ValueError):
            optical_psf((.25,.08,.08),model=MODELS[1],scope=SCOPES[1],**(PARAMS|values))
    with pytest.raises(ValueError,match="square"):
        optical_psf((.07,.08),model=MODELS[0],scope=SCOPES[0],**PARAMS)


def test_flash_sizes():
    assert flash_kernel_shape((260,311,282))==(127,257,257)
    assert flash_kernel_shape((2,256,58))==(1,255,57)
    assert flash_kernel_shape((10,27))==(9,27)
    with pytest.raises(ValueError,match="same axes"):
        optical_psf((.08,.08),model=MODELS[0],scope=SCOPES[0],image_shape=(2,4,6),**PARAMS)
    with pytest.raises(ValueError,match="pinhole"):
        optical_psf((.08,.08),model=MODELS[0],scope="Widefield",pinhole_airy=1.,**PARAMS)


def test_released_optical_models(tmp_path):
    jar,home=os.getenv("FLASH_JAR"),os.getenv("FIJI_HOME")
    if not jar or not home:
        pytest.skip("Set FLASH_JAR and FIJI_HOME to compare with the Java plugin")
    ij=next((Path(home)/"jars").glob("ij-1*.jar"))
    probe=tmp_path/"Kernel.java"
    probe.write_text("""
import java.io.*;
import flash.pipeline.deconv.psf.*;
import ij.ImagePlus;
class Kernel {
    public static void main(String[] args) throws Exception {
        try(DataOutputStream stream=new DataOutputStream(new FileOutputStream(args[0]))) {
            for(PsfModel model: PsfModel.values()) for(ScopeModality scope: ScopeModality.values()) {
                PsfSpec params=new PsfSpec(1.4,1.515,1.33,525,80,250,13,13,7,scope,null);
                ImagePlus image=ScalarPsfSynthesizer.synthesize(params,model);
                for(int z=1;z<=7;z++) for(int i=0;i<13*13;i++)
                    stream.writeFloat(image.getStack().getProcessor(z).getf(i));
            }
            for(int[] shape:new int[][]{{19,15,9},{15,11,1}}) {
                int x=shape[0], y=shape[1], depth=shape[2];
                for(PsfModel model: PsfModel.values()) for(ScopeModality scope: ScopeModality.values()) {
                    PsfSpec params=new PsfSpec(1.4,1.515,1.33,525,80,250,x,y,depth,scope,
                        scope==ScopeModality.CONFOCAL ? Double.valueOf(1.25) : null);
                    ImagePlus image=EpflPsfGeneratorAdapter.synthesize(params,model);
                    for(int z=1;z<=depth;z++) for(int i=0;i<x*y;i++)
                        stream.writeFloat(image.getStack().getProcessor(z).getf(i));
                }
            }
        }
    }
}
""",encoding="utf8")
    output=tmp_path/"optical.bin"
    subprocess.run(["java","-Djava.awt.headless=true","-cp",os.pathsep.join([jar,str(ij)]),
                    str(probe),str(output)],check=True,timeout=45,
                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    values=np.fromfile(output,dtype=">f4")
    offset=3*3*7*13*13
    expected=values[:offset].reshape(3,3,7,13,13)
    for i,model in enumerate(MODELS):
        for j,scope in enumerate(SCOPES):
            result=optical_psf((.25,.08,.08),model=model,scope=scope,**PARAMS)
            np.testing.assert_allclose(result,expected[i,j],atol=2e-8,rtol=2e-5,err_msg=f"{model} {scope}")

    for source,spacing in (((10,16,20),(.25,.08,.08)),((12,16),(.08,.08))):
        shape=flash_kernel_shape(source)
        count=9*np.prod(shape)
        expected=values[offset:offset+count].reshape(3,3,*shape)
        offset+=count
        for i,model in enumerate(MODELS):
            for j,scope in enumerate(SCOPES):
                result=optical_psf(spacing,model=model,scope=scope,image_shape=source,
                                   pinhole_airy=1.25 if scope=="Confocal" else None,**PARAMS)
                np.testing.assert_allclose(result,expected[i,j],atol=2e-8,rtol=2e-5,err_msg=f"{source} {model} {scope}")
                assert np.unravel_index(result.argmax(),shape)==tuple(n//2 for n in shape)
    assert offset==values.size


def test_restore_dialog(monkeypatch,tmp_path):
    from test_imaging_parity import Workspace,W,QTest,G,capture,click
    from PyFLASH.imaging.project import Project
    from PyFLASH.imaging.restoration_dialog import RestoreDialog,restore
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    w=Workspace()
    w.load_demo()
    from dataclasses import replace
    w.fields=[replace(f,spacing_um=(.25,.08,.08)) for f in w.fields[:2]]
    w.show()
    app.processEvents()
    original=w.current().channels["Signal"].copy()
    def wait(d):
        import time
        for _ in range(3000):
            app.processEvents()
            time.sleep(.01)
            if d.worker is None:
                return
        pytest.fail(d.status.text())
    d=RestoreDialog(w)
    d.show()
    try:
        d.channel.setCurrentText("Signal")
        d.iterations.setValue(2)
        d.preview.click()
        d.cancel.click()
        wait(d)
        assert "Cancelled" in d.status.text()
        assert d.pages.currentIndex()==0
        d.preview.click()
        wait(d)
        assert d.pages.currentIndex()==1,d.status.text()
        d.back.click()
        d.model.setCurrentIndex(2)
        assert d.match_flash.isChecked() and not d.optical["width"].isVisible()
        assert not d.pinhole.isVisible()
        d.scope.setCurrentText("Confocal")
        assert d.pinhole.isVisible()
        d.pinhole.setValue(1.25)
        d.quick.click()
        wait(d)
        assert d.inline_image is not None,d.status.text()
        assert d.settings["match_flash"] and "width" not in d.settings
        assert d.settings["pinhole_airy"]==1.25
        capture(d,"flash-kernel")
        d.match_flash.click()
        assert d.optical["width"].isVisible()
        d.optical["width"].setValue(12)
        d.preview.click()
        wait(d)
        assert "odd" in d.status.text()
        d.optical["width"].setValue(13)
        d.optical["depth"].setValue(7)
        d.scope.setCurrentText("Confocal")
        from PyFLASH.imaging.restoration_variations import Variations
        from qtpy import QtCore as C
        v=Variations(d)
        v.show()
        v.values.setText("0, 3")
        assert not v.generate.isEnabled()
        v.values.setText("2, 5")
        v.models.click()
        v.choices[1].click()
        v.generate.click()
        wait(v)
        assert v.grid.count()==5,v.info.text()
        assert not np.array_equal(v.outputs[0],v.outputs[1])
        v.slider.setValue(2)
        capture(v,"restoration-grid")
        QTest.mouseClick(v.grid.viewport(),C.Qt.LeftButton,pos=v.grid.visualItemRect(v.grid.item(2)).center())
        assert v.selected["iterations"]==5 and v.selected["model"]==MODELS[0]
        capture(d,"restoration-settings")
        d.preview.click()
        wait(d)
        assert d.pages.currentIndex()==1,d.status.text()
        expected=restore(w.current(),"Signal",d.settings).channels["Signal restored"]
        np.testing.assert_allclose(d.output,expected)
        capture(d,"restoration-preview")
        click(d,"Large view")
        d.enlarged.slice.setValue(2)
        assert d.slice.value()==2
        d.enlarged.hide()
        click(d,"Adjust Brightness/Contrast")
        d.limits.result.auto()
        d.limits.hide()
        d.reject()
        assert "Signal restored" not in w.current().channels
        def run(dialog):
            dialog.channel.setCurrentText("Signal")
            dialog.iterations.setValue(2)
            dialog.preview.click()
            wait(dialog)
            dialog.run_button.click()
            wait(dialog)
            return W.QDialog.result(dialog)
        monkeypatch.setattr(RestoreDialog,"exec_",run)
        monkeypatch.setattr(W.QInputDialog,"getItem",lambda *args:("Restore detection channel",True))
        w.prepare()
        assert "Signal restored" in w.fields[1].channels
        assert w.provenance["detection"]=="Signal"
        np.testing.assert_array_equal(w.current().channels["Signal"],original)
        path=w.project().save(tmp_path/"prepared.pyflash")
        restored=Project.load(path)
        np.testing.assert_allclose(restored.fields[0].channels["Signal restored"],w.current().channels["Signal restored"])
    finally:
        d.close()
        w.close()

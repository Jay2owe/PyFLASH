"""Optional Windows-only check of both handoffs through the installed Fiji Script Editor."""
import os
from pathlib import Path
import shutil
import subprocess
from uuid import uuid4

import numpy as np
import pytest
from test_macro_session import session,click,capture,QTest
from test_map_dialog import suite
import MacroBuilder

pytestmark=pytest.mark.skipif(os.name!="nt" or not os.getenv("FIJI_EDITOR_TEST"),
                               reason="Requires the private desktop and Fiji Script Editor")


def run_editor(bridge,exchange,finish):
    import win32process as process
    import win32service
    import win32event
    desktop="PyFlash"+uuid4().hex
    screen=win32service.CreateDesktop(desktop,0,0x1ff,None)
    startup=process.STARTUPINFO()
    startup.lpDesktop=desktop
    fiji=Path(os.environ["FIJI_HOME"])
    out=Path(os.environ.get("IMAGING_CAPTURE",Path.cwd()))
    jars=fiji/"jars"
    script=Path(__file__).parent/"reference"/"EditorReference.groovy"
    args=[shutil.which("java"),"-XX:ActiveProcessorCount=2","-Xmx512m",
          "--add-opens=java.base/java.lang=ALL-UNNAMED",
          "-javaagent:"+str(next(jars.glob("ij1-patcher-*.jar")))+"=init",
          "-Duser.home="+str(out),"-Dgroovy.source.encoding=UTF-8",
          "-cp",os.pathsep.join(map(str,[jars/"*",jars/"bio-formats"/"*",fiji/"plugins"/"*"])),
          "groovy.ui.GroovyMain",script,bridge,out]
    log=out/("editor-recorder.txt" if "MacroBuilder" in bridge.name else "editor-images.txt")
    def report():
        return log.read_text("utf8",errors="replace")[-1800:] if log.exists() else "Fiji did not start"
    try:
        child,thread,_,_=process.CreateProcess(None,subprocess.list2cmdline(args),None,None,False,
            subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,None,None,startup)
        thread.Close()
        try:
            for _ in range(900):
                QTest.qWait(100)
                assert win32event.WaitForSingleObject(child,0)==258,report()
                if log.exists() and "Connected" in report() and exchange():
                    break
            else:
                pytest.fail(report())
            finish()
            for _ in range(100):
                QTest.qWait(100)
                if win32event.WaitForSingleObject(child,0)==0:
                    break
            assert process.GetExitCodeProcess(child)==0,report()
        finally:
            if win32event.WaitForSingleObject(child,0)==258:
                process.TerminateProcess(child,1)
                win32event.WaitForSingleObject(child,5000)
            child.Close()
    finally:
        screen.CloseDesktop()


def test_editor_recorder(session):
    session.accept_recipe(MacroBuilder.Macro().then("multiply",value=2),"starting filter")
    click(session,session.tiles[1])
    w=session.child
    click(w,"Connect Fiji")
    def finish():
        np.testing.assert_allclose(w.output,session.image.astype(float)*2+3,rtol=1e-6)
        capture(w,"recorded-editor")
        click(w,"Stop Fiji")
    def exchange():
        assert w.live is not None and not w.problem,w.notice.text()
        return bool(w.live.received) and len(w.editor.recipe.steps)==2
    run_editor(w.live.script,exchange,finish)
    assert w.live is None
    click(w,"Use this filter")
    assert [step.name for step in session.recipe.steps]==["multiply","add"]


def test_editor_images(suite):
    for field in suite.labels:
        field.clear()
    click(suite,"From Fiji...")
    picker=suite.fiji_picker
    def finish():
        for i in (1,2):
            picker.boxes[f"Labels {i}"].setCurrentText(f"Cells-{i}.tif")
            picker.boxes[f"Intensity {i}"].setCurrentText(f"Signal-{i}.tif")
        picker.boxes["Region"].setCurrentText("Active selection")
        capture(picker,"images-editor")
        click(picker,"Use selected")
        for _ in range(100):
            QTest.qWait(100)
            if picker.result():
                break
        assert picker.result(),picker.message.text()
        suite.methods=["whole-image-intensity","volume-overlap"]
        suite.refresh()
        click(suite,"Run")
        assert suite.data["whole"].VoxelsAnalyzed.tolist()==[390,390]
        assert suite.data["whole"].Pearson.iloc[0]==pytest.approx(.76309424)
        suite.reject()
    run_editor(picker.script,lambda:bool(picker.boxes),finish)


def test_editor_profile(suite):
    import tifffile
    from PyFLASH.imaging.profile_roi import roi_map
    home=suite.parent()
    suite.reject()
    click(home,"Profile individual images...")
    profile=home.images
    profile.source.setCurrentIndex(1)
    click(profile,"From Fiji...")
    picker=profile.fiji_picker
    def finish():
        picker.boxes["Object ROI set"].setCurrentText("ROI Manager (2)")
        picker.boxes["Raw 1"].setCurrentText("Signal-1.tif")
        picker.boxes["Region ROI set (optional)"].setCurrentText("Active selection")
        capture(picker,"profile-editor")
        click(picker,"Use selected")
        for _ in range(100):
            QTest.qWait(100)
            if picker.result():
                break
        assert picker.result(),picker.message.text()
        data=tifffile.imread("Signal-1.tif")
        np.testing.assert_array_equal(tifffile.imread(profile.paths["Raw 1"].text()),data)
        labels=roi_map(profile.paths["Object ROI set"].text(),data.shape)
        assert np.unique(labels,return_counts=True)[1][1:].tolist()==[64,64]
        assert roi_map(profile.paths["Region ROI set (optional)"].text(),data.shape).sum()==390
        profile.reject()
    run_editor(picker.script,lambda:bool(picker.boxes),finish)

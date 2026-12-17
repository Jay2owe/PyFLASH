"""Windows mouse messages on a private desktop. Never activate the desktop."""
import os
from pathlib import Path
import subprocess
import sys


def test_windows_macro_drag(tmp_path):
    import pytest
    if os.name!="nt" or not os.environ.get("MACRO_NATIVE_DRAG"):
        pytest.skip("Requires an isolated Windows desktop")
    import MacroBuilder
    import qtpy
    target=Path(os.environ.get("BACKGROUND_CHECKS_OUTPUT",tmp_path))
    packages=[str(Path(m.__file__).resolve().parents[1]) for m in (MacroBuilder,qtpy)]
    result=subprocess.run([sys.executable,"-I",str(Path(__file__).resolve()),str(target),*packages],
        cwd=tmp_path,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,
        capture_output=True,text=True,errors="replace")
    assert result.returncode==0,result.stdout+result.stderr


def run():
    import ctypes as ct
    import uuid
    user=ct.WinDLL("user32",use_last_error=True)
    user.CreateDesktopW.restype=ct.c_void_p
    desktop=user.CreateDesktopW("MacroDrag"+uuid.uuid4().hex,None,None,0,0x1ff,None)
    if not desktop or not user.SetThreadDesktop(ct.c_void_p(desktop)):
        raise ct.WinError(ct.get_last_error())
    # The helper process owns the desktop until it exits.
    sys.path[:0]=sys.argv[2:]
    os.environ["QT_QPA_PLATFORM"]="windows"
    from qtpy import QtWidgets as W, QtCore as C
    from qtpy.QtTest import QTest
    import numpy as np
    import MacroBuilder
    from MacroBuilder import session,Macro
    assert Path(MacroBuilder.__file__).resolve().is_relative_to(Path(sys.argv[2]))
    app=W.QApplication([])
    session.session_settings=lambda:C.QSettings("drag.ini",C.QSettings.IniFormat)
    home=MacroBuilder.launch()
    QTest.qWait(150)
    next(b for b in home.findChildren(W.QToolButton) if b.text()=="Build Macro").click()
    window=home.child
    window.resize(1100,730)
    editor=window.editor
    recipe=Macro().add(value=1).multiply(value=2).add(value=3)
    editor.set_recipe(recipe,reset=True)
    window.process()
    QTest.qWait(200)
    canvas=editor.canvas
    diagram=canvas.diagram
    start=diagram.cards[(0,)].geometry().center()
    end=diagram.cards[(2,)].geometry().center()+C.QPoint(0,32)
    def mouse(message,point):
        pos=diagram.mapTo(window,point)
        ratio=window.devicePixelRatioF()
        packed=(round(pos.y()*ratio)<<16)|round(pos.x()*ratio)
        if not user.PostMessageW(ct.c_void_p(int(window.winId())),message,0 if message==0x202 else 1,packed):
            raise ct.WinError(ct.get_last_error())
        QTest.qWait(70)
    mouse(0x201,start)
    assert canvas.key==(0,),canvas.key
    mouse(0x200,start+C.QPoint(0,18))
    mouse(0x200,end)
    assert window.grab().save(str(Path(sys.argv[1])/"native-drag.png"))
    marked=diagram.marker.isVisible()
    mouse(0x202,end)
    QTest.qWait(300)
    assert window.grab().save(str(Path(sys.argv[1])/"native-reordered.png"))
    assert marked,"No insertion marker after moving the pressed card"
    assert canvas.key==(2,),canvas.key
    assert [s.params["value"] for s in editor.recipe.steps]==[2,3,1]
    np.testing.assert_allclose(window.output,Macro().multiply(value=2).add(value=3).add(value=1).run(window.input))
    editor.undo()
    assert editor.recipe.to_dict()==recipe.to_dict()
    window.close()
    home.close()


if __name__=="__main__":
    run()

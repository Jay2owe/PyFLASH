"""Run the documented model workflow against installed wheels and optional model environments."""
from pathlib import Path
import os
import re
import sys
from PyFLASH import imaging
from qtpy import QtWidgets as W

def check():
    scope={}
    text=Path(sys.argv[1]).read_text(encoding="utf8")
    for block in re.findall(r"```python\n(.*?)\n```",text,re.S):
        exec(compile(block,"trained-models.md","exec"),scope)
    sample=scope["sample"]
    result=scope["run"]
    assert result.objects.IntDen.sum()==sample.channels["Signal"][scope["seg"].mask].sum()
    assert scope["seg"].settings["linking"]["links"]>0
    from dataclasses import replace
    two=imaging.run_pipeline([sample,replace(sample,image="copy")],method="stardist_trackmate")
    assert len(two.fields)==2 and two.fields.Count.tolist()==[scope["seg"].count]*2
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt" and os.getenv("IMAGING_CAPTURE"):
        from qtpy.QtGui import QFontDatabase
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    win=imaging.launch()
    try:
        win.load(imaging.Project([sample],dict(method="stardist_trackmate")),"Allen Institute · cells3d")
        win.goto(2)
        win.measure()
        assert win.run_result is not None,win.status.text()
        assert (win.run_result.segmentation[sample.key].labels==scope["seg"].labels).all()
        win.goto(3)
        app.processEvents()
        if os.getenv("IMAGING_CAPTURE"):
            assert win.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/"linked.png"))
        print("Linked desktop and Python",scope["seg"].settings,flush=True)
    finally:
        win.close()

if __name__=="__main__":
    check()

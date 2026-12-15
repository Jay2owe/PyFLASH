"""Opt-in integration check on the Allen Institute cells3d stack from scikit-image."""
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import pytest


@pytest.mark.skipif(os.getenv("PYFLASH_CELLS3D")!="1",reason="optional downloaded microscopy image")
def test_allen_stack(tmp_path):
    from skimage.data import cells3d
    from PyFLASH import imaging as im
    data=cells3d()
    assert data.shape==(60,2,256,256)
    f=im.Field("cells3d","practice","single",{"Nuclei":data[:,1],"Signal":data[:,0]},spacing_um=(.29,.26,.26))
    recipe=im.Macro().gaussian_3d(x=1,y=1,z=1)
    p=im.Project([f],dict(method="otsu",min_size=100,macro=recipe))
    start=perf_counter()
    r=p.run()
    elapsed=perf_counter()-start
    seg=r.segmentation[f.key]
    assert seg.count>0
    total=data[:,0][seg.labels>0].sum(dtype=float)
    assert r.objects.IntDen.sum()==total
    print("cells3d",seg.count,"objects",elapsed,"s",total,"integrated signal")
    original=im.Project.load(p.save(tmp_path/"cells.pyflash"))
    np.testing.assert_array_equal(original.run().segmentation[f.key].labels,seg.labels)
    if os.getenv("IMAGING_CAPTURE"):
        from qtpy import QtWidgets as W, QtGui as G
        app=W.QApplication.instance() or W.QApplication([])
        if os.name=="nt":
            for font in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
                G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/font))
        win=im.launch()
        try:
            win.load(original,"Allen Institute · cells3d")
            win.goto(2)
            win.measure()
            win.goto(3)
            app.processEvents()
            np.testing.assert_array_equal(win.run_result.segmentation[f.key].labels,seg.labels)
            assert win.grab().save(str(Path(os.environ["IMAGING_CAPTURE"])/"cells.png"))
        finally:
            win.close()

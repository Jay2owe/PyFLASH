import os
from pathlib import Path
import numpy as np
import pytest
from PyFLASH import imaging as im


def test_restoration():
    field=im.demo_data()[0]
    k=im.gaussian_psf((2,1,1),field.spacing_um)
    assert k.shape==(9,17,17) and np.isclose(k.sum(),1)
    out=im.deconvolve(field,"Signal",np.ones((1,1,1)),iterations=2)
    np.testing.assert_allclose(out.channels["Signal restored"],field.channels["Signal"],atol=1e-8)
    assert "Signal restored" not in field.channels
    with pytest.raises(ValueError):
        im.deconvolve(field,"Nuclei",np.ones((2,2)))


def test_unmix():
    a=np.array([[1,2],[3,4]])
    b=a.T**2
    f=im.Field("i","s","c",{"a":a+.15*b,"b":.1*a+b})
    out=im.unmix(f,["a","b"],[[1,.15],[.1,1]])
    np.testing.assert_allclose(out.channels["a unmixed"],a)
    np.testing.assert_allclose(out.channels["b unmixed"],b)
    assert len(f.channels)==2
    with pytest.raises(ValueError):
        im.unmix(f,["a","b"],np.ones((2,2)))
    rgb=im.presentation(out,{"a unmixed":(0,4),"b unmixed":(0,16)})
    assert tuple(rgb[1,1])==(255,255,0)


def test_panel(tmp_path):
    pytest.importorskip("FigurePanelBuilder")
    out=tmp_path/"panels"
    result=im.build_panels(im.demo_data()[:2],out,channels=["Nuclei","Signal"],scale_bar_um=10)
    assert len(result.measurements)==4
    if os.getenv("IMAGING_CAPTURE"):
        import shutil
        shutil.copy(next(out.glob("*.png")),Path(os.environ["IMAGING_CAPTURE"])/"panel.png")

import pytest
import numpy as np
from PyFLASH import imaging as im


def test_safeguards(tmp_path):
    f=im.demo_data()[0]
    r=im.run_pipeline(f,threshold=100)
    r.tables["../outside"]=r.objects
    with pytest.raises(ValueError):
        r.export(tmp_path/"unsafe")
    with pytest.raises(ValueError):
        im.Project([f],dict(method="intensity",signal="Signal",threshold=30)).run()
    custom=im.Field("a","01","A",{"D":np.ones((4,4))},labels=np.eye(4,dtype=int))
    p=im.Project([custom],dict(signal="D",method="labels"))
    edited=p.review(p.run())
    assert edited.settings["detection"]=="D"

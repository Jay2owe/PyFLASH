import os
import numpy as np
import pytest
from ObjectSegmentation.trackmate import link_slices


def test_empty_and_one_slice():
    a=np.zeros((3,10,10),np.uint16)
    assert not link_slices(a).any()
    a[0,1,1]=100
    assert link_slices(a).max()==1
    with pytest.raises(ValueError):
        link_slices(a,gap=-1)


@pytest.mark.skipif(not os.environ.get("FIJI_HOME"),reason="requires local Fiji")
def test_sparse_lap():
    a=np.zeros((5,40,40),np.uint16)
    a[0,3:6,3:6]=10
    a[1,3:6,4:7]=60
    a[3,3:6,5:8]=15
    a[4,3:6,6:9]=13
    a[0,22:25,22:25]=9
    a[1,32:35,32:35]=9
    b,info=link_slices(a,gap=2,return_info=True)
    assert np.array_equal(a>0,b>0)
    assert info["objects"]==3 and info["links"]==3,info
    assert b[0,4,4]==b[4,4,7]
    assert link_slices(a,gap=0).max()==4
    assert link_slices(a,spacing_um=(2,1,10)).max()==6

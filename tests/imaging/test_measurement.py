from pathlib import Path
import pytest
import numpy as np
from PyFLASH import imaging as im


def test_intensity():
    path=Path(__file__).parent/"reference"/"flash-5.4.0"/"Simulated-A01_LH_Demo.tif"
    data=im.read_tiff(path,subject="01",condition="A")
    table=im.measure_intensity(data)
    assert len(table)==10
    assert table.iloc[1].IntDen_Unfiltered==94937
    assert table.iloc[1].Channel==2 and table.iloc[1].z==1
    f=im.demo_data()[0]
    rows=im.measure_intensity(f,channels="Signal",z_range=(2,3))
    assert rows.z.tolist()==[2,3]
    assert rows.IntDen_Unfiltered.sum()==f.channels["Signal"][1:3].sum()*.25


def test_orientation_regions(tmp_path):
    data=np.arange(24).reshape(4,6)
    f=im.Field("a","01","c",{"A":data},spacing_um=(2,.5),labels=data)
    xy=[(1,1),(3,1),(3,2),(1,2)]
    region=im.select_region(f,"test",xy)
    assert region.roi.sum()==6
    path=tmp_path/"test.roi"
    im.save_region(path,"test",xy)
    restored=im.read_regions(f,path)["test"]
    np.testing.assert_array_equal(region.roi,restored.roi)
    moved=im.orient(region,turns=1,flip_y=True)
    assert moved.spacing_um==(.5,2)
    np.testing.assert_array_equal(moved.labels,data.T)
    assert im.measure_intensity(moved).RawSum.item()==data[1:3,1:4].sum()


def test_distance_to_segments():
    a=np.zeros((5,7),int)
    a[1,3]=34
    a[4,5]=301
    result=im.line_distance(a,[(0,0),(3,0)],spacing_um=(2,.5))
    assert result.Label.tolist()==[34,301]
    np.testing.assert_allclose(result.Distance,[2,np.sqrt(65)])
    assert result.AlongLine.tolist()==[1.5,1.5]
    assert im.line_distance(a*0,[(0,0),(3,0)]).empty
    with pytest.raises(ValueError):
        im.line_distance(a,[(0,0),(0,0)])

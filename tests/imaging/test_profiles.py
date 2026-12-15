import numpy as np
import pytest
import ObjectIntensityProfiling as oip


def test_blocks(tmp_path):
    lab,a=oip.demo_data()
    result=oip.profile(lab,{"A":a,"B":a*0},bins=20,spacing_um=(2,1,1))
    values=result.values(3,"A")
    assert np.isnan(values).any()
    assert np.nanmax(values)==np.nanmin(values)==150
    assert np.nanmax(result.values(3,"B"))==0
    assert result.objects.Samples.tolist()==[192]*8
    assert result.objects.Contrast.sum()==0 and result.objects.Energy.min()==1
    assert result.aggregate.Objects.max()==4
    result.to_csv(tmp_path/"profile.csv",table="objects")


def test_2d_singleton_and_box():
    lab=np.zeros((5,5),int)
    lab[2,2]=53
    result=oip.profile(lab,lab)
    assert result.values(53)[0]==53 and np.isnan(result.values(53)[1])
    assert oip.profile(lab,lab,region="box",margin=1).objects.Samples.item()==9
    assert oip.profile(lab*0,lab).objects.empty
    with pytest.raises(ValueError):
        oip.profile(lab,lab[:1])


def test_java_profiles():
    from pathlib import Path
    import pandas as pd
    original=pd.read_csv(Path(__file__).parent/"reference/profiles.csv")
    labels,_=oip.demo_data()
    z,y,x=np.indices(labels.shape)
    data=oip.profile(labels,1+x+3*y+z*z,spacing_um=(2,1,1))
    cols=["Label","Axis","Bin"]
    both=original.merge(data.profiles,on=cols,validate="one_to_one")
    assert len(both)==len(original)==140
    np.testing.assert_allclose(both.Mean_x,both.Mean_y,equal_nan=True,atol=1e-9)

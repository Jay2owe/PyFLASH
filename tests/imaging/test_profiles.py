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


def test_profile_reference_thresholds_and_curve_switches():
    labels=np.ones((2,2),int)
    a=np.array([[0.,1.],[2.,4.]])
    b=np.array([[2.,-1.],[0.,3.]])
    p=oip.profile(labels,{"A":a,"B":b},reference="B",reference_threshold=2,
                  partner_threshold=1,radial_profile=False,angular=False,principal=False,
                  concentric=False,curve_bins=7)
    row=p.objects.iloc[0]
    assert row.Reference=="B"
    assert row.Pearson==pytest.approx(np.corrcoef(a.ravel(),b.ravel())[0,1])
    assert row.Overlap==pytest.approx(11/np.sqrt(21*14))
    assert row.MandersM1==pytest.approx(3/5) and row.MandersM2==pytest.approx(4/7)
    assert set(p.profiles.Axis)=={"X","Y"} and len(p.profiles)==28
    assert "RingCompleteness" not in p.objects and "CoreEdge" not in p.objects
    q=oip.profile(labels,a,correlation=False)
    assert "Pearson" not in q.objects
    with pytest.raises(ValueError,match="reference"):
        oip.profile(labels,a,reference="missing")


def test_fiji_profile_normalization_and_padding():
    labels=np.ones((1,3),int)
    data=np.array([[1.,2.,3.]])
    for mode,expected in (("minmax",[0,.5,1]),("mean",[.5,1,1.5]),
                          ("zscore",[-np.sqrt(1.5),0,np.sqrt(1.5)])):
        result=oip.profile(labels,data,normalization=mode,curve_bins=3)
        rows=result.profiles.query("Axis=='X'")
        np.testing.assert_allclose(rows.Normalized,expected)
        np.testing.assert_allclose(rows.Mean,[1,2,3])
    zero=oip.profile(labels,data-2,normalization="mean")
    assert zero.aggregate.NormalizedObjects.sum()==0
    flat=oip.profile(labels,labels,normalization="zscore")
    assert (flat.profiles.Normalized.dropna()==0).all()
    assert flat.profiles.Normalized.isna().equals(flat.profiles.Samples==0)
    patch=np.pad(np.ones((2,6),int),3)
    result=oip.profile(patch,patch,region="box",padding_percent=25)
    assert result.objects.Samples.item()==40
    with pytest.raises(ValueError,match="padding"):
        oip.profile(patch,patch,region="box",margin=1,padding_percent=5)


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

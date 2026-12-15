import numpy as np
import pytest
import ObjectColocalizationSuite as ocs


def test_all_methods():
    a,b=ocs.demo_data()
    r=ocs.compare(a,b,signals=(a,b),radii=[1,2,4],spacing_um=(1,.5))
    assert not r.skipped and len(ocs.METHODS)==13
    assert len(r.objects)==8 and len(r.pairs)==8 and len(r.curves)==6
    assert r.objects.iloc[0].VolumeOverlap==87.5
    assert r.objects.iloc[0].Jaccard==7/9 and r.objects.iloc[0].Dice==7/8
    assert r.objects.iloc[0].Distance==.5
    assert r.objects.Targets.sum()==8
    assert np.isclose(r.objects.TerritorySize.sum(),1600)
    assert r.curves.CrossG.iloc[0]==.5
    assert len(r.threshold_sweep("Distance",[.5,2]))==4
    assert r.agreement().shape==(4,4)


def test_ties_empty_and_containment():
    a=np.array([[0,1,1,1,0]])
    b=np.array([[0,5,0,4,0]])
    r=ocs.compare(a,b)
    row=r.objects.iloc[0]
    assert row.Partner==row.Nearest==4 and row.CentroidPartner==0
    assert np.isclose(row.VolumeOverlap,200/3) and np.isclose(row.Jaccard,1/3)
    assert row.Containment=="target_inside_source"
    assert r.objects.iloc[1].Containment=="source_inside_target"
    assert np.isnan(ocs.compare(a,b*0).objects.Distance.item())
    assert ocs.compare(a*0,b*0).objects.empty
    with pytest.raises(ValueError):
        ocs.compare(a,b[:,1:])


def test_xyz_and_signal():
    a=np.zeros((3,7,7),int)
    a[0,2,2]=1
    r=ocs.compare(a,a[::-1],spacing_um=(3,1,1),radii=[1])
    assert r.objects.Distance.iloc[0]==6 and not r.objects.Near.iloc[0]
    assert r.curves.CrossG.iloc[0]==1
    assert np.isnan(ocs.intensity([0,-1],[1,1])["M1"])
    x=ocs.intensity([1,2,3],[1,2,3],thresholds=(1,1))
    assert np.isclose(x["Pearson"],1) and np.isclose(x["M1"],5/6)


def test_randomization():
    a,b=ocs.demo_data()
    roi=np.ones_like(a,bool)
    for mode in ("objects","shift"):
        r=ocs.randomize(a,b,roi=roi,iterations=5,seed=14,mode=mode)
        assert 1/6<=r["p"]<=1
        assert r["samples"].equals(ocs.randomize(a,b,roi=roi,iterations=5,seed=14,mode=mode)["samples"])
    with pytest.raises(ValueError):
        ocs.randomize(a,b,roi=a>0)

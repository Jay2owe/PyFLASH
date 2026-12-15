from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from PyFLASH.imaging import Macro
import ObjectColocalizationSuite as ocs

REF=Path(__file__).parent/"reference"


@pytest.mark.parametrize("depth",[1,3])
def test_java_objects(depth):
    a,b=ocs.demo_data()
    if depth==3:
        a,b=[np.stack([c]*3) for c in (a,b)]
    result=ocs.compare(a,b,spacing_um=(2,.5,.5)[-a.ndim:])
    data=pd.read_csv(REF/"spatial.csv")
    data=data[data.Depth==depth]
    assert len(data)==56
    for row in data.itertuples():
        d=["A to B","B to A"][row.Source]
        obj=result.objects.set_index(["Direction","Label"]).loc[(d,row.Label)]
        label,num,positive={
            "cpc":(obj.CentroidPartner,float(obj.Coincident),obj.Coincident),
            "distance-tolerance":(obj.Nearest,obj.Distance,obj.Near),
            "volume-overlap":(obj.Partner,obj.VolumeOverlap,obj.OverlapPass),
            "jaccard-dice":(obj.Partner,obj.Jaccard,obj.JaccardPass),
            "bounding-box":(obj.BoxPartner,obj.BoxOverlap,obj.BoxOverlap>=30),
            "containment":(obj.Partner,float("inside" in obj.Containment),"inside" in obj.Containment),
            "territory-occupancy":(obj.TerritoryPartner,obj.Occupancy,obj.Occupancy>=1),
        }[row.Method]
        assert row.Partner==label,row
        assert num==pytest.approx(row.Value,abs=1e-9),row
        assert row.Positive==positive,row


@pytest.mark.parametrize("kind",[-1,0,1,2,3,4])
def test_ij_filters(kind):
    data=pd.read_csv(REF/"filters.csv")
    x=np.arange(121).reshape(11,11)
    image=(x*x+31*x)%43
    command=Macro().gaussian(sigma=1) if kind==-1 else Macro().then(
        ["mean","minimum","maximum","variance","median"][kind],radius=2)
    np.testing.assert_allclose(command.run(image).ravel(),data[data.Filter==kind].Value,
                               atol=2e-5,rtol=1e-6)


def test_directional_intensity_and_curves():
    a,b=ocs.demo_data()
    i=np.arange(a.size).reshape(a.shape)
    p=(31*i+i*i)%200+20
    q=(31*i+i*i)%200+(53*i)%70
    r=ocs.compare(a,b,signals=(p,q),spacing_um=(.5,.5),radii=np.arange(.25,5.1,.25),permutations=100)
    data=pd.read_csv(REF/"metrics.csv")
    assert len(data)==268
    mapping={"Pearson r":"Pearson","Pearson":"Pearson","Pearson r Thresholded":"PearsonThresholded",
             "Manders M1":"M1","Manders M2":"M2","Costes Ta":"ThresholdA","Costes Tb":"ThresholdB",
             "Costes Threshold Fitted?":"CostesFitted","Costes p":"BlockP"}
    curves={"cross-g":"CrossG","cross-k":"CrossK","cross-l":"CrossL","cross-pair-correlation":"PairCorrelation"}
    checks=0
    for row in data.itertuples():
        d=["A to B","B to A"][row.Source]
        if row.Method in curves:
            value=r.curves.loc[(r.curves.Direction==d)&(r.curves.Radius==float(row.Metric)),curves[row.Method]].item()
        elif row.Metric in mapping:
            table=r.whole if row.Label==0 else r.objects[r.objects.Label==row.Label]
            value=table.loc[table.Direction==d,mapping[row.Metric]].item()
        else:
            continue
        checks+=1
        assert float(value)==pytest.approx(row.Value,abs=1e-6),row
    assert checks==232

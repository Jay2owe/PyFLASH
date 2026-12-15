import numpy as np
import pytest
import ObjectSegmentation as os


def test_sweep():
    a=np.zeros((3,22,22),int)
    for pos,level in zip([(1,1),(1,12),(12,1),(12,12)],[50,100,150,200]):
        i,j=pos
        a[:,i:i+8,j:j+8]=level
    r=os.sweep(a,[201,40,100,125,150,175])
    assert r.table.Count.tolist()==[4,3,2,2,1,0]
    assert r.stable==125 and r.apply(a).count==2
    assert os.sweep(a,range(1,6)).reason=="plateau"
    empty=os.sweep(a,[202,203])
    assert empty.stable is None and empty.knee is None
    with pytest.raises(ValueError):
        empty.apply(a)


def test_watershed_filters():
    y,x=np.ogrid[:36,:50]
    a=np.where((y-18)**2+np.minimum((x-16)**2,(x-32)**2)<=100,120,0)
    assert os.segment(a,threshold=100).count==1
    r=os.watershed(a,threshold=100,prominence=1)
    assert r.count==2
    assert np.array_equal(r.mask,a>0)
    f=os.filter_objects(r,intensity=a,limits={"Mean":(100,140)})
    assert f.count==2
    assert os.watershed(a*0,threshold=100).count==0


def test_predict():
    a=np.eye(3,dtype=int)
    class Model:
        def predict_instances(self,x,**kwargs):
            return x,None
    assert os.predict(a,model=Model(),model_id="demo").count==1
    with pytest.raises(ValueError):
        os.predict(a,model=lambda x:x[0],model_id="demo")

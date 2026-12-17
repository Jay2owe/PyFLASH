"""Public recipe API and reproducible model settings."""
import numpy as np
import pytest
import tifffile
from PyFLASH import imaging as im
from MacroBuilder import Macro,run_pipeline,demo_data
from ObjectSegmentation import models, segment


def test_standalone(tmp_path):
    assert Macro is im.Macro
    assert len(Macro.discover())>=100
    a=demo_data()
    m=Macro.from_imagej('run("Smooth");\nsetThreshold(65, 255);\nrun("Convert to Mask");\nrun("Fill Holes");')
    o=tmp_path/"out"
    raw=tmp_path/"in.tif"
    tifffile.imwrite(raw,a,photometric="minisblack",metadata={"axes":"ZYX"})
    r=run_pipeline({"a":a,"b":raw},m,output=o)
    np.testing.assert_array_equal(r["a"],tifffile.imread(o/"0002-b.tif"))
    assert "PyFLASH" not in (o/"recipe.py").read_text()
    np.testing.assert_array_equal(run_pipeline(a,o/"recipe.json"),r["a"])
    with pytest.raises(FileExistsError):
        run_pipeline(a,m,output=o)
    with pytest.raises(ValueError):
        Macro.from_imagej('setThreshold(5, 20);')
    with pytest.raises(ValueError):
        im.run_pipeline(im.demo_data(),macro=Macro().flip_vertical(),threshold=2)


def test_deterministic_extensions():
    a=np.arange(25).reshape((5,5))
    np.testing.assert_array_equal(Macro().flip_horizontal().run(a),a[:,::-1])
    np.testing.assert_array_equal(Macro().threshold_range(low=3,high=9).run(a),(a>=3)&(a<=9))
    np.testing.assert_array_equal(Macro().square().sqrt().run(a),a)
    np.testing.assert_allclose(Macro().dog().run(np.ones((15,15))),0,atol=1e-12)
    assert Macro.from_imagej('setAutoThreshold("Otsu dark");\nrun("Convert to Mask");').steps[0].name=="threshold_otsu"
    assert Macro.from_imagej('run("Remove Outliers...", "radius=2 threshold=5 which=Dark stack");').steps[0].name=="remove_dark"
    with pytest.raises(ValueError):
        Macro().dog(sigma=3,outer=1)
    with pytest.raises(ValueError):
        Macro().threshold_range(low=5,high=4)


def test_model_exclusions_and_replay(monkeypatch,tmp_path):
    f=im.demo_data()[0]
    labels=np.zeros_like(f.channels["Signal"],dtype="int32")
    labels[:,10:12,10:12]=3
    labels[:,12:14,10:12]=9
    labels[:,0,0]=1
    seen=[]
    def predict(a,opts):
        seen.append(opts)
        return labels,"test"
    monkeypatch.setattr(models,"_predict",predict)
    options=dict(method="cellpose",model_options=dict(model="nuclei",diameter=24.),exclude_xy_edges=True)
    p=im.Project([f],options)
    a=p.run()
    assert a.fields.Count.item()==2
    assert seen[0]["diameter"]==24.
    assert seen[0]["anisotropy"]==pytest.approx(f.spacing_um[0]/f.spacing_um[2])
    b=im.Project.load(p.save(tmp_path/"test.zip")).run()
    np.testing.assert_array_equal(b.segmentation[f.key].labels,a.segmentation[f.key].labels)
    np.testing.assert_allclose(a.objects.IntDen.sum(),f.channels["Signal"][labels>1].sum())
    mask=labels==9
    assert segment(labels,method="stardist_3d",roi=mask).count==1
    for method,opts in [("stardist_2d",{}),("cellpose",dict(model="other")),
                        ("stardist_trackmate",dict(gap=-1)),("stardist_3d",dict(probability=2)),
                        ("cellpose",dict(diameter=0)),("cellpose",dict(path="file"))]:
        with pytest.raises(ValueError):
            segment(labels,method=method,**opts)


def test_companion_alignment(monkeypatch):
    from ObjectSegmentation import _inference as runner
    f=im.demo_data()[0]
    a,b=f.channels["Nuclei"],f.channels["Signal"]
    seen=[]
    class Model:
        def eval(self,x,**kwargs):
            seen.append((x,kwargs))
            return (np.zeros(x.shape[:-1],dtype=np.int32),)
    monkeypatch.setattr(runner,"_load",lambda *args:Model())
    monkeypatch.setattr(runner,"version",lambda *_:"test")
    monkeypatch.setattr(models,"_predict",runner.infer)
    for first,second in ((a[0],b[0]),(a,b)):
        mask=np.ones_like(first,dtype=bool)
        mask[...,0]=False
        segment(first,method="cellpose",companion=second,roi=mask)
        x,opts=seen.pop()
        np.testing.assert_array_equal(x[...,0],np.where(mask,first,0))
        np.testing.assert_array_equal(x[...,1],np.where(mask,second,0))
        assert opts["channel_axis"]==-1 and opts["channels"]==[1,2]
        assert opts.get("do_3D",False)==(first.ndim==3)
    with pytest.raises(ValueError,match="grid"):
        segment(a,method="cellpose",companion=b[0])
    for model in ("nuclei","cpsam"):
        with pytest.raises(ValueError,match="cyto"):
            segment(a,method="cellpose",model=model,companion=b)
    with pytest.raises(ValueError,match="different"):
        im.Project([f],dict(method="cellpose",model_options=dict(companion_channel="Nuclei"))).run()
    im.Project([f],dict(method="cellpose",model_options=dict(companion_channel="Signal",
               companion_filter="Default"))).run()
    np.testing.assert_allclose(seen[-1][0][...,1],Macro.preset("Default").run(b),rtol=1e-6)
    options=dict(companion_channel="Signal",companion_filter="Custom")
    with pytest.raises(ValueError,match="saved companion recipe"):
        im.Project([f],dict(method="cellpose",model_options=options)).run()
    options["companion_recipe"]=Macro().then("multiply",value=2).to_dict()
    im.Project([f],dict(method="cellpose",model_options=options)).run()
    np.testing.assert_allclose(seen[-1][0][...,1],b.astype(float)*2)
    np.testing.assert_array_equal(seen[-1][0][...,0],a)


def test_real_cyto3_pair(tmp_path,monkeypatch):
    import os,subprocess,sys
    from pathlib import Path
    python=Path(sys.prefix)/"models"/"Scripts"/"python.exe"
    if not python.exists() or not (Path.home()/".cellpose/models/cyto3").exists():
        pytest.skip("Needs the local Cellpose 3 runtime and cyto3 weights")
    for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):
        monkeypatch.setenv(key,"2")
    monkeypatch.setenv("PYFLASH_CELLPOSE_PYTHON",str(python))
    y,x=np.mgrid[:112,:112]
    r2=np.minimum((y-32)**2+(x-38)**2,(y-77)**2+(x-73)**2)
    pair=np.stack([255/(1+np.exp(np.clip((r2-225)/25,-50,50))),255*np.exp(-r2/50)],axis=-1).astype("float32")
    np.save(tmp_path/"pair.npy",pair)
    subprocess.run([str(python),"-I","-c", """
import numpy as np
from cellpose.models import CellposeModel
a=np.load("pair.npy")
labels=CellposeModel(model_type="cyto3",gpu=False).eval(a,channels=[1,2],channel_axis=-1,
            diameter=30.,flow_threshold=.4,cellprob_threshold=0.,min_size=1)[0]
np.save("labels.npy",labels)
"""],cwd=tmp_path,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),check=True,timeout=45)
    expected=np.load(tmp_path/"labels.npy")
    assert expected.max()>0
    result=segment(pair[...,0],method="cellpose",model="cyto3",companion=pair[...,1])
    np.testing.assert_array_equal(result.labels,expected)

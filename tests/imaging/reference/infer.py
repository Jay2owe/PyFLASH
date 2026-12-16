"""Model integration on the public Allen Institute cells3d sample."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from skimage.data import cells3d
import numpy as np
from ObjectSegmentation import segment,link_slices

v=cells3d()[:,1]
a=np.zeros((5,30,30),np.int32)
a[[0,1,3,4],2:5,2:5]=1
for gap in (0,1,2):
    result,info=link_slices(a,gap=gap,return_info=True)
    print("gap",gap,info,flush=True)
    assert info["objects"]==(1 if gap==2 else 2)
for method,image,model in [
        ("stardist_2d",v[29],"2D_versatile_fluo"),
        ("stardist_trackmate",v[25:31],"2D_versatile_fluo"),
        ("stardist_3d",v[18:42,:128,:128],"3D_demo"),
        ("stardist_2d",v[29],"2D_paper_dsb2018"),("cellpose",v[29],"cyto2"),("cellpose",v[29],"nuclei"),("cellpose",v[29],"cyto3"),
        ("cellpose",v[25:33,:96,:96],"cyto3")]:
    r=segment(image,method=method,model=model,spacing_um=(.29,.26,.26)[-image.ndim:])
    print(method,model,image.shape,r.count,r.settings.get("linking"),flush=True)
    assert r.labels.shape==image.shape
    assert np.isclose(r.measurements.IntDen.sum(),image[r.mask].sum())
    if method=="stardist_trackmate":
        assert r.settings["linking"]["links"]>0
    if image.ndim==2:
        assert r.count>0
print("Model execution complete")

"""Isolated CPU/GPU model runner. Input is numeric arrays and allow-listed JSON."""
import json
import os
import sys
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import numpy as np


@lru_cache(maxsize=2)
def _load(name,gpu):
    if name in ("cyto3","nuclei","cyto2","cpsam"):
        from cellpose.models import CellposeModel
        major=int(version("cellpose").split(".")[0])
        if name=="cpsam" and major==4:
            return CellposeModel(pretrained_model="cpsam",gpu=gpu)
        if name!="cpsam" and major==3:
            return CellposeModel(model_type=name,gpu=gpu)
        raise ValueError("Use Cellpose 3 for cyto3, nuclei or cyto2 and Cellpose 4 for cpsam")
    from stardist.models import StarDist2D, StarDist3D
    cls=StarDist3D if name=="3D_demo" else StarDist2D
    try:
        model=cls.from_pretrained(name)
    except OSError as exc:
        # CSBDeep may create a directory symlink after Keras verified/extracted the archive.
        if getattr(exc,"winerror",0)!=1314 or not exc.filename2:
            raise
        folder=Path(exc.filename2).parent/(name+"_extracted")
        if not (folder/"config.json").is_file():
            raise
        model=cls(None,name=folder.name,basedir=str(folder.parent))
    if model is None:
        raise ValueError(f"Missing pretrained StarDist model {name}")
    return model


def infer(a,settings):
    method=settings["method"]
    name=settings["model"]
    if __name__=="__main__" and not settings["gpu"]:
        os.environ["CUDA_VISIBLE_DEVICES"]="-1"
    if method!="cellpose" and not settings["gpu"]:
        import tensorflow as tf
        with tf.device("/CPU:0"):
            return _evaluate(a,settings,method,name)
    return _evaluate(a,settings,method,name)


def _evaluate(a,settings,method,name):
    model=_load(name,settings["gpu"])
    if __name__=="__main__":
        (folder/"predicting").touch()
    a=a.astype(np.float32,copy=False)
    if method=="cellpose":
        opts={key:settings[key] for key in ("diameter","flow_threshold","cellprob_threshold")}
        paired=settings.get("paired",False)
        if paired:
            opts["channel_axis"]=-1
        if a.ndim-int(paired)==3:
            opts.update(do_3D=True,z_axis=0,anisotropy=settings["anisotropy"])
        if name!="cpsam":
            opts.update(channels=[1,2] if paired else [0,0])
        result=model.eval(a,min_size=1,**opts)[0]
    else:
        from csbdeep.utils import normalize
        def detect(plane):
            if plane.min()==plane.max():
                return np.zeros(plane.shape,np.int32)
            image=normalize(plane,settings["low"],settings["high"])
            return model.predict_instances(image,prob_thresh=settings["probability"],
                                           nms_thresh=settings["nms"],verbose=False)[0]
        result=np.stack([detect(plane) for plane in a]) if method=="stardist_trackmate" else detect(a)
    return result,version("cellpose" if method=="cellpose" else "stardist")


if __name__=="__main__":
    # Some private Windows Python builds have no default CA file. Keep verification on.
    if "SSL_CERT_FILE" not in os.environ:
        try:
            import certifi
        except ImportError:
            pass
        else:
            os.environ["SSL_CERT_FILE"]=certifi.where()
    folder=Path(sys.argv[1])
    for request in sys.stdin:
        if request.strip()!="run":
            raise ValueError("Expected an inference request")
        config=json.loads((folder/"config.json").read_text())
        labels,release=infer(np.load(folder/"input.npy",allow_pickle=False),config)
        np.save(folder/"labels.npy",labels,allow_pickle=False)
        (folder/"version.txt").write_text(release)
        (folder/"ready").touch()
        del labels

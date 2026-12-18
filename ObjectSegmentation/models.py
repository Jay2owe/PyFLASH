"""Named prediction methods with replayable settings and optional external environments."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np

from . import _image, _spacing
from .experiments import filter_objects
from .trackmate import link_slices

MODELS={"stardist_2d":("2D_versatile_fluo","2D_paper_dsb2018"),
        "stardist_trackmate":("2D_versatile_fluo","2D_paper_dsb2018"),
        "stardist_3d":("3D_demo",),
        "cellpose":("cyto3","nuclei","cyto2","cpsam")}


from contextlib import contextmanager
from contextvars import ContextVar
import time


_active=ContextVar("segmentation_inference",default=None)
_status=ContextVar("model_status",default=None)


@contextmanager
def model_progress(callback):
    """Report isolated worker phases to the requesting session only."""
    token=_status.set(callback)
    try:
        yield
    finally:
        _status.reset(token)


def weight_file(method,model):
    """Locate a local weight file without importing a framework or downloading."""
    if method=="cellpose":
        root=Path(os.getenv("CELLPOSE_LOCAL_MODELS_PATH") or Path.home()/".cellpose"/"models")
        filename=model+"torch_0" if model in ("cyto2","nuclei") else model
        candidates=[root/filename]
    else:
        root=Path(os.getenv("KERAS_HOME") or Path.home()/".keras")/"models"
        root=root/("StarDist3D" if method=="stardist_3d" else "StarDist2D")/model
        candidates=[root/"weights_best.h5",root/(model+"_extracted")/"weights_best.h5"]
    return next((p for p in candidates if p.is_file() and p.stat().st_size),None)


class _Session:
    """Reuse one model runtime inside a single analysis. No resident service."""
    def __init__(self):
        self.worker=None

    def close(self):
        if self.worker is None:
            return
        try:
            self.worker.stdin.close()
            try:
                self.worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.worker.kill()
                self.worker.wait()
        finally:
            self.log.close()
            self.temp.cleanup()
            self.worker=None

    def run(self,python,a,params):
        key=(str(python),params["model"],params["gpu"])
        if self.worker is not None and self.key!=key:
            self.close()
        if self.worker is None:
            self.temp=tempfile.TemporaryDirectory()
            self.folder=Path(self.temp.name)
            self.log=(self.folder/"progress.txt").open("wb")
            self.key=key
            try:
                self.worker=subprocess.Popen([python,"-I",str(Path(__file__).with_name("_inference.py")),self.temp.name],
                    stdin=subprocess.PIPE,stdout=self.log,stderr=self.log,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            except BaseException:
                self.log.close()
                self.temp.cleanup()
                raise
        folder=self.folder
        done=folder/"ready"
        done.unlink(missing_ok=True)
        phase=folder/"predicting"
        phase.unlink(missing_ok=True)
        np.save(folder/"input.npy",a,allow_pickle=False)
        (folder/"config.json").write_text(json.dumps(params,allow_nan=False))
        self.worker.stdin.write(b"run\n")
        self.worker.stdin.flush()
        deadline=time.monotonic()+3600
        while not done.exists():
            callback=_status.get()
            if callback is not None:
                try:
                    if phase.exists():
                        callback("Predicting with "+params["model"])
                    elif weight_file(params["method"],params["model"]):
                        callback("Loading "+params["model"])
                    else:
                        callback("Preparing "+params["model"]+" · downloading missing weights on first use")
                except BaseException:
                    # This child belongs to this model session only.
                    if self.worker.poll() is None:
                        self.worker.terminate()
                    raise
            if self.worker.poll() is not None:
                detail=(folder/"progress.txt").read_text(encoding="utf8",errors="replace")
                raise RuntimeError(f"{params['model']} prediction failed. "+detail[-1200:])
            if time.monotonic()>deadline:
                raise TimeoutError("Model inference exceeded one hour")
            time.sleep(.05)
        return np.load(folder/"labels.npy",allow_pickle=False),(folder/"version.txt").read_text()


@contextmanager
def model_session():
    """Keep optional model workers warm for a batch, then release them."""
    session=_Session()
    token=_active.set(session)
    try:
        yield session
    finally:
        _active.reset(token)
        session.close()


def model_runtime(params):
    family="CELLPOSE" if params["method"]=="cellpose" else "STARDIST"
    runtime="sam" if params["model"]=="cpsam" else "models"
    if runtime=="sam":
        family="SAM"
    python=os.getenv("PYFLASH_"+family+"_PYTHON") or os.getenv("PYFLASH_MODEL_PYTHON")
    bundled=Path(sys.prefix)/runtime/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    if not python and bundled.is_file():
        python=str(bundled)
    return python,family


def _predict(a,params):
    python,family=model_runtime(params)
    if not python:
        try:
            from ._inference import infer
            return infer(a,params)
        except ImportError as exc:
            raise RuntimeError(f"Install ObjectSegmentation[{family.lower()}] or configure PYFLASH_MODEL_PYTHON. {exc}") from exc
    if _active.get() is not None:
        return _active.get().run(python,a,params)
    with model_session() as session:
        return session.run(python,a,params)


def segment_model(image, *, method, companion=None, model=None, spacing_um=None, intensity=None, gpu=False,
                  min_size=1,max_size=None,exclude_xy_edges=False,connectivity=None,roi=None,**options):
    """Measure instances without merging touching IDs. Z links operate in calibrated XY."""
    data=_image(image)
    pitch=_spacing(data.shape,spacing_um)
    if method not in MODELS:
        raise ValueError("Choose a named model method")
    model=MODELS[method][0] if model is None else model
    custom=options.pop("model_folder",None) if method=="stardist_3d" else None
    if custom is not None and (not isinstance(custom,str) or not custom.strip() or gpu):
        raise ValueError("Choose a local StarDist3D model folder and CPU inference")
    if model not in MODELS[method] or type(gpu)!=bool:
        raise ValueError(f"Choose a supported model from {MODELS[method]} and a boolean gpu flag")
    if connectivity is not None:
        raise ValueError("Connectivity is determined by the instance model")
    if method=="stardist_2d" and data.ndim!=2:
        raise ValueError("Use stardist_trackmate for slice linking or stardist_3d for a volume")
    if method in ("stardist_trackmate","stardist_3d") and data.ndim!=3:
        raise ValueError("Select a Z stack or use stardist_2d on a plane")
    if type(min_size)!=int or min_size<1 or (max_size is not None and
            (type(max_size)!=int or max_size<min_size)):
        raise ValueError("Check minimum and maximum object sizes")
    if roi is not None and (np.shape(roi)!=data.shape or np.asarray(roi).dtype.kind!="b"):
        raise ValueError("Provide an aligned binary region")
    links={}
    if method=="stardist_trackmate":
        min_slices=options.pop("min_slices",1)
        if type(min_slices)!=int or min_slices<1:
            raise ValueError("Minimum slices must be a positive whole number")
        links=dict(distance=options.pop("distance",5.),gap_distance=options.pop("gap_distance",5.),
                   gap=options.pop("gap",1))
        if type(links["gap"])!=int or any(type(x) not in (float,int) or not np.isfinite(x) or x<0 for x in links.values()):
            raise ValueError("Use nonnegative distances and a whole maximum frame gap")
    if method=="cellpose":
        defaults=dict(diameter=30.,flow_threshold=.4,cellprob_threshold=0.)
        if data.ndim==3:
            if not np.isclose(pitch[-2],pitch[-1]) and "anisotropy" not in options:
                raise ValueError("Resample unequal XY pixels or specify the Cellpose anisotropy")
            defaults["anisotropy"]=float(pitch[0]/pitch[-1])
    else:
        defaults=dict(low=1.,high=99.8,probability=.5,nms=.4)
    if options.keys()-defaults.keys():
        raise ValueError(f"Unsupported settings for {method}: {sorted(options.keys()-defaults.keys())}")
    defaults.update(options)
    if not all(type(x) in (float,int) and np.isfinite(x) for x in defaults.values()):
        raise ValueError("Model parameters must be finite numbers")
    if method=="cellpose":
        if defaults["diameter"]<=0 or defaults.get("anisotropy",1)<=0 or defaults["flow_threshold"]<0:
            raise ValueError("Check diameter, flow threshold and anisotropy")
    elif not (0<=defaults["low"]<defaults["high"]<=100 and 0<=defaults["probability"]<=1 and 0<=defaults["nms"]<=1):
        raise ValueError("Check normalization percentiles and StarDist thresholds")
    params=dict(method=method,model=model,gpu=gpu,**defaults)
    raw=data if intensity is None else _image(intensity)
    if raw.shape!=data.shape:
        raise ValueError("Intensity must match the detection grid")
    source=data if roi is None else np.where(roi,data,0)
    if companion is not None:
        if method!="cellpose" or model not in ("cyto3","cyto2"):
            raise ValueError("Choose Cellpose 3 cyto3 or cyto2 for a companion channel")
        second=_image(companion)
        if second.shape!=data.shape:
            raise ValueError("Companion channel must match the detection grid")
        source=np.stack((source,second if roi is None else np.where(roi,second,0)),axis=-1)
        params["paired"]=True
    if custom is not None:
        from .stardist_bridge import predict
        params.update(model_folder=custom,model=Path(custom).name)
        labels,release=predict(source,custom,params,spacing_um)
    else:
        labels,release=_predict(source,params)
    labels=_image(labels)
    if labels.shape!=data.shape or labels.dtype.kind not in "ui" or labels.min()<0:
        raise ValueError("The model must return integer instance labels on the input grid")
    if roi is not None:
        labels=np.where(roi,labels,0)
    if links:
        labels,params["linking"]=link_slices(labels,spacing_um=spacing_um,return_info=True,**links)
        if min_slices>1:
            # Count occupied planes, excluding any gap bridged by the tracker.
            counts=np.zeros(int(labels.max())+1,dtype=np.int64)
            for plane in labels:
                counts[np.unique(plane)]+=1
            labels=np.where(counts[labels]>=min_slices,labels,0)
            params["linking"]["min_slices"]=min_slices
    result=filter_objects(labels,intensity=raw,spacing_um=spacing_um,
                          limits={"Voxels":(min_size,max_size)},exclude_xy_edges=exclude_xy_edges)
    result.settings.update(**params,model_version=release)
    return result

"""Segmentation experiments with explicit, independently inspectable criteria."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy import ndimage as ndi

from . import _image, _spacing, measure_objects, segment


def filter_objects(labels, *, intensity=None, spacing_um=None, limits=None, exclude_xy_edges=False,extended=None):
    """Keep original IDs meeting all inclusive measurement ranges, ignoring background."""
    result=measure_objects(labels,intensity,spacing_um=spacing_um,extended=extended)
    table=result.measurements
    keep=np.ones(len(table),bool)
    for key,(low,high) in (limits or {}).items():
        if low is None and high is None:
            raise ValueError("Supply at least one bound")
        if low is not None and high is not None and low>high:
            raise ValueError("Inverted filter bounds")
        if low is not None:
            keep &= table[key]>=low
        if high is not None:
            keep &= table[key]<=high
    if exclude_xy_edges:
        a=result.labels
        edges=np.union1d(a[..., [0,-1],:],a[..., :, [0,-1]])
        keep &= ~table.Label.isin(edges)
    labels=np.where(np.isin(result.labels,table.Label[keep]),result.labels,0)
    filtered=measure_objects(labels,intensity,spacing_um=result.calibration,extended=extended)
    filtered.settings.update(method="filter_objects",limits=limits,exclude_xy_edges=exclude_xy_edges)
    return filtered


def watershed(image,*,threshold,min_size=1,max_size=None,exclude_xy_edges=False,connectivity=None,
              intensity=None,spacing_um=None, prominence=None):
    """Split touching foreground at saddles of the calibrated distance transform."""
    from skimage.morphology import h_maxima,local_maxima
    from skimage.segmentation import watershed as split
    a=_image(image)
    pitch=_spacing(a.shape,spacing_um)
    if not np.isfinite(threshold) or (prominence is not None and
            (not np.isfinite(prominence) or prominence<=0)):
        raise ValueError("Use a finite threshold and positive peak prominence")
    if type(min_size)!=int or min_size<1 or (max_size is not None and
            (type(max_size)!=int or max_size<min_size)):
        raise ValueError("Invalid size limits")
    options={2:{4:1,8:2},3:{6:1,18:2,26:3}}[a.ndim]
    if connectivity is None:
        connectivity=max(options)
    if connectivity not in options:
        raise ValueError("Invalid connectivity")
    structure=ndi.generate_binary_structure(a.ndim,options[connectivity])
    mask=(a!=0)&(a>=threshold)
    crop=(slice(1,-1),)*a.ndim
    depth=ndi.distance_transform_edt(np.pad(mask,1),sampling=pitch)[crop]
    peaks=(local_maxima(depth,footprint=structure) if prominence is None else
           h_maxima(depth,prominence,footprint=structure)).astype(bool)
    markers=ndi.label(peaks&mask,structure)[0]
    labels=split(-depth,markers,connectivity=structure,mask=mask)
    result=filter_objects(labels,intensity=a if intensity is None else intensity,spacing_um=spacing_um,
                          limits={"Voxels":(min_size,max_size)},exclude_xy_edges=exclude_xy_edges)
    result.settings.update(method="watershed",threshold=threshold,connectivity=connectivity,
                           prominence=prominence)
    return result


def predict(image,*,model,model_id,spacing_um=None,intensity=None,**options):
    """Use a loaded StarDist, Cellpose or callable instance model. Never fetch weights."""
    a=_image(image)
    if not isinstance(model_id,str) or not model_id.strip():
        raise ValueError("Record a model and weights identifier")
    if hasattr(model,"predict_instances"):
        labels=model.predict_instances(a,**options)[0]
    elif hasattr(model,"eval") and hasattr(model,"diam_mean"):
        labels=model.eval(a,**options)[0]
    else:
        labels=model(a,**options)
    if np.shape(labels)!=a.shape:
        raise ValueError("Predicted labels must have the input shape")
    result=measure_objects(labels,a if intensity is None else intensity,spacing_um=spacing_um)
    result.settings.update(method="predict",model_id=model_id,options=options)
    return result


def _knee(x,y):
    if len(x)<4:
        return None,"too few points"
    if np.ptp(y)==0:
        return None,"plateau"
    increasing=y[-1]>=y[0]
    y=(y-y.min())/np.ptp(y)
    if not increasing:
        y=1-y
    difference=y-(x-x.min())/np.ptp(x)
    if np.ptp(difference)<.1:
        return None,"flat difference"
    best=int(difference.argmax())
    steep=int(np.argmax(np.abs(np.diff(y))))+int(not increasing)
    if abs(steep-best)<=1:
        best=steep
    else:
        best=next((i for i in range(1,best) if difference[best]-difference[i]<=.05),best)
    return float(x[best]),"bend"


@dataclass
class SweepResult:
    table: pd.DataFrame
    knee: float | None
    stable: float | None
    reason: str
    parameter: str
    method: str
    options: dict

    def to_dataframe(self):
        return self.table.copy()

    def to_csv(self,path=None):
        return self.table.to_csv(path,index=False,mode="x")

    def apply(self,image,*,criterion="stable"):
        if criterion not in ("knee","stable"):
            raise ValueError("Choose stable or knee")
        value=getattr(self,criterion)
        if value is None:
            raise ValueError("No supported selection for this criterion")
        return segment(image,method=self.method,**self.options,**{self.parameter:_value(self.parameter,value)})


def _value(parameter,value):
    if parameter in ("min_size","max_size","gap","min_slices"):
        if int(value)!=value:
            raise ValueError("Use whole voxel counts")
        return int(value)
    return float(value)


def sweep(image,values,*,parameter="threshold",method="3d_objects_counter_plus",**options):
    """Sweep one axis. Compare neighbouring foreground masks, retaining only the previous mask."""
    return _series(image,values,parameter,method,options)


def _series(image,values,parameter,method,options,on_result=None):
    keys={"threshold","min_size","max_size","prominence"}
    if method.startswith("stardist"):
        keys.update(("probability","nms","low","high"))
        if method=="stardist_trackmate":
            keys.update(("distance","gap_distance","gap","min_slices"))
    if method=="cellpose":
        keys.update(("diameter","flow_threshold","cellprob_threshold"))
    if parameter not in keys or parameter in options:
        raise ValueError("Specify one distinct sweep parameter")
    x=np.sort(np.asarray(list(values),float))
    if x.ndim!=1 or len(x)<2 or not np.isfinite(x).all() or not (np.diff(x)>0).all():
        raise ValueError("Supply at least two distinct finite values")
    a=_image(image)
    counts=[]
    sizes=[]
    previous=None
    scores=np.zeros(len(x))
    for i,v in enumerate(x):
        result=segment(a,method=method,**options,**{parameter:_value(parameter,v)})
        if on_result is not None:
            on_result(result)
        counts.append(result.count)
        mask=result.mask
        sizes.append(int(mask.sum()))
        if i:
            union=np.count_nonzero(mask|previous)
            scores[i-1:i+1]+=np.count_nonzero(mask&previous)/union if union else 0.
        previous=mask
    scores[1:-1]/=2
    table=pd.DataFrame({parameter:x,"Count":counts,"Foreground":sizes,"Stability":scores})
    knee,reason=_knee(x,np.array(counts))
    stable=float(x[scores.argmax()]) if scores.max()>0 else None
    return SweepResult(table,knee,stable,reason,parameter,method,options)

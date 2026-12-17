"""Directional FLASH object overlap, centroid and box measurements."""
import numpy as np
import pandas as pd
from scipy import ndimage as ndi


def geometry(labels):
    # Work on consecutive indices without changing identifiers in the output.
    ids,indices=np.unique(labels,return_inverse=True)
    indices=indices.reshape(labels.shape)
    if ids[0]==0:
        ids=ids[1:]
    else:
        indices=indices+1
    for key,box in zip(ids,ndi.find_objects(indices)):
        mask=labels[box]==key
        start=np.array([s.start for s in box])
        stop=np.array([s.stop for s in box])
        center=start+np.floor(np.array(ndi.center_of_mass(mask))+.5).astype(int)
        yield int(key),box,start,stop,center


def counts(values):
    _,sizes=np.unique(values[values>0],return_counts=True)
    return int(sizes.max(initial=0)),int(sizes.sum())


def directional(a,b,source,partner,settings):
    voxel,box_cut=settings["thresholds"][source]
    if not (0<=voxel<=100 and 0<=box_cut<=100):
        raise ValueError("Colocalisation thresholds must be between 0 and 100.")
    enabled=set(settings["methods"])
    targets=list(geometry(b))
    rows=[]
    for key,box,start,stop,center in geometry(a):
        values=b[box]
        fields={"Label":key}
        def write(name,value):
            fields[f"{source}_{name}_{partner}"]=value
        if "volume" in enabled:
            overlap=values[a[box]==key]
            pct=100*counts(overlap)[0]/len(overlap)
            fields["Colocalisation with "+partner]=pct
            write(f"VolColoc{int(voxel)}",int(pct>=voxel))
        if "centroid" in enabled:
            write("CPCColoc",int(b[tuple(center)]>0))
            write("CPCContains",sum(int(a[tuple(t[4])]==key) for t in targets))
        if "box" in enabled:
            best=max((np.prod(np.maximum(0,np.minimum(stop,end)-np.maximum(start,begin)))
                      for _,_,begin,end,_ in targets),default=0)
            pct=100*best/values.size
            write("BBColoc",pct)
            write(f"BBColoc{int(box_cut)}",int(pct>=box_cut))
        if "inside" in enabled:
            write("BBCPCColoc",int(any(np.all((center>=lo)&(center<hi)) for _,_,lo,hi,_ in targets)))
            write("BBCPCContains",sum(int(np.all((c>=start)&(c<stop))) for _,_,_,_,c in targets))
        if "fill" in enabled:
            best,total=counts(values)
            pct=100*best/values.size
            write("BBVolColoc",pct)
            write("BBVolColocTotal",100*total/values.size)
            write(f"BBVolColoc{int(box_cut)}",int(pct>=box_cut))
        rows.append(fields)
    return pd.DataFrame(rows) if rows else pd.DataFrame({"Label":pd.Series(dtype=int)})


def compare_objects(field,seg,primary,cfg):
    from ObjectSegmentation import segment
    if primary!=cfg["primary"]:
        raise ValueError("Reopen 3D Object Analysis settings for the new detection channel.")
    if not cfg["methods"] or set(cfg["methods"])-{"volume","centroid","box","inside","fill"}:
        raise ValueError("Choose supported object comparison methods.")
    labels={primary:seg.labels}
    for key,threshold in cfg["partners"].items():
        if key==primary:
            raise ValueError("Select different object channels.")
        data=field.channels[key]
        if field.roi is not None:
            data=np.where(field.roi,data,0)
        labels[key]=segment(data,method="3d_objects_counter_plus",threshold=threshold,
                            spacing_um=field.spacing_um).labels
    for source,a in labels.items():
        tables=[directional(a,b,source,partner,cfg).set_index("Label")
                for partner,b in labels.items() if partner!=source]
        if tables:
            yield source,pd.concat(tables,axis=1).reset_index()

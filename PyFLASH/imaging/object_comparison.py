"""Directional FLASH object overlap, centroid and box measurements."""
import numpy as np
import pandas as pd
from scipy import ndimage as ndi


# ImageJ 1.54p, ij/process/BinaryProcessor.java (public domain), table and table2.
LUTS=tuple(np.array(list(s),np.uint8) for s in (
    "0000001300311013000000000020303300000000300000000000000020003022"
    "0000000000000000000000000000000020000000200020003000000030003020"
    "0031001300000001000000000000000131000000000000002000000000000000"
    "2313001300000001000000000000000023010001000000003301000022002000",
    "0001000000000000000000002022000000000000000000202000000000200000"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "0100000000000000000000000020000000000000000000000000000020000000"
    "0000000000000000000000000000000000100000000000000000000000000000",
))


def skeleton(mask):
    """ImageJ BinaryProcessor two-pass thinning on each plane, including border pixels."""
    work=mask.astype(np.uint8)
    kernel=np.array([[1,2,4],[128,0,8],[64,32,16]],np.uint8)
    for plane in work.reshape((-1,*work.shape[-2:])):
        for lut in LUTS:
            changed=True
            while changed:
                changed=False
                for bit in (1,2):
                    code=ndi.correlate(plane,kernel,mode="constant")
                    remove=(plane>0)&((lut[code]&bit)>0)
                    if remove.any():
                        plane[remove]=0
                        changed=True
    return work.astype(bool)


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
        if settings.get("marker")==partner and source in settings.get("targets",[]):
            count=sum(int(a[tuple(t[4])]==key) for t in targets)
            write("OverlapCount",count)
            write("HasMarker",int(count>0))
            write("IsCluster",int(count>=2))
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


def object_sources(channels, history, saved):
    """Resolve recorded restorations by name. A similar channel name alone is not evidence."""
    restored = {name: target for name, target in saved.get("restored", {}).items()
                if name in channels and target in channels}
    while isinstance(history, dict):
        name = history.get("detection")
        if (str(history.get("operation", "")).startswith("Restore") and name in channels
                and name+" restored" in channels):
            restored[name] = name+" restored"
        history = history.get("previous", history.get("before_review"))
    return dict(deconvolved=saved.get("deconvolved", True), restored=restored)


def object_field(field, options):
    """Use available restorations for this analysis without changing the input project."""
    if not options.get("deconvolved") or not options.get("restored"):
        return field
    from dataclasses import replace
    channels = dict(field.channels)
    for name, target in options["restored"].items():
        if name in channels and target in field.channels:
            channels[name] = field.channels[target]
    return replace(field, channels=channels)


def compare_objects(field,seg,primary,cfg,centroid_roi=False):
    from ObjectSegmentation import segment
    if primary!=cfg["primary"]:
        raise ValueError("Reopen 3D Object Analysis settings for the new detection channel.")
    if not cfg["methods"] or set(cfg["methods"])-{"volume","centroid","box","inside","fill","intensity"}:
        raise ValueError("Choose supported object comparison methods.")
    labels={primary:seg.labels}
    for key,threshold in cfg["partners"].items():
        if key==primary:
            raise ValueError("Select different object channels.")
        data=field.channels[key]
        from .region_filter import split_region,retain_centers
        crop,area=split_region(field.roi,centroid_roi)
        if crop is not None:
            data=np.where(crop,data,0)
        result=segment(data,method="3d_objects_counter_plus",threshold=threshold,spacing_um=field.spacing_um)
        retain_centers(result,area)
        labels[key]=result.labels
    process=cfg.get("process") or {}
    if process:
        nuclear=process["nuclear"]
        if nuclear in process["channels"] or not process["channels"]:
            raise ValueError("Select process channels distinct from the nuclear marker.")
        nucleus=skeleton(labels[nuclear]>0)
    for source,a in labels.items():
        tables=[]
        for partner,b in labels.items():
            if partner==source:
                continue
            table=directional(a,b,source,partner,cfg)
            if "intensity" in cfg["methods"]:
                from .object_intensity import intensity_columns
                intensity_columns(table,a,field,source,partner,centroid_roi)
            tables.append(table.set_index("Label"))
        if tables:
            frame=pd.concat(tables,axis=1).reset_index()
            if source in process.get("channels",[]):
                spacing=field.spacing_um
                scale=np.cbrt(np.prod(spacing)) if spacing and len(spacing)==3 else np.nan
                voxels=skeleton(a>0)&~nucleus
                ids,counts=np.unique(a[voxels],return_counts=True)
                lookup=dict(zip(ids,counts))
                frame["SkeletonVoxels"]=[int(lookup.get(key,0)) for key in frame.Label]
                frame["Length"]=frame.SkeletonVoxels*scale
            yield source,frame

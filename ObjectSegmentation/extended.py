"""Optional per-label measurements for 3D Objects Counter Plus."""
from itertools import product

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import ConvexHull, distance

DIRECTIONS=tuple(np.asarray(v)/np.linalg.norm(v) for v in product((-1,0,1),repeat=3)
                 if v>(0,0,0))
# Standard columns can be filtered without adding duplicate measurements.
STANDARD_LIMITS={"volume_calibrated":("Volume (","Area ("),"surface_area":("Surface (","Perimeter ("),
                 "mean_intensity":"Mean","max_intensity":"Max"}

GROUPS={
    "morphology":("sphericity","compactness","elongation","feret_diameter_max","surface_voxels"),
    "fractal":("fractal_dim_xy","fractal_r2_xy","lacunarity_mean_xy","lacunarity_spread_xy"),
    "composite":("ri","sri","pb","mp","vsd"),
    "arborization":("sholl_critical_radius_um","sholl_critical_intersections",
                    "sholl_schoenen_index","sholl_primary_branches","skeleton_branches",
                    "skeleton_junctions","skeleton_endpoints","skeleton_voxels")
}


def select(names):
    if names is None or names is False:
        return ()
    if names is True:
        names=tuple(GROUPS)
    if isinstance(names,str):
        names=[names]
    keys=[]
    for name in names:
        if name in GROUPS:
            keys.extend(GROUPS[name])
        elif any(name in group for group in GROUPS.values()):
            keys.append(name)
        else:
            raise ValueError(f"Unknown extended measurement {name!r}")
    return tuple(dict.fromkeys(keys))


def fractal(mask):
    xy=mask.any(axis=0)
    if min(xy.shape)<8 or xy.sum()<32:
        return {}
    size=max(xy.shape)
    pad=(size+3)//4
    integral=np.pad(xy.astype(np.int64),pad+1)[:-1,:-1].cumsum(0).cumsum(1)
    counts=[]
    gaps=[]
    for side in (1,2,4,8,16,32,64):
        if side>size:
            break
        blocks=np.logical_or.reduceat(xy,np.arange(0,len(xy),side),axis=0)
        counts.append(np.logical_or.reduceat(blocks,np.arange(0,xy.shape[1],side),axis=1).sum())
        if side<min(integral.shape):
            mass=(integral[side:,side:]+integral[:-side,:-side]
                  -integral[:-side,side:]-integral[side:,:-side])
            gaps.append(1+mass.var()/mass.mean()**2)
    from scipy.stats import linregress
    fit=linregress(-np.arange(len(counts))*np.log(2),np.log(counts))
    r2=fit.rvalue**2
    if r2<.9:
        return dict(fractal_r2_xy=r2)
    return dict(fractal_dim_xy=fit.slope,fractal_r2_xy=r2,
                lacunarity_mean_xy=np.mean(gaps),lacunarity_spread_xy=np.std(gaps))


def arborization(mask,pitch):
    from skimage.morphology import skeletonize
    full=np.ones((3,3,3),np.uint8)
    if ndi.label(mask,full)[1]!=1:
        return {}
    sk=skeletonize(np.pad(mask,1),method="lee").astype(bool)
    if ndi.label(sk,full)[1]!=1:
        return {}
    degree=ndi.convolve(sk.astype(np.uint8),full,mode="constant")-sk
    junctions=sk & (degree>=3)
    ends=int((sk & (degree<=1)).sum())
    # Collapse adjacent junction voxels. Every remaining path has two ends.
    external=ndi.convolve((sk & ~junctions).astype(np.uint8),full,mode="constant")
    arms=int(external[junctions].sum())+int((sk & (degree==1)).sum())
    branches=arms//2 if arms else int(np.all(degree[sk]==2))
    out=dict(skeleton_branches=branches,skeleton_junctions=ndi.label(junctions,full)[1],
             skeleton_endpoints=ends,skeleton_voxels=int(sk.sum()))
    if pitch is None:
        return out
    from scipy.spatial import cKDTree
    points=np.argwhere(sk)
    center=np.argwhere(mask).mean(axis=0)+1
    radius=np.linalg.norm((points-center)*pitch,axis=1)/5
    count=int(np.floor(radius.max()+1e-12))
    if not 1<=count<=100000:
        return out
    edges=cKDTree(points).query_pairs(1,p=np.inf,output_type="ndarray")
    lo,hi=np.sort(radius[edges],axis=1).T
    start=np.floor(lo).astype(int)+1
    stop=np.floor(hi+1e-12).astype(int)+1
    crossings=(np.bincount(start,minlength=count+2)-np.bincount(stop,minlength=count+2)).cumsum()[1:-1]
    if crossings.any():
        primary=int(crossings[np.flatnonzero(crossings)[0]])
        peak=int(crossings.max())
        out.update(sholl_critical_radius_um=5*(int(crossings.argmax())+1),
                   sholl_critical_intersections=peak,sholl_schoenen_index=peak/primary,
                   sholl_primary_branches=primary)
    return out


def shape_features(mask,pitch,groups):
    n=int(mask.sum())
    padded=np.pad(mask,1)
    points=np.argwhere(padded)
    faces=np.zeros(n,int)
    opposing=np.zeros(n,bool)
    for delta in np.eye(3,dtype=int):
        a=~padded[tuple((points-delta).T)]
        b=~padded[tuple((points+delta).T)]
        faces+=a.astype(int)+b
        opposing|=a & b
    weights=np.array([0,.894,1.3409,1.5879,8/3,10/3,0])[faces]
    weights[(faces==3)&opposing]=2
    scale=np.ones(3) if pitch is None else np.array(pitch)
    xyz=(points-points.mean(0))*scale
    out={}
    if "morphology" in groups:
        out["surface_voxels"]=int(np.count_nonzero(faces))
        if weights.sum()>0:
            sphere=np.cbrt(36*np.pi*n*n)/weights.sum()
            out.update(sphericity=sphere,compactness=sphere**3)
        eigen=np.linalg.eigvalsh(xyz.T@xyz/n)
        if eigen[0]>1e-12:
            out["elongation"]=np.sqrt(eigen[-1]/eigen[0])
        # Counter+ estimates the span of voxel centres along 13 unoriented axes.
        out["feret_diameter_max"]=max(np.ptp(xyz@direction) for direction in DIRECTIONS)
    if "composite" not in groups or n<8:
        return out
    surface=xyz[faces>0]
    distances=np.linalg.norm(surface,axis=1)
    if weights.sum()>0:
        out["ri"]=weights.sum()/np.cbrt(36*np.pi*n*n)
    if distances.mean()>0:
        out["sri"]=distances.std(ddof=1)/distances.mean()
    axes=np.sqrt(5*np.maximum(0,np.linalg.eigvalsh(xyz.T@xyz/n)))
    volume=n*scale.prod()
    if axes[0]>0:
        spareness=volume/(4*np.pi/3*axes.prod())
        if 0<=spareness<=1:
            out["pb"]=1-spareness
        elongation=axes[2]/axes[1]-1
        flatness=axes[1]/axes[0]-1
        if elongation+flatness>1e-9:
            out["mp"]=elongation/(elongation+flatness)
    if np.linalg.matrix_rank(surface-surface.mean(0))==3:
        surface=surface[ConvexHull(surface).vertices]
    diameter=max(distance.cdist(surface[i:i+128],surface).max() for i in range(0,len(surface),128))
    if diameter:
        out["vsd"]=np.log10(diameter**3/volume)
    return out


def append_columns(data,dense,boxes,pitch,keys):
    groups={group for group,columns in GROUPS.items() if set(keys).intersection(columns)}
    scale=pitch if dense.ndim==3 or pitch is None else (1,*pitch)
    data.update({key:np.full(len(boxes),np.nan) for key in keys})
    for i,box in enumerate(boxes):
        mask=dense[box]==i+1
        if mask.ndim==2:
            mask=mask[None]
        values={}
        if groups.intersection(("morphology","composite")):
            values.update(shape_features(mask,scale,groups))
        if "fractal" in groups:
            values.update(fractal(mask))
        if "arborization" in groups:
            values.update(arborization(mask,pitch if dense.ndim==3 else None))
        for key in keys:
            if key in values:
                data[key][i]=values[key]


def apply_extended(result,features,limits=None):
    """Enrich an existing detector result without changing retained label IDs."""
    keys=select(features)
    if not keys:
        if limits:
            raise ValueError("Select a measurement before setting limits")
        return
    ids,inverse=np.unique(result.labels,return_inverse=True)
    dense=inverse.reshape(result.labels.shape)
    if ids[0]==0:
        ids=ids[1:]
    else:
        dense+=1
    boxes=ndi.find_objects(dense,max_label=len(ids))
    values={}
    append_columns(values,dense,boxes,result.calibration,keys)
    table=result.measurements.copy()
    positions=np.searchsorted(ids,table.Label.to_numpy())
    for key,column in values.items():
        table[key]=column[positions]
    keep=np.ones(len(table),bool)
    for key,(low,high) in (limits or {}).items():
        column=key
        if key in STANDARD_LIMITS and set(GROUPS["morphology"]).intersection(keys):
            source=STANDARD_LIMITS[key]
            column=source if isinstance(source,str) else next(c for c in table if c.startswith(source))
        elif key not in keys:
            raise ValueError(f"Select {key} before setting limits")
        if low is None and high is None:
            raise ValueError(f"Select {key} and supply at least one bound")
        if any(v is not None and not np.isfinite(v) for v in (low,high)) or (low is not None and high is not None and low>high):
            raise ValueError(f"Check the limits for {key}")
        if low is not None:
            keep&=table[column]>=low
        if high is not None:
            keep&=table[column]<=high
    result.measurements=table.loc[keep].reset_index(drop=True)
    if not keep.all():
        result.labels=np.where(np.isin(result.labels,result.measurements.Label),result.labels,0)
    result.settings.update(extended=list(keys),extended_limits=limits or {})

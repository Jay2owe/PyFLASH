"""Plane measurements and geometry in zero-based pixel-centre coordinates."""
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd


from .fields import Field
from .workflow import IDENTITY


def orient(field, *, turns=0, flip_x=False, flip_y=False):
    """Rotate counterclockwise in quarter turns, then mirror in the displayed axes."""
    if type(turns) is not int:
        raise ValueError("Use an integer number of quarter turns")
    def transform(a):
        if a is None:
            return None
        out=np.rot90(a,turns,axes=(-2,-1))
        if flip_x:
            out=np.flip(out,-1)
        if flip_y:
            out=np.flip(out,-2)
        return out.copy()
    pitch=field.spacing_um
    if turns%2 and pitch:
        pitch=(*pitch[:-2],pitch[-1],pitch[-2])
    return replace(field,channels={k:transform(v) for k,v in field.channels.items()},
                   labels=transform(field.labels),roi=transform(field.roi),spacing_um=pitch,
                   reviewed_regions={key:transform(a) for key,a in field.reviewed_regions.items()})


def _vertices(xy,n):
    points=np.asarray(xy,float)
    if (points.ndim!=2 or points.shape[1]!=2 or len(points)<n or
            len(np.unique(points,axis=0))<n or not np.isfinite(points).all()):
        raise ValueError(f"Use at least {n} distinct finite XY points")
    return points


def select_region(field, name, xy):
    """Select a polygon, including pixel centres on its boundary, over all slices."""
    from skimage.draw import polygon
    points=_vertices(xy,3)
    mask=np.zeros(next(iter(field.channels.values())).shape[-2:],bool)
    mask[polygon(points[:,1],points[:,0],mask.shape)]=True
    return replace(field,region=name,roi=mask)


def read_regions(field,path):
    """Read ImageJ XY polygons or rectangles spanning the full Z range."""
    from roifile import roiread, ROI_TYPE
    items=roiread(path)
    output={}
    for roi in items if isinstance(items,list) else [items]:
        if (roi.roitype not in (ROI_TYPE.POLYGON, ROI_TYPE.FREEHAND, ROI_TYPE.RECT, ROI_TYPE.TRACED)
                or roi.position or roi.z_position or roi.t_position or roi.shape_roi_size):
            raise ValueError("Use simple, unpositioned polygon or rectangle selections")
        name=roi.name or Path(path).stem
        if name in output:
            raise ValueError("Give each region a unique name")
        if roi.roitype==ROI_TYPE.RECT:
            mask=np.zeros(next(iter(field.channels.values())).shape[-2:],bool)
            mask[max(0,roi.top):max(0,roi.bottom),max(0,roi.left):max(0,roi.right)]=True
            output[name]=replace(field,roi=mask,region=name)
        else:
            output[name]=select_region(field,name,roi.coordinates())
    return output


def save_region(path,name,xy):
    """Write an ImageJ polygon for use with read_regions."""
    from roifile import ImagejRoi, ROI_TYPE
    roi=ImagejRoi.frompoints(_vertices(xy,3).astype(np.float32),name=name)
    roi.roitype=ROI_TYPE.POLYGON
    with Path(path).open("xb") as f:
        f.write(roi.tobytes())


def measure_intensity(fields, *, channels=None, z_range=None, foreground=None):
    """One row per Z plane and channel. Z endpoints are one-based and inclusive.

    IntDen_Unfiltered sums selected raw pixels times lateral pixel area.
    Empty planes have zero sum and undefined mean.
    """
    fields=[fields] if isinstance(fields,Field) else list(fields)
    rows=[]
    if not fields or len({f.key for f in fields})!=len(fields):
        raise ValueError("Supply one or more uniquely identified fields")
    for f in fields:
        names=list(f.channels) if channels is None else ([channels] if isinstance(channels,str) else list(channels))
        if not names or len(set(names))!=len(names) or set(names)-f.channels.keys():
            raise ValueError("Choose distinct channels present in all fields")
        shape=next(iter(f.channels.values())).shape
        depth=shape[0] if len(shape)==3 else 1
        start,end=(1,depth) if z_range is None else z_range
        if type(start)!=int or type(end)!=int or not 1<=start<=end<=depth:
            raise ValueError("Z range must be inside every stack, starting at one")
        area=1.0 if f.spacing_um is None else float(np.prod(f.spacing_um[-2:]))
        mask=f.roi
        if foreground is not None:
            extra=np.asarray(foreground[f.key])
            if extra.shape!=shape or extra.dtype.kind!="b":
                raise ValueError("Use an aligned boolean foreground mask for each field")
            mask=extra if mask is None else mask & extra
        for z in range(start,end+1):
            take=lambda a:a[z-1] if a.ndim==3 else a
            for name in names:
                plane=take(f.channels[name])
                values=plane.ravel() if mask is None else plane[take(mask)]
                total=values.sum(dtype=float)
                rows.append(dict(**dict(zip(IDENTITY,f.key)),Channel=list(f.channels).index(name)+1,
                                 ChannelName=name,z=z,Frame=f.frame,Pixels=values.size,Area=area*values.size,
                                 AreaUnit="um2" if f.spacing_um else "pixel",RawSum=total,
                                 IntDen_Unfiltered=total*area,Mean=total/values.size if values.size else np.nan))
    return pd.DataFrame(rows)


def line_distance(labels,xy,*,spacing_um=None):
    """Shortest physical distance from each geometric centroid to an XY polyline."""
    from ObjectSegmentation import measure_objects
    line=_vertices(xy,2)
    if hasattr(labels,"labels"):
        if spacing_um is None:
            spacing_um=labels.calibration
        labels=labels.labels
    lab=np.asarray(labels)
    table=measure_objects(lab,spacing_um=spacing_um).centroids
    pitch=np.ones(2) if spacing_um is None else np.array(spacing_um)[-2:][::-1]
    vertices=line*pitch
    edges=np.diff(vertices,axis=0)
    squared=np.sum(edges**2,axis=1)
    if (squared==0).any():
        raise ValueError("Remove repeated adjacent vertices")
    along=np.r_[0,np.cumsum(np.sqrt(squared))]
    rows=[]
    for label,x,y,_ in table.itertuples(index=False,name=None):
        point=np.array([x,y])*pitch
        t=np.clip(((point-vertices[:-1])*edges).sum(axis=1)/squared,0,1)
        nearest=vertices[:-1]+t[:,None]*edges
        distances=np.linalg.norm(nearest-point,axis=1)
        k=np.argmin(distances)
        rows.append((label,distances[k],along[k]+t[k]*np.sqrt(squared[k]),
                     *(nearest[k]/pitch),"um" if spacing_um is not None else "pixel"))
    return pd.DataFrame(rows,columns=["Label","Distance","AlongLine","NearestX","NearestY","Unit"])

"""ImageJ area selections used by Object Intensity Profiling."""
from pathlib import Path
from zipfile import ZipFile

import numpy as np


def _outlines(path):
    from roifile import ImagejRoi
    path=Path(path)
    if path.suffix.lower()==".roi":
        yield ImagejRoi.frombytes(path.read_bytes())
    elif path.suffix.lower()==".zip":
        with ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.filename.lower().endswith(".roi"):
                    yield ImagejRoi.frombytes(archive.read(entry))
    else:
        raise ValueError("Choose an ImageJ .roi or .zip file.")


def _rings(roi):
    try:
        rings=roi.coordinates(multi=True)
    except (NotImplementedError,IndexError,RuntimeError) as exc:
        raise ValueError("Use straight-edged composite selections or convert curves to polygons in ImageJ.") from exc
    if not rings or any(len(r)<3 or not np.isfinite(r).all() for r in rings):
        raise ValueError("The composite area has an incomplete outline.")
    return [r.astype(float) for r in rings]


def _toggle(mask,points):
    # Even-odd filling preserves nested holes within one ImageJ ShapeRoi.
    height,width=mask.shape
    # ImageJ's polygon filler intersects edges halfway through a pixel row.
    x,y=points.T
    u,v=np.roll(points,1,axis=0).T
    for row in range(max(0,int(y.min())),min(height,int(np.ceil(y.max())))):
        mid=row+.5
        k=(y>mid)!=(v>mid)
        cuts=x[k]+(mid-y[k])*(u[k]-x[k])/(v[k]-y[k])
        bounds=np.floor(np.sort(cuts)+.50000001).clip(0,width).astype(int)
        for start,end in bounds.reshape(-1,2):
            mask[row,start:end]^=True


def _area(roi,height,width):
    from roifile import ROI_TYPE
    kind=roi.roitype
    if roi.subtype or roi.rounded_rect_arc_size or roi.options & 1:
        raise ValueError("Convert spline or special selections to plain area outlines in ImageJ.")
    mask=np.zeros((height,width),bool)
    if roi.shape_roi_size:
        for points in _rings(roi):
            _toggle(mask,points)
    elif kind in (ROI_TYPE.RECT,ROI_TYPE.OVAL):
        a,b,c,d=roi.left,roi.top,roi.right,roi.bottom
        if c>a and d>b:
            y,x=np.ogrid[max(b,0):min(max(d,0),height),max(a,0):min(max(c,0),width)]
            target=mask[max(b,0):max(d,0),max(a,0):max(c,0)]
            if kind==ROI_TYPE.RECT:
                target[:]=True
            else:
                target[:]=((2*x+1-a-c)/(c-a))**2+((2*y+1-b-d)/(d-b))**2<=1
    elif kind in (ROI_TYPE.POLYGON,ROI_TYPE.FREEHAND,ROI_TYPE.TRACED):
        _toggle(mask,roi.coordinates().astype(float))
    else:
        raise ValueError("Choose an area such as a rectangle, oval or polygon. Lines and points have no area.")
    return mask


def roi_map(path,shape,*,region=False):
    """Draw one-based object IDs in archive order, or the union of region selections."""
    stack=np.zeros(shape if len(shape)==3 else (1,*shape),bool if region else np.int32)
    count=0
    for count,roi in enumerate(_outlines(path),1):
        z=roi.z_position or roi.position
        if not 0<=z<=len(stack):
            raise ValueError(f"ROI {count} uses slice {z}. The image has {len(stack)} slices.")
        mask=_area(roi,*stack.shape[-2:])
        if not region and not mask.any():
            raise ValueError(f"ROI {count} covers no pixels in this image.")
        planes=stack[z-1:z] if z else stack
        planes[:,mask]=True if region else count
    if not count:
        raise ValueError("The selected file contains no ImageJ regions.")
    return stack if len(shape)==3 else stack[0]


def select_centres(labels,path):
    """Restrict membership at the nearest XYZ pixel without clipping retained objects."""
    from ObjectSegmentation import measure_objects
    region=roi_map(path,labels.shape,region=True)
    table=measure_objects(labels).measurements
    axes=list("ZYX"[-labels.ndim:])
    points=np.floor(table[axes].to_numpy()+.5).astype(int)
    selected=region[tuple(points.T)]
    return np.where(np.isin(labels,table.Label[selected]),labels,0)

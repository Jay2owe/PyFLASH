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


def _flatten(points,tolerance,depth=0):
    """Split quadratic and cubic Beziers as in Java's FlatteningPathIterator."""
    start,end=points[0],points[-1]
    delta=end-start
    length2=delta@delta
    offsets=points[1:-1]-start
    if length2:
        offsets=offsets-np.clip(offsets@delta/length2,0,1)[:,None]*delta
    if depth==10 or np.max(np.sum(offsets**2,axis=1))<tolerance**2:
        yield end
        return
    left,right=[start],[end]
    while len(points)>1:
        points=(points[:-1]+points[1:])*.5
        left.append(points[0])
        right.append(points[-1])
    yield from _flatten(np.asarray(left),tolerance,depth+1)
    yield from _flatten(np.asarray(right[::-1]),tolerance,depth+1)


def _curve_rings(path,tolerance):
    rings=[]
    i=0
    if not np.isfinite(path).all():
        raise ValueError("The composite path contains invalid coordinates.")
    while i<len(path):
        op=path[i]
        if op not in (0,1,2,3,4) or (not rings and op!=0):
            raise ValueError("The composite path contains an invalid drawing command.")
        n=(2,2,4,6,0)[int(op)]
        if i+1+n>len(path):
            raise ValueError("The composite path ends before its last coordinate.")
        points=path[i+1:i+1+n].astype(float).reshape(-1,2)
        i+=1+n
        if op==0:
            rings.append([points[0]])
        elif op==1:
            rings[-1].append(points[0])
        elif op==4:
            rings[-1].append(rings[-1][0])
        else:
            rings[-1].extend(_flatten(np.vstack((rings[-1][-1],points)),tolerance))
    return [np.asarray(r,dtype=np.float32 if tolerance==.01 else float) for r in rings]


def _rings(roi,*,tolerance=.01):
    # ShapeRoi.getMask uses a float polygon with 0.01 pixel flatness.
    try:
        rings=roi.coordinates(multi=True)
    except NotImplementedError:
        rings=_curve_rings(roi.multi_coordinates,tolerance)
    except (IndexError,RuntimeError) as exc:
        raise ValueError("The composite area has an incomplete outline.") from exc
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


def _traced_length(points):
    # PolygonRoi.getTracedPerimeter discounts paired pixel corners.
    steps=np.abs(points-np.roll(points,1,axis=0)).sum(axis=1)
    corners=0
    previous=False
    for step in steps:
        previous=bool(step>1 or not previous)
        corners+=previous
    return steps.sum()-corners*(2-np.sqrt(2))


def _polygon(roi):
    from roifile import ROI_OPTIONS, ROI_TYPE
    points=roi.coordinates()
    if not roi.options & ROI_OPTIONS.SPLINE_FIT:
        return points.astype(float)
    from scipy.interpolate import CubicSpline
    # PolygonRoi.fitSpline uses the square root of chord length for knot
    # spacing. SplineFitter extends each end by up to seven wrapped points.
    if len(points)<3 or not np.isfinite(points).all():
        raise ValueError("The fitted polygon needs at least three finite points.")
    closed=np.vstack((points,points[0])).astype(np.float32)
    length=np.sqrt(np.sum(np.diff(closed,axis=0)**2,axis=1).astype(float))
    perimeter=length.sum()
    if roi.roitype==ROI_TYPE.FREEHAND:
        # ImageJ samples a freehand fit using a moving average of three
        # points, retaining both endpoints and the original closing edge.
        raw=points.astype(float)
        smooth=(raw[:-2]+raw[1:-1]+raw[2:])/3
        loop=np.vstack((raw[0],smooth,raw[-1],raw[0]))
        perimeter=np.linalg.norm(np.diff(loop,axis=0),axis=1).sum()
    elif roi.roitype==ROI_TYPE.TRACED:
        # With floating coordinates ImageJ has no integer trace to measure
        # and fitSpline falls back to its minimum of 100 samples.
        perimeter=0 if roi.subpixel_coordinates is not None else _traced_length(points.astype(float))
    elif (roi.roitype==ROI_TYPE.POLYGON and
          np.all(np.any(np.diff(closed,axis=0)==0,axis=1)) and
          np.all((points-points.min(axis=0))%1==0)):
        # ImageJ recognizes orthogonal polygons on a pixel grid as traces.
        perimeter=_traced_length(points.astype(float))
    if not np.isfinite(perimeter) or perimeter>2_000_000:
        raise ValueError("The fitted polygon is too large to sample safely.")
    count=max(100,int(perimeter/2))
    knots=np.zeros(len(closed),np.float32)
    knots[1:]=np.maximum(.001,np.sqrt(length)).astype(np.float32).cumsum()
    n=min(7,len(points))
    extended=np.r_[knots[-n-1:-1]-knots[-1],knots,knots[1:n+1]+knots[-1]]
    values=np.vstack((closed[-n-1:-1],closed,closed[1:n+1]))
    fit=CubicSpline(extended,values,bc_type="natural")
    return fit(np.linspace(0,float(knots[-1]),count)).astype(np.float32).astype(float)


def _area(roi,height,width):
    from roifile import ROI_TYPE, ROI_OPTIONS
    kind=roi.roitype
    outlines=(ROI_TYPE.POLYGON,ROI_TYPE.FREEHAND,ROI_TYPE.TRACED)
    if roi.subtype or roi.rounded_rect_arc_size or (roi.options & ROI_OPTIONS.SPLINE_FIT and kind not in outlines):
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
    elif kind in outlines:
        _toggle(mask,_polygon(roi))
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

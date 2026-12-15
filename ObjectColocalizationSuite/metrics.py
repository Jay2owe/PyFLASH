"""Intensity and planar point-pattern measures."""
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree


def _r(a,b):
    if len(a)<2:
        return np.nan
    x=a-a.mean()
    y=b-b.mean()
    denom=np.linalg.norm(x)*np.linalg.norm(y)
    return float(x@y/denom) if denom else np.nan


def _costes(a,b):
    low,high=a.min(),a.max()
    fallback=(low,b.min(),False)
    if low==high or b.min()==b.max():
        return fallback
    x=a-a.mean()
    slope=x@(b-b.mean())/(x@x)
    intercept=b.mean()-slope*a.mean()
    lo,hi=b.min(),b.max()
    def partner(t):
        return np.clip(slope*t+intercept,lo,hi)
    def above(t):
        take=(a<=t)&(b<=partner(t))
        return _r(a[take],b[take])>.01
    if above(low) or not above(high):
        return fallback
    for i in range(32):
        mid=(high+low)*.5
        if above(mid):
            high=mid
        else:
            low=mid
        if i>=2 and high-low<=1e-6:
            break
    return high,partner(high),True


def intensity(a,b,*,thresholds=None):
    """Pearson and directional Manders fractions with explicit Costes fallback status."""
    a,b=np.asarray(a,float),np.asarray(b,float)
    if a.shape!=b.shape or not np.isfinite(a).all() or not np.isfinite(b).all() or not a.size:
        raise ValueError("Use paired nonempty finite signals")
    a,b=a.ravel(),b.ravel()
    if thresholds is None:
        ta,tb,fitted=_costes(a,b)
    else:
        ta,tb=thresholds
        if not np.isfinite([ta,tb]).all():
            raise ValueError("Use finite intensity thresholds")
        fitted=None
    positive=(a>ta)&(b>tb)
    valid=a.min()>=0 and b.min()>=0
    return dict(Pearson=_r(a,b),ThresholdA=ta,ThresholdB=tb,CostesFitted=fitted,
                PearsonThresholded=_r(a[positive],b[positive]),
                M1=a[b>tb].sum()/a.sum() if valid and a.sum()>0 else np.nan,
                M2=b[a>ta].sum()/b.sum() if valid and b.sum()>0 else np.nan)


def spatial_curves(source,target,shape,pitch,radii,*,edge="translation"):
    """Calibrated XY centroid patterns on a rectangular window. Ignore Z separation explicitly."""
    x=np.asarray(source,float)[:,-2:]*pitch[-2:]
    y=np.asarray(target,float)[:,-2:]*pitch[-2:]
    r=np.asarray(radii,float)
    if (r.ndim!=1 or not r.size or not np.isfinite(r).all() or (r<=0).any() or
            (np.diff(r)<=0).any() or edge not in ("translation","none")):
        raise ValueError("Use positive increasing radii and translation or none for edge correction")
    extent=np.asarray(shape[-2:])*pitch[-2:]
    area=np.prod(extent)
    if len(x) and len(y):
        tree=cKDTree(y)
        nearest=np.sort(tree.query(x)[0])
        g=np.searchsorted(nearest,r,side="right")/len(x)
        histogram=np.zeros(len(r))
        for center in x:
            delta=y[tree.query_ball_point(center,r[-1])]-center
            distances=np.linalg.norm(delta,axis=1)
            weights=area/np.prod(extent-abs(delta),axis=1) if edge=="translation" else None
            histogram+=np.bincount(np.searchsorted(r,distances),weights=weights,minlength=len(r))[:len(r)]
        k=area*np.cumsum(histogram)/(len(x)*len(y))
    else:
        k=np.full(len(r),np.nan)
        g=np.full(len(r),np.nan if not len(x) else 0.)
    pair=np.diff(k,prepend=0)/np.diff(np.pi*r**2,prepend=0)
    return pd.DataFrame(dict(Radius=r,CrossG=g,CrossK=k,CrossL=np.sqrt(k/np.pi),PairCorrelation=pair))

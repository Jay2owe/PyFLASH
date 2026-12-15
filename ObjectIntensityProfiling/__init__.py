"""Calibrated intensity profiles of labelled objects. No viewer required."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy import ndimage as ndi

from ObjectSegmentation import measure_objects
from ObjectSegmentation import _image, _spacing

__version__="0.1.0.dev0"


@dataclass
class ProfileResult:
    profiles: pd.DataFrame
    objects: pd.DataFrame
    settings: dict

    @property
    def aggregate(self):
        return self.profiles.groupby(["Channel","Axis","Bin"],as_index=False).agg(
            Mean=("Mean","mean"),SD=("Mean","std"),Objects=("Mean","count"))

    def to_dataframe(self,table="profiles"):
        if table not in ("profiles","objects","aggregate"):
            raise ValueError("Choose profiles, objects or aggregate")
        return getattr(self,table).copy()

    def to_csv(self,path=None,*,table="profiles"):
        return self.to_dataframe(table).to_csv(path,index=False,mode="x")

    def values(self,label,channel="Signal",axis="radial"):
        frame=self.profiles
        subset=frame[(frame.Label==label)&(frame.Channel==channel)&(frame.Axis==axis)]
        if subset.empty:
            raise KeyError((label,channel,axis))
        return subset.sort_values("Bin").Mean.to_numpy(copy=True)


def _mean(values):
    return np.nanmean(values) if np.isfinite(values).any() else np.nan


def _texture(mask,image,levels,limits):
    # Symmetric pairs of adjacent labelled pixels or voxels along array axes.
    low,high=limits
    scaled=(image.astype(float)-low)/max(high-low,np.finfo(float).eps)
    q=np.clip(scaled*levels,0,levels-1).astype(int)
    pairs=np.zeros((levels,levels))
    for axis in range(mask.ndim):
        m=np.moveaxis(mask,axis,0)
        v=np.moveaxis(q,axis,0)
        good=m[:-1]&m[1:]
        np.add.at(pairs,(v[:-1][good],v[1:][good]),1)
    if not pairs.sum():
        return np.nan,np.nan,np.nan
    p=(pairs+pairs.T)/(2*pairs.sum())
    i,j=np.indices(p.shape)
    return np.sum(p*(i-j)**2),np.sum(p/(1+(i-j)**2)),np.sqrt(np.sum(p**2))


def profile(labels,intensity,*,spacing_um=None,bins=10,angular_bins=36,shells=3,
            region="object",margin=0,ring_percent=50,texture_levels=16):
    """Measure radial, shell, angular, marginal and principal-axis bin means.

    Each object's centroid is the origin. Radius is divided by the largest
    sampled radius. Angles increase clockwise on a Y-down image from positive X.
    A box includes background and neighbours. Margin is in pixels per axis.
    """
    for n in (bins,angular_bins,shells,texture_levels):
        if type(n)!=int or not 1<=n<=512:
            raise ValueError("Use 1 to 512 whole bins")
    if region not in ("object","box") or type(margin)!=int or margin<0 or (margin and region=="object"):
        raise ValueError("Choose object or box with optional nonnegative box margin")
    if not 0<=ring_percent<=100:
        raise ValueError("Use a ring threshold from 0 to 100 percent")
    result=measure_objects(labels,spacing_um=spacing_um)
    lab=result.labels
    pitch=_spacing(lab.shape,result.calibration)
    channels=intensity if hasattr(intensity,"items") else {"Signal":intensity}
    channels={key:_image(a) for key,a in channels.items()}
    if not channels or any(a.shape!=lab.shape for a in channels.values()):
        raise ValueError("Provide aligned intensity channels")
    limits={k:(float(a.min()),float(a.max())) for k,a in channels.items()}
    rows=[]
    summary=[]
    ids=result.measurements.Label.to_numpy()
    dense=np.searchsorted(ids,lab)+1
    dense[lab==0]=0
    for label,box in zip(ids,ndi.find_objects(dense,max_label=len(ids))):
        box=tuple(slice(max(0,b.start-margin),min(n,b.stop+margin)) for b,n in zip(box,lab.shape))
        mask=lab[box]==label
        inside=np.argwhere(mask)
        center=inside.mean(axis=0)
        if region=="box":
            mask=np.ones_like(mask)
        coords=(np.argwhere(mask)-center)*pitch
        radius=np.linalg.norm(coords,axis=1)
        rmax=radius.max()
        radial=radius/(rmax or 1.)
        angles=np.arctan2(coords[:,-2],coords[:,-1])%(2*np.pi)/(2*np.pi)
        axes={"radial":(radial,bins),"shell":(radial,shells),"angle":(angles,angular_bins)}
        def signed(v):
            span=np.where(v<0,-v.min(),v.max())
            return (.5+.5*v/np.maximum(span,1e-12),bins)
        covariance=(inside-center)*pitch
        vectors=np.linalg.eigh(covariance.T@covariance)[1][:,::-1]
        for i in range(lab.ndim):
            axes["XYZ"[i]]=signed(coords[:,-1-i])
            direction=vectors[:,i]
            if direction[np.argmax(abs(direction))]<0:
                direction=-direction
            axes[f"PC{i+1}"]=signed(coords@direction)
        for name,a in channels.items():
            patch=a[box]
            values=patch[mask].astype(float)
            means={}
            for axis,(v,n) in axes.items():
                index=np.clip(np.floor(v*n).astype(int),0,n-1)
                count=np.bincount(index,minlength=n)
                total=np.bincount(index,weights=values,minlength=n)
                means[axis]=np.divide(total,count,out=np.full(n,np.nan),where=count>0)
                rows.extend((label,name,axis,j,(j+.5)/n,count[j],means[axis][j]) for j in range(n))
            m=means["radial"]
            inner=_mean(m[:max(1,bins//3)])
            outer=_mean(m[min(bins-1,2*bins//3):])
            peak=(np.nanargmax(m)+.5)/bins
            angular=means["angle"]
            maximum=np.nanmax(angular)
            ring=(angular>=ring_percent*maximum/100).mean() if maximum>0 else np.nan
            summary.append((label,name,len(values),values.mean(),rmax,inner/outer if outer>0 else np.nan,
                            peak,ring,*_texture(mask,patch,texture_levels,limits[name])))
    return ProfileResult(pd.DataFrame(rows,columns=["Label","Channel","Axis","Bin","Position","Samples","Mean"]),
                         pd.DataFrame(summary,columns=["Label","Channel","Samples","Mean","Radius","CoreEdge",
                                                      "PeakRadius","RingCompleteness","Contrast","Homogeneity","Energy"]),
                         dict(spacing_um=result.calibration,bins=bins,angular_bins=angular_bins,shells=shells,
                              region=region,margin=margin,ring_percent=ring_percent,texture_levels=texture_levels,
                              ranges=limits))


def demo_data():
    labels=np.zeros((3,24,24),np.int32)
    for i in range(4):
        x,y=2+12*(i%2),2+12*(i//2)
        labels[:,y:y+8,x:x+8]=i+1
    return labels,labels*50

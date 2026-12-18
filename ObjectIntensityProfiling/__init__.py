"""Calibrated intensity profiles of labelled objects. No viewer required."""
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from scipy import ndimage as ndi

from .classes import FAMILIES, assign, principal_axes
from .texture import texture

from ObjectSegmentation import measure_objects
from ObjectSegmentation import _image, _spacing

__version__="0.1.1"


@dataclass
class ProfileResult:
    profiles: pd.DataFrame
    objects: pd.DataFrame
    settings: dict
    shell_overlap: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def aggregate(self):
        if self.profiles.empty:
            return pd.DataFrame(columns=["Channel","Axis","Bin","Mean","SD","Objects","Normalized",
                                         "NormalizedSD","NormalizedObjects"])
        return self.profiles.groupby(["Channel","Axis","Bin"],as_index=False).agg(
            Mean=("Mean","mean"),SD=("Mean","std"),Objects=("Mean","count"),
            Normalized=("Normalized","mean"),NormalizedSD=("Normalized","std"),
            NormalizedObjects=("Normalized","count"))

    def to_dataframe(self,table="profiles"):
        if table not in ("profiles","objects","aggregate","shell_overlap"):
            raise ValueError("Choose profiles, objects, aggregate or shell_overlap")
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


def _association(reference,partner,reference_threshold,partner_threshold):
    """Match the Fiji within-box calculations on the chosen sampling mask."""
    def cosine(a,b):
        denom=np.linalg.norm(a)*np.linalg.norm(b)
        return a.dot(b)/denom if denom>0 else np.nan
    def fraction(a,above):
        positive=np.maximum(a,0)
        total=positive.sum()
        return positive[above].sum()/total if total>0 else np.nan
    return (cosine(reference-reference.mean(),partner-partner.mean()),
            cosine(reference,partner),fraction(reference,partner>partner_threshold),
            fraction(partner,reference>reference_threshold))


def profile(labels,intensity,*,spacing_um=None,bins=20,angular_bins=12,shells=3,
            region="object",margin=0,ring_percent=50,texture_levels=16,
            reference=None,reference_threshold=0.,partner_threshold=0.,
            correlation=True,curve_bins=None,radial_profile=True,marginal=True,
            principal=True,angular=True,concentric=True,normalization="minmax",padding_percent=0.,
            profile_classes=False,profile_class_type="radial",profile_classes_k=4,
            glcm=None,glcm_distance=1,quantization_ranges=None,texture_classes=False,texture_classes_k=4,
            minimum_texture_voxels=64,zernike=False,zernike_degree=9):
    """Measure radial, shell, angular, marginal and principal-axis bin means.

    Each object's centroid is the origin. Radius is divided by the largest
    sampled radius. Angles increase clockwise on a Y-down image from positive X.
    A box includes background and neighbours. Margin is in pixels per axis.

    Reference defaults to the first channel. Pearson and overlap use signed
    intensities. Manders fractions sum positive intensities where the opposite
    channel exceeds its threshold. Curve bins default to the radial bin count.
    Principal axes use the reference channel to orient all measured channels.
    Set glcm=True for Fiji slice textures or False to omit them. Omitting glcm
    retains the original adjacent-voxel measurements for existing Python calls.
    """
    options=dict(profile_classes=profile_classes,profile_class_type=profile_class_type,
                 profile_classes_k=profile_classes_k,glcm=glcm,glcm_distance=glcm_distance,
                 texture_classes=texture_classes,texture_classes_k=texture_classes_k,
                 minimum_texture_voxels=minimum_texture_voxels,zernike=zernike,zernike_degree=zernike_degree)
    for key,limit in (("profile_classes_k",255),("texture_classes_k",255),("zernike_degree",20),
                      ("glcm_distance",2**31-1),("minimum_texture_voxels",2**31-1)):
        if type(options[key])!=int or not 1<=options[key]<=limit:
            raise ValueError(f"Use 1 to {limit} for {key}")
    if glcm and not 2<=texture_levels<=256:
        raise ValueError("Use 2 to 256 GLCM grey levels")
    if profile_classes:
        if profile_class_type not in FAMILIES:
            raise ValueError("Choose a supported profile class curve")
        available=dict(radial_profile=radial_profile,concentric=concentric,angular=angular,
                       principal=principal,marginal=marginal)
        if not available[FAMILIES[profile_class_type][1]]:
            raise ValueError(f"Enable the {profile_class_type} profile before classifying it")
    if normalization not in ("minmax","mean","zscore"):
        raise ValueError("Choose minmax, mean or zscore for profile normalization")
    if not np.isfinite(padding_percent) or padding_percent<0 or (padding_percent and (region!="box" or margin)):
        raise ValueError("Use percentage padding on a bounding box without a pixel margin")
    if curve_bins is None:
        curve_bins=bins
    for n in (bins,angular_bins,shells,texture_levels,curve_bins):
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
    reference=next(iter(channels)) if reference is None else reference
    if reference not in channels:
        raise ValueError("Choose a correlation reference from the selected raw channels")
    if not all(np.isfinite(v) for v in (reference_threshold,partner_threshold)):
        raise ValueError("Use finite reference and partner thresholds")
    enabled={"radial":radial_profile,"shell":concentric,"angle":angular}
    axes_columns=["Label","Channel","Axis","Bin","Position","Samples","Mean","Normalized"]
    limits={k:(float(a.min()),float(a.max())) for k,a in channels.items()}
    for name,bounds in (quantization_ranges or {}).items():
        if name not in channels or len(bounds)!=2 or not np.isfinite(bounds).all() or bounds[0]>bounds[1]:
            raise ValueError("Choose a finite quantization range for each selected channel")
        limits[name]=tuple(map(float,bounds))
    rows=[]
    overlaps=[]
    summary=[]
    details=[]
    ids=result.measurements.Label.to_numpy()
    dense=np.searchsorted(ids,lab)+1
    dense[lab==0]=0
    # The seeded Java classifier sees labels in first-voxel order (Z, Y, X).
    labels_seen,first=np.unique(dense,return_index=True)
    boxes=ndi.find_objects(dense,max_label=len(ids))
    for number in labels_seen[first.argsort()]:
        if number==0:
            continue
        label,box=ids[number-1],boxes[number-1]
        tight=box
        pads=[margin or int(min(n,padding_percent/100*(b.stop-b.start))+.5)
              for b,n in zip(box,lab.shape)]
        box=tuple(slice(max(0,b.start-pad),min(n,b.stop+pad)) for b,n,pad in zip(box,lab.shape,pads))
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
            return (.5+.5*v/np.maximum(span,1e-12),curve_bins)
        ref=channels[reference][box][mask].astype(float)
        for i in range(lab.ndim):
            axes["XYZ"[i]]=signed(coords[:,-1-i])
        flips=set()
        shape={}
        if principal:
            eigen,vectors=principal_axes((inside-center)*pitch)
            shape["Elongation"]=np.sqrt(eigen[0]/eigen[1]) if eigen[1]>1e-12 else np.nan
            shape["Flatness"]=np.sqrt(eigen[1]/eigen[2]) if eigen[2]>1e-12 else np.nan
            for i,direction in enumerate(vectors.T):
                axis=f"PC{i+1}"
                # Preserve the XYZ sum order for zero-skew references at roundoff.
                projection=sum(coords[:,j]*direction[j] for j in reversed(range(lab.ndim)))
                normalized=projection/max(1e-9,np.abs(projection).max())
                axes[axis]=(.5+.5*normalized,curve_bins)
                if np.cumsum(ref*projection)[-1]<0:
                    flips.add(axis)
                if i==0:
                    major=-normalized if axis in flips else normalized
        for name,a in channels.items():
            patch=a[box]
            values=patch[mask].astype(float)
            low,high,avg=values.min(),values.max(),values.mean()
            if normalization=="mean":
                origin=0.
                divisor=avg if abs(avg)>1e-12*max(abs(low),abs(high)) else np.nan
            elif normalization=="zscore":
                origin,divisor=avg,values.std()
            else:
                origin,divisor=low,high-low
            means={}
            for axis,(v,n) in axes.items():
                index=np.clip(np.floor(v*n).astype(int),0,n-1)
                count=np.bincount(index,minlength=n)
                total=np.bincount(index,weights=values,minlength=n)
                if axis in flips:
                    total,count=total[::-1],count[::-1]
                means[axis]=np.divide(total,count,out=np.full(n,np.nan),where=count>0)
                if not enabled.get(axis,principal if axis.startswith("PC") else marginal):
                    continue
                norm=(means[axis]-origin)/divisor if divisor!=0 else np.where(count>0,0.,np.nan)
                rows.extend((label,name,axis,j,(j+.5)/n,count[j],means[axis][j],norm[j]) for j in range(n))
                if axis=="shell":
                    # Fiji measures the signed overlap coefficient independently of Pearson output.
                    cross=np.bincount(index,weights=ref*values,minlength=n)
                    scale=np.sqrt(np.bincount(index,weights=ref*ref,minlength=n)*
                                  np.bincount(index,weights=values*values,minlength=n))
                    overlap=np.divide(cross,scale,out=np.full(n,np.nan),where=scale>0)
                    overlaps.extend((label,name,reference,j,(j+.5)/n,count[j],overlap[j])
                                for j in range(n))
            m=means["radial"]
            inner=_mean(m[:max(1,bins//3)])
            outer=_mean(m[min(bins-1,2*bins//3):])
            peak=(np.nanargmax(m)+.5)/bins
            sectors=means["angle"]
            maximum=np.nanmax(sectors)
            ring=(sectors>=ring_percent*maximum/100).mean() if maximum>0 else np.nan
            coloc=(_association(ref,values,reference_threshold,partner_threshold) if correlation else ())
            legacy=_texture(mask,patch,texture_levels,limits[name]) if glcm is None else ()
            summary.append((label,name,len(values),values.mean(),rmax,inner/outer if outer>0 else np.nan,
                            peak,ring,*legacy,*coloc))
            detail=dict(shape)
            if principal:
                detail["PCMajorPolarity"]=values@major/values.sum() if values.sum()>0 else np.nan
            if glcm or texture_classes or zernike:
                detail.update(texture(lab[tight]==label,a[tight],limits[name],
                                      dict(options,texture_levels=texture_levels)))
            details.append(detail)
    columns=["Label","Channel","Samples","Mean","Radius","CoreEdge","PeakRadius","RingCompleteness"]
    if glcm is None:
        columns.extend(["Contrast","Homogeneity","Energy"])
    if correlation:
        columns.extend(["Pearson","Overlap","MandersM1","MandersM2"])
    metrics=pd.DataFrame(summary,columns=columns)
    if not radial_profile:
        metrics=metrics.drop(columns=["CoreEdge","PeakRadius"])
    if not angular:
        metrics=metrics.drop(columns=["RingCompleteness"])
    if correlation:
        metrics["Reference"]=reference
    metrics=pd.concat([metrics,pd.DataFrame(details)],axis=1)
    profiles=pd.DataFrame(rows,columns=axes_columns)
    assign(metrics,profiles,options)
    return ProfileResult(profiles,metrics,
                         dict(spacing_um=result.calibration,bins=bins,angular_bins=angular_bins,shells=shells,
                              region=region,margin=margin,ring_percent=ring_percent,texture_levels=texture_levels,
                              reference=reference,reference_threshold=reference_threshold,
                              partner_threshold=partner_threshold,correlation=correlation,
                              normalization=normalization,padding_percent=padding_percent,
                              curve_bins=curve_bins,radial_profile=radial_profile,marginal=marginal,
                              principal=principal,angular=angular,concentric=concentric,ranges=limits,**options),
                         pd.DataFrame(overlaps,columns=["Label","Channel","Reference","Bin","Position","Samples","Overlap"]))


def demo_data():
    labels=np.zeros((3,24,24),np.int32)
    for i in range(4):
        x,y=2+12*(i%2),2+12*(i//2)
        labels[:,y:y+8,x:x+8]=i+1
    return labels,labels*50

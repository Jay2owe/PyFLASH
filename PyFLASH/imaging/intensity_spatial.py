"""FLASH spatial intensity measurements on calibrated planes and volumes."""
from pathlib import Path
import math
import re

import numpy as np
from scipy import ndimage as ndi
from scipy.special import entr, ndtr

SINGLE = ("patchiness","hotspots","nullmodel","granularity","depth","anisotropy",
          "periodicity","glcm","textureclass","scaledivergence")
PAIRED = ("crosscorr","crossmark","mi","distance_shell")
VOLUME = ("anisotropy_3d","crossmark_3d","distance_shell_3d")
MODES = {"perSliceAnalyses":"Per-Slice","mipAnalyses":"MIP","native3dAnalyses":"3D"}
RECOMMENDED = dict(perSliceAnalyses=["nullmodel","glcm"],mipAnalyses=["patchiness","glcm"],native3dAnalyses=[])
DEFAULTS = dict(shellWidthUm=10.,shellCount=5,tileScalesUm=[50.,100.,250.],
                granularityScalesUm=[2.,4.,8.,16.,32.,64.],depthBinWidthUm=10.,rimDepthUm=10.,
                textureClassCount=4,permutations=199,costesPermutations=199,seed=1)
NAN = float("nan")


def spatial_settings(settings):
    """Read both legacy FLASH presets and the independent mode lists."""
    raw=settings or {}
    raw=raw.get("config",raw)
    cfg={}
    for name,default in DEFAULTS.items():
        value=raw.get(name,default)
        if isinstance(default,list):
            value=[float(x) for x in value]
            if not value or not all(math.isfinite(x) and x>0 for x in value):
                raise ValueError("Enter positive, finite scales.")
        else:
            value=type(default)(value)
            minimum=0 if name in ("permutations","costesPermutations") else 1
            if not math.isfinite(value) or (name!="seed" and (value<minimum if isinstance(default,int) else value<=0)):
                raise ValueError(f"Check {name}.")
            if name=="seed" and not -(2**63)<=value<2**63:
                raise ValueError("Enter a signed 64-bit integer seed.")
        cfg[name]=value
    if any(key in raw for key in MODES):
        selections=raw
    elif "analyses" in raw:
        flat=raw["analyses"]
        mip=raw.get("mip",raw.get("sourceMode")=="mip")
        selections={"mipAnalyses" if mip else "perSliceAnalyses":flat,
                    "native3dAnalyses":flat if raw.get("native3d") else []}
    else:
        selections=RECOMMENDED
    for key in MODES:
        available=VOLUME if key=="native3dAnalyses" else SINGLE+PAIRED
        cfg[key]=[k for k in available if k in selections.get(key,[])]
    analyses=list(dict.fromkeys(k for group in MODES for k in cfg[group]))
    mip=bool(cfg["mipAnalyses"])
    cfg.update(enabled=bool(raw.get("enabled",True) and analyses),analyses=analyses,
               overlays=bool(raw.get("overlays",False)),mip=mip,native3d=bool(cfg["native3dAnalyses"]),
               sourceMode="mip" if mip and not cfg["perSliceAnalyses"] else "full_stack",
               failurePolicy="SKIP_FAILED_ANALYSIS")
    return cfg


def _token(value):
    return f"{value:.6f}".rstrip("0").rstrip(".").replace(".","p")


def _mean(x):
    return x.mean() if x.size else NAN


def _slope(x,y):
    if len(x)<2:
        return NAN
    dx=np.asarray(x)-np.mean(x)
    return (dx*y).sum()/(dx*dx).sum() if dx.any() else NAN


def _bins(indices,values):
    counts=np.bincount(indices)
    total=np.bincount(indices,weights=values)
    return np.divide(total,counts,out=np.full(counts.shape,NAN),where=counts>0),counts


def _tiles(image,valid,size):
    y,x=np.nonzero(valid)
    width=math.ceil(image.shape[1]/size[1])
    height=math.ceil(image.shape[0]/size[0])
    means,counts=_bins(y//size[0]*width+x//size[1],image[valid])
    return np.pad(means,(0,width*height-len(means)),constant_values=NAN).reshape(height,width),counts[counts>0]


def _pixels(scale,spacing):
    return tuple(max(1,int(scale/d+.5)) for d in spacing)


def _patchiness(image,valid,spacing,cfg):
    x=np.sort(image[valid])
    n=len(x)
    gini=NAN
    if n and x[0]>=0:
        gini=max(0,2*(np.arange(1,n+1)*x).sum()/(n*x.sum())-(n+1)/n) if x.sum() else 0.
    out={"PatchinessGini":gini}
    for scale in cfg["tileScalesUm"]:
        tile,_=_tiles(image,valid,_pixels(scale,spacing))
        values=tile[np.isfinite(tile)]
        cv=values.std()/values.mean() if _mean(values)>0 else NAN
        out["PatchinessCV"+_token(scale)]=cv
        out["Lacunarity"+_token(scale)]=cv*cv
    return out


def _seed(base,*fields):
    """FLASH hashes the UTF-16 context fields and retains 53 exactly representable bits."""
    mask=(1<<64)-1
    value=0xcbf29ce484222325
    pieces=[(int(base)&mask).to_bytes(8,"little")]
    for field in fields:
        encoded=str(field).encode("utf-16le")
        pieces.extend(((len(encoded)//2).to_bytes(8,"little"),encoded))
    for byte in b"".join(pieces):
        value=((value^byte)*0x100000001b3)&mask
    for multiplier in (0xff51afd7ed558ccd,0xc4ceb9fe1a85ec53):
        value=((value^(value>>33))*multiplier)&mask
    return (value^(value>>33))&((1<<53)-1)


def _java_shuffle(seed):
    """Fisher-Yates using java.util.Random's bounded integer sequence."""
    state=(seed^0x5deece66d)&((1<<48)-1)
    def shuffle(shuffled):
        nonlocal state
        for bound in range(len(shuffled),1,-1):
            while True:
                state=(state*0x5deece66d+11)&((1<<48)-1)
                sample=state>>17
                if bound&(bound-1)==0:
                    target=(bound*sample)>>31
                    break
                target=sample%bound
                if sample-target+bound-1<1<<31:
                    break
            shuffled[bound-1],shuffled[target]=shuffled[target],shuffled[bound-1]
    return shuffle


def _permutations(values,seed,n):
    shuffle=_java_shuffle(seed)
    shuffled=values.tolist()
    for _ in range(n):
        shuffle(shuffled)
        yield np.asarray(shuffled)


def _hotspots(image,valid,spacing,cfg):
    size=tuple(max(math.ceil(n/64),m) for n,m in zip(image.shape,_pixels(2,spacing)))
    tile,counts=_tiles(image,valid,size)
    keep=np.isfinite(tile)
    x=tile[keep]
    n=len(x)
    out=dict(HotspotFraction=NAN,HotspotMoransI=NAN,HotspotP=NAN,HotspotSeed=NAN)
    if n<4:
        return out
    if not x.std():
        return dict(HotspotFraction=0.,HotspotMoransI=0.,HotspotP=1.,HotspotSeed=NAN)
    kernel=np.ones((3,3))
    kernel[1,1]=0
    degree=ndi.convolve(keep.astype(float),kernel,mode="constant")[keep]
    if not degree.sum():
        return out
    def scores(z):
        grid=np.zeros(tile.shape)
        grid[keep]=z
        product=z*ndi.convolve(grid,kernel,mode="constant")[keep]
        return product/np.maximum(degree,1),product.sum()/degree.sum()
    z=(x-x.mean())/x.std()
    local,observed=scores(z)
    times=cfg["permutations"]
    hits=np.zeros(n)
    total=0
    for shuffled in _permutations(z,_seed(cfg["seed"],"local")^0x5deece66d,times):
        hits+=scores(shuffled)[0]>=local
    for shuffled in _permutations(z,_seed(cfg["seed"],"global"),times):
        total+=scores(shuffled)[1]>=observed
    hot=(z>0)&(local>0)&((hits+1)/(times+1)<=.05)
    return dict(HotspotFraction=counts[hot].sum()/counts.sum(),HotspotMoransI=observed,
                HotspotP=(total+1)/(times+1) if times else NAN,HotspotSeed=cfg["seed"] if times else NAN)


def _nullmodel(image,valid,spacing,cfg):
    x=image[valid]
    if x.size<2 or x.mean()<=0:
        return dict(NullModelP=NAN,NullModelZ=NAN,NullModelPass=NAN)
    z=(x.var(ddof=1)/x.mean()-1)*math.sqrt((len(x)-1)/2)
    p=2*ndtr(-abs(z))
    return dict(NullModelP=p,NullModelZ=z,NullModelPass=float(p>=.05))


def _depth(image,valid,spacing,cfg):
    depth=ndi.distance_transform_edt(np.pad(valid,1),sampling=spacing)[1:-1,1:-1][valid]-.5*min(spacing)
    width=cfg["depthBinWidthUm"]
    x=image[valid]
    # Compress occupied bins so that fine physical bin widths do not require huge arrays.
    ids,inverse=np.unique(np.floor(depth/width),return_inverse=True)
    means,_=_bins(inverse.ravel(),x)
    by_id=dict(zip(ids,means))
    rim=depth<=cfg["rimDepthUm"]
    edge,core=_mean(x[rim]),_mean(x[~rim])
    out=dict(DepthSlope=_slope(depth,x),DepthPeak_um=(ids[np.argmax(means)]+.5)*width if len(ids) else NAN,
             RimCoreRatio=edge/core if core>0 else NAN,EdgeCouplingIdx=(edge-core)/x.mean() if _mean(x)>0 else NAN)
    for i in range(3):
        out["DepthBin"+_token(i*width)+"to"+_token((i+1)*width)]=by_id.get(i,NAN)
    return out


def _shift(image,other,valid,dy,dx,step=1):
    h,w=image.shape
    y,x=max(0,-dy),max(0,-dx)
    yy,xx=min(h,h-dy),min(w,w-dx)
    if yy<=y or xx<=x:
        return np.empty(0),np.empty(0)
    a=np.s_[y:yy:step,x:xx:step]
    b=np.s_[y+dy:yy+dy:step,x+dx:xx+dx:step]
    inside=valid[a]&valid[b]
    return image[a][inside],other[b][inside]


def _pearson(x,y):
    if x.size<2:
        return NAN
    dx,dy=x-x.mean(),y-y.mean()
    norm=np.sqrt((dx*dx).sum()*(dy*dy).sum())
    return (dx*dy).sum()/norm if norm else NAN


def _haar(image,valid,h,w):
    # Compare neighboring rectangular means at half-block steps.
    if h>=image.shape[0] and w>=image.shape[1]:
        return 0.
    def integral(x):
        return np.pad(x.cumsum(0).cumsum(1),((1,0),(1,0)))
    total=integral(np.where(valid,image,0.))
    counts=integral(valid)
    y=np.arange(0,image.shape[0],max(1,h//2))[:,None]
    x=np.arange(0,image.shape[1],max(1,w//2))[None,:]
    def block(a,b):
        iy=np.minimum(a,image.shape[0])
        ix=np.minimum(b,image.shape[1])
        ey=np.minimum(a+h,image.shape[0])
        ex=np.minimum(b+w,image.shape[1])
        def area(t):
            return t[ey,ex]-t[iy,ex]-t[ey,ix]+t[iy,ix]
        n=area(counts)
        return np.divide(area(total),n,out=np.full(n.shape,NAN),where=n>0)
    center=block(y,x)
    delta=np.stack((center-block(y+h,x),center-block(y,x+w)))
    return np.nanmean(delta**2)/image[valid].var() if np.isfinite(delta).any() else 0.


def _granularity(image,valid,spacing,cfg):
    scales=cfg["granularityScalesUm"]
    sizes=[_pixels(s,spacing) for s in scales]
    energies=[]
    for h,w in sizes:
        corr=np.array([_pearson(*_shift(image,image,valid,y,x)) for y,x in ((h,0),(0,w))])
        energies.append(max(0.,-_mean(corr[np.isfinite(corr)])))
    if not sum(energies) and valid.any() and image[valid].var():
        energies=[_haar(image,valid,h,w) for h,w in sizes]
    if valid.sum()<4:
        energies=[NAN]*len(scales)
    out={"GranularityEnergy"+_token(s):v for s,v in zip(scales,energies)}
    out["GranularityPeak_um"]=scales[np.argmax(energies)] if sum(energies)>0 else NAN
    out["GranularityCentroid_um"]=np.average(scales,weights=energies) if sum(energies)>0 else NAN
    return out


def _levels(x):
    span=np.ptp(x)
    if not span:
        return np.zeros_like(x,dtype=int)
    return np.minimum(31,(32*(x-x.min())/span).astype(int))


def _glcm(image,valid,spacing,cfg):
    names=["GLCMContrast","GLCMEntropy","GLCMHomogeneity","GLCMASM","GLCMCorrelation"]
    if valid.sum()<2 or min(image.shape)<2:
        return dict.fromkeys(names,NAN)
    levels=np.zeros_like(image,dtype=int)
    levels[valid]=_levels(image[valid])
    matrix=np.zeros(1024)
    for dy,dx in [(0,1),(1,0),(1,1),(1,-1)]:
        x,y=_shift(levels,levels,valid,dy,dx)
        matrix+=np.bincount(32*x+y,minlength=1024)
    if not matrix.sum():
        return dict.fromkeys(names,NAN)
    matrix=matrix.reshape(32,32)
    p=(matrix+matrix.T)/(2*matrix.sum())
    i,j=np.indices(p.shape)
    mean=(i*p).sum()
    var=((i-mean)**2*p).sum()
    return dict(GLCMContrast=((i-j)**2*p).sum(),GLCMEntropy=entr(p).sum()/np.log(1024),
                GLCMHomogeneity=(p/(1+abs(i-j))).sum(),GLCMASM=(p*p).sum(),
                GLCMCorrelation=((i-mean)*(j-mean)*p).sum()/var if var else 1.)


def _periodicity(image,valid,spacing,cfg):
    out=dict(PeriodicityWavelength_um=NAN,PeriodicityAngle_deg=NAN,
             PeriodicityStripiness=NAN,PeriodicityPeakPower=NAN)
    if valid.sum()<8 or min(image.shape)<4:
        return out
    h,w=image.shape
    centered=np.where(valid,image-image[valid].mean(),0.)
    power=abs(np.fft.fft2(centered*np.outer(np.hanning(h),np.hanning(w))))**2
    y,x=np.indices((h,w))
    y[y>h//2]-=h
    x[x>w//2]-=w
    half=(y>0)|((y==0)&(x>0))
    values=power[half]
    if not values.sum():
        out.update(PeriodicityPeakPower=0.,PeriodicityStripiness=0.)
        return out
    index=values.argmax()
    fy,fx=y[half][index]/(h*spacing[0]),x[half][index]/(w*spacing[1])
    subset=values[:h*w//2]
    return dict(PeriodicityWavelength_um=1/np.hypot(fx,fy),
                PeriodicityAngle_deg=(90-np.degrees(np.arctan2(fy,fx)))%180,
                PeriodicityStripiness=values[index]/np.median(subset[subset>0]),
                PeriodicityPeakPower=values[index]/values.sum())


def _scaledivergence(image,valid,spacing,cfg):
    out=dict(MultifractalDeltaAlpha=NAN,MultifractalAsymmetry=NAN)
    if valid.sum()<4:
        return out
    mass=np.where(valid,image-min(0.,image[valid].min()),0.)
    if not mass.sum():
        return out
    xs,ys=[],[]
    scale=1
    while scale<=min(image.shape)//2:
        cells=np.add.reduceat(np.add.reduceat(mass,np.arange(0,image.shape[0],scale),0),
                              np.arange(0,image.shape[1],scale),1)
        p=np.maximum(1e-12,cells[cells>0]/mass.sum())
        xs.append(np.log(scale))
        ys.append([np.average(np.log(p),weights=p**q) for q in (-2,0,2)])
        scale*=2
    if len(xs)<2:
        return out
    left,center,right=(_slope(xs,col) for col in np.array(ys).T)
    delta=abs(left-right)
    return dict(MultifractalDeltaAlpha=delta,
                MultifractalAsymmetry=np.clip((left+right-2*center)/delta,-1,1) if delta>1e-12 else 0.)


def _gradient(image,spacing):
    return tuple(ndi.correlate1d(image,[-.5,0,.5],axis=i,mode="mirror")/step
                 for i,step in enumerate(spacing))


def _smooth(image,sigma):
    """ImgLib2 Gauss3 uses a three-sigma kernel with a quadratic taper at its ends."""
    result=image.astype(np.float32)
    for axis in (1,0):
        width=sigma[axis]
        n=max(2,int(3*width+.5)+1)
        radii=np.arange(n)
        half=np.exp(-.5*(radii/width)**2)
        tails=half/(n-radii)**2
        cut=n-1
        while cut>n//2 and tails[cut-1]<tails[cut]:
            cut-=1
        half[cut+1:]=tails[cut]*(n-radii[cut+1:])**2
        weights=np.r_[half[:0:-1],half]
        result=ndi.correlate1d(result,weights/weights.sum(),axis=axis,mode="mirror")
    return result.astype(float)


def _textureclass(image,valid,spacing,cfg):
    k=cfg["textureClassCount"]
    names=[f"TextureClass{i+1}_fraction" for i in range(k)]
    n=valid.sum()
    if not n or min(image.shape)<2:
        return dict.fromkeys(names,NAN)
    raw=np.where(valid,image,image[valid].mean())
    small,large=(_smooth(raw,(s,s)) for s in (1,3))
    gradient=np.hypot(*_gradient(small,spacing))
    features=np.stack([raw,small-large,gradient,abs(raw-small)],axis=-1)[valid]
    features=(features-features.mean(0))/np.maximum(features.std(0),1e-12)*[6,.35,.35,.35]
    order=np.argsort(features[:,0],kind="stable")
    k=min(n,k)
    centers=features[order[((np.arange(k)+.5)*n/k).astype(int)]]
    labels=np.full(n,-1)
    for _ in range(30):
        best=np.full(n,np.inf)
        assignment=np.zeros(n,int)
        for i,center in enumerate(centers):
            dist=((features-center)**2).sum(1)
            closer=dist<best
            assignment[closer]=i
            best[closer]=dist[closer]
        if np.array_equal(labels,assignment):
            break
        labels=assignment
        for i in range(k):
            if np.any(labels==i):
                centers[i]=features[labels==i].mean(0)
    fractions=np.bincount(labels,minlength=k)[np.argsort(centers[:,0],kind="stable")]/n
    return dict(zip(names,np.pad(fractions,(0,len(names)-k))))


def _anisotropy(image,valid,spacing,cfg):
    volume=image.ndim==3
    prefix="Anisotropy3D" if volume else "Anisotropy"
    missing={prefix+k:NAN for k in ("Coherency","Angle_deg","Entropy")}
    if valid.sum()<2:
        return missing
    raw=np.where(valid,image,image[valid].mean())
    eps=max(1e-12,np.abs(image[valid]).mean()**2*1e-12)
    if volume:
        gradients=np.stack([np.gradient(raw,d,axis=i) if image.shape[i]>1 else np.zeros_like(raw)
                            for i,d in enumerate(spacing)],axis=0)[:,valid]
        eigen,vectors=np.linalg.eigh(gradients@gradients.T)
        if eigen.sum()<=eps:
            return missing
        coherency=(eigen[-1]-eigen[-2])/eigen.sum()
        _,vy,vx=vectors[:,-1]
        angle=(np.arctan2(vy,vx)+np.pi/2)%np.pi if np.hypot(vx,vy)>eps else NAN
        _,dy,dx=gradients
        good=np.hypot(dx,dy)>eps
        angles=(np.arctan2(dy[good],dx[good])+np.pi/2)%np.pi
    else:
        dy,dx=_gradient(raw,spacing)
        sigma=np.maximum(.5,2/np.array(spacing))
        xx,yy,xy=(_smooth(a,sigma) for a in (dx*dx,dy*dy,dx*dy))
        trace=xx+yy
        use=valid&(trace>=eps)
        if not use.any():
            return missing
        coherency=np.mean(np.hypot(xx[use]-yy[use],2*xy[use])/trace[use])
        angles=(.5*np.arctan2(2*xy[use],yy[use]-xx[use]))%np.pi
        weights=np.maximum(0,image[use])
        angle=(.5*np.angle(np.average(np.exp(2j*angles),weights=weights if weights.any() else None)))%np.pi
    hist=np.histogram(angles,bins=18,range=(0,np.pi))[0]
    entropy=entr(hist/hist.sum()).sum()/np.log(18) if hist.sum() else NAN
    return {prefix+"Coherency":coherency,prefix+"Angle_deg":np.degrees(angle)%180,prefix+"Entropy":entropy}


_SAME=dict(patchiness=_patchiness,hotspots=_hotspots,nullmodel=_nullmodel,depth=_depth,
           anisotropy=_anisotropy,anisotropy_3d=_anisotropy,periodicity=_periodicity,
           textureclass=_textureclass,glcm=_glcm,granularity=_granularity,scaledivergence=_scaledivergence)


def _mi(a,b):
    if a.size<4:
        return NAN
    joint=np.bincount(_levels(a)*32+_levels(b),minlength=1024).reshape(32,32)/a.size
    h=entr(joint.sum(0)).sum()+entr(joint.sum(1)).sum()
    return np.clip(2*(h-entr(joint).sum())/h,0.,1.) if h else 0.


def _shifted_pair(image,other,valid,spacing,keys):
    out={}
    correlation=bool(keys.intersection(("crosscorr","crossmark")))
    if correlation:
        out.update(Pearson=NAN,CCFPeakDist_um=NAN,CCFPeakAmp=NAN)
    if "mi" in keys:
        out.update(NMI=NAN,MIPeakRadius_um=NAN,MIPeakStrength=NAN)
    limit=min(12,min(image.shape)//4)
    products=np.zeros(limit+1)
    counts=np.zeros(limit+1)
    step=max(1,math.ceil(math.sqrt(valid.sum()/32768)))
    for dy in range(-limit,limit+1):
        for dx in range(-limit,limit+1):
            a,b=_shift(image,other,valid,dy,dx,step)
            distance=math.hypot(dy*spacing[0],dx*spacing[1])
            if correlation:
                r=_pearson(a,b)
                if not (dy or dx):
                    out["Pearson"]=r
                if np.isfinite(r) and (np.isnan(out["CCFPeakAmp"]) or r>out["CCFPeakAmp"]):
                    out.update(CCFPeakAmp=r,CCFPeakDist_um=distance)
            if "mi" in keys:
                score=_mi(a,b)
                if not (dy or dx):
                    out["NMI"]=score
                if np.isfinite(score) and (np.isnan(out["MIPeakStrength"]) or score>out["MIPeakStrength"]):
                    out.update(MIPeakStrength=score,MIPeakRadius_um=distance)
            if "crossmark" in keys:
                radius=int(math.hypot(dy,dx)+.5)
                if radius<=limit:
                    products[radius]+=(a*b).sum()
                    counts[radius]+=len(a)
    if "crossmark" in keys:
        baseline=_mean(image[valid])*_mean(other[valid])
        out.update(MarkCorrRadius_um=NAN,MarkCorrStrength=NAN)
        if baseline>0 and counts.any():
            scores=products/np.maximum(1,counts)/baseline
            out.update(MarkCorrRadius_um=scores.argmax()*np.mean(spacing),MarkCorrStrength=scores.max())
    return out


def _costes_randomization(image,other,valid,cfg):
    times=min(cfg["costesPermutations"],199)
    if not times or valid.sum()>262144 or not valid.any():
        return NAN,NAN
    observed=_pearson(image[valid],other[valid])
    if not np.isfinite(observed):
        return NAN,NAN
    # Coloc 2 shuffles blocks the size of the point spread function and smooths
    # each surrogate before forming the reference distribution of correlations.
    size=3
    counts=tuple(math.ceil(n/size) for n in image.shape)
    expanded=tuple(n*size for n in counts)
    padded=np.pad(np.where(valid,image,0.),[(0,b-a) for a,b in zip(image.shape,expanded)],mode="reflect")
    dims=tuple(v for n in counts for v in (n,size))
    order=tuple(range(0,len(dims),2))+tuple(range(1,len(dims),2))
    blocks=padded.reshape(dims).transpose(order).reshape(math.prod(counts),-1)
    crop=tuple(slice(n) for n in image.shape)
    results=[]
    for shuffled_index in _permutations(np.arange(len(blocks)),cfg["seed"],times):
        sample=blocks[shuffled_index].reshape(counts+(size,)*image.ndim)
        shuffled=sample.transpose(np.argsort(order)).reshape(expanded)[crop]
        smoothed=ndi.gaussian_filter(shuffled.astype(np.float32),size,mode="mirror",truncate=3.)
        value=_pearson(smoothed[valid],other[valid])
        if np.isfinite(value):
            results.append(value)
    if len(results)<2 or not np.std(results):
        return NAN,cfg["seed"]
    return ndtr((observed-np.mean(results))/np.std(results,ddof=1)),cfg["seed"]


def _thresholds(a,b):
    """Orthogonal regression and descending Costes thresholds as in Coloc 2."""
    dx,dy=a-a.mean(),b-b.mean()
    # Coloc 2 consumes the first pair when determining pixel type, then
    # accumulates squared deviations using the means of the full sample.
    def variance(delta):
        return np.cumsum(delta[1:]**2)[-1]/(delta.size-2)
    vx,vy=variance(dx),variance(dy)
    twice_cov=variance(a+b-(a.mean()+b.mean()))-(vx+vy)
    if not twice_cov:
        return 0.,0.
    difference=vy-vx
    slope=(difference+math.sqrt(difference**2+twice_cov**2))/twice_cov
    intercept=b.mean()-slope*a.mean()
    x_axis=abs(slope)<1
    start=a.max() if x_axis else b.max()
    previous=1.
    for step in range(max(1,int(start))):
        threshold=start-step
        x=threshold if x_axis else (threshold-intercept)/slope
        y=slope*threshold+intercept if x_axis else threshold
        ta,tb=math.floor(x+.5),math.floor(y+.5)
        under=(a<ta)|(b<tb)
        r=_pearson(a[under],b[under])
        if r<.0001 or r>previous or not np.isfinite(r):
            break
        previous=r
    return ta,tb


def _coloc(image,other,valid,cfg,binarized=False):
    suffix="3D" if image.ndim==3 else ""
    if valid.sum()<3:
        names=["CostesP","CostesSeed","MandersM1","MandersM2"]
        if not binarized:
            names.extend(["Pearson","CostesTa","CostesTb"])
        return {key+suffix:NAN for key in names}
    a,b=image[valid],other[valid]
    ta,tb=(0.,0.) if binarized else _thresholds(a,b)
    p,seed=_costes_randomization(image,other,valid,cfg)
    def manders(source,partner,threshold):
        keep=(partner>0)&(partner>=threshold)
        return source[keep].sum()/source.sum() if source.sum() else NAN
    out=dict(CostesP=p,CostesSeed=seed,MandersM1=manders(a,b,tb),MandersM2=manders(b,a,ta))
    if not binarized:
        out.update(Pearson=_pearson(a,b),CostesTa=ta,CostesTb=tb)
    return {k+suffix:v for k,v in out.items()}


def _shells(image,mask,valid,spacing,cfg):
    width,count=cfg["shellWidthUm"],cfg["shellCount"]
    prefix="DistShell3D" if image.ndim==3 else "DistShell"
    target=valid&mask
    out={}
    if target.any():
        distances=ndi.distance_transform_edt(~target,sampling=spacing)
        sample=valid&(distances<width*count)
        means,_=_bins(np.floor(distances[sample]/width).astype(int),image[sample])
    else:
        means=np.empty(0)
    for i in range(count):
        key=prefix+_token(i*width)+"to"+_token((i+1)*width)
        out[key]=means[i] if i<len(means) else NAN
    selected=np.flatnonzero(np.isfinite(means))
    out[prefix+"Slope"]=_slope((selected+.5)*width,means[selected])
    out[prefix+"AUC"]=means[selected].sum()*width if selected.size else NAN
    return out


def _overlay(directory,name,mode,z,image,valid,mask,spacing,cfg,keys):
    from PIL import Image
    if image.ndim==3:
        image=np.where(valid,image,-np.inf).max(0)
        valid=valid.any(0)
        mask=mask.any(0) if mask is not None else None
    gray=np.zeros(image.shape,dtype=np.uint8)
    if valid.any():
        data=image[valid]
        gray[valid]=40+180*(data-data.min())/(np.ptp(data) or 1.)
    rgb=np.repeat(gray[...,None],3,axis=2)
    if "patchiness" in keys and valid.any():
        y,x=np.nonzero(valid)
        dy,dx=_pixels(cfg["tileScalesUm"][0],spacing[-2:])
        edge=((y-y.min())%dy==0)|((x-x.min())%dx==0)
        rgb[y[edge],x[edge]]=(74,191,225)
    if mask is not None:
        rgb[mask&valid&~ndi.binary_erosion(mask)]=(248,176,54)
    rgb[valid&~ndi.binary_erosion(valid)]=(72,228,158)
    directory=Path(directory)
    directory.mkdir(exist_ok=True,parents=True)
    filename=re.sub(r"[^\w.-]","_",name)+f"_{mode}_z{z:03d}.png"
    with (directory/filename).open("xb") as stream:
        Image.fromarray(rgb).save(stream,format="PNG")


def _measure_row(row,source,images,foreground,shells,region,spacing,keys,cfg,image_id,roi_label):
    output_mode={"Per-Slice":"BASE","MIP":"MIP","3D":"NATIVE_3D"}[row["Mode"]]
    def seeded(binary,partner=None):
        prefix=("costes","3d" if output_mode=="NATIVE_3D" else "2d") if partner else ("hotspot",)
        channels=(source,partner) if partner else (source,)
        seed=_seed(cfg["seed"],*prefix,image_id,*channels,roi_label,row["z"] or 1,output_mode,
                   "binarized" if binary else "raw")
        return dict(cfg,seed=seed)
    raw=images[source]
    masked=foreground.get(source)
    valid=region&np.isfinite(raw)
    errors=[]
    for key in keys:
        if key not in _SAME:
            continue
        for binary in (False,True):
            if binary and (masked is None or key not in ("patchiness","hotspots","granularity","depth")):
                continue
            image=masked if binary else raw
            try:
                pitch=spacing
                use=valid
                if key in ("periodicity","textureclass","scaledivergence") and max(raw.shape)>128:
                    size=tuple(math.ceil(n/128) for n in raw.shape)
                    image,_=_tiles(image,valid,size)
                    use=np.isfinite(image)
                    pitch=np.multiply(spacing,size)
                values=_SAME[key](image,use,pitch,seeded(binary) if key=="hotspots" else cfg)
                suffix="_binarized" if binary else ""
                row.update({"Intensity_"+k+suffix:float(v) for k,v in values.items()})
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as exc:
                errors.append(f"{key} ({exc})")
    for partner,other in images.items():
        if source==partner:
            continue
        paired=valid&np.isfinite(other)
        def add(values,suffix=""):
            row.update({f"{source}_{k}_{partner}{suffix}":float(v) for k,v in values.items()})
        if keys.intersection(("crosscorr","crossmark","mi")):
            add(_shifted_pair(raw,other,paired,spacing,keys))
        if keys.intersection(("crossmark","crossmark_3d")):
            try:
                add(_coloc(raw,other,paired,seeded(False,partner)))
                if masked is not None and partner in foreground:
                    add(_coloc(masked,foreground[partner],paired,seeded(True,partner),True),
                        "_binarized")
            except (ValueError,ArithmeticError,np.linalg.LinAlgError) as exc:
                errors.append(f"CrossMark with {partner} ({exc})")
        if partner in shells and keys.intersection(("distance_shell","distance_shell_3d")):
            add(_shells(raw,shells[partner],paired,spacing,cfg))
    if errors:
        row["SpatialWarnings"]="; ".join(errors)


def measure_spatial(channels,masks,spacing_um,settings,*,roi=None,overlay_dir=None,
                    image_id="unknown",roi_label="",shell_masks=None):
    """Measure each ordered pair in the source row. Spacing is Z, Y, X or Y, X.

    The supplied substack uses local one-based slice indices. Maximum projections
    and native volumes have z=0. An absent calibration uses unit pixel spacing.
    """
    cfg=spatial_settings(settings)
    if not cfg["enabled"] or not channels:
        return []
    images={name:np.asarray(a) if np.ndim(a)==3 else np.asarray(a)[None,...] for name,a in channels.items()}
    shape=next(iter(images.values())).shape
    if len(shape)!=3 or not all(shape) or any(a.shape!=shape for a in images.values()):
        raise ValueError("Spatial measurements require aligned YX or ZYX images.")
    depth=shape[0]
    pitch=tuple(spacing_um) if spacing_um is not None else (1.,1.,1.)
    if len(pitch)==2:
        pitch=(1.,*pitch)
    if len(pitch)!=3 or any(not math.isfinite(d) or d<=0 for d in pitch):
        raise ValueError("Expected positive Z, Y, X spacing.")
    region=np.broadcast_to(np.asarray(roi if roi is not None else True,bool),shape)
    masks={name:np.broadcast_to(np.asarray(a,bool),shape) for name,a in masks.items() if name in images}
    shells=masks if shell_masks is None else {
        name:np.broadcast_to(np.asarray(a,bool),shape) for name,a in shell_masks.items() if name in images}
    rows=[]
    for group,mode in MODES.items():
        keys=set(cfg[group])
        if depth<{"Per-Slice":1,"MIP":2,"3D":5}[mode]:
            continue
        if len(images)<2:
            keys-=set(PAIRED+VOLUME[1:])
        if not shells:
            keys.difference_update(("distance_shell","distance_shell_3d"))
        if not keys:
            continue
        for z in range(1,depth+1) if mode=="Per-Slice" else [0]:
            if z:
                current={k:a[z-1] for k,a in images.items()}
                binary={k:a[z-1] for k,a in masks.items()}
                targets={k:a[z-1] for k,a in shells.items()}
                area=region[z-1]
            elif mode=="MIP":
                current={k:np.where(region&np.isfinite(a),a,-np.inf).max(0) for k,a in images.items()}
                binary={k:(a&region).any(0) for k,a in masks.items()}
                targets={k:(a&region).any(0) for k,a in shells.items()}
                area=region.any(0)
            else:
                current,binary,targets,area=images,masks,shells,region
            spacing=pitch[-area.ndim:]
            crop=ndi.find_objects(area.astype(np.uint8))
            bounds=crop[0] if crop else (...,)
            inside={k:np.asarray(a[bounds],float) for k,a in current.items()}
            clipped={k:a[bounds] for k,a in targets.items()}
            # Project the masked stack independently. The raw maximum can be
            # on a different slice from the detected foreground.
            if mode=="MIP":
                foreground={k:np.where(m&region&np.isfinite(images[k]),images[k],0.).max(0)[bounds]
                            for k,m in masks.items()}
            else:
                foreground={k:np.where(m[bounds],inside[k],0.) for k,m in binary.items()}
            for i,(name,a) in enumerate(current.items(),1):
                row=dict(ChannelName=name,Mode=mode,z=z)
                _measure_row(row,name,inside,foreground,clipped,area[bounds],spacing,keys,cfg,image_id,roi_label)
                if len(row)==3:
                    continue
                calibrated=spacing_um is not None and (area.ndim==2 or len(spacing_um)==3)
                row["SpatialUnit"]="um" if calibrated else "pixel"
                if not calibrated:
                    # Do not label uncalibrated distances as micrometres.
                    for key in list(row):
                        pixel_key=re.sub(r"(Peak|Centroid|Wavelength|PeakDist|Radius)_um(?=_|$)",r"\1_px",key)
                        if pixel_key!=key:
                            row[pixel_key]=row.pop(key)
                if cfg["overlays"] and overlay_dir is not None:
                    try:
                        _overlay(overlay_dir,f"{i}_{name}",mode,z,a.astype(float),area&np.isfinite(a),
                                 binary.get(name),spacing,cfg,keys)
                    except OSError as exc:
                        row["OverlayWarning"]=str(exc)
                rows.append(row)
    return rows

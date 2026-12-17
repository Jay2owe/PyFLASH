"""Per-plane local thresholds. Zero optional parameters select the Fiji defaults."""
import numpy as np
from scipy import ndimage as ndi

METHODS=("Bernsen","Contrast","Mean","Median","MidGrey","Niblack","Otsu","Phansalkar","Sauvola")


def _otsu(a,r):
    # Fiji clips a 2r by 2r oval at the image edges, without extending pixels.
    y,x=np.ogrid[-r:r,-r:r]
    oval=(x+.5)**2+(y+.5)**2<=r*r
    def cutoff(values):
        h=np.bincount(values[values>=0].astype(int),minlength=256)
        p=h*(1./h.sum())
        weight=p.cumsum()
        moment=(p*np.arange(256)).cumsum()
        delta=moment[-1]*weight-moment
        denom=weight*(1-weight)
        score=delta*np.divide(delta,denom,out=np.zeros(256),where=denom>0)
        return score.argmax()
    level=ndi.generic_filter(a,cutoff,footprint=oval,mode="constant",cval=-1)
    return (a>level)|(a==255)


def _mask(a,method,r,p,q,white):
    if method=="Otsu":
        return _otsu(a,r)
    y,x=np.ogrid[-r:r+1,-r:r+1]
    disk=x*x+y*y<=r*r+1
    if method in ("Bernsen","Contrast","MidGrey"):
        lo=ndi.minimum_filter(a,footprint=disk,mode="nearest")
        hi=ndi.maximum_filter(a,footprint=disk,mode="nearest")
        mid=(hi+lo)//2
        if method=="Bernsen":
            return np.where(hi-lo<int(p or 15),mid>=128,a>=mid)
        if method=="Contrast":
            return (a>0)&(hi-a<=a-lo)
        return a>mid-int(p)
    if method=="Median":
        return a>ndi.median_filter(a,footprint=disk,mode="nearest")-int(p)
    if method=="Phansalkar":
        if np.ptp(a):
            a=np.floor((a-a.min())*(255/np.ptp(a)))
        a=(a.astype(np.float32)*np.float32(1/255)).astype(float)
    def mean(values):
        return ndi.convolve(values,disk.astype(float),mode="nearest")/disk.sum()
    m=mean(a)
    avg=m.astype(np.float32).astype(float)
    if method=="Mean":
        return a>np.trunc(avg-int(p))
    sd=np.sqrt(np.maximum(0,mean(a*a)-m*m).astype(np.float32).astype(float))
    if method=="Niblack":
        return a>np.trunc(avg+(p or (.2 if white else -.2))*sd-int(q))
    if method=="Sauvola":
        return a>np.trunc(avg*(1+(p or .5)*(sd/(q or 128)-1)))
    return a>avg*(1+2*np.exp(-10*avg)+(p or .25)*(sd/(q or .5)-1))


def local_threshold(image,*,method="Bernsen",radius=15,parameter_1=0.,parameter_2=0.,white=True):
    if (2*radius+1)**2>1_000_000:
        raise ValueError("Reduce the neighbourhood radius")
    if image.min()<0 or image.max()>255 or np.any(image!=np.trunc(image)):
        raise ValueError("Add an 8-bit conversion before Auto Local Threshold.")
    def plane(a):
        mask=_mask(a,method,radius,parameter_1,parameter_2,white)
        return np.where(mask==white,255,0).astype(np.uint8)
    return plane(image) if image.ndim==2 else np.stack([plane(a) for a in image])

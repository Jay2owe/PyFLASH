"""Explicit preparation and presentation. Source fields are never modified."""
from dataclasses import replace

import numpy as np


def gaussian_psf(sigma_um, spacing_um, *, truncate=4):
    """Centred, normalized Gaussian approximation for an explicitly supplied optical blur."""
    sigma=np.asarray(sigma_um,float)
    pitch=np.asarray(spacing_um,float)
    if (pitch.shape not in ((2,),(3,)) or sigma.shape!=pitch.shape or
            not np.isfinite([sigma,pitch]).all() or np.min([sigma,pitch])<=0
            or not np.isfinite(truncate) or truncate<=0):
        raise ValueError("Give positive, finite sigma and pixel spacing for each axis")
    width=sigma/pitch
    radii=np.ceil(truncate*width)
    if np.prod(2*radii+1)>16_000_000:
        raise ValueError("Check units before allocating this large kernel")
    grids=np.ogrid[tuple(slice(-r,r+1) for r in radii.astype(int))]
    kernel=np.exp(-.5*sum((axis/s)**2 for axis,s in zip(grids,width)))
    return kernel/kernel.sum()


def deconvolve(field,channel,psf,*,iterations=10,output=None):
    """Add a Richardson-Lucy restoration using reflection padding and a measured or modelled PSF."""
    from skimage.restoration import richardson_lucy
    image=field.channels[channel]
    kernel=np.asarray(psf,float)
    if (kernel.ndim!=image.ndim or not all(n%2 for n in kernel.shape) or
            not np.isfinite(kernel).all() or kernel.min()<0 or kernel.sum()<=0):
        raise ValueError("Use an odd-sized nonnegative kernel matching the image dimensions")
    if type(iterations)!=int or iterations<1 or image.min()<0:
        raise ValueError("Use positive iterations and nonnegative intensities")
    output=output or channel+" restored"
    if output in field.channels:
        raise ValueError("Use a new channel name")
    pad=tuple(n//2 for n in kernel.shape)
    padded=np.pad(image.astype(float),[(p,p) for p in pad],mode="reflect")
    out=richardson_lucy(padded,kernel/kernel.sum(),num_iter=iterations,clip=False)
    restored=out[tuple(slice(p,p+n) for p,n in zip(pad,image.shape))].copy()
    return replace(field,channels={**field.channels,output:restored})


def unmix(field,channels,matrix,*,outputs=None):
    """Experimental linear unmixing. Matrix rows are detectors and columns are sources.

    Negative estimates are retained. Inspect these channels before any subsequent run.
    """
    m=np.asarray(matrix,float)
    n=len(channels)
    if (n<2 or len(set(channels))!=n or m.shape!=(n,n) or not np.isfinite(m).all()
            or (m<0).any() or np.linalg.cond(m)>1e8):
        raise ValueError("Provide a well-conditioned square response matrix for distinct channels")
    if outputs is None:
        outputs=[k+" unmixed" for k in channels]
    if len(outputs)!=n or len(set(outputs))!=n or set(outputs)&set(field.channels):
        raise ValueError("Give one new name per source")
    arr=np.stack([field.channels[c] for c in channels]).astype(float)
    corrected=np.linalg.solve(m,arr.reshape(n,-1)).reshape(arr.shape)
    return replace(field,channels={**field.channels,**dict(zip(outputs,corrected))})


def presentation(field, ranges, *, colors=None, projection="max"):
    """Return an RGB uint8 image with explicit fixed display limits and additive channel colours."""
    if not ranges or len(ranges)>3 and colors is None:
        raise ValueError("Choose display limits and specify colours for more than three channels")
    combined=0
    for i,(name,(lo,hi)) in enumerate(ranges.items()):
        image=field.channels[name]
        if not np.isfinite([lo,hi]).all() or lo>=hi:
            raise ValueError("Choose finite, increasing display limits")
        if image.ndim==3:
            if projection=="max":
                image=image.max(axis=0)
            elif projection=="mean":
                image=image.mean(axis=0)
            elif type(projection)==int and 1<=projection<=len(image):
                image=image[projection-1]
            else:
                raise ValueError("Use max, mean or a one-based slice number")
        rgb=np.asarray(colors[name] if colors is not None else
                       ((1,1,1) if len(ranges)==1 else np.eye(3)[[1,0,2][i]]),float)
        if rgb.shape!=(3,) or not np.isfinite(rgb).all() or (rgb<0).any() or (rgb>1).any():
            raise ValueError("Supply red, green and blue weights between 0 and 1")
        combined=combined+np.clip((image.astype(float)-lo)/(hi-lo),0,1)[...,None]*rgb
    return np.rint(255*np.minimum(combined,1)).astype(np.uint8)


def _panel_inputs(fields,channels):
    fields=list(fields)
    if not fields or len({f.key for f in fields})!=len(fields):
        raise ValueError("Provide uniquely identified fields")
    pitches={f.spacing_um[-1] if f.spacing_um else None for f in fields}
    if len(pitches)!=1:
        raise ValueError("Group images with matching horizontal calibration")
    pitch=pitches.pop()
    images={}
    for i,f in enumerate(fields,1):
        arrays=[f.channels[c] for c in channels]
        key=f"{i:04d} {f.condition} {f.subject} {f.image}"
        images[key]=np.stack(arrays,axis=-3)
    return images,pitch


def build_panels(fields,output,*,channels,**kwargs):
    """Pass whole fields in explicit channel order to FigurePanelBuilder."""
    import FigurePanelBuilder as fpb
    channels=list(channels)
    images,pitch=_panel_inputs(fields,channels)
    if pitch is not None:
        kwargs.setdefault("pixel_size_um",pitch)
    if kwargs.get("scale_bar_um") and not kwargs.get("pixel_size_um"):
        raise ValueError("A scale bar requires a confirmed horizontal pixel size")
    return fpb.run_pipeline(images,output=output,channels=list(channels),**kwargs)

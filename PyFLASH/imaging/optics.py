"""FLASH scalar optical models. Array axes and pixel pitches follow the input field."""
import numpy as np
from scipy.special import j0


MODELS = ("Born & Wolf", "Gibson & Lanni", "Dougherty's Theoretical")
SCOPES = ("Widefield", "Confocal", "Spinning Disk")


def flash_kernel_shape(image_shape):
    """Choose the largest odd extent within each source axis and FLASH's caps."""
    if len(image_shape) not in (2,3) or any(not isinstance(n,(int,np.integer)) or n<1 for n in image_shape):
        raise ValueError("Use a positive YX or ZYX image shape.")
    capped = (min(int(n),cap) for n,cap in zip(image_shape,(127,257,257)[-len(image_shape):]))
    return tuple(n if n%2 else n-1 for n in capped)


def optical_psf(spacing_um, *, model, scope, wavelength_nm, aperture, immersion_ri,
                sample_ri, width=31, depth=15, image_shape=None, pinhole_airy=None):
    """Return a unit-sum point spread function for YX or ZYX data, in array order.

    Pixel spacing uses micrometres. The optical wavelength is in nanometres.
    The Gibson & Lanni model uses the same fixed 2 µm sample depth as FLASH.
    Set image_shape to the original YX or ZYX dimensions for FLASH sizing and
    brightest-voxel centring. This overrides width and depth. A confocal
    pinhole is recorded for provenance. FLASH's approximation does not vary
    its intensity profile with the pinhole diameter.
    """
    pitch = np.asarray(spacing_um, float)
    if pitch.shape not in ((2,), (3,)) or not np.all(np.isfinite(pitch) & (pitch>0)):
        raise ValueError("Set positive calibrated pixel spacing for all axes first.")
    if not np.isclose(pitch[-2], pitch[-1],rtol=1e-8,atol=0):
        raise ValueError("Optical models need square XY pixels. Use a Gaussian or measured PSF.")
    if model not in MODELS or scope not in SCOPES:
        raise ValueError("Choose a supported microscope and optical model.")
    params = np.asarray([wavelength_nm,aperture,immersion_ri,sample_ri],float)
    if not np.all(np.isfinite(params) & (params>0)) or aperture>=immersion_ri:
        raise ValueError("Use positive optical values and an aperture below the immersion refractive index.")
    if pinhole_airy is not None and (scope!="Confocal" or not np.isfinite(pinhole_airy) or pinhole_airy<=0):
        raise ValueError("Use a positive pinhole in Airy units for confocal images only.")
    height=width
    if image_shape is not None:
        shape=flash_kernel_shape(image_shape)
        if len(shape)!=pitch.size:
            raise ValueError("Image shape and pixel spacing must use the same axes.")
        height,width=shape[-2:]
        depth=shape[0]
    if pitch.size==2:
        depth=1
    if any(type(n) is not int or n<1 or n%2==0 for n in (width, depth)) or width*height*depth>16_000_000:
        raise ValueError("Choose positive odd dimensions up to 16 million voxels.")
    cx,cy=width//2,height//2
    y,x=np.ogrid[-cy:cy+1,-cx:cx+1]
    radius=np.hypot(y,x)*4
    grid=np.arange(int(np.ceil(radius.max()+4))+1)
    radial_nm=grid*pitch[-1]*250
    k=2*np.pi/wavelength_nm
    v=k*aperture*radial_nm
    mismatch=model=="Gibson & Lanni"
    pupil=min(1.,sample_ri/aperture) if mismatch else 1.
    planes=[]
    for plane in range(depth):
        z=(plane-depth//2)*pitch[0]*1000
        if model==MODELS[2]:
            xy_sigma=.21*wavelength_nm/aperture
            z_sigma=.88*wavelength_nm/(immersion_ri-np.sqrt(immersion_ri**2-aperture**2))/2.3548
            intensity=np.exp(-.5*((radial_nm/xy_sigma)**2+(z/z_sigma)**2))
        else:
            u=k*aperture**2*z/immersion_ri
            # FLASH adapts Simpson integration to the faster of the two phases.
            steps=np.ceil(8*np.maximum(v*pupil,abs(u)*pupil**2/2)).clip(128,2048).astype(int)
            steps+=steps%2
            intensity=np.empty_like(v)
            for count in np.unique(steps):
                rho=np.linspace(0,pupil,count+1)
                weights=np.ones_like(rho)
                weights[1:-1:2]=4
                weights[2:-1:2]=2
                phase=u*rho**2/2
                if mismatch:
                    def path(index):
                        return index*(np.sqrt(np.maximum(0,1-(aperture*rho/index)**2))-1)
                    phase+=k*2000*(path(sample_ri)-path(immersion_ri))
                selected=steps==count
                integrand=j0(v[selected,None]*rho)*rho*weights*np.exp(1j*phase)
                intensity[selected]=4*np.abs(integrand.sum(axis=1)*pupil/(3*count))**2
        if scope!="Widefield":
            intensity **= 2
        planes.append(np.interp(radius,grid,intensity).astype(np.float32))
    data=np.stack(planes)
    total=data.sum(dtype=float)
    if not np.isfinite(total) or total<=0:
        raise ValueError("Check the optical settings and pixel spacing.")
    data/=total
    if image_shape is not None:
        # EpflPsfGeneratorAdapter uses the first maximum in Z, Y, X order.
        peak=np.unravel_index(data.argmax(),data.shape)
        offset=tuple(n//2-i for n,i in zip(data.shape,peak))
        if any(offset):
            data=np.roll(data,offset,axis=(0,1,2))
    return data[0] if pitch.size==2 else data

"""Image operations shared by recorded workflows, Python and interactive clients."""
from dataclasses import dataclass
import inspect
from .local_threshold import METHODS, local_threshold

import numpy as np
from scipy import ndimage as ndi


@dataclass(frozen=True)
class Command:
    name: str
    title: str
    category: str
    function: object
    help: str

    def defaults(self):
        return {p.name: p.default for p in inspect.signature(self.function).parameters.values()
                if p.name != "image" and p.default is not p.empty}

    def validate(self, values):
        inspect.signature(self.function).bind(None, **values)
        complete=self.defaults() | values
        if "low" in complete and complete["low"]>complete["high"]:
            raise ValueError("Low must be less than or equal to high")
        if self.name=="dog" and complete["outer"]<=complete["sigma"]:
            raise ValueError("Use a larger outer sigma")
        for key, value in values.items():
            if key=="method" and self.name=="auto_local_threshold":
                if value not in METHODS:
                    raise ValueError("Choose a supported local threshold method")
                continue
            if key=="white" and type(value) is bool:
                continue
            if key=="white":
                raise ValueError("white must be True or False")
            if key in ("iterations","size","dx","dy") and (type(value)!=int or abs(value)>100000):
                raise ValueError(f"{key} needs a whole number")
            if key in ("iterations","size","conductance","outer","gamma","clip") and value<=0:
                raise ValueError(f"{key} must be positive")
            if key in ("iterations","outer") and value>512 or key=="clip" and value>1:
                raise ValueError(f"Reduce {key}")
            if isinstance(value, bool) or not isinstance(value, (int,float)) or not np.isfinite(value):
                raise ValueError(f"{key} requires a finite number")
            if key in ("radius", "x", "y", "z", "sigma") and not 0 < value <= 512:
                raise ValueError(f"{key} must be positive and at most 512")
            if key == "radius" and self.name != "unsharp_mask" and type(value) is not int:
                raise ValueError("Use a whole pixel radius")
            if key == "saturated" and not 0 <= value < 100:
                raise ValueError("Saturation must be in [0, 100)")
            if key == "mask" and not 0 <= value < 1:
                raise ValueError("Unsharp mask weight must be in [0, 1)")
            if self.name == "divide" and value == 0:
                raise ValueError("Cannot divide by zero")


COMMANDS = {}


def _add(name, title, category, function, help_text):
    COMMANDS[name] = Command(name, title, category, function, help_text)


def _planes(image, fn):
    return fn(image) if image.ndim == 2 else np.stack([fn(a) for a in image])


def _rank(image, footprint, kind):
    if footprint.size > 1_000_000:
        raise ValueError("Reduce the neighbourhood radius")
    if kind in ("mean", "variance"):
        kernel = footprint / footprint.sum()
        mean = ndi.convolve(image, kernel, mode="nearest")
        if kind == "mean":
            return mean
        return np.maximum(0, ndi.convolve(image**2, kernel, mode="nearest") - mean**2)
    return getattr(ndi, kind+"_filter")(image, footprint=footprint, mode="nearest")


def _rank_filter(kind):
    def run(image, *, radius=2):
        y,x = np.ogrid[-radius:radius+1,-radius:radius+1]
        kernel = x*x + y*y <= radius**2 + 1
        return _planes(image, lambda plane: _rank(plane, kernel, kind))
    return run


def _rank_3d(kind):
    def run(image, *, x=2, y=2, z=1):
        if image.ndim != 3:
            raise ValueError("This operation needs a Z stack")
        radii = np.array([z,y,x])
        limits = np.ceil(radii).astype(int)
        if np.prod(2*limits+1)>1_000_000:
            raise ValueError("Reduce the 3D neighbourhood")
        grid = np.ogrid[tuple(slice(-v,v+1) for v in limits)]
        return _rank(image, sum((a/r)**2 for a,r in zip(grid,radii)) <= 1, kind)
    return run


def _gaussian(image, *, sigma=2):
    # Include the tail out to ImageJ's float-image accuracy cutoff.
    radius=int(np.ceil(sigma*np.sqrt(-2*np.log(.0002))))
    return _planes(image, lambda a: ndi.gaussian_filter(a, sigma, radius=radius, mode="nearest"))


def _gaussian_3d(image, *, x=2, y=2, z=1):
    if image.ndim != 3:
        raise ValueError("Gaussian Blur 3D needs a Z stack")
    return ndi.gaussian_filter(image, (z,y,x), mode="nearest")


def _background(image, *, radius=50):
    from skimage.restoration import rolling_ball
    key = "workers" if "workers" in inspect.signature(rolling_ball).parameters else "num_threads"
    return _planes(image, lambda a: a - rolling_ball(a, radius=radius, **{key:1}))


def _binary(kind):
    def run(image):
        if np.unique(image[image!=0]).size > 1:
            raise ValueError(f"{kind} needs a binary mask. Threshold first.")
        from skimage.morphology import skeletonize
        ops = {"dilate": ndi.binary_dilation, "erode": ndi.binary_erosion,
               "open": ndi.binary_opening, "close": ndi.binary_closing}
        def apply(a):
            if kind=="skeletonize":
                return skeletonize(a)
            if kind=="fill_holes":
                return ndi.binary_fill_holes(a)
            return ops[kind](a, structure=np.ones((3,3), bool))
        return _planes(image != 0, apply)
    return run


def _unsharp(image, *, radius=10, mask=0.60):
    return (image-mask*_gaussian(image,sigma=radius))/(1-mask)


def _bernsen(image, *, radius=15, contrast=15, midpoint=128):
    minimum = _rank_filter("minimum")(image, radius=radius)
    maximum = _rank_filter("maximum")(image, radius=radius)
    mid = (minimum+maximum)/2
    return np.where(maximum-minimum < contrast, mid >= midpoint, image >= mid)


def _normalise(image, *, saturated=0.35):
    low,high = np.percentile(image, (saturated/2,100-saturated/2))
    if low == high:
        return np.zeros_like(image)
    return np.clip((image-low)/(high-low),0,1)


def _cast(bits):
    def run(image):
        if bits==32:
            return image.astype(np.float32)
        maximum = 2**bits-1
        return np.rint(np.clip(image,0,maximum)).astype("uint"+str(bits))
    return run


_add("gaussian","Gaussian Blur","Smoothing",_gaussian,"Gaussian sigma in XY pixels, independently per slice.")
for _op in ("median", "minimum", "maximum", "variance", "mean"):
    _add(_op,_op.title(),"Smoothing",_rank_filter(_op),"Circular neighbourhood, radius in pixels per slice.")
_add("gaussian_3d","Gaussian Blur 3D","3D",_gaussian_3d,"Gaussian sigma per axis in voxels.")
for _op in ("median","minimum"):
    _add(_op+"_3d",_op.title()+" 3D","3D",_rank_3d(_op),"Ellipsoid radii in voxels.")
_add("subtract_background","Subtract Background","Background",_background,"Subtract rolling ball per slice, radius in pixels.")
for _op in ("dilate","erode","open","close","fill_holes","skeletonize"):
    _add(_op,_op.replace("_"," ").title(),"Morphology",_binary(_op),"Binary foreground per slice.")
_add("unsharp_mask","Unsharp Mask","Morphology",_unsharp,"Gaussian radius in pixels and sharpening weight.")
_add("auto_local_threshold","Auto Local Threshold","Thresholding",local_threshold,"Use an 8-bit image. Zero selects the method defaults.")
_add("bernsen_legacy","Bernsen (custom midpoint)","Thresholding",_bernsen,"Bernsen local threshold. Set contrast and midpoint in image units.")
_add("threshold","Threshold","Thresholding",lambda image, *, value=100: (image!=0)&(image>=value),"Nonzero pixels at or above the cutoff.")
_add("invert","Invert","Math",lambda image: image.max()+image.min()-image,"Reflect values around the observed midrange.")
for _name,_function in (("add",np.add),("subtract",np.subtract),("multiply",np.multiply),("divide",np.divide)):
    def _math(op):
        def operation(image, *, value=1):
            return op(image,value)
        return operation
    _add(_name,_name.title(),"Math",_math(_function),"Apply one constant to the full image.")
for _bits in (8,16,32):
    _add("to_"+str(_bits)+"bit",str(_bits)+"-bit","Bit depth",_cast(_bits),
         "Cast without display scaling. Round and clip for unsigned integer output.")
_add("enhance_contrast","Enhance Contrast","Enhance",_normalise,"Clip equal tails across the stack and return values in [0, 1].")

from . import extended as _extended

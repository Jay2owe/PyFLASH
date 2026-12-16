"""Shape-preserving whole-image commands. XY filters run independently on each plane."""
import numpy as np
from scipy import ndimage as ndi
from .commands import _add,_planes,_rank_3d


def _per_plane(fn):
    def run(image):
        return _planes(image,fn)
    return run


def _volume(fn):
    def run(image):
        if image.ndim!=3:
            raise ValueError("Select a depth stack")
        return fn(image)
    return run


def _morph(op):
    def run(image):
        if np.unique(image[image!=0]).size>1:
            raise ValueError("Threshold to a binary mask first")
        return op(image!=0)
    return run


def _threshold(method):
    def run(image):
        from skimage import filters
        def apply(a):
            if np.ptp(a)==0:
                return np.zeros_like(a,dtype=bool)
            return a>getattr(filters,"threshold_"+method)(a)
        return _planes(image,apply)
    return run


def _edge(method):
    def run(image):
        from skimage import filters
        return _planes(image,getattr(filters,method))
    return run


def _filter(op):
    def run(image,*,radius=2):
        from skimage.morphology import disk
        return _planes(image,lambda a:op(a,footprint=disk(radius),mode="nearest"))
    return run


def _outliers(sign):
    def run(image,*,radius=2,threshold=50.):
        centre=_filter(ndi.median_filter)(image,radius=radius)
        return np.where(sign*(image-centre)>threshold,centre,image)
    return run


def _remove(image,*,size=64):
    from skimage.measure import label
    def plane(a):
        ids=label(a!=0,connectivity=1)
        return (ids!=0)&(np.bincount(ids.ravel())[ids]>=size)
    return _planes(image,_morph(plane))


def _clahe(image,*,size=32,clip=.01):
    from skimage.exposure import equalize_adapthist
    def plane(a):
        span=np.ptp(a)
        return equalize_adapthist((a-a.min())/span,kernel_size=size,clip_limit=clip) if span else np.zeros_like(a)
    return _planes(image,plane)


def _dog(image,*,sigma=1.,outer=3.):
    return _planes(image,lambda a:ndi.gaussian_filter(a,sigma,mode="nearest")-ndi.gaussian_filter(a,outer,mode="nearest"))


def _log(image,*,sigma=1.):
    return _planes(image,lambda a:-sigma**2*ndi.gaussian_laplace(a,sigma,mode="nearest"))


def _log_pixels(a):
    return np.log(a,out=np.zeros_like(a),where=a>0)


def _reciprocal(a):
    return np.divide(1.,a,out=np.zeros_like(a),where=a!=0)


def _power(image,*,exponent=2.):
    if np.min(image)<0 and not float(exponent).is_integer():
        raise ValueError("Fractional powers require nonnegative pixels")
    return np.power(image,exponent)


def _gamma(image,*,gamma=.5):
    low=image.min()
    span=np.ptp(image)
    return image if not span else low+span*((image-low)/span)**gamma


def _clip(image,*,low=0.,high=255.):
    return np.clip(image,low,high)


def _range(image,*,low=1.,high=255.):
    return (image>=low)&(image<=high)


def _hysteresis(image,*,low=50.,high=100.):
    from skimage.filters import apply_hysteresis_threshold
    return _planes(image,lambda a:apply_hysteresis_threshold(a,low,high))


def _local(method):
    def run(image,*,radius=7,k=.2):
        from skimage import filters
        def plane(a):
            span=np.ptp(a)
            if not span:
                return np.zeros_like(a,dtype=bool)
            norm=(a-a.min())/span
            return norm>getattr(filters,"threshold_"+method)(norm,window_size=2*radius+1,k=k)
        return _planes(image,plane)
    return run


def _water(a):
    from skimage.segmentation import watershed
    distance=ndi.distance_transform_edt(a)
    seeds=ndi.label((distance==ndi.maximum_filter(distance,3))&a)[0]
    return watershed(-distance,seeds,mask=a,watershed_line=True)>0


def _skeleton(a):
    from skimage.morphology import skeletonize
    return skeletonize(a)


def _equalize(a):
    from skimage.exposure import equalize_hist
    return equalize_hist(a) if np.ptp(a) else np.zeros_like(a)


def _diffusion(image,*,iterations=5,conductance=20.):
    result=image.copy()
    for _ in range(iterations):
        update=np.zeros_like(result)
        for axis in (-2,-1):
            delta=np.diff(result,axis=axis)
            flux=delta*np.exp(-(delta/conductance)**2)
            update+=np.diff(flux,axis=axis,prepend=0.,append=0.)
        result+=.2*update
    return result


def _offset(image,*,dx=0,dy=0):
    return _planes(image,lambda a:ndi.shift(a,(dy,dx),order=0,mode="constant"))


def _floor(image,*,value=0.):
    return np.maximum(image,value)


def _ceiling(image,*,value=255.):
    return np.minimum(image,value)


for name,fn in {"abs":np.abs,"square":np.square,"sqrt":np.sqrt,"log":_log_pixels,
                "exp":np.exp,"reciprocal":_reciprocal,"round":np.rint,
                "floor":np.floor,"ceil":np.ceil,"sin":np.sin,"cos":np.cos,
                "power":_power,"clip":_clip,"lower_bound":_floor,"upper_bound":_ceiling}.items():
    _add(name,name.replace("_"," ").title(),"Math",_per_plane(fn) if isinstance(fn,np.ufunc) or fn in (_reciprocal,_log_pixels) else fn,
         {"log":"Natural log. Nonpositive pixels become zero.","reciprocal":"One divided by each pixel. Zeros remain zero."}.get(name,"Pointwise float operation. Inputs must give finite real results."))
for name in ("maximum","mean","variance"):
    _add(name+"_3d",name.title()+" 3D","3D",_rank_3d(name),"Ellipsoid radii in voxels.")
for name,fn in {"dilate":ndi.binary_dilation,"erode":ndi.binary_erosion,
                "open":ndi.binary_opening,"close":ndi.binary_closing,"fill_holes":ndi.binary_fill_holes,
                "skeletonize":_skeleton,"watershed":_water,"distance_map":ndi.distance_transform_edt,
                "outline":lambda a:a&~ndi.binary_erosion(a),"invert_mask":np.logical_not}.items():
    if name in ("watershed","distance_map","outline","invert_mask"):
        _add(name,name.replace("_"," ").title(),"Morphology",_per_plane(_morph(fn)),"Binary XY planes. Distance is in pixels.")
    _add(name+"_3d",name.replace("_"," ").title()+" 3D","3D",_volume(_morph(fn)),"Connected volume, binary input. Distances in voxels.")
for name,fn in {"white_tophat":ndi.white_tophat,"black_tophat":ndi.black_tophat,
                "grey_opening":ndi.grey_opening,"grey_closing":ndi.grey_closing,
                "grey_dilation":ndi.grey_dilation,"grey_erosion":ndi.grey_erosion,
                "gradient":ndi.morphological_gradient}.items():
    _add(name,name.replace("_"," ").title(),"Grayscale morphology",_filter(fn),"Circular XY footprint in pixels.")
for name in ("otsu","yen","li","triangle","isodata","mean"):
    _add("threshold_"+name,name.title()+" threshold","Thresholding",_threshold(name),"Bright foreground above a per-plane threshold.")
for name in ("sauvola","niblack"):
    _add(name,name.title(),"Thresholding",_local(name),"Local threshold on normalized planes. Window is 2 × radius + 1.")
for name in ("sobel","scharr","prewitt","roberts","laplace","farid","sato","frangi","meijering"):
    _add(name,name.title(),"Edges and ridges",_edge(name),"Per-plane scikit-image response with library defaults.")
for name,fn in {"flip_horizontal":np.fliplr,"flip_vertical":np.flipud,"rotate_180":lambda a:np.rot90(a,2)}.items():
    _add(name,name.replace("_"," ").title(),"Geometry",_per_plane(fn),"Reorients pixels. Transform every aligned channel before measuring.")
for name,title,group,fn,help_text in [
    ("smooth","Smooth","Smoothing",_per_plane(lambda a:ndi.uniform_filter(a,3,mode="nearest")),"3 × 3 mean."),
    ("despeckle","Despeckle","Smoothing",_per_plane(lambda a:ndi.median_filter(a,3,mode="nearest")),"3 × 3 median."),
    ("sharpen","Sharpen","Enhance",_per_plane(lambda a:ndi.convolve(a,np.array([[-1,-1,-1],[-1,12,-1],[-1,-1,-1]])/4,mode="nearest")),"3 × 3 sharpening filter."),
    ("diffusion","Anisotropic diffusion","Smoothing",_diffusion,"XY diffusion. Conductance uses raw image units."),
    ("remove_bright","Remove bright outliers","Smoothing",_outliers(1),"Replace positive deviations above threshold with the local median."),
    ("remove_dark","Remove dark outliers","Smoothing",_outliers(-1),"Replace negative deviations above threshold with the local median."),
    ("dog","Difference of Gaussians","Edges and ridges",_dog,"Inner and larger outer sigma in pixels."),
    ("log_blobs","Laplacian of Gaussian","Edges and ridges",_log,"Scale-normalized bright blob response."),
    ("clahe","Adaptive histogram equalization","Enhance",_clahe,"Local contrast in [0,1]. Size is the tile width in pixels."),
    ("equalize","Equalize histogram","Enhance",_per_plane(_equalize),"Per-plane cumulative histogram mapped to [0,1]."),
    ("gamma","Gamma","Enhance",_gamma,"Gamma on stack min-max range, returned in original units."),
    ("threshold_range","Threshold range","Thresholding",_range,"Include both bounds."),
    ("hysteresis","Hysteresis","Thresholding",_hysteresis,"Keep weak pixels connected to strong responses."),
    ("remove_small","Remove small particles","Morphology",_remove,"Minimum area in pixels for four-connected masks."),
    ("translate","Translate","Geometry",_offset,"Integer X and Y shift, zero outside. Transform every channel together."),
]:
    _add(name,title,group,fn,help_text)

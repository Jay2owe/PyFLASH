"""Native deconvolution options and sampling checks for the FLASH restoration dialog."""
import numpy as np
from scipy import fft


RL = "Richardson-Lucy"
TV = "Richardson-Lucy + TV"
TM = "Tikhonov-Miller"
WIENER = "Wiener"
LW = "Landweber"
ALGORITHMS = (RL,TV,TM,WIENER,LW)
REFLECT = "Native · reflected edges"
FOURIER = "Native · Fourier"
REPLAY = "FLASH 5.4.0 replay"
ENGINES = (REFLECT,FOURIER,REPLAY)
ITERATIVE = (RL,TV,LW)
REGULARIZED = (TV,TM,WIENER)


REPLAY_LABELS = {TM:"Initial estimate",WIENER:"Input copy"}


def algorithms_for(engine):
    return {REFLECT:(RL,),FOURIER:ALGORITHMS,REPLAY:tuple(REPLAY_LABELS)}[engine]


def output_name(channel,cfg):
    if cfg.get("engine")==REPLAY:
        return f"{channel} FLASH 5.4.0 {REPLAY_LABELS[cfg['algorithm']].lower()}"
    return channel+" restored"


def replay_flash_540(image,kernel,algorithm,cancel=None):
    """Reproduce the WIF and TM command outcomes in FLASH 5.4.0 / DL2 2.1.2.

    For the released regularization range (0 to 0.1), TM's first argument
    becomes zero iterations. WIF leaves the source untouched. These are
    comparison outputs only, separate from the native inverse filters.
    """
    if cancel and cancel():
        raise InterruptedError("Cancelled")
    source=np.asarray(image,dtype=np.float32)
    if not np.isfinite(source).all():
        raise ValueError("Use finite intensities for FLASH replay.")
    if algorithm==WIENER:
        return source.copy()
    if algorithm!=TM:
        raise ValueError("Choose Tikhonov-Miller or Wiener for FLASH 5.4.0 replay.")
    kernel=np.asarray(kernel,dtype=np.float32)
    if source.ndim!=kernel.ndim or not np.isfinite(kernel).all() or np.min(kernel)<0:
        raise ValueError("Use a matching nonnegative point spread function.")
    adjoint=_transfer(kernel,source.shape).conj()
    return fft.ifftn(fft.fftn(source.astype(float))*adjoint).real.astype(np.float32)


def sampling(spacing,cfg):
    """Apply FLASH sampling thresholds. Ignore the axial test for a plane."""
    if "sigma" in cfg:
        return ""
    emission = cfg["wavelength_nm"]/1000
    aperture = cfg["aperture"]
    xy = emission/(4*aperture)
    axial = emission*cfg["sample_ri"]/aperture**2
    if cfg["scope"]=="Confocal":
        axial /= 2
    targets = (axial,xy,xy)[-len(spacing):]
    ratios = np.asarray(spacing)/targets
    state = "Under-sampled" if max(ratios)>1.5 else "Over-sampled" if min(ratios)<.3 else ""
    if not state:
        return ""
    message = f"{state} · XY {spacing[-1]:.3g} µm, target {xy:.3g} µm"
    if len(spacing)==3:
        message += f" · Z {spacing[0]:.3g} µm, target {axial:.3g} µm"
    return message


def _transfer(kernel,shape):
    """Centre crop or extend using DeconvolutionLab2's integer offsets."""
    data = np.zeros(shape,float)
    before,after = [],[]
    for src,dst in zip(kernel.shape,shape):
        delta = abs(src-dst)//2
        a,b = (delta,0) if src>dst else (0,delta)
        before.append(slice(a,a+min(src,dst)))
        after.append(slice(b,b+min(src,dst)))
    data[tuple(after)] = kernel[tuple(before)]
    if data.sum()<=0:
        raise ValueError("The centred point spread function has no signal.")
    return fft.fftn(fft.ifftshift(data/data.sum()))


def _tv_factor(estimate,first,second,weight):
    # The forward differences omit the final sample on each axis. DL2 initializes
    # both derivative buffers from the input, retaining these boundary values.
    def difference(signal,buffer,axis):
        part = [slice(None)]*signal.ndim
        part[axis] = slice(None,-1)
        buffer[tuple(part)] = -np.diff(signal,axis=axis)
    for axis,buffer in enumerate(first):
        difference(estimate,buffer,axis)
    magnitude = np.sqrt(sum(a*a for a in first))
    small = magnitude<1e-6
    for axis,buffer in enumerate(first):
        np.divide(buffer,magnitude,out=buffer,where=~small)
        buffer[small] = 1e-6
        difference(buffer,second[axis],axis)
    return 1/(1+weight*sum(second))


def fourier_restore(image,kernel,algorithm,iterations=10,regularization=.01,cancel=None):
    """Use circular convolution. The two inverse filters directly regularize the transfer function."""
    y = np.asarray(image,float)
    kernel = np.asarray(kernel,float)
    if (kernel.ndim!=y.ndim or not np.isfinite(kernel).all() or np.min(kernel)<0
            or not np.isfinite(y).all() or np.min(y)<0):
        raise ValueError("Use finite nonnegative intensities and a matching kernel.")
    if algorithm not in ALGORITHMS or not 0<=regularization<=.1 or type(iterations)!=int or iterations<1:
        raise ValueError("Choose a valid algorithm, positive iteration count and regularization from 0 to 0.1.")
    h = _transfer(kernel,y.shape)
    adjoint = np.conj(h)
    if algorithm in (TM,WIENER):
        penalty = 1.
        if algorithm==TM:
            laplace = np.zeros_like(y)
            for i,n in enumerate(y.shape):
                dims = [1]*y.ndim
                dims[i] = n
                laplace += 4*np.sin(np.pi*fft.fftfreq(n).reshape(dims))**2
            penalty = laplace**2
        result = fft.ifftn(fft.fftn(y)*adjoint/np.maximum(abs(h)**2+regularization*penalty,1e-12)).real
    elif algorithm==LW:
        data = adjoint*fft.fftn(y)
        step = 1-abs(h)**2
        estimate = data
        for _ in range(iterations):
            if cancel and cancel():
                raise InterruptedError("Cancelled")
            estimate = step*estimate+data
        result = fft.ifftn(estimate).real
    else:
        result = y.copy()
        if algorithm==TV:
            first,second = ([y.copy() for i in y.shape] for _ in range(2))
        for _ in range(iterations):
            if cancel and cancel():
                raise InterruptedError("Cancelled")
            factor = _tv_factor(result,first,second,regularization) if algorithm==TV else 1.
            blurred = fft.ifftn(h*fft.fftn(result)).real
            ratio = np.divide(y,blurred,out=np.zeros_like(y),where=blurred>1e-6)
            update = fft.ifftn(adjoint*fft.fftn(ratio)).real
            result *= update*factor
            if algorithm==TV:
                # DL2 reuses X, Y and Z gradient buffers for the backprojection,
                # ratio and TV factor. The next forward difference leaves their
                # last faces intact, so the reuse affects the next boundary.
                first = [factor,ratio,update][-y.ndim:]
    if not np.isfinite(result).all():
        raise ValueError("Restoration produced invalid values. Reduce the iteration count or regularization.")
    return result.copy()

"""Slice textures and projection features restricted to the object's own label."""
from math import factorial
import numpy as np
from scipy import ndimage as ndi
from .classes import FEATURES


def cooccurrences(mask, image, levels, distance, limits):
    low, high = limits
    q = np.zeros_like(image, dtype=int)
    if high > low:
        q = np.clip((image - low) * levels / (high - low), 0, levels - 1).astype(int)
    rows = []
    reliable = True
    pairs = 0
    d = distance
    for plane, values in zip(mask, q):
        directions = []
        count = 0
        for dy, dx in ((0, d), (d, -d), (d, 0), (d, d)):
            src = (slice(None, -dy or None), slice(max(0, -dx), -max(0, dx) or None))
            dst = (slice(dy, None), slice(max(0, dx), min(0, dx) or None))
            valid = plane[src] & plane[dst]
            a, b = values[src][valid], values[dst][valid]
            if not len(a):
                continue
            count += len(a)
            m = np.bincount(a * levels + b, minlength=levels**2).reshape(levels, levels)
            m = m + m.T
            i, j = np.nonzero(m)
            p = m[i, j] / (2 * len(a))
            delta = (i - j)**2
            mu = np.sum(p * i)
            var = np.sum(p * (i - mu)**2)
            corr = np.sum(p * (i - mu) * (j - mu)) / var if var else np.nan
            directions.append([p @ delta, p @ p, corr, -p @ np.log2(p), np.sum(p / (1 + delta))])
        if count >= 16:
            pairs += count
            reliable &= len(directions) == 4 and np.isfinite(directions).all()
            rows.append(average(directions))
    names = ["Contrast", "ASM", "Correlation", "Entropy", "Homogeneity"]
    return dict(zip(names, average(rows) if rows else [np.nan]*5),
                GLCMReliable=bool(rows and reliable), Pairs=pairs)


def average(rows):
    values = np.asarray(rows)
    n = np.isfinite(values).sum(axis=0)
    return np.divide(np.nansum(values, axis=0), n, out=np.full(5, np.nan), where=n > 0)


def features(mask, image):
    current = np.where(mask, image - image[mask].mean(), 0.)
    y, x = np.mgrid[-6:7, -6:7]
    measurements = []
    for theta in np.arange(4) * np.pi / 4:
        u = x * np.cos(theta) + y * np.sin(theta)
        v = y * np.cos(theta) - x * np.sin(theta)
        kernel = np.exp(-(u*u + .25*v*v)/8) * np.cos(np.pi*u/2)
        kernel -= kernel.mean()
        kernel /= np.abs(kernel).sum()
        response = ndi.correlate(current, kernel, mode="constant")
        measurements.append(np.abs(response[mask]).mean())
    for step in (1, 2, 4, 8):
        kernel = np.zeros(step * 4 + 1)
        kernel[::step] = np.array([1, 4, 6, 4, 1]) / 16
        smooth = ndi.convolve1d(current, kernel, axis=1, mode="nearest")
        smooth = ndi.convolve1d(smooth, kernel, axis=0, mode="nearest")
        measurements.append(np.mean((current[mask] - smooth[mask])**2))
        current = smooth
    vector = np.array(measurements, dtype=np.float32)
    valid = bool(np.isfinite(vector).all())
    return dict(zip(FEATURES, vector), FeatureValid=valid,
                FeatureReliable=bool(valid and mask.sum() >= 16 and min(mask.shape) >= 13))


def moments(mask, image, degree):
    y, x = np.nonzero(mask)
    y, x = y - y.mean(), x - x.mean()
    radius = np.hypot(x, y).max() + .5
    rho, theta = np.hypot(x, y) / radius, np.arctan2(y, x)
    signal = image[mask]
    total = signal.sum()
    result = dict(ZernikeRadius=radius, ZernikeReliable=bool(radius >= 5 and total > 0))
    for n in range(degree + 1):
        for m in range(n, -1, -2):
            key = f"Zernike_{n}_{m}"
            radial = np.zeros_like(rho)
            for s in range((n - m)//2 + 1):
                coefficient = ((-1)**s * factorial(n - s) /
                               (factorial(s) * factorial((n + m)//2 - s) * factorial((n - m)//2 - s)))
                radial += coefficient * rho**(n - 2*s)
            value = np.sum(signal * radial * np.exp(-1j * m * theta))
            result[key] = abs(value) / total if total > 0 else np.nan
            result[key + "_Phase"] = np.angle(value) if total > 0 else np.nan
    return result


def texture(mask, image, limits, cfg):
    suppressed = mask.sum() < cfg["minimum_texture_voxels"]
    row = {"Suppressed": bool(suppressed)}
    mask = mask.reshape((-1, *mask.shape[-2:]))
    image = image.astype(float).reshape(mask.shape)
    if cfg["glcm"]:
        row.update(cooccurrences(mask[:0] if suppressed else mask, image, cfg["texture_levels"],
                                 cfg["glcm_distance"], limits))
    if cfg["texture_classes"] or cfg["zernike"]:
        area = mask.any(axis=0)
        mip = np.where(mask, image, -np.inf).max(axis=0)
        mip[~area] = 0
        if cfg["texture_classes"]:
            if suppressed:
                row.update(dict.fromkeys(FEATURES, np.nan), FeatureValid=False, FeatureReliable=False)
            else:
                row.update(features(area, mip))
        if cfg["zernike"]:
            row.update(moments(area, mip, cfg["zernike_degree"]))
    return row

def class_map(labels, rows, calibration=None):
    """Indexed TIFF. Background and unassigned objects share the black index zero."""
    from colorsys import hsv_to_rgb
    from io import BytesIO
    import tifffile

    palette = np.zeros((3, 256), dtype=np.uint16)
    for i in range(1, 256):
        rgb = hsv_to_rgb((i * .6180339887498949) % 1, .72, .95)
        palette[:, i] = np.rint(np.array(rgb) * 255) * 257
    lookup = rows.set_index("Label").TextureClass
    ids, inverse = np.unique(labels, return_inverse=True)
    pixels = lookup.reindex(ids).fillna(0).to_numpy(np.uint8)[inverse].reshape(labels.shape)
    buffer = BytesIO()
    meta = {"axes": "ZYX"[-pixels.ndim:], "spacing_um": calibration, "Channel": str(rows.Channel.iloc[0])}
    tifffile.imwrite(buffer, pixels, photometric="palette", colormap=palette, metadata=meta)
    return buffer.getvalue()

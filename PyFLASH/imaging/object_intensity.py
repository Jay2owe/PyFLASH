"""FLASH 3D intensity colocalization on unfiltered image and labelled object voxels."""
import math

import numpy as np
from scipy import ndimage as ndi

from .intensity_spatial import _java_shuffle


def _sum(values):
    # Sequential additions retain the same tie decisions as Fiji when comparing shuffled correlations.
    return float(values.cumsum(dtype=np.float64)[-1])


def _stats(a, b):
    if a.size < 2:
        return math.nan, math.nan, math.nan
    sa, sb = _sum(a), _sum(b)
    var_a = _sum(a*a) - sa*sa/a.size
    var_b = _sum(b*b) - sb*sb/a.size
    cov = _sum(a*b) - sa*sb/a.size
    r = cov/math.sqrt(var_a*var_b) if var_a > 0 and var_b > 0 else math.nan
    if 1 < abs(r) < 1+1e-12:
        r = math.copysign(1, r)
    return r, var_a, cov


def _thresholds(a, b, r, var_a, cov):
    low, high = float(a.min()), float(a.max())
    floor, ceiling = float(b.min()), float(b.max())
    default = low, floor
    if a.size < 3 or not r > .01 or not math.isfinite(r) or var_a <= 0 or high <= low:
        return default
    slope = cov/var_a
    intercept = _sum(b)/b.size-slope*(_sum(a)/a.size)

    def partner(t):
        return min(ceiling, max(floor, slope*t + intercept))

    def above(t):
        below = (a <= t) & (b <= partner(t))
        return _stats(a[below], b[below])[0] > .01

    if above(low) or not above(high):
        return default
    for i in range(32):
        mid = (high+low)/2
        if above(mid):
            high = mid
        else:
            low = mid
        if i >= 2 and high-low <= 1e-6:
            break
    return high, partner(high)


def _randomization(a, b, shape, observed):
    """Shuffle equally sized 5 x 5 x 1 blocks, including partial edge blocks."""
    if a.size > 50_000_000 or not math.isfinite(observed):
        return math.nan
    depth, height, width = (1,)*(3-len(shape)) + shape
    indices = np.arange(a.size, dtype=np.int32).reshape(depth, height, width)
    blocks = {}
    for z in range(depth):
        for y in range(0, height, 5):
            for x in range(0, width, 5):
                block = indices[z, y:y+5, x:x+5]
                blocks.setdefault(block.shape, []).append(block)
    groups = [np.stack(group) for group in blocks.values()]
    partner = np.concatenate([b[group].ravel() for group in groups])
    shuffle = _java_shuffle(20260422)
    hits = 0
    for _ in range(100):
        shuffled = []
        for group in groups:
            order = list(range(len(group)))
            shuffle(order)
            shuffled.append(a[group[order]].ravel())
        r = _stats(np.concatenate(shuffled), partner)[0]
        hits += r >= observed
    return (hits+1)/101


def intensity_metrics(source, partner):
    """Return FLASH ColocalizationMetrics values with the supplied voxel geometry."""
    if source.shape != partner.shape or not source.size:
        raise ValueError("Intensity colocalization needs aligned, nonempty channels.")
    a = np.asarray(source, dtype=np.float64).ravel()
    b = np.asarray(partner, dtype=np.float64).ravel()
    r, var_a, cov = _stats(a, b)
    ta, tb = _thresholds(a, b, r, var_a, cov)
    positive = (a > ta) & (b > tb)

    def manders(values, mask):
        total = _sum(values)
        if not total:
            return math.nan
        return _sum(values[mask])/total if mask.any() else 0.

    return dict(Pearson=r, MandersM1=manders(a, b > tb), MandersM2=manders(b, a > ta),
                CostesTa=ta, CostesTb=tb, PearsonT=_stats(a[positive], b[positive])[0],
                CostesP=_randomization(a, b, source.shape, r))


def intensity_columns(frame, labels, field, source, partner, centroid):
    """Attach object metrics and repeat the shared region thresholds on each source row."""
    a = field.channels[source]
    b = field.channels[partner]
    area = field.roi
    if area is not None:
        bounds = ndi.find_objects(area.astype(np.uint8), max_label=1)[0]
        if centroid:
            a, b = a[bounds], b[bounds]
        else:
            a, b = np.where(area[bounds], a[bounds], 0), np.where(area[bounds], b[bounds], 0)
        labels = labels[bounds]
    region = intensity_metrics(a, b)
    values = []
    for label in frame.Label:
        take = labels == label
        values.append(intensity_metrics(a[take], b[take]) if take.any() else {})
    for name in region:
        frame[f"{source}_Obj{name}_{partner}"] = [v.get(name, math.nan) for v in values]
    for name in ("CostesTa", "CostesTb", "CostesP"):
        frame[f"{source}_ROI{name}_{partner}"] = region[name]

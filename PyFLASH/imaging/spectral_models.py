"""Native spectral corrections on aligned grayscale detector channels."""
import numpy as np
from scipy import ndimage as ndi


def percentile(values, p):
    """Nearest rank, including the zero bin, as used by the FLASH histogram."""
    data = np.asarray(values).ravel()
    if not data.size:
        return 0.
    index = max(0, int(np.ceil(p / 100 * data.size)) - 1)
    return float(np.partition(data, index)[index])


def rounded(image):
    return np.floor(np.clip(image, 0, 65535) + .5).astype(np.uint16)


def subtract(target, sources, weights):
    corrected = target.astype(float)
    for source, weight in zip(sources, weights):
        corrected -= source.astype(float) * weight
    return rounded(corrected)


def fit(target, sources, quiet, strict=False):
    x = np.array([a[quiet] for a in sources], dtype=float).T
    if not np.any(x):
        return np.zeros(len(sources))
    gram = x.T @ x
    rhs = x.T @ target[quiet]
    if np.linalg.matrix_rank(gram, tol=max(1e-12, np.max(abs(gram))*1e-8)) < len(sources):
        if strict:
            raise ValueError("Linear fit cannot separate the contaminant channels. Select independent channels.")
        result = np.divide(rhs, gram.diagonal(), out=np.zeros_like(rhs), where=gram.diagonal()>0)
    else:
        result = np.linalg.solve(gram, rhs)
    return np.maximum(0, result)


def window_sum(data, radius):
    # Each local fit uses only the current XY plane, clipping at the image edge.
    values = data.astype(float)
    for axis in (-1, -2):
        values = ndi.uniform_filter1d(values, 2*radius+1, axis=axis, mode="constant") * (2*radius+1)
    return np.rint(values)


def correct_af(target, sources, cfg, local, valid=None):
    if valid is None:
        valid = np.maximum.reduce([target,*sources]) < 65535
    quiet = valid & (target <= percentile(target, cfg["af_quiet_percentile"]))
    coeff = fit(target, sources, quiet)
    if not local:
        return subtract(target, sources, coeff), coeff, []
    radius = cfg["af_window_radius"]
    counts = window_sum(quiet, radius)
    use = counts >= cfg["min_local_fit_pixels"]
    n = len(sources)
    gram = np.empty(target.shape+(n,n))
    rhs = np.empty(target.shape+(n,))
    for i, a in enumerate(sources):
        weight = a.astype(float) * quiet
        rhs[...,i] = window_sum(weight * target, radius)
        for j in range(i+1):
            gram[...,i,j] = gram[...,j,i] = window_sum(weight * sources[j], radius)
    maps = np.broadcast_to(coeff, rhs.shape).copy()
    if n == 1:
        np.divide(rhs[...,0], gram[...,0,0], out=maps[...,0], where=use & (gram[...,0,0]>0))
    elif use.any():
        matrices = gram[use]
        singular = np.linalg.svd(matrices, compute_uv=False)
        ok = singular[:,-1] > np.maximum(1e-12, 1e-8 * np.max(abs(matrices),axis=(1,2)))
        local_coeff = maps[use]
        if ok.any():
            local_coeff[ok] = np.linalg.solve(matrices[ok], rhs[use][ok,...,None])[...,0]
        maps[use] = local_coeff
    weights = np.moveaxis(maps.clip(min=0),-1,0)
    return subtract(target,sources,weights), coeff, weights


def forward_model(target, auto, bleed, cfg):
    valid = np.maximum.reduce([target,*auto,*bleed]) < 65535
    corrected, global_weights, maps = correct_af(target,auto,cfg,True,valid)
    pure = []
    for raw in bleed:
        quiet = valid & (raw <= percentile(raw,cfg["source_quiet_percentile"]))
        pure.append(subtract(raw,auto,fit(raw,auto,quiet)))
    bright = np.logical_or.reduce([a >= percentile(a,cfg["source_bright_percentile"]) for a in pure])
    use = valid & bright & (np.maximum.reduce(pure)>0)
    use &= corrected <= percentile(corrected,cfg["af_quiet_percentile"])
    count = int(use.sum())
    weights = fit(corrected,pure,use) if count >= cfg["min_bleed_fit_pixels"] else np.zeros(len(pure))
    return subtract(corrected,pure,weights),global_weights,maps,weights,count


def envelope(target, sources, cfg):
    score = np.sum(sources, axis=0, dtype=float)
    high = score.max()
    if not high:
        return target.copy()
    n = cfg["bin_count"]
    use = (score>0) & (score>=percentile(score,cfg["dominant_percentile"]))
    bins = np.minimum((score / high * n).astype(int),n-1)
    values = np.zeros(n)
    for i in range(n):
        sample = target[use & (bins==i)]
        if len(sample)>=cfg["min_bin_pixels"]:
            values[i] = percentile(sample,cfg["envelope_percentile"])
    prediction = np.interp(score/high*(n-1),np.arange(n),np.maximum.accumulate(values))
    return rounded(target - np.where(score>0,prediction,0))


def correlations(target, auto):
    a = target.astype(float)
    count = window_sum(np.ones_like(a),2)
    sx = window_sum(a,2)
    xx = window_sum(a*a,2) * count - sx*sx
    maximum = np.zeros_like(a)
    for b in auto:
        b = b.astype(float)
        sy = window_sum(b,2)
        yy = window_sum(b*b,2) * count - sy*sy
        xy = window_sum(a*b,2) * count - sx*sy
        denom = np.sqrt(np.maximum(xx*yy,0))
        corr = np.divide(xy,denom,out=np.zeros_like(a),where=(count>=9)&(denom>0))
        maximum = np.maximum(maximum,corr)
    return maximum


def size_filter(mask, low, high):
    labels, _ = ndi.label(mask, np.ones((3,)*mask.ndim))
    counts = np.bincount(labels.ravel())
    keep = (counts >= low) & (counts <= (high or mask.size))
    keep[0] = False
    return keep[labels]


def roc_threshold(states, cfg):
    start, end, step = cfg["threshold_min"],cfg["threshold_max"],cfg["threshold_step"]
    if cfg["metric"]=="Target-to-contaminant ratio" and (start,end,step)==(0.,65535.,512.):
        start,end,step = 1.,10.,.25
    if step <= 0 or end < start or (end-start)/step >= 10000:
        raise ValueError("Choose an increasing threshold grid of at most 10,000 points.")
    grid = np.arange(int(np.floor((end-start)/step))+1)*step + start
    groups = [[],[]]
    for s in states:
        role = s.condition in cfg["experimental"]
        if not role and s.condition not in cfg["controls"]:
            continue
        image = s.corrected
        metric = cfg["metric"]
        if metric == "Positive volume":
            counts = np.bincount(image.ravel(),minlength=65536)
            values = np.r_[counts[::-1].cumsum()[::-1],0][np.ceil(grid).astype(int).clip(0,65536)]
            positive = values > 0
        elif metric == "Object count":
            values = np.array([ndi.label(image>=v,np.ones((3,)*image.ndim))[1] for v in grid])
            positive = values > 0
        else:
            if metric == "Target-to-contaminant ratio":
                score = (image / np.maximum(1,np.maximum.reduce(s.contaminants))).max()
            else:
                quiet = np.logical_and.reduce([a <= np.median(a) for a in s.contaminants])
                score = percentile(image[quiet],99.99 if metric.startswith("P99.99") else 99.9)
            positive = score >= grid
            values = score * positive
        groups[int(role)].append((positive,values))
    if not all(groups):
        raise ValueError("Threshold calibration needs control and experimental images.")
    fpr = np.mean([p for p,v in groups[0]],axis=0)
    retention = np.mean([p for p,v in groups[1]],axis=0)
    mean = np.mean([v for p,v in groups[1]],axis=0)
    best = max(range(len(grid)),key=lambda i:(fpr[i]<=cfg["roc_fpr"],retention[i],mean[i],-fpr[i],-grid[i]))
    return dict(threshold=float(grid[best]),control_false_positive_rate=float(fpr[best]),
                experimental_retention=float(retention[best]),experimental_mean_metric=float(mean[best]))

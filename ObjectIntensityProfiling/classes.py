"""Deterministic profile and texture classes grouped by measured channel."""
import math
import numpy as np


FAMILIES = {
    "radial": ("radial", "radial_profile"),
    "shell": ("shell", "concentric"),
    "angular": ("angle", "angular"),
    "pc_major": ("PC1", "principal"),
    "marginal_x": ("X", "marginal"),
    "marginal_y": ("Y", "marginal"),
}
FEATURES = ["Gabor0", "Gabor45", "Gabor90", "Gabor135", "Wavelet1", "Wavelet2", "Wavelet3", "Wavelet4"]


def principal_axes(offsets):
    """Jacobi rotation in XYZ order, including ImageJ's axis order for ties."""
    xyz = offsets[:, ::-1]
    a = np.zeros((3, 3))
    n = xyz.shape[1]
    # Sequential sums matter for a nearly symmetric object. A rounding change
    # can reverse the sign of the reference projection or change tied axes.
    for i in range(n):
        for j in range(i, n):
            a[i, j] = a[j, i] = np.cumsum(xyz[:, i] * xyz[:, j])[-1] / len(xyz)
    v = np.eye(3)
    for _ in range(50):
        if abs(a[0, 1]) + abs(a[0, 2]) + abs(a[1, 2]) < 1e-12:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            if abs(a[p, q]) < 1e-15:
                continue
            phi = .5 * math.atan2(2 * a[p, q], a[q, q] - a[p, p])
            c, s = math.cos(phi), math.sin(phi)
            pp, pq, qq = a[p, p], a[p, q], a[q, q]
            a[p, p] = c*c*pp - 2*s*c*pq + s*s*qq
            a[q, q] = s*s*pp + 2*s*c*pq + c*c*qq
            a[p, q] = a[q, p] = 0
            r = 3 - p - q
            rp, rq = a[r, p], a[r, q]
            a[r, p] = a[p, r] = c*rp - s*rq
            a[r, q] = a[q, r] = s*rp + c*rq
            v[:, p], v[:, q] = c*v[:, p] - s*v[:, q], s*v[:, p] + c*v[:, q]
    values = a.diagonal().copy()
    for i in range(2):
        j = i + values[i:].argmax()
        values[[i, j]] = values[[j, i]]
        v[:, [i, j]] = v[:, [j, i]]
    # A single plane still has a third axis with zero projection, as in Fiji.
    return values, v[:n][::-1]


def cluster(x, k):
    """K-means++ using the plugin's seeded java.util.Random and sorted centroids."""
    seed = 3405691582 ^ 0x5DEECE66D

    def bits(n):
        nonlocal seed
        seed = (seed * 0x5DEECE66D + 11) & ((1 << 48) - 1)
        return seed >> (48 - n)

    size = len(x)
    k = min(k, size)
    if size & (size - 1):
        first = bits(31)
        while first - first % size + size - 1 >= 2**31:
            first = bits(31)
        first %= size
    else:
        first = size * bits(31) >> 31
    centres = x[[first]].copy()
    best = np.full(size, np.inf)
    for i in range(1, k):
        best = np.minimum(best, ((x - centres[-1])**2).sum(axis=1))
        weights = best.cumsum()
        idx = i
        if 0 < weights[-1] < np.inf:
            target = ((bits(26) << 27) + bits(27)) / 2**53 * weights[-1]
            idx = weights.searchsorted(target)
        centres = np.vstack([centres, x[idx]])

    def nearest():
        return np.column_stack([((x - c)**2).sum(axis=1) for c in centres]).argmin(axis=1)

    old = None
    for _ in range(100):
        groups = nearest()
        if np.array_equal(groups, old):
            break
        for i in np.unique(groups):
            centres[i] = x[groups == i].mean(axis=0)
        old = groups
    centres = centres[np.lexsort(centres.T[::-1])]
    groups = nearest()
    return groups + 1, np.linalg.norm(x - centres[groups], axis=1)


def assign(objects, profiles, config, identity=()):
    """Pool eligible objects across fields, keeping each channel independent."""
    keys = [*identity, "Label", "Channel"]
    for prefix, option in (("Profile", "profile_classes"), ("Texture", "texture_classes")):
        if not config.get(option):
            continue
        columns = [prefix + "Class", prefix + "Distance"]
        objects[columns] = np.nan
        if objects.empty:
            continue
        if prefix == "Profile":
            axis = FAMILIES[config.get("profile_class_type", "radial")][0]
            curves = profiles[profiles.Axis == axis].pivot(index=keys, columns="Bin", values="Normalized")
            vectors = curves.reindex(objects.set_index(keys).index).to_numpy()
            eligible = np.isfinite(vectors).all(axis=1)
        else:
            vectors = objects[FEATURES].to_numpy(float)
            eligible = objects.FeatureReliable.to_numpy(bool) & np.isfinite(vectors).all(axis=1)
        for indices in objects.groupby("Channel", sort=False).indices.values():
            use = indices[eligible[indices]]
            if not len(use):
                continue
            x = vectors[use]
            if prefix == "Texture":
                std = x.std(axis=0)
                x = ((x - x.mean(axis=0)) / np.where(std > 0, std, 1)).astype("f4").astype(float)
            groups, distance = cluster(x, config.get(option + "_k", 4))
            objects.loc[objects.index[use], columns] = np.column_stack([groups, distance])


def class_means(objects, profiles, family, identity=()):
    """Mean and sample deviation of normalized curves per channel and fitted class."""
    keys = [*identity, "Label", "Channel"]
    curves = profiles[profiles.Axis == FAMILIES[family][0]]
    data = curves.merge(objects[keys + ["ProfileClass"]], on=keys, validate="many_to_one")
    return data.groupby(["Channel", "ProfileClass", "Axis", "Bin"], as_index=False).agg(
        Mean=("Normalized", "mean"), SD=("Normalized", "std"), Objects=("Normalized", "count"))

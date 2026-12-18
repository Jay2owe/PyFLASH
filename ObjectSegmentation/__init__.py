"""Count connected fluorescence objects or measure existing labels in 2D and 3D."""
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
import pandas as pd
import scipy.ndimage as ndi

__version__ = "0.1.2rc1"


def _image(source):
    if isinstance(source, (str, Path)):
        import tifffile
        with tifffile.TiffFile(source) as tif:
            if len(tif.series) != 1 or tif.series[0].axes not in ("YX", "ZYX", "QYX", "IYX"):
                raise ValueError("Select a single grayscale plane or Z stack first")
            source = tif.series[0].asarray()
    arr = np.asarray(source)
    if arr.ndim not in (2, 3) or not arr.size or arr.dtype.kind not in "buif" or not np.isfinite(arr).all():
        raise ValueError("Expected a nonempty finite YX or ZYX image")
    return arr


def _spacing(shape, spacing):
    if spacing is None:
        return np.ones(len(shape))
    values = np.asarray(spacing, dtype=float)
    if values.shape != (len(shape),) or not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("Supply a positive spacing in micrometres per array axis")
    return values


@dataclass
class SegmentationResult:
    """Labels preserve input IDs. Centroids are zero-based image coordinates."""
    labels: np.ndarray = field(repr=False)
    measurements: pd.DataFrame
    settings: dict

    @property
    def count(self):
        return len(self.measurements)

    @property
    def mask(self):
        return self.labels != 0

    @property
    def centroids(self):
        return self.measurements[["Label", "X", "Y", "Z"]].copy()

    @property
    def calibration(self):
        return self.settings["spacing_um"]

    @property
    def method(self):
        return self.settings["method"]

    @property
    def threshold(self):
        return self.settings.get("threshold")

    def to_dataframe(self):
        return self.measurements.copy()

    def to_csv(self, path=None):
        return self.measurements.to_csv(path, index=False, mode="x")

    def save_labels(self, path):
        import tifffile
        meta = {"axes": "ZYX"[-self.labels.ndim:]}
        if self.calibration:
            meta["spacing_um"] = self.calibration
        with open(path, "xb") as stream:
            tifffile.imwrite(stream, self.labels, photometric="minisblack", metadata=meta)


def _surface(labels, count, spacing):
    """Sum the exposed voxel faces, including both sides of label interfaces."""
    total = np.zeros(count + 1)
    for axis, pitch in enumerate(spacing):
        swept = np.moveaxis(labels, axis, 0)
        changed = swept[1:] != swept[:-1]
        area = np.prod(spacing) / pitch
        for face in (swept[0], swept[-1], swept[:-1][changed], swept[1:][changed]):
            total += area * np.bincount(face.ravel(), minlength=count+1)
    return total[1:]


def measure_objects(labels, intensity=None, *, spacing_um=None, extended=None):
    """Measure each positive integer ID once, optionally using an aligned raw channel.

    Pass extended=True for all optional columns, or select "morphology", "fractal",
    "composite", "arborization" or a list of individual measurement names.
    Sholl distances need calibrated ZYX spacing. Undefined values are NaN.
    """
    if isinstance(labels,(str,Path)) and spacing_um is None:
        import tifffile
        with tifffile.TiffFile(labels) as tif:
            if tif.shaped_metadata:
                spacing_um=(tif.shaped_metadata[0] or {}).get("spacing_um")
    if isinstance(labels, SegmentationResult):
        if spacing_um is None:
            spacing_um = labels.calibration
        labels = labels.labels
    a = _image(labels)
    if a.dtype.kind not in "iu" or np.any(a < 0):
        raise ValueError("Labels need nonnegative integers, zero for background")
    pitch = _spacing(a.shape, spacing_um)
    ids, dense = np.unique(a, return_inverse=True)
    dense = dense.reshape(a.shape)
    if ids[0] == 0:
        ids = ids[1:]
    else:
        dense += 1
    n = len(ids)
    coords = np.nonzero(dense)
    index = dense[coords]

    def sums(weights=None):
        return np.bincount(index, weights=weights, minlength=n+1)[1:]

    sizes = sums()
    weights = None
    if intensity is not None:
        raw = _image(intensity)
        if raw.shape != a.shape:
            raise ValueError("Signal and labels must have identical shapes")
        weights = raw[coords].astype(float)
    integrated = sums(weights) if weights is not None else np.full(n, np.nan)
    boxes = ndi.find_objects(dense, max_label=n)
    calibrated = spacing_um is not None
    dim = a.ndim
    def quantity(name, power):
        return f"{name} (micron^{power})" if calibrated else f"{name} (pixel^{power})"
    data = {"Label": ids.astype(np.uint64), "Voxels": sizes, "IntDen": integrated, "Mean": integrated/sizes,
            quantity("Volume" if dim == 3 else "Area", dim): sizes * np.prod(pitch),
            quantity("Surface" if dim == 3 else "Perimeter", dim-1): _surface(dense, n, pitch)}
    if weights is not None:
        low,high=np.full(n,np.inf),np.full(n,-np.inf)
        np.minimum.at(low,index-1,weights)
        np.maximum.at(high,index-1,weights)
        # Population spread of the raw measurement channel, including zeroes.
        residual=weights-data["Mean"][index-1]
        data.update(Min=low,Max=high,StdDev=np.sqrt(sums(residual*residual)/sizes))
    else:
        for name in ("Min","Max","StdDev"):
            data[name]=np.full(n,np.nan)
    box_size = np.ones(n, dtype=np.int64)
    for ax, (key, extent) in enumerate(zip("XYZ", ("width", "height", "depth"))):
        if ax < dim:
            c = coords[-1-ax]
            center = sums(c)/sizes
            weighted = center.copy()
            if weights is not None:
                np.divide(sums(c*weights), integrated, out=weighted, where=integrated != 0)
            start = np.array([b[-1-ax].start for b in boxes], dtype=int)
            length = np.array([b[-1-ax].stop for b in boxes], dtype=int)-start
        else:
            center = weighted = start = np.zeros(n)
            length = np.ones(n, dtype=int)
        data.update({key: center, key+"M": weighted, "B"+key: start, "B-"+extent: length})
        box_size *= length
    data["B-volume (voxels)"] = box_size
    if dim == 3 and calibrated:
        data["B-volume (micron^3)"] = box_size*np.prod(pitch)
    settings={"method":"labels","spacing_um":pitch.tolist() if calibrated else None}
    if extended is not None:
        from .extended import select,append_columns
        keys=select(extended)
        if keys:
            append_columns(data,dense,boxes,pitch if calibrated else None,keys)
            settings["extended"]=list(keys)
    return SegmentationResult(a.copy(),pd.DataFrame(data),settings)


def connected_components(mask, *, min_size=1, max_size=None, exclude_xy_edges=False,
                         connectivity=None, intensity=None, spacing_um=None, extended=None):
    """Label connected foreground pixels. Default connectivity is 8 in 2D and 26 in 3D."""
    a = _image(mask)
    if a.dtype.kind != "b" and len(np.unique(a[a != 0])) > 1:
        raise ValueError("Expected a binary mask. Use measure_objects for object IDs.")
    if type(min_size) is not int or min_size < 1 or (max_size is not None and
            (type(max_size) is not int or max_size < min_size)):
        raise ValueError("Expected 1 <= min_size <= max_size")
    options = {2:{4:1, 8:2}, 3:{6:1, 18:2, 26:3}}[a.ndim]
    connectivity = max(options) if connectivity is None else connectivity
    if connectivity not in options:
        raise ValueError(f"Choose connectivity from {list(options)}")
    labels, count = ndi.label(a != 0, structure=ndi.generate_binary_structure(a.ndim, options[connectivity]))
    sizes = np.bincount(labels.ravel(), minlength=count+1)
    keep = sizes >= min_size
    keep[0] = False
    if max_size is not None:
        keep &= sizes <= max_size
    if exclude_xy_edges:
        keep[labels[..., [0,-1], :]] = False
        keep[labels[..., :, [0,-1]]] = False
    mapping = np.where(keep, np.cumsum(keep), 0).astype(np.int32)
    result = measure_objects(mapping[labels], intensity, spacing_um=spacing_um,extended=extended)
    result.settings.update(method="connected_components", connectivity=connectivity,
                           min_size=min_size, max_size=max_size, exclude_xy_edges=exclude_xy_edges)
    return result


def objects_counter_3d_plus(image, *, threshold, min_size=1, max_size=None,
                            exclude_xy_edges=False, connectivity=None, intensity=None,
                            spacing_um=None,extended=None):
    """Count connected nonzero voxels at or above the cutoff, matching FLASH's counter convention."""
    a = _image(image)
    if isinstance(threshold, bool) or not isinstance(threshold, (int,float)) or not np.isfinite(threshold):
        raise ValueError("Expected a finite threshold")
    result = connected_components((a != 0) & (a >= threshold), min_size=min_size,
        max_size=max_size, exclude_xy_edges=exclude_xy_edges, connectivity=connectivity,
        intensity=a if intensity is None else intensity, spacing_um=spacing_um,extended=extended)
    result.settings.update(method="3d_objects_counter_plus", threshold=threshold)
    return result


def segment(image, *, method="3d_objects_counter_plus", **options):
    """Apply a named segmentation method with its own parameters."""
    if method == "3d_objects_counter_plus":
        return objects_counter_3d_plus(image, **options)
    if method == "connected_components":
        return connected_components(image, **options)
    if method == "watershed":
        return watershed(image,**options)
    if method in MODELS:
        return segment_model(image,method=method,**options)
    if method == "predict":
        return predict(image,**options)
    if method == "labels":
        return measure_objects(image, **options)
    if method in ("otsu", "li", "triangle", "yen", "isodata"):
        from skimage import filters
        data = _image(image)
        # Automatic methods require contrast. Flat channels yield no foreground.
        cutoff = float(data.min()) if data.min()==data.max() else float(getattr(filters, "threshold_"+method)(data))
        options.setdefault("intensity", data)
        result = connected_components(data > cutoff, **options)
        result.settings.update(method=method, threshold=cutoff)
        return result
    raise ValueError(f"Unknown segmentation method {method!r}")


from .experiments import SweepResult, filter_objects, predict, sweep, watershed

from .models import MODELS, segment_model, model_session
from .trackmate import link_slices

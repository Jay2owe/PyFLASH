"""Single-field microscopy inputs. A field contains one time point."""
from dataclasses import dataclass, field
from PyFLASH.image_io import _observe_read
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd
import tifffile


def _text(value, key):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Give {key} as nonempty text")
    return value.strip()


@dataclass(frozen=True, eq=False)
class Field:
    """Aligned raw channels with experiment identity and optional object or region labels."""
    image: str
    subject: str
    condition: str
    channels: dict = field(repr=False)
    region: str = "Whole image"
    spacing_um: tuple | None = None
    labels: np.ndarray | None = field(default=None, repr=False)
    roi: np.ndarray | None = field(default=None, repr=False)

    frame: int = 1
    condition_axes: dict = field(default_factory=dict)
    hemisphere: str = ""
    notes: str = ""
    anatomy: str | None = None
    reviewed_regions: dict = field(default_factory=dict,repr=False)

    def __post_init__(self):
        if type(self.frame)!=int or self.frame<1:
            raise ValueError("Use one-based frame numbers")
        for key in ("image", "subject", "condition", "region"):
            object.__setattr__(self, key, _text(getattr(self,key),key))
        axes = {_text(k,"axis"): _text(v,"group") for k,v in self.condition_axes.items()}
        names={k.casefold() for k in axes}
        if "condition" in names or len(names)!=len(self.condition_axes):
            raise ValueError("Use distinct names for condition axes")
        object.__setattr__(self,"condition_axes",MappingProxyType(axes))
        channels = {_text(k,"channel"): np.asarray(v) for k,v in self.channels.items()}
        if not channels or len(channels)!=len(self.channels):
            raise ValueError("Channel names must be unique")
        shape = next(iter(channels.values())).shape
        for a in channels.values():
            if (a.shape!=shape or a.ndim not in (2,3) or not a.size or
                    a.dtype.kind not in "uif" or not np.isfinite(a).all()):
                raise ValueError("Each channel must be finite, grayscale and aligned in YX or ZYX order")
        object.__setattr__(self,"channels",MappingProxyType(channels))
        if self.spacing_um is not None:
            pitch = np.asarray(self.spacing_um,dtype=float)
            if pitch.shape!=(len(shape),) or not np.isfinite(pitch).all() or (pitch<=0).any():
                raise ValueError("Supply positive spacing in micrometres for each axis")
            object.__setattr__(self, "spacing_um", tuple(pitch.tolist()))
        if self.labels is not None:
            labels = np.asarray(self.labels)
            if labels.shape!=shape or labels.dtype.kind not in "iu" or (labels<0).any():
                raise ValueError("Object labels must be aligned nonnegative integers")
            object.__setattr__(self,"labels",labels)
        if self.roi is not None:
            mask = np.asarray(self.roi)
            if mask.dtype.kind!="b" or mask.shape not in (shape,shape[-2:]) or not mask.any():
                raise ValueError("Use a nonempty aligned boolean region mask")
            object.__setattr__(self,"roi",np.broadcast_to(mask,shape))

    @property
    def key(self):
        return self.condition, self.subject, self.image, self.region


def _tiff_spacing(tif, index, dims):
    series = tif.series[index]
    spacing_um = None
    meta = tif.imagej_metadata or {}
    if tif.ome_metadata:
        from xml.etree import ElementTree
        records=ElementTree.fromstring(tif.ome_metadata).findall(".//{*}Pixels")
        pixels=records[index] if index<len(records) else None
        if pixels is not None:
            factors={"µm":1,"um":1,"nm":.001,"mm":1000,"m":1e6}
            pitch=[]
            for axis in "ZYX":
                if axis not in dims:
                    continue
                key="PhysicalSize"+axis
                unit=pixels.get(key+"Unit","µm")
                if pixels.get(key) is None or unit not in factors:
                    break
                pitch.append(float(pixels.get(key))*factors[unit])
            else:
                spacing_um=pitch
    if spacing_um is None and meta.get("unit") in ("um","micron","microns","µm"):
        tags=series.pages[0].tags
        if all(k in tags for k in ("YResolution","XResolution")) and ("Z" not in dims or "spacing" in meta):
            spacing_um = ([meta["spacing"]] if "Z" in dims else []) + [
                tags[k].value[1]/tags[k].value[0] for k in ("YResolution","XResolution")]
    return spacing_um


def map_spacing(path):
    """Read the calibration of a single label map without decoding image pixels."""
    _observe_read(path)
    with tifffile.TiffFile(path) as tif:
        if len(tif.series)!=1:
            raise ValueError("Choose a single label map.")
        series = tif.series[0]
        axes = series.axes
        if ("Y" not in axes or "X" not in axes or len(set(axes))!=len(axes) or
                not set(axes)<=set("CZYX") or ("C" in axes and series.shape[axes.index("C")]!=1)):
            raise ValueError("Choose a single YX or ZYX map.")
        pitch = _tiff_spacing(tif, 0, axes)
        if pitch is None:
            return None
        values = np.asarray(pitch, dtype=float)
        if not np.isfinite(values).all() or (values<=0).any():
            raise ValueError("Invalid pixel size")
        return tuple(values.tolist())


def read_tiff(path, *, subject, condition, channels=None, axes=None, frame=None,
              spacing_um=None, image=None, region="Whole image", roi=None, labels=None, series_index=None):
    """Split a TIFF into named channels. Frames start at one and series_index at zero."""
    path = Path(path)
    _observe_read(path)
    with tifffile.TiffFile(path) as tif:
        if series_index is None and len(tif.series)!=1:
            raise ValueError("Select one series before loading")
        index=0 if series_index is None else series_index
        if type(index) is not int or not 0<=index<len(tif.series):
            raise ValueError("Choose a valid TIFF series index")
        series = tif.series[index]
        dims = series.axes if axes is None else axes.upper()
        if (len(dims)!=len(series.shape) or len(set(dims))!=len(dims) or
                not set("YX")<=set(dims)<=set("TCZYX")):
            raise ValueError(f"Check axes {dims!r} and give explicit T, C, Z, Y, X order")
        for page in series.pages:
            if page is None or any(start+length>page.parent.filehandle.size
                                   for start,length in zip(page.dataoffsets,page.databytecounts)):
                raise ValueError(f"Incomplete TIFF data in {path.name}. Check the original file.")
        data = series.asarray()
        if spacing_um is None:
            spacing_um = _tiff_spacing(tif, index, dims)
    if "T" in dims:
        t = dims.index("T")
        if type(frame) is not int or not 1<=frame<=data.shape[t]:
            raise ValueError("Choose a frame starting at 1")
        data = np.take(data,frame-1,axis=t)
        dims = dims.replace("T","")
    elif frame is not None and frame!=1:
        raise ValueError("Image has only one time point")
    if "C" not in dims:
        data,dims = data[None], "C"+dims
    data = data.transpose([dims.index(k) for k in "CZYX" if k in dims])
    names = [f"Channel {i+1}" for i in range(len(data))] if channels is None else channels
    if isinstance(names,str) or len(names)!=len(data) or len(set(names))!=len(data):
        raise ValueError("Give one unique name per channel")
    return Field(path.name if image is None else image,subject,condition,dict(zip(names,data)),
                 region,spacing_um,labels,roi,frame or 1)


def read_manifest(path, *, channels, **options):
    """Load TIFF paths relative to a CSV manifest. Preserve identifiers such as 01 and NA."""
    path = Path(path)
    _observe_read(path)
    table = pd.read_csv(path,dtype=str,keep_default_na=False)
    required = {"path","subject","condition"}
    if table.empty or not required<=set(table):
        raise ValueError("Manifest requires path, subject and condition")
    fields = []
    for row in table.to_dict("records"):
        args = options.copy()
        for key in ("image","region","axes","frame","labels","roi"):
            if row.get(key):
                value = row[key]
                if key in ("labels","roi"):
                    _observe_read(path.parent/value)
                    value = tifffile.imread(path.parent/value)
                    if key=="roi":
                        value = value != 0
                if key=="frame":
                    value = int(value)
                args[key]=value
        fields.append(read_tiff(path.parent/row["path"], subject=row["subject"],
                                 condition=row["condition"],channels=channels,**args))
    return fields


def demo_data(*, labelled=False):
    """Six deterministic two-channel fields from four synthetic subjects."""
    fields = []
    for i,(condition,subject,n) in enumerate([("A","01",1),("A","1",2),("B","02",2),("B","2",1)]):
        for j in range(n):
            z,y,x = np.ogrid[:5,:80,:96]
            mask = np.zeros((5,80,96),np.uint16)
            for k,(cy,cx) in enumerate(((22,22),(22,66),(56,22),(56,66))[:2+j+i%2]):
                mask[((z-2)**2/4+(y-cy)**2/64+(x-cx)**2/64)<=1] = k+1
            nuclei = np.where(mask,200,10).astype(np.uint16)
            signal = np.where(mask,30+10*i+4*j+mask,5).astype(np.uint16)
            fields.append(Field(f"F{j+1}",subject,condition,{"Nuclei":nuclei,"Signal":signal},
                                "Tissue",(2,.5,.5),mask if labelled else None))
    return fields

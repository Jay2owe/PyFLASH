"""Calibrated display units for the filter editor. Recipes always store pixels."""
import math
from pathlib import Path


def physical(value,unit):
    factor={"µm":1,"μm":1,"um":1,"micron":1,"microns":1,"micrometer":1,"micrometre":1,
            "nm":.001,"mm":1000,"m":1e6,"cm":1e4,"inch":25400}.get(str(unit).strip().lower())
    if factor and value is not None:
        try:
            number=float(value)*factor
            if math.isfinite(number) and number>0:
                return number
        except (TypeError,ValueError):
            pass
    return None


def pixel_sizes(path,index=0):
    """Resolve documented TIFF spacing in Z,Y,X order. Missing axes stay in pixels."""
    if not isinstance(path,(str,Path)) or Path(path).suffix.lower() not in (".tif",".tiff"):
        return None
    import tifffile
    from xml.etree import ElementTree
    with tifffile.TiffFile(path) as tif:
        if tif.ome_metadata:
            try:
                records=ElementTree.fromstring(tif.ome_metadata).findall(".//{*}Pixels")
            except ElementTree.ParseError:
                return None
            if index<len(records):
                node=records[index]
                return tuple(physical(node.get(k),node.get(k+"Unit","µm"))
                             for k in ("PhysicalSizeZ","PhysicalSizeY","PhysicalSizeX"))
            return None
        meta=tif.imagej_metadata or {}
        tags=tif.series[index].pages[0].tags
        unit=meta.get("unit")
        if not unit and "ResolutionUnit" in tags:
            unit={2:"inch",3:"cm"}.get(tags["ResolutionUnit"].value)
        sizes=[physical(meta.get("spacing"),meta.get("unit"))]
        for axis in ("YResolution","XResolution"):
            numerator,denominator=tags[axis].value if axis in tags else (0,0)
            sizes.append(physical(denominator/numerator,unit) if numerator else None)
        return tuple(sizes)


def scale(key,spacing):
    if not spacing:
        return None
    z,y,x=(None,*spacing) if len(spacing)==2 else spacing
    if key in ("sigma","radius","rolling","outer"):
        return x if x and y and math.isclose(x,y,rel_tol=1e-6,abs_tol=1e-9) else None
    return {"x":x,"y":y,"z":z}.get(key)


def detail(params,spacing):
    if "method" in params:
        factor=scale("radius",spacing)
        size=params.get("radius",15)*(factor or 1)
        color="white" if params.get("white",True) else "black"
        return f"{params['method']} · {size:g} {'µm' if factor else 'px'} · {color}"
    parts=[]
    for key,value in params.items():
        if key in ("method","white"):
            parts.append(value if key=="method" else ("white" if value else "black"))
            continue
        factor=scale(key,spacing)
        if factor:
            parts.append(f"{key}={value*factor:g} µm")
        elif key in ("sigma","radius","rolling","outer","x","y","z"):
            parts.append(f"{key}={value:g} px")
        else:
            parts.append(f"{key}={value:g}")
    return ", ".join(parts)

"""Native counterparts to Macro Builder named filters and a restricted IJM reader."""
import re

from .commands import COMMANDS
from .macro import Macro


def _particle(sigma,radius):
    return Macro().gaussian(sigma=sigma).subtract_background(radius=radius).median(radius=sigma)


def _byte(m,saturation=0):
    return m.enhance_contrast(saturated=saturation).multiply(value=255).to_8bit()


def _local(m):
    return _byte(m).auto_local_threshold().to_32bit()


def _puncta():
    density=_local(Macro().subtract_background(radius=50).gaussian_3d())
    edge=_local(Macro()).gaussian_3d().variance(radius=5)
    return (_byte(edge,1).combine("@input",operation="add",
            branch=_byte(density.gaussian_3d(x=8,y=8,z=2),1))
            .to_8bit().gaussian(sigma=3).minimum_3d(x=4,y=4,z=1))


PRESETS={
    "Default":_particle(2,20),
    "High signal-to-noise":_particle(2,20),
    "Clustered large particles":_particle(3,40),
    "Clustered small particles":_particle(1,10),
    "Intensity":Macro().median(radius=2).subtract_background(radius=50),
    "Microglia":Macro().mean(radius=2).subtract_background(radius=20),
    "Overlapping cellular marker":_particle(2,20).unsharp_mask(radius=10,mask=.7),
    "Diffuse objects (3D)":Macro().gaussian_3d().combine("@input",operation="subtract",
                           branch=Macro().gaussian_3d(x=15,y=15,z=4)).median_3d(x=1,y=1,z=1),
    "Puncta resolve (3D)":_puncta(),
}


def imagej_commands():
    titles={c.title.casefold():k for k,c in COMMANDS.items()}
    titles.update({"find edges":"sobel","edm":"distance_map","distance map":"distance_map",
                   "absolute":"abs","square root":"sqrt","reciprocal":"reciprocal",
                   "rotate 180 degrees":"rotate_180","flip horizontally":"flip_horizontal",
                   "flip vertically":"flip_vertical","convert to mask":"threshold","make binary":"threshold",
                   "min":"lower_bound","max":"upper_bound","mean 3d":"mean_3d",
                   "minimum 3d":"minimum_3d","maximum 3d":"maximum_3d"})
    titles["remove outliers"]="remove_bright"
    return titles


def from_imagej(text):
    """Read literal, line-oriented filters. Never evaluate expressions or window actions."""
    if re.search(r"(?m)^[ \t]*// @ihf-dag", text):
        from .imagej import read_graph
        return read_graph(text)
    titles=imagej_commands()
    result=Macro()
    pending=None
    for number,line in enumerate(text.splitlines(),1):
        line=line.partition("//")[0].strip()
        if not line:
            continue
        try:
            limits=re.fullmatch(r'setThreshold\(\s*([0-9+eE.-]+)\s*,\s*([0-9+eE.-]+)\s*\);',line)
            auto=re.fullmatch(r'setAutoThreshold\("([A-Za-z]+) dark"\);',line)
            if limits or auto:
                if pending:
                    raise ValueError("Convert the previous threshold to a mask first")
                pending=("threshold_range",dict(low=float(limits[1]),high=float(limits[2]))) if limits else ("threshold_"+auto[1].lower(),{})
                continue
            match=re.fullmatch(r'run\(\s*"([^"]+)"(?:\s*,\s*"([^"]*)")?\s*\)\s*;',line)
            if not match:
                raise ValueError("Expected one literal filter per line")
            title=match[1].removesuffix("...").casefold()
            if title in ("convert to mask","make binary"):
                if not pending or (match[2] or "").strip() not in ("","stack"):
                    raise ValueError("Use an explicit threshold followed by Convert to Mask")
                result=result.then(pending[0],**pending[1])
                pending=None
                continue
            if pending:
                raise ValueError("Convert the threshold to a mask before the next step")
            name=titles[title]
            params={}
            if name=="auto_local_threshold":
                params["white"]=False
            for token in (match[2] or "").split():
                if name=="auto_local_threshold" and token=="white" and not params["white"]:
                    params["white"]=True
                    continue
                if token=="stack":
                    continue
                key,eq,value=token.partition("=")
                if title=="remove outliers" and key=="which" and value in ("Bright","Dark"):
                    name="remove_"+value.lower()
                    continue
                key={("subtract_background","rolling"):"radius",("gamma","value"):"gamma",
                     ("translate","x"):"dx",("translate","y"):"dy"}.get((name,key),key)
                if not eq or key in params:
                    raise ValueError(f"Unsupported or repeated option {token!r}")
                if name=="auto_local_threshold" and key=="method":
                    params[key]=value
                    continue
                params[key]=int(value) if re.fullmatch(r"[+-]?\d+",value) else float(value)
            result=result.then(name,**params)
        except (TypeError,KeyError,ValueError) as exc:
            raise ValueError(f"ImageJ line {number} cannot be translated: {exc}") from exc
    if pending:
        raise ValueError("A display threshold requires Convert to Mask")
    if not result.steps:
        raise ValueError("No ImageJ commands found")
    return result

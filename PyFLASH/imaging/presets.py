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
    edge=_local(Macro()).multiply(value=255).gaussian_3d().variance(radius=5)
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


def from_imagej(text):
    """Translate literal run commands. Never execute code or ignore unsupported options."""
    titles={c.title.casefold():k for k,c in COMMANDS.items()}
    result=Macro()
    for number,line in enumerate(text.splitlines(),1):
        line=line.partition("//")[0].strip()
        if not line:
            continue
        try:
            match=re.fullmatch(r'run\(\s*"([^"]+)"(?:\s*,\s*"([^"]*)")?\s*\)\s*;',line)
            if not match:
                raise ValueError("Expected one literal run command per line")
            name=titles[match[1].removesuffix("...").casefold()]
            params={}
            for token in (match[2] or "").split():
                if token=="stack":
                    continue
                key,eq,value=token.partition("=")
                if name=="subtract_background" and key=="rolling":
                    key="radius"
                if not eq or key in params:
                    raise ValueError(f"Unsupported or repeated option {token!r}")
                params[key]=int(value) if re.fullmatch(r"[+-]?\d+",value) else float(value)
            result=result.then(name,**params)
        except (TypeError,KeyError,ValueError) as exc:
            raise ValueError(f"ImageJ line {number} cannot be translated: {exc}") from exc
    if not result.steps:
        raise ValueError("No ImageJ commands found")
    return result

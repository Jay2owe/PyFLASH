"""Build, save and replay image recipes with no viewer dependency."""
import numpy as np
from .macro import Macro, Step
from .batch import run_pipeline, read_image

__version__="0.1.0.dev0"

def demo_data():
    z,y,x=np.indices((7,150,200))
    rng=np.random.default_rng(42)
    out=rng.normal(12,4,z.shape)+x/12
    for i,j,r in [(45,50,13),(50,96,8),(106,138,20),(100,55,9),(49,155,11)]:
        out+=180*np.exp(-((y-i)**2+(x-j)**2)/r**2-((z-3)/3)**2)
    return np.clip(out,0,255).astype("uint8")


def launch(image=None):
    from .desktop import launch as start
    return start(image)

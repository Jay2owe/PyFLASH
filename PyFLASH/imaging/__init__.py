"""Image workflows with optional user interfaces."""
from .fields import Field, read_tiff, read_manifest, demo_data
from .macro import Macro
from .project import Project
from .workflow import ImagingResult, run_pipeline

from .measurement import measure_intensity, orient, select_region, read_regions, save_region, line_distance

from .optics import optical_psf
from .preparation import gaussian_psf, deconvolve, unmix, presentation, build_panels

from .analysis import analyze, intensity_only

__all__ = ["analyze","intensity_only","gaussian_psf","optical_psf","deconvolve","unmix","presentation","build_panels","measure_intensity","orient","select_region","read_regions","save_region","line_distance","Project","Field","Macro","ImagingResult","read_tiff","read_manifest","demo_data","run_pipeline"]

def launch(*,home=None):
    """Open the guided desktop or return the window in an existing Qt session."""
    import os,sys
    from importlib.util import find_spec
    if not any(name in sys.modules for name in ("qtpy","PyQt5","PyQt6","PySide2")) and find_spec("PySide6"):
        os.environ.setdefault("QT_API","pyside6")
    from .desktop import launch as start
    return start(home=home)

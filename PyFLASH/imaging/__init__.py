"""Image workflows with optional user interfaces."""
from .fields import Field, read_tiff, read_manifest, demo_data
from .macro import Macro
from .project import Project
from .workflow import ImagingResult, run_pipeline

from .measurement import measure_intensity, orient, select_region, read_regions, save_region, line_distance

from .preparation import gaussian_psf, deconvolve, unmix, presentation, build_panels

from .analysis import analyze, intensity_only

__all__ = ["analyze","intensity_only","gaussian_psf","deconvolve","unmix","presentation","build_panels","measure_intensity","orient","select_region","read_regions","save_region","line_distance","Project","Field","Macro","ImagingResult","read_tiff","read_manifest","demo_data","run_pipeline"]

def launch():
    """Open the guided desktop or return the window in an existing Qt session."""
    from .desktop import launch as start
    return start()

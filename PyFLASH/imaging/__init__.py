"""Image workflows with optional user interfaces."""
from .fields import Field, read_tiff, read_manifest, demo_data
from .macro import Macro
from .project import Project
from .workflow import ImagingResult, run_pipeline

__all__ = ["Project","Field","Macro","ImagingResult","read_tiff","read_manifest","demo_data","run_pipeline"]

def launch():
    """Open the guided desktop or return the window in an existing Qt session."""
    from .desktop import launch as start
    return start()

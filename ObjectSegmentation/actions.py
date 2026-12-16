"""Detect objects and link labelled slices."""
import json
import numpy as np
from . import segment, link_slices, _image, MODELS


def detect(image, method="3d_objects_counter_plus", **options):
    """Segment a grayscale TIFF or array. Supply threshold for the counter or use method otsu."""
    result = segment(image, method=method, **options)
    return {"tables": {"objects": json.loads(result.to_dataframe().to_json(orient="records", double_precision=15))},
            "_image": result.labels, "settings": result.settings}


def link(labels, *, distance=5., gap_distance=5., gap=1, spacing_um=None):
    """Link labels along depth with TrackMate. Requires a configured Fiji installation."""
    linked, info = link_slices(_image(labels), distance=distance, gap_distance=gap_distance,
                               gap=gap, spacing_um=spacing_um, return_info=True)
    return {"_image": linked, "settings": info}


def methods():
    """List named threshold and model methods."""
    return {"methods": ["3d_objects_counter_plus", "connected_components", "labels",
                        "watershed", "otsu", "li", "triangle", "yen", "isodata", *MODELS]}


def demo():
    """Measure two separated objects in a synthetic volume."""
    data = np.zeros((4, 24, 24), dtype=np.uint8)
    data[:, 2:6, 2:6] = data[:, 12:18, 12:18] = 200
    return detect(data, threshold=100)


ACTION_REGISTRY = {"segment": detect, "link_slices": link, "methods": methods, "demo": demo}

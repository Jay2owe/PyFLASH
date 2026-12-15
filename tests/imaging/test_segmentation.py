import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import tifffile

import ObjectSegmentation as seg

REF = Path(__file__).parent/"reference"/"flash-5.4.0"


def test_flash_540_reference():
    for name, digest in json.loads((REF/"hashes.json").read_text()).items():
        if not name.endswith(".jar"):
            assert hashlib.sha256((REF/name).read_bytes()).hexdigest() == digest
    data = tifffile.imread(REF/"Simulated-A01_LH_Demo.tif")
    original = tifffile.imread(REF/"labels.tif")
    result = seg.objects_counter_3d_plus(data[:,0], threshold=100, intensity=data[:,1],
                                         spacing_um=(2,1,1))
    assert result.count == 9
    np.testing.assert_array_equal(result.labels, original)
    expected = pd.read_csv(REF/"measurements.csv").sort_values("Label")
    for col in expected.columns:
        np.testing.assert_allclose(result.measurements[col], expected[col], atol=1e-9, rtol=0, err_msg=col)


def test_sparse_labels_and_empty(tmp_path):
    lab = np.array([[0, 403000, 1], [0, 1, 1]], dtype=np.int32)
    res = seg.measure_objects(lab, np.zeros_like(lab))
    assert res.count == 2 and res.measurements.Label.tolist() == [1,403000]
    assert res.measurements.XM.tolist() == res.centroids.X.tolist()
    res.save_labels(tmp_path/"a.tif")
    assert seg.measure_objects(tmp_path/"a.tif").count == 2
    with pytest.raises(FileExistsError):
        res.save_labels(tmp_path/"a.tif")
    assert seg.connected_components(lab==2).count == 0
    with pytest.raises(ValueError):
        seg.connected_components(lab)
    with pytest.raises(ValueError):
        seg.measure_objects(lab, np.zeros((2,2)))


def test_edges_cutoff_and_connectivity():
    image = np.zeros((3,7,7))
    image[0,2,2] = image[1,3,3] = image[2,0,0] = 100
    result = seg.objects_counter_3d_plus(image, threshold=100, exclude_xy_edges=True)
    assert result.count == 1 and result.mask.sum() == 2
    assert seg.segment(image, threshold=100, connectivity=6).count == 3
    assert seg.segment(image, threshold=101).count == 0
    assert seg.segment(image, threshold=0, min_size=2, max_size=2).count == 1
    assert seg.measure_objects(np.ones((2,2),int)).measurements.Voxels.tolist() == [4]


@pytest.mark.parametrize("method",["otsu","li","triangle","yen","isodata"])
def test_constant_auto(method):
    assert seg.segment(np.ones((4,4)),method=method).count==0


def test_retained_calibration(tmp_path):
    r=seg.measure_objects(np.eye(3,dtype=np.uint16),spacing_um=(.3,.6))
    r.save_labels(tmp_path/"labels.tif")
    back=seg.measure_objects(tmp_path/"labels.tif")
    assert back.calibration==[.3,.6]
    pd.testing.assert_frame_equal(r.measurements,back.measurements)

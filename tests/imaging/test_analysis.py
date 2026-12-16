import numpy as np
import pandas as pd
from PyFLASH import imaging as im


def test_task_replay(tmp_path):
    fields=im.demo_data()[:2]
    settings=dict(detection="Nuclei",threshold=100,signal="Signal",measurements=dict(
            profiles={"bins":5},planes=True,lines=[[[0,0],[95,0]]]*2,
            spatial=dict(primary="Nuclei",channel="Signal",segmentation={"threshold":10},radii=[1,2,5])))
    project=im.Project(fields,settings)
    r=project.run()
    assert len(r.tables["line_distance"])==5
    assert len(r.tables["spatial"])==10
    assert len(r.tables["curves"])==12
    assert len(r.tables["planes"])==20
    assert len(r.tables["profile_metrics"])==5
    f=fields[0]
    changes={f.key:np.where(r.segmentation[f.key].labels==2,0,r.segmentation[f.key].labels)}
    edited=project.review(r,changes)
    restored=im.Project.load(edited.save(tmp_path/"edited.zip")).run()
    assert len(restored.tables["profile_metrics"])==4
    pd.testing.assert_frame_equal(restored.tables["spatial"],edited.run().tables["spatial"])
    folder=restored.export(tmp_path/"out",excel=True)
    assert (folder/"partner-0001.tif").is_file() and (folder/"profiles.csv").is_file()


def test_intensity_only(tmp_path):
    p=im.Project(im.demo_data(),dict(method="intensity",signal="Signal",z_range=[1,2]))
    rows=im.Project.load(p.save(tmp_path/"image.zip")).run()
    assert rows.table_names==("summary","fields","planes")
    assert len(rows.tables["planes"])==12 and len(rows.summary)==4
    assert not rows.segmentation


def test_java_method_checks(tmp_path):
    import os
    from dataclasses import replace
    import pytest
    from PyFLASH.imaging.method_catalog import PRESETS
    if not os.environ.get("PYFLASH_OCS_JAR"):
        pytest.skip("requires the separately installed Object Colocalization Suite")
    field=im.demo_data()[0]
    field=replace(field,roi=np.ones_like(field.channels["Nuclei"],dtype=bool))
    checks=dict(chance=True,agreement=True,sweep=True,discovery=True,shuffles=3,seed=20260812)
    spatial=dict(primary="Nuclei",channel="Signal",segmentation={"threshold":10},radii=[1,2,5],
                 methods=list(PRESETS["Discovery - everything"]),checks=checks,
                 tolerance=5,overlap=50,jaccard=.5,containment=98)
    project=im.Project([field],dict(detection="Nuclei",threshold=100,signal="Signal",
                       measurements=dict(spatial=spatial)))
    result=im.Project.load(project.save(tmp_path/"checks.zip")).run()
    assert result.settings["measurements"]["spatial"]["checks"]==checks
    for key in ("ocs_chance","ocs_agreement","ocs_sweep","ocs_discovery"):
        assert not result.tables[key].empty
        assert set(result.tables[key].AnimalName)=={"01"}
    assert (result.export(tmp_path/"out")/"ocs_discovery.csv").is_file()

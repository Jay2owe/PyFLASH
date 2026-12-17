from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from PyFLASH import imaging as im


def test_project_replays_edits(tmp_path):
    p = im.Project(im.demo_data(),{"threshold":100,"macro":im.Macro().gaussian(sigma=.6)})
    initial = p.run()
    file = p.save(tmp_path/"raw.pyflash")
    with pytest.raises(FileExistsError):
        p.save(file)
    raw=im.Project.load(file)
    pd.testing.assert_frame_equal(raw.run().objects,initial.objects)
    first = p.fields[0]
    edit=initial.segmentation[first.key].labels.copy()
    edit[edit==1]=0
    reviewed=p.review(initial,{first.key:edit})
    name=reviewed.save(tmp_path/"reviewer's project.pyflash")
    ns={}
    exec(im.Project.replay_script(name),ns)
    assert ns["result"].fields.Count.iloc[0]==1
    assert initial.fields.Count.iloc[0]==2
    np.testing.assert_array_equal(ns["result"].segmentation[first.key].labels,edit)


def test_region_export(tmp_path):
    from PyFLASH.imaging.excel_summary import export_summary,metrics,PRESETS
    openpyxl=pytest.importorskip("openpyxl")
    from PyFLASH import imaging
    field = imaging.demo_data()[0]
    left = imaging.select_region(field, "Left", [(5, 5), (40, 5), (40, 38), (5, 38)])
    right = imaging.select_region(field, "Right", [(50, 5), (85, 5), (85, 38), (50, 38)])
    run = imaging.run_pipeline([left, right], threshold=100, centroid_roi=True)
    assert run.fields.Count.tolist()==[1,1]
    assert run.subject_data("Left").MeanCount.tolist()==[1]
    assert run.summary.Region.tolist()==["Left","Right"]
    assert set(metrics(run)[0].values)=={"A / Left","A / Right"}
    book=openpyxl.load_workbook(export_summary(tmp_path/"two.xlsx",run,settings=PRESETS[0]))
    try:
        labels={v for row in book[metrics(run)[0].sheet].values for v in row if isinstance(v,str)}
        assert {"A / Left","A / Right"}<=labels
    finally:
        book.close()


def test_region_survives(tmp_path):
    f=im.demo_data()[0]
    mask=np.zeros((80,96),bool)
    mask[:,:40]=True
    p=im.Project([replace(f,roi=mask)],dict(threshold=100))
    restored=im.Project.load(p.save(tmp_path/"crop.pyflash"))
    assert restored.run().fields.Count.item()==1

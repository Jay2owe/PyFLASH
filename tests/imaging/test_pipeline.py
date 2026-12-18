from dataclasses import replace
from pathlib import Path
import json

import numpy as np
import pandas as pd
import pytest
import tifffile

from PyFLASH import imaging as im

REF=Path(__file__).parent/"reference"/"flash-5.4.0"


def test_equal_subjects_and_raw_signal():
    fields = im.demo_data()
    raw = im.run_pipeline(fields, threshold=100)
    labelled = im.run_pipeline(im.demo_data(labelled=True))
    pd.testing.assert_frame_equal(raw.objects,labelled.objects)
    assert raw.fields.Count.tolist()==[2,3,4,2,3,3]
    assert raw.summary.AnimalName.tolist()==["01","1","02","2"]
    assert raw.summary.MeanCount.tolist()==[2,3.5,2.5,3]
    assert raw.summary.MeanObjectIntensity.tolist()==[31.5,44.25,53.75,62.]
    assert raw.group_summary("MeanCount").to_dataframe().n.tolist()==[2,2]
    exp=raw.to_experiment()
    assert len(exp.summary)==4 and exp.summary.AnimalName.nunique()==4
    recipe = im.Macro().multiply(value=2)
    changed = im.run_pipeline(fields,threshold=200,macro=recipe)
    pd.testing.assert_frame_equal(changed.objects,raw.objects)


def test_input_and_export(tmp_path):
    path=REF/"Simulated-A01_LH_Demo.tif"
    manifest=tmp_path/"fields.csv"
    manifest.write_text(f"path,condition,subject\n{path.resolve()},A,NA\n")
    fields=im.read_manifest(manifest,channels=["Nuclei","Signal"])
    assert fields[0].spacing_um==(2,1,1) and fields[0].subject=="NA"
    result=im.run_pipeline(fields,threshold=100)
    assert result.fields.Count.item()==9
    out=result.export(tmp_path/"out",excel=True)
    assert len(pd.read_excel(out/"tables.xlsx",sheet_name="objects"))==9
    assert json.loads((out/"settings.json").read_text())["fields"][0]["segmentation"]["threshold"]==100
    with pytest.raises(FileExistsError):
        result.export(out)
    np.testing.assert_array_equal(tifffile.imread(out/result.fields.LabelFile.item()),tifffile.imread(REF/"labels.tif"))


def test_roi_and_empty():
    f=im.demo_data()[0]
    mask=np.zeros((80,96),bool)
    mask[:,:40]=True
    assert im.run_pipeline(replace(f,roi=mask),threshold=100).fields.Count.item()==1
    empty=im.run_pipeline(f,threshold=256)
    assert empty.objects.empty and empty.summary.MeanCount.item()==0
    assert empty.summary.FieldsWithObjects.item()==0
    assert pd.isna(empty.summary.MeanObjectIntensity.item())
    with pytest.raises(ValueError):
        im.run_pipeline([f,f],threshold=100)
    with pytest.raises(ValueError):
        im.run_pipeline(im.demo_data(labelled=True),threshold=100)
    regions=im.run_pipeline([f,replace(f,region="other")],threshold=100)
    assert regions.summary.set_index("Region").MeanCount.to_dict()=={"Tissue":2,"other":2}
    with pytest.raises(ValueError,match="region"):
        regions.subject_data()
    assert regions.subject_data(region="other").MeanCount.item()==2


def test_group_comparison():
    result=im.run_pipeline(im.demo_data(),threshold=100)
    stats=result.compare_groups("MeanObjectIntensity",min_n=2,effect_ci=False,report_power=False)
    assert stats["n_rows"]==4
    assert [g["n_rows"] for g in stats["groups"]]==[2,2]
    assert stats["n_tests"]==1
    result.summary.loc[2,"AnimalName"]="01"
    with pytest.raises(ValueError,match="paired"):
        result.compare_groups("MeanCount")


def test_ome_frame_identity_and_nm_spacing(tmp_path):
    path=tmp_path/"image.ome.tif"
    data=np.zeros((2,3,2,10,12),np.uint16)
    data[1,:,1]=8
    tifffile.imwrite(path,data,ome=True,photometric="minisblack",metadata={
        "axes":"TZCYX","PhysicalSizeX":300,"PhysicalSizeXUnit":"nm",
        "PhysicalSizeY":400,"PhysicalSizeYUnit":"nm","PhysicalSizeZ":2,"PhysicalSizeZUnit":"µm"})
    f=im.read_tiff(path,channels=["Nuclei","Signal"],subject="01",condition="A",frame=2)
    assert f.spacing_um==(.0+2,.4,.3)
    assert im.measure_intensity(f).Frame.unique().tolist()==[2]
    assert im.intensity_only(f,"Signal").summary.MeanIntensity.item()==8

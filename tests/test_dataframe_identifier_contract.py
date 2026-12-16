import importlib.util
import shutil
import pytest
from reproducibility import dataframe_identifier_contract as contract

@pytest.mark.parametrize('row',contract.cases(),ids=lambda row:row['key'])
def test_exact_identifiers_and_unchanged_measurements_through_public_constructor(row,tmp_path):
    contract.check_identity()
    assert contract.production(row,tmp_path)==row['expected']
    assert not contract.COMPLETE_CAPABILITIES

@pytest.mark.parametrize('name',['source-manifest.json','dataframe-identifiers-functional-before-20261007-v3/frozen-before.json'])
def test_changed_identifier_evidence_refuses_before_constructing_a_table(tmp_path,monkeypatch,name):
    spec=importlib.util.spec_from_file_location('isolated_identifier_evidence',contract.__file__)
    isolated=importlib.util.module_from_spec(spec);spec.loader.exec_module(isolated)
    archive=tmp_path/'archive';shutil.copytree(contract.ARCHIVE,archive)
    target=archive/name;target.write_bytes(target.read_bytes()+b'\n');isolated.ARCHIVE=archive
    monkeypatch.setattr(isolated,'production',lambda *_:pytest.fail('Changed evidence reached a constructor'))
    with pytest.raises(ValueError,match='evidence'):isolated.validate(tmp_path/'output')


@pytest.mark.parametrize("options, expected", [
    ({}, ["1", "1", "2"]),
    ({"preserve_subject_text": False}, ["1", "1", "2"]),
    ({"preserve_subject_text": True}, ["01", "1", "2"]),
])
def test_image_subject_text_across_all_tables(options, expected, tmp_path):
    """The imaging opt-in is independent of the original constructor fixtures."""
    import pandas as pd
    from PyFLASH import from_dataframe
    from PyFLASH.dataframe import DataFrameExperiment
    raw = pd.DataFrame({"AnimalName": [" 01 ", "1", 2],
                        "Condition": ["A", "A", "B"], "Count": [11, 22, 33]})
    before = raw.copy(deep=True)
    for build in (DataFrameExperiment, from_dataframe):
        result = build(raw, group_col="Condition", subject_col="AnimalName",
                       file_path=str(tmp_path), summaries={"Field": raw},
                       data={"Signal": raw}, **options)
        for table in (result.summary, result.summaries["Field"], result.data["Signal"].df):
            assert table["AnimalName"].tolist() == expected
            assert table["Count"].tolist() == [11, 22, 33]
        pd.testing.assert_frame_equal(raw, before)

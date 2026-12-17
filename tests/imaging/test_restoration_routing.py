"""Restore every selected source even if intensity was configured after preparation."""
from PyFLASH.imaging.intensity_dialog import restoration_map


def test_history_preserves_sources_when_more_channels_are_added():
    history = dict(operation="Rotate left",previous=dict(
        operation="Restore detection channel", detection="B",
        restoration_channels={"B":{}, "A":{}},
        previous=dict(operation="Restore detection channel",detection="C")))
    keys=["A","B","C","C restored","B restored","A restored","Signal cleaned"]
    assert restoration_map(keys,history)=={"0":5,"1":4,"2":3}
    assert restoration_map(keys[:5],history)=={"1":4,"2":3}
    assert restoration_map(keys,None)=={}
    assert restoration_map(keys,dict(operation="Unmix",detection="A"))=={}

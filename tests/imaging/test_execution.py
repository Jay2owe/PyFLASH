"""Desktop stage dependencies and consistency against a fresh calculation."""
from threading import Event
from concurrent.futures import CancelledError

import numpy as np
import pandas as pd
import pytest

from PyFLASH.imaging import Project, demo_data
from PyFLASH.imaging.execution import Execution,StageCache
from PyFLASH.imaging.macro import Macro


def test_signal_does_not_resegment_but_threshold_and_pixel_edits_do():
    field=demo_data()[0]
    cache=StageCache()
    run=Execution(cache,Event())
    settings=dict(threshold=100,macro=Macro().gaussian(sigma=0.5))
    project=Project([field],settings)
    first=run.run(project)
    first.segmentation[field.key].labels.fill(0)
    project.settings["signal"]="Nuclei"
    second=run.run(project)
    assert cache.hits=={"labels":1,"filter":1}
    fresh=project.run()
    pd.testing.assert_frame_equal(second.objects,fresh.objects)
    assert second.settings==fresh.settings
    assert second.segmentation[field.key].labels.any()
    project.settings["threshold"]=110
    run.run(project)
    assert cache.hits=={"labels":1,"filter":2}
    field.channels["Nuclei"][0,0,0]+=1
    run.run(project)
    assert cache.hits=={"labels":1,"filter":2}
    assert cache.used<=cache.limit


def test_cancel_discards_partial_results():
    stop=Event()
    cache=StageCache()
    def interrupted(*args):
        stop.set()
        return StageCache.segment(cache,*args)
    cache.segment=interrupted
    with pytest.raises(CancelledError):
        Execution(cache,stop).run(Project(demo_data(),dict(threshold=100)))

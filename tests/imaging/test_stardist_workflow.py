"""Integration with the optional, separately installed Fiji StarDist workflow."""
import json
import os
from pathlib import Path

import pytest
import tifffile

from ObjectSegmentation import segment_model, stardist_bridge as backend


@pytest.mark.skipif(os.getenv("PYFLASH_TEST_TRAINING")!="1",reason="requires installed StarDist3D training runtime")
def test_tiny_training(tmp_path):
    example=backend.run("example",{"output":str(tmp_path/"pairs")})
    path=Path(example["config"])
    config=json.loads(path.read_text())
    config["data"]["manifest"]=str(path.parent/"pairs.csv")
    config["runtime"]["threads"]=1
    config["training"].update(epochs=1,steps=1)
    assert backend.run("validate",{"config":config})["dataset"]
    output=tmp_path/"training"
    request=dict(config=config,output=str(output))
    trained=backend.run("train",request)
    assert Path(trained["model"],"oc3d-model.json").is_file()
    assert backend.run("model_info",{"model":trained["model"]})["metadata"]
    array=tifffile.imread(path.parent/"specimen-6-image.tif")
    result=segment_model(array,method="stardist_3d",model_folder=trained["model"],spacing_um=(2,1,1))
    assert result.labels.shape==array.shape
    assert result.settings["weights_sha256"]
    report=backend.run("evaluate",dict(config=config,model=trained["model"],split="test",
                                       output=str(tmp_path/"evaluation")))
    assert report["answer"]
    def history(folder):
        return json.loads((folder/"training-state.json").read_text())["history"]
    first=history(output)
    resumed=backend.run("train",dict(request,resume=True,
        config={**config,"training":{**config["training"],"epochs":2}}))
    assert history(output)[:1]==first
    assert [row["epoch"] for row in history(output)]==[1,2]
    next_run=tmp_path/"fine-tuned"
    tuned=backend.run("train",dict(config=config,output=str(next_run),fine_tune=resumed["model"]))
    assert [row["epoch"] for row in history(next_run)]==[1]
    assert history(output)[-1]["epoch"]==2
    assert Path(tuned["model"]).parent==next_run
    assert backend.run("model_info",{"model":tuned["model"]})["metadata"]

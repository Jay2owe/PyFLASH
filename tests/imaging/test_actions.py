import json
import pandas as pd

from PyFLASH import control, imaging
from PyFLASH.actions import call_action


def test_actions(tmp_path,capsys):
    key="PyFLASH.image_actions.measure"
    assert "gaussian" in call_action("PyFLASH.image_actions.commands")["commands"]
    out=tmp_path/"job"
    code=control.main(["run",key,"--output",str(out),"--params",json.dumps(
        {"settings":{"threshold":100,"measurements":{"profiles":{"bins":6}}}})])
    assert code==0,capsys.readouterr().out
    path=out/"images"/"project.pyflash"
    r=imaging.Project.load(path).run()
    rows=call_action(key,parameters={"project_file":str(path)})["tables"]["summary"]
    pd.testing.assert_frame_equal(pd.DataFrame(rows),r.summary)
    assert len(r.tables["profile_metrics"])==17

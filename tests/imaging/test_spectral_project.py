"""Spectral outputs must survive preparation, save, reopen, measurement and export."""
import os
import numpy as np
import pytest

from PyFLASH.imaging import spectral as sp
from PyFLASH.imaging.project import Project


@pytest.mark.parametrize("goal",["image","mask","measure","score"])
def test_spectral_project(goal,tmp_path,monkeypatch):
    if os.environ.setdefault("QT_QPA_PLATFORM","offscreen")!="offscreen":
        pytest.skip("Offscreen only")
    from test_imaging_parity import W, Workspace
    from test_spectral import sample
    from PyFLASH.imaging.spectral_dialog import SpectralDialog
    app=W.QApplication.instance() or W.QApplication([])
    w=Workspace()
    f=sample()
    w.load(Project([f],dict(method="labels",signal="Target")),"Practice")
    w.show()
    app.processEvents()
    try:
        config=sp.defaults([f],"Target")
        config.update(goal=goal,bleed=["Bleed"],auto=["Auto"],stack=[] if goal=="score" else [sp.LINEAR])
        if goal=="mask":
            config["stack"].append(sp.THRESHOLD)
        def apply(dialog):
            states=sp.run_spectral([f],config)
            dialog.prepared,dialog.settings=sp.prepare(states,config)
            return W.QDialog.Accepted
        def select(*args):
            label="Spectral Decontamination (Experimental)"
            assert label in args[3]
            return label,True
        monkeypatch.setattr(W.QInputDialog,"getItem",select)
        monkeypatch.setattr(SpectralDialog,"exec_",apply)
        w.prepare()
        assert w.provenance["spectral"]["goal"]==goal
        assert len(w.fields[0].channels)==3+int(goal in {"image","mask"})
        w.measure()
        app.processEvents()
        w.goto(4)
        w.table_name.setCurrentText("Spectral_fields")
        app.processEvents()
        assert w.table_name.currentText()=="Spectral_fields"
        assert w.table.rowCount()==1
        if goal=="score":
            w.table_name.setCurrentText("Spectral_objects")
            assert w.table.rowCount()==2
        np.testing.assert_array_equal(w.fields[0].channels["Target"],f.channels["Target"])
        path=w.project().save(tmp_path/"prepared.pyflash")
        reopened=Project.load(path)
        fields=reopened.spectral_tables()["spectral_fields"]
        assert fields.iloc[0]["Target"]=="Target"
        assert fields.iloc[0]["raw_mean"]==pytest.approx(f.channels["Target"].mean())
        result=reopened.run(output=tmp_path/"measured")
        assert (tmp_path/"measured"/"spectral_fields.csv").is_file()
        if goal=="score":
            assert set(result.to_dataframe("spectral_objects").Label)=={4,7}
    finally:
        w.close()

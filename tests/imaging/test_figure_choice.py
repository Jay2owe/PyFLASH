"""Representative figure transfer through the controls and the isolated editor."""
import time
import numpy as np
from qtpy import API_NAME

from test_imaging_parity import app,Workspace,W,Q,QTest,click,capture
from PyFLASH.imaging.figure_choice import FigureChoice,measurements


def test_measurement_order(app):
    w=Workspace()
    try:
        w.measure()
        result=w.run_result
        expected=result.fields.Count.tolist()
        result.fields=result.fields.iloc[::-1].copy()
        result.fields.loc[result.fields.index[0],"ObjectMean"]=np.nan
        options=measurements(result,w.fields)
        assert options["Count"]==expected
        assert "ObjectMean" not in options
        assert "Frame" not in options
    finally:
        w.close()


def test_choose_figure(app,tmp_path,monkeypatch):
    import os
    from pathlib import Path
    import pandas as pd
    from PIL import Image
    if API_NAME=="PySide6":
        from FigurePanelBuilder.desktop import Window,_windows
        monkeypatch.setattr(Window,"confirm_close",lambda self:True)
    w=Workspace()
    w.show()
    w.measure()
    w.goto(4)
    app.processEvents()
    panel=None
    try:
        dialog=FigureChoice(w)
        dialog.options[1].setChecked(True)
        dialog.column_box.setCurrentText("Count")
        dialog.name.setText("Cell counts")
        choice=dialog.selection()
        assert choice["column"]=="Count"
        assert choice["values"]==w.run_result.fields.Count.tolist()
        if API_NAME!="PySide6":
            process=w.panel_editor(choice=choice,check=True)
            assert process is not None,w.status.text()
            try:
                assert process.wait(timeout=60)==0
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            return
        errors=[]
        def select():
            d=w.figure_choice
            try:
                assert not d.column_box.isVisible()
                QTest.mouseClick(d.cards[1],Q.Qt.LeftButton)
                assert d.options[1].isChecked() and d.column_box.isVisible()
                d.column_box.setCurrentText("Count")
                d.name.setText("Cell counts")
                capture(d,"figure-selection")
                click(d,"Assign conditions")
            except BaseException as exc:
                errors.append(exc)
                d.reject()
        Q.QTimer.singleShot(50,select)
        click(w,"Open FigurePanelBuilder editor")
        if errors:
            raise errors[0]
        panel=w.figure_window
        assert panel is not None,w.status.text()
        def wait():
            end=time.monotonic()+25
            while panel.job or panel.debounce.isActive() or not panel.figure_name:
                app.processEvents()
                time.sleep(.02)
                assert time.monotonic()<end,panel.status.text()
            app.processEvents()
        wait()
        assert panel.figure_name=="Cell counts"
        panel.steps[1].click()
        wait()
        sizes=((895,615),(1240,790))
        capture(panel,"figure-channels",sizes)
        panel.steps[2].click()
        wait()
        assert panel.result.settings["guiding_statistic"]=="Count",panel.status.text()
        actual=panel.result.measurements.drop_duplicates("image").guiding_value.tolist()
        assert actual==choice["values"]
        assert list(panel.plot.scores)==["Count"]
        assert len(panel.result.selected)==2
        capture(panel,"figure-guided",sizes)
        panel.steps[3].click()
        wait()
        chosen=list(panel.result.selected)
        ranges=panel.result.ranges.copy()
        panel.steps[4].click()
        wait()
        panel.destination.setText(str(tmp_path))
        panel.build_button.click()
        wait()
        folder=tmp_path/"Figure Panels"/"Cell_counts"
        project=folder/"figure.fpb.json"
        assert project.exists(),panel.status.text()
        support=folder/"Supporting files"
        counts=pd.read_csv(support/"group_quantification.csv")
        assert set(counts.StatisticName)=={"Count"}
        assert set(counts.loc[counts.Chosen,"SourceImage"])==set(chosen)
        np.testing.assert_allclose(counts.SectionValue,choice["values"])
        table=pd.read_csv(support/"manifest.csv",na_values=["not available"])
        assert set(table.SourceImageId)==set(chosen)
        for label,limits in ranges.items():
            rows=table[table.ChannelName==label]
            assert len(rows)==len(chosen)
            for entry in rows.itertuples():
                np.testing.assert_allclose([entry.DisplayMin,entry.DisplayMax],limits)
                assert Path(entry.PanelFile).is_file()
        paths={f"{group}/{file}" for group in ("A","B")
               for file in ("C1_Nuclei.png","C2_Signal.png","Merge.png")}
        def panels(root):
            individual=root/"Individual Images"
            return {p.relative_to(individual).as_posix() for p in individual.rglob("*.png")}
        assert panels(folder)==paths
        capture(panel,"figure-built",sizes)
        panel.close()
        panel=w.panel_editor(choice=dict(name="New",column=None,manual=False,values=None))
        wait()
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(project),""))
        before=_windows.copy()
        panel.open_project_button.click()
        wait()
        opened=_windows-before
        assert len(opened)==1,panel.status.text()
        panel.close()
        panel=opened.pop()
        wait()
        assert panel.result.selected==chosen and panel.result.ranges==ranges
        assert panel.figure_name=="Cell counts"
        assert panel.pages.currentIndex()==4
        second=tmp_path/"Rebuilt"
        panel.destination.setText(str(second))
        panel.build_button.click()
        wait()
        assert panels(second)==paths
        with Image.open(folder/"figure.png") as original, Image.open(second/"figure.png") as rebuilt:
            np.testing.assert_array_equal(np.asarray(original),np.asarray(rebuilt))
            if os.getenv("IMAGING_CAPTURE"):
                rebuilt.thumbnail((960,760))
                rebuilt.save(Path(os.environ["IMAGING_CAPTURE"])/"figure-rebuilt.png")
    finally:
        if panel:
            panel.close()
        w.close()

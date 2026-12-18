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


def compare_flash(w,folder,chosen,ranges,tmp_path):
    import os
    import subprocess
    import tifffile
    from pathlib import Path
    from PyFLASH.imaging.preparation import _panel_inputs
    images,_=_panel_inputs(w.fields,["Nuclei","Signal"])
    jars=os.pathsep.join([os.environ["FLASH_JAR"],str(Path(os.environ["FIJI_HOME"])/"jars"/"*")])
    def run(*args):
        subprocess.run(args,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    run("javac","-J-XX:ActiveProcessorCount=1","-cp",jars,"-d",tmp_path,
        Path(__file__).parent/"reference"/"FigureReference.java")
    picks=tmp_path/"suggestions.txt"
    counts=measurements(w.run_result,w.fields)["Count"]
    args=[value for field,count in zip(w.fields,counts,strict=True)
          for value in (field.condition,field.subject,field.image,str(count))]
    run("java","-XX:ActiveProcessorCount=1","-Xmx384m","-Djava.awt.headless=true",
        "-cp",str(tmp_path)+os.pathsep+jars,"flash.pipeline.representative.FigureReference",
        "recommend",picks,*args)
    recommended=[list(images)[int(i)] for i in picks.read_text().splitlines()]
    assert chosen==recommended
    for name in chosen:
        field=w.fields[list(images).index(name)]
        source=tmp_path/f"{field.condition}.tif"
        tifffile.imwrite(source,images[name],imagej=True,metadata={"axes":"ZCYX"})
        out=tmp_path/f"Flash-{field.condition}"
        out.mkdir()
        run("java","-XX:ActiveProcessorCount=1","-Xmx384m","-Djava.awt.headless=true",
            "-cp",str(tmp_path)+os.pathsep+jars,"flash.pipeline.representative.FigureReference",
            source,out,field.condition,*(f"{a:g}-{b:g}" for a,b in ranges.values()),field.subject)
        import pandas as pd
        from PIL import Image
        reference=pd.read_csv(out/"Figure Panels"/"Counts"/"Supporting files"/"manifest.csv",dtype=str)
        actual=pd.read_csv(folder/"Supporting files"/"manifest.csv",dtype=str)
        actual=actual[actual.Group==field.condition].set_index("ChannelName")
        assert set(reference.ChannelName)==set(actual.index)=={"Nuclei","Signal","Merge"}
        for row in reference.itertuples():
            match=actual.loc[row.ChannelName]
            assert match.Subject==row.Subject==field.subject
            assert match.ChannelIndex==row.ChannelIndex
            if row.ChannelName!="Merge":
                assert float(match.DisplayMin)==float(row.DisplayMin)
                assert float(match.DisplayMax)==float(row.DisplayMax)
            with Image.open(row.PanelFile) as java,Image.open(match.PanelFile) as python:
                np.testing.assert_array_equal(np.asarray(java.convert("RGB")),np.asarray(python.convert("RGB")),
                                              err_msg=f"{field.condition} {row.ChannelName}")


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
        assert panel.ranking.isVisible() and panel.ranking.currentText()=="Rank fields"
        defaults=list(panel.result.selected)
        assert panel.result.settings["rank_fields"]
        panel.ranking.setCurrentIndex(0)
        wait()
        subjects=list(panel.result.selected)
        panel.ranking.setCurrentIndex(1)
        wait()
        assert list(panel.result.selected)==defaults and defaults!=subjects
        capture(panel,"figure-fields",sizes)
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
        selection=pd.read_csv(support/"selection.csv")
        assert set(selection.AggregationUnit)=={"field"}
        assert set(selection.loc[selection.Suggested=="yes","SourceImage"])==set(chosen)
        assert set(selection.loc[selection.Chosen=="yes","SourceImage"])==set(chosen)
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
        assert panel.ranking.currentText()=="Rank fields"
        assert panel.pages.currentIndex()==4
        second=tmp_path/"Rebuilt"
        panel.destination.setText(str(second))
        panel.build_button.click()
        wait()
        assert panels(second)==paths
        if os.getenv("FLASH_JAR"):
            compare_flash(w,folder,chosen,ranges,tmp_path)
        with Image.open(folder/"figure.png") as original, Image.open(second/"figure.png") as rebuilt:
            np.testing.assert_array_equal(np.asarray(original),np.asarray(rebuilt))
            if os.getenv("IMAGING_CAPTURE"):
                rebuilt.thumbnail((960,760))
                rebuilt.save(Path(os.environ["IMAGING_CAPTURE"])/"figure-rebuilt.png")
    finally:
        if panel:
            panel.close()
        w.close()

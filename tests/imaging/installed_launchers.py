"""Exercise the installed desktop launchers in isolated Python processes."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time


def exercise(module):
    os.environ["QT_QPA_PLATFORM"]="offscreen"
    os.environ.pop("QT_API",None)
    if module=="MacroBuilder":
        from qtpy import QtWidgets as W, QtCore as C, QtGui as G
        from qtpy.QtTest import QTest
    else:
        from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
        from PySide6.QtTest import QTest
    captures=Path(os.environ.get("BACKGROUND_CHECKS_OUTPUT",tempfile.gettempdir()))
    error=[]
    checked=[]
    def check():
        try:
            app=W.QApplication.instance()
            assert app.platformName()=="offscreen"
            w=next(w for w in app.topLevelWidgets() if w.isVisible() and not w.parent())
            if module=="FigurePanelBuilder" and (w.pages.count()!=5 or not w.isEnabled()):
                C.QTimer.singleShot(100,check)
                return
            def ready(window):
                end=time.monotonic()+25
                while window.job or window.debounce.isActive():
                    app.processEvents()
                    time.sleep(.01)
                    assert time.monotonic()<end,window.status.text()
                app.processEvents()
                assert window.result is not None,window.status.text()

            def capture(window,label):
                app.processEvents()
                assert window.isVisible()
                assert window.grab().save(str(captures/(label+".png")))

            def click(widget):
                assert widget.isVisible() and widget.isEnabled()
                QTest.mouseClick(widget,C.Qt.LeftButton)
                app.processEvents()

            def check_group_images(editor,second_prefix):
                # Labels and focus borders can change even when the image is stale.
                def signal():
                    tile=editor.grid.cellWidget(0,2)
                    assert tile.isVisible() and not tile.image.isNull()
                    bounds=tile.rect().adjusted(10,10,-10,-10)
                    assert bounds.isValid()
                    return tile.image.toImage(),tile.grab(bounds).toImage()
                def switch(index):
                    QTest.mouseClick(editor.tabs,C.Qt.LeftButton,pos=editor.tabs.tabRect(index).center())
                    ready(editor)
                    assert editor.tabs.currentIndex()==index
                    return signal()
                original=list(editor.cards.names)
                first=signal()
                second=switch(1)
                assert editor.cards.names[0].startswith(second_prefix)
                assert set(original).isdisjoint(editor.cards.names)
                assert first[0]!=second[0] and first[1]!=second[1]
                assert switch(0)==first and list(editor.cards.names)==original
                assert switch(1)==second

            if module=="FigurePanelBuilder":
                ready(w)
                assert w.meta.rowCount()==6
                w.resize(1120,760)
                click(w.steps[2])
                ready(w)
                assert w.ranking.currentText()=="Rank subjects"
                check_group_images(w,"Treated")
                click(w.rails[1].title_button)
                assert w.pick_view.currentText()=="Signal"
                capture(w,"installed-chooser")
                click(w.steps[3])
                ready(w)
                name,(x,y,right,bottom)=w.preview.panels[1]
                centre=w.preview.mapFromScene(C.QPointF((x+right)/2,(y+bottom)/2))
                QTest.mouseMove(w.preview.viewport(),centre)
                app.processEvents()
                assert w.preview.turns.isVisible()
                capture(w,"installed-layout")
                annotations=w.dialogs["Annotations"]
                click(next(b for b in w.findChildren(W.QPushButton) if b.text().startswith("Annotations")))
                ready(w)
                capture(annotations,"installed-annotations")
                canvas=annotations.canvas
                note=dict(canvas.targets)["note"]
                start=(canvas.origin+note.center()*canvas.scale).toPoint()
                end=canvas.rect().center()
                QTest.mousePress(canvas,C.Qt.LeftButton,pos=start)
                QTest.mouseMove(canvas,end,delay=12)
                QTest.mouseRelease(canvas,C.Qt.LeftButton,pos=end)
                ready(w)
                assert w.fields["snap"].isChecked()
                moved=dict(canvas.targets)["note"]
                assert abs(moved.center().x()-canvas.image.width()/2)<2
                assert abs(moved.center().y()-canvas.image.height()/2)<2
                capture(annotations,"installed-annotation-center")
                QTest.keyClick(annotations,C.Qt.Key_Escape)
                ready(w)
                assert not w.free_positions
                QTest.mouseMove(w.preview.viewport(),C.QPoint(4,4))
                app.processEvents()
                QTest.mouseMove(w.preview.viewport(),centre+C.QPoint(3,2))
                app.processEvents()
                click(next(b for b in w.preview.turns.findChildren(W.QPushButton)
                           if b.toolTip()=="Rotate right"))
                ready(w)
                assert w.result.settings["orientations"][name]=="rotate-right"
                click(w.steps[4])
                ready(w)
                w.resize(895,615)
                folder=Path(tmp)/"Demo figure"
                w.destination.setText(str(folder))
                click(w.inline_build)
                ready(w)
                assert (folder/"figure.png").is_file() and w.open_output.isEnabled()
                assert "figure.png" in w.export_log.toPlainText()
                assert not w.pages.widget(4).verticalScrollBar().maximum()
                capture(w,"installed-export")
            elif module=="MacroBuilder":
                assert w.windowTitle()=="Macro Builder"
                click(w.tiles[1])
                r=w.child
                r.editor.search.setText("Gaussian Blur")
                click(next(b for b in r.findChildren(W.QPushButton) if b.text()=="Apply and record"))
                click(r.use)
                assert w.recipe.steps[-1].name=="gaussian"
                capture(w,"installed-macro")
                click(w.tiles[2])
                click(w.child.run_button)
                assert w.child.results
                w.child.close()
                click(w.tiles[0])
                editor=w.child
                from PIL import Image
                import numpy as np
                import tifffile
                raw=w.image[len(w.image)//2].astype("uint8")
                bitmap=Path(tmp)/"Practice.png"
                Image.fromarray(raw).save(bitmap)
                other=Path(tmp)/"Channels.ome.tif"
                partner=np.fliplr(raw).copy()
                tifffile.imwrite(other,np.stack([raw,partner]),ome=True,
                                 metadata={"axes":"CYX","PhysicalSizeX":.5,"PhysicalSizeY":.5},photometric="minisblack")
                original_file=W.QFileDialog.getOpenFileName
                original_item=W.QInputDialog.getItem
                original_text=W.QInputDialog.getText
                try:
                    W.QFileDialog.getOpenFileName=lambda *args:(str(bitmap),"")
                    click(next(b for b in editor.findChildren(W.QPushButton) if b.text()=="Open image"))
                    np.testing.assert_array_equal(editor.input,raw)
                    W.QFileDialog.getOpenFileName=lambda *args:(str(other),"")
                    W.QInputDialog.getItem=lambda *args:(args[3][1],True)
                    W.QInputDialog.getText=lambda *args,**kw:("Partner",True)
                    click(next(b for b in editor.findChildren(W.QPushButton) if b.text()=="Add channel"))
                    before=editor.raw.grab().toImage()
                    editor.primary.setCurrentText("Partner")
                    app.processEvents()
                    np.testing.assert_array_equal(editor.input,partner)
                    assert before!=editor.raw.grab().toImage()
                    capture(editor,"installed-partner")
                    click(next(b for b in editor.findChildren(W.QPushButton) if b.text()=="Open image"))
                    editor.editor.search.setText("Gaussian Blur")
                    editor.editor.inputs["sigma"].setValue(2)
                    click(next(b for b in editor.findChildren(W.QPushButton) if b.text()=="Add step"))
                    assert editor.editor.recipe.steps[-1].params["sigma"]==4
                    deadline=time.monotonic()+5
                    while editor.timer.isActive():
                        QTest.qWait(15)
                        assert time.monotonic()<deadline
                    np.testing.assert_array_equal(editor.output,editor.editor.recipe.run(editor.input))
                    capture(editor,"installed-width")
                    from MacroBuilder import Macro
                    e=editor.editor
                    e.set_recipe(Macro().to_8bit(),reset=True)
                    e.search.setText("Auto Local Threshold")
                    e.inputs["method"].setCurrentText("Phansalkar")
                    e.inputs["radius"].setValue(2.5)
                    e.inputs["white"].setChecked(False)
                    click(next(b for b in editor.findChildren(W.QPushButton) if b.text()=="Add step"))
                    deadline=time.monotonic()+5
                    while editor.timer.isActive():
                        QTest.qWait(15)
                        assert time.monotonic()<deadline
                    assert e.recipe.steps[-1].params["radius"]==5
                    np.testing.assert_array_equal(editor.output,Macro.from_imagej(e.recipe.to_imagej()).run(editor.input))
                    capture(editor,"installed-threshold")
                finally:
                    W.QFileDialog.getOpenFileName=original_file
                    W.QInputDialog.getItem=original_item
                    W.QInputDialog.getText=original_text
                    editor.close()
            else:
                assert w.windowTitle()=="FLASH Home"
                capture(w,"installed-home")
                from PyFLASH.imaging.fields import demo_data
                import numpy as np
                import tifffile
                directory=Path(tmp)/"Practice fields"
                for f in demo_data():
                    parent=directory/f.condition/f.subject
                    parent.mkdir(parents=True,exist_ok=True)
                    tifffile.imwrite(parent/(f.image+"_LH.tif"),np.stack(list(f.channels.values())),
                                     metadata={"axes":"CZYX"},photometric="minisblack")
                roster=directory/"animals.csv"
                roster.write_text("Animal,Condition,Treatment\n01,A,Drug\n1,A,Vehicle\n02,B,Drug\n2,B,Vehicle\n")
                click(next(b for b in w.findChildren(W.QPushButton) if b.text()=="+ New project"))
                builder=w.builder
                original_folder=W.QFileDialog.getExistingDirectory
                original_open=W.QFileDialog.getOpenFileName
                try:
                    W.QFileDialog.getExistingDirectory=lambda *a:str(directory)
                    W.QFileDialog.getOpenFileName=lambda *a:(str(roster),"")
                    click(next(b for b in builder.findChildren(W.QPushButton) if b.text()=="Add folder..."))
                    click(next(b for b in builder.findChildren(W.QPushButton) if b.text()=="Import roster..."))
                    assert len(list(builder.rows()))==6 and builder.axes==["Treatment"]
                    builder.root.setText(directory.name)
                    capture(builder,"installed-builder")
                    builder.root.setText(str(directory))
                    click(next(b for b in builder.findChildren(W.QPushButton) if b.text()=="Save && Open"))
                    assert (directory/"Practice fields.pyflash").is_file(),builder.status.text()
                    assert w.workspace.fields[0].condition_axes["Treatment"]=="Drug"
                    w.show()
                    w.workspace.close()
                finally:
                    W.QFileDialog.getExistingDirectory=original_folder
                    W.QFileDialog.getOpenFileName=original_open
                click(next(b for b in w.findChildren(W.QPushButton) if b.text()=="Use practice images"))
                assert w.workspace.fields
                workspace=w.workspace
                # Drive both modal windows, including the actual asynchronous preview.
                steps=[]
                def set_pitch():
                    d=app.activeModalWidget()
                    d.setTextValue("0.25 0.08 0.08")
                    d.accept()
                def choose_spacing():
                    d=app.activeModalWidget()
                    d.setTextValue("Set pixel spacing")
                    C.QTimer.singleShot(50,set_pitch)
                    d.accept()
                C.QTimer.singleShot(50,choose_spacing)
                workspace.prepare()
                assert tuple(workspace.fields[0].spacing_um)==(.25,.08,.08)
                def choose_operation():
                    d=app.activeModalWidget()
                    try:
                        assert isinstance(d,W.QInputDialog)
                        d.setTextValue("Restore detection channel")
                        steps.append("operation")
                        C.QTimer.singleShot(50,preview_restoration)
                        d.accept()
                    except BaseException as exc:
                        error.append(exc)
                        if d:
                            d.reject()
                def preview_restoration():
                    d=app.activeModalWidget()
                    try:
                        d.channel.setCurrentText("Signal")
                        d.model.setCurrentIndex(2)
                        d.iterations.setValue(2)
                        click(d.match_flash)
                        d.optical["width"].setValue(13)
                        d.optical["depth"].setValue(7)
                        d.scope.setCurrentText("Confocal")
                        capture(d,"installed-optics")
                        click(d.preview)
                        deadline=time.monotonic()+20
                        while d.worker is not None:
                            app.processEvents()
                            time.sleep(.01)
                            assert time.monotonic()<deadline
                        assert d.pages.currentIndex()==1,d.status.text()
                        assert not d.rendered.pixmap().isNull()
                        capture(d,"installed-restoration")
                        assert set(d.pairs)=={"Signal"}
                        click(d.back)
                        click(next(b for b in d.findChildren(W.QPushButton) if b.text()=="Select all"))
                        click(next(b for b in d.findChildren(W.QPushButton) if b.text()=="Copy to selected"))
                        d.channel.setCurrentText("Nuclei")
                        d.optical["wavelength_nm"].setValue(460.)
                        d.engine.setCurrentIndex(1)
                        d.algorithm.setCurrentIndex(1)
                        d.regularization.setValue(.002)
                        click(d.quick)
                        deadline=time.monotonic()+20
                        while d.worker is not None:
                            app.processEvents()
                            time.sleep(.01)
                            assert time.monotonic()<deadline
                        assert d.inline_image is not None,d.status.text()
                        capture(d,"installed-channel-settings")
                        click(d.preview)
                        while d.worker is not None:
                            app.processEvents()
                            time.sleep(.01)
                            assert time.monotonic()<deadline
                        assert set(d.pairs)=={"Nuclei","Signal"},d.status.text()
                        click(d.following)
                        assert d.preview_name=="Signal"
                        capture(d,"installed-channel-pairs")
                        steps.append("preview")
                    except BaseException as exc:
                        error.append(exc)
                    finally:
                        if d:
                            d.reject()
                C.QTimer.singleShot(50,choose_operation)
                workspace.prepare()
                if error:
                    raise error[0]
                assert steps==["operation","preview"]
                assert "Signal restored" not in workspace.fields[0].channels
                def choose_spectral():
                    d=app.activeModalWidget()
                    try:
                        d.setTextValue("Spectral Decontamination (Experimental)")
                        C.QTimer.singleShot(50,review_spectral)
                        d.accept()
                    except BaseException as exc:
                        error.append(exc)
                        if d:
                            d.reject()
                def review_spectral():
                    d=app.activeModalWidget()
                    try:
                        d.target.setCurrentText("Signal")
                        d.roles["bleed","Nuclei"].setChecked(True)
                        capture(d,"installed-spectral")
                        click(d.next)
                        assert d.page=="Conditions",d.status.text()
                        click(d.next)
                        assert d.page=="Correction stack",d.status.text()
                        d.preset.setCurrentText("Basic")
                        d.numbers["strength"].setValue(.25)
                        d.numbers["mask_percentile"].setValue(98)
                        capture(d,"installed-spectral-stack")
                        click(d.next)
                        d.sweep.setChecked(False)
                        click(d.next)
                        deadline=time.monotonic()+20
                        while not d.next.isEnabled():
                            app.processEvents()
                            time.sleep(.01)
                            assert time.monotonic()<deadline
                        assert d.page=="Preview",d.status.text()
                        capture(d,"installed-spectral-preview")
                        click(d.next)
                        assert d.page=="Run",d.status.text()
                        capture(d,"installed-spectral-results")
                        click(d.next)
                    except BaseException as exc:
                        error.append(exc)
                        if d:
                            d.reject()
                C.QTimer.singleShot(50,choose_spectral)
                workspace.prepare()
                if error:
                    raise error[0]
                assert len(workspace.project().spectral_tables()["spectral_fields"])==6
                assert "Signal cleaned" in workspace.fields[0].channels
                workspace.measure()
                workspace.goto(4)
                workspace.table_name.setCurrentText("Spectral_fields")
                assert workspace.table_name.currentText()=="Spectral_fields"
                assert workspace.table.rowCount()==6
                table=workspace.project().spectral_tables()["spectral_fields"]
                assert (table["corrected_mean"]>0).all()
                assert table["positive_fraction"].between(.00001,.99999).all()
                capture(workspace,"installed-spectral-table")
                workspace.load_demo()
                workspace.goto(2)
                workspace.method.setCurrentIndex(workspace.methods.index("cellpose"))
                controls=workspace.model_settings
                controls.companion.setCurrentText("Signal")
                controls.companion_filter.setCurrentText("Raw")
                assert workspace.project().settings["model_options"]["companion_channel"]=="Signal"
                capture(workspace,"installed-companion")
                workspace.method.setCurrentIndex(0)
                def set_extended():
                    window=app.activeModalWidget()
                    try:
                        for check in window.groups.values():
                            check.click()
                        window.bounds["skeleton_voxels"][-2].setText("1")
                        capture(window,"installed-extended")
                        click(window.apply)
                    finally:
                        if window.isVisible():
                            window.reject()
                C.QTimer.singleShot(0,set_extended)
                click(workspace.extended_button)
                workspace.preview_field()
                assert workspace.preview_result.count>0
                assert "skeleton_voxels" in workspace.preview_result.measurements
                workspace.load_demo()
                workspace.show_pipeline(True)
                capture(workspace,"installed-pipeline")
                panel=workspace.pipeline
                panel.recipe.setCurrentIndex(1)
                panel.recipe.activated.emit(1)
                assert len(panel.stages())==6
                capture(workspace,"installed-recipe")
                click(next(b for b in panel.findChildren(W.QPushButton) if b.text()=="Check my data"))
                capture(panel.dialog,"installed-preflight")
                click(next(b for b in panel.dialog.findChildren(W.QPushButton) if b.text()=="Close"))
                workspace.load_demo()
                workspace.show_pipeline(True)
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.text()=="Set Up Configuration"))
                setup=workspace.pipeline.dialog
                click(setup.next)
                setup.limit.setChecked(True)
                click(setup.next)
                click(setup.next)
                setup.windows[0][0].setValue(2)
                setup.windows[0][1].setValue(3)
                click(next(b for b in setup.findChildren(W.QPushButton) if b.text()=="Apply to all"))
                click(setup.next)
                assert setup.pages.currentIndex()==4,setup.error.text()
                capture(setup,"installed-quality")
                click(setup.next)
                click(setup.next)
                assert workspace.configuration["windows"]==[[2,3]]*len(workspace.fields)
                workspace.pipeline.run()
                assert workspace.run_result is not None,workspace.status.text()
                assert all(not seg.labels[[0,3,4]].any() for seg in workspace.run_result.segmentation.values())
                workspace.goto(0)
                workspace.show_pipeline(True)
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.text()=="Draw ROIs"))
                dialog=workspace.pipeline.dialog
                dialog.name.setText("Left")
                dialog.subset.setCurrentIndex(1)
                click(next(b for b in dialog.findChildren(W.QPushButton) if b.isVisible() and b.text()=="Add region"))
                dialog.table.cellWidget(1,0).setText("Right")
                dialog.table.cellWidget(1,1).setCurrentText("Signal")
                capture(dialog,"installed-region-channels")
                click(dialog.next)
                assert dialog.next.text()=="Draw"
                click(next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Select all"))
                capture(dialog,"installed-region-images")
                click(dialog.next)
                assert dialog.slice.minimum()==2 and dialog.slice.maximum()==3
                for offset,key in ((0,"Nuclei"),(44,"Signal")):
                    for i in range(len(workspace.fields)):
                        assert dialog.raw() is workspace.fields[i].channels[key]
                        for x,y in ((4,4),(41,4),(41,40),(4,40)):
                            QTest.mouseClick(dialog.canvas.viewport(),C.Qt.LeftButton,
                                             pos=dialog.canvas.mapFromScene(offset+x+.5,y+.5))
                        if i==0:
                            capture(dialog,"installed-region-right" if offset else "installed-regions")
                        click(dialog.next)
                assert workspace.region_sets["Right"]["channel"]=="Signal"
                assert not dialog.isVisible(),dialog.error.text()
                measured=workspace.project().run()
                assert measured.fields.groupby("Region").size().to_dict()=={"Left":6,"Right":6}
                assert measured.fields.loc[measured.fields.Region=="Left","Count"].tolist()==[1]*6
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.accessibleName()=="3D Object Analysis settings"))
                settings=workspace.pipeline.dialog
                settings.scroll.verticalScrollBar().setValue(settings.scroll.verticalScrollBar().maximum())
                settings.regions["Right"].click()
                capture(settings,"installed-object-regions")
                click(next(b for b in settings.findChildren(W.QPushButton) if b.text()=="Apply"))
                assert workspace.project().run().fields.Count.tolist()==[1]*6
                workspace.pipeline.run()
                workspace.goto(0)
                workspace.show_pipeline(True)
                click(workspace.pipeline.stats)
                stats=workspace.statistics_dialog
                click(next(b for b in stats.findChildren(W.QPushButton) if b.text()=="Assign conditions..."))
                capture(stats.conditions_dialog,"installed-stat-groups")
                click(next(b for b in stats.conditions_dialog.findChildren(W.QPushButton) if b.text()=="Cancel"))
                click(next(b for b in stats.findChildren(W.QPushButton) if b.text()=="Run"))
                assert stats.data is not None and stats.data.Test.iloc[0]=="Mann-Whitney U",stats.info.text()
                capture(stats,"installed-statistics")
                stats.close()
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.accessibleName()=="Fluorescence Intensity Analysis settings"))
                d=workspace.pipeline.dialog
                d.binary[0].setChecked(True)
                d.use_spatial.setChecked(True)
                click(d.next)
                d.mask.setCurrentIndex(1)
                capture(d,"installed-intensity")
                click(d.next)
                spatial=d.spatial_dialog
                capture(spatial,"installed-spatial")
                click(spatial.run)
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton) if b.text()=="Run"))
                measured=workspace.run_result
                assert measured is not None,workspace.status.text()
                # Six fields, two channels and two selected slices for each named region.
                counts=measured.tables["planes"].groupby("Region").size().to_dict()
                assert counts=={"Left":24,"Right":24},counts
                assert measured.tables["intensity_spatial"].shape[0]>0
                assert measured.fields.Count.tolist()==[1]*6
                workspace.goto(0)
                workspace.show_pipeline(True)
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.accessibleName()=="Line Distance Analysis settings"))
                d=workspace.pipeline.dialog
                d.source.setCurrentIndex(1)
                click(d.next)
                for i in range(6):
                    for y in (1,77):
                        QTest.mouseClick(d.canvas.viewport(),C.Qt.LeftButton,
                                         pos=d.canvas.mapFromScene(40.5,y+.5))
                    if i==0:
                        capture(d,"installed-landmark")
                    click(d.next)
                click(d.next)
                assert workspace.selected_landmarks==["Ventricle wall"]
                data=workspace.project().run().tables["line_distance"]
                assert len(data)==6 and (data.Distance==9).all()
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton) if b.text()=="Run"))
                workspace.goto(0)
                workspace.show_pipeline(True)
                click(workspace.pipeline.results)
                combine=workspace.pipeline.dialog
                capture(combine,"installed-combine")
                click(next(b for b in combine.findChildren(W.QPushButton) if b.text()=="Combine"))
                assert workspace.table_name.currentText()=="Combined"
                assert workspace.table.rowCount()==4
                assert workspace.run_result.tables["combined"].Count.sum()==6
                workspace.goto(0)
                workspace.show_pipeline(True)
                click(workspace.pipeline.stats)
                stats=workspace.statistics_dialog
                click(next(b for b in stats.findChildren(W.QPushButton) if b.text()=="Run"))
                assert workspace.latest_stats is not None,stats.info.text()
                stats.close()
                click(workspace.pipeline.excel)
                excel=workspace.pipeline.dialog
                capture(excel,"installed-excel")
                target=Path(tmp)/"summary.xlsx"
                save=W.QFileDialog.getSaveFileName
                try:
                    W.QFileDialog.getSaveFileName=lambda *a,**k:(str(target),"")
                    click(excel.export)
                finally:
                    W.QFileDialog.getSaveFileName=save
                assert excel.path==target
                from zipfile import ZipFile
                with ZipFile(target) as book:
                    xml=book.read("xl/workbook.xml")
                    assert b"Statistics" in xml and b"Data Summary" in xml
                click(workspace.pipeline.display)
                display=workspace.pipeline.dialog
                click(next(b for b in display.findChildren(W.QPushButton) if b.text()=="Preview"))
                assert not display.preview.pixmap().isNull()
                capture(display,"installed-presentation")
                display.close()
                click(next(b for b in workspace.pipeline.findChildren(W.QPushButton)
                           if b.accessibleName()=="3D Object Analysis settings"))
                objects=workspace.pipeline.dialog
                objects.rows["Signal"][0].click()
                objects.methods["box"].click()
                objects.marker.setCurrentText("Nuclei")
                objects.process.click()
                capture(objects,"installed-object-settings")
                click(next(b for b in objects.findChildren(W.QPushButton) if b.text()=="Apply"))
                objects.child.targets["Signal"].click()
                capture(objects.child,"installed-process")
                click(next(b for b in objects.child.findChildren(W.QPushButton) if b.text()=="Apply"))
                workspace.pipeline.run()
                assert len(workspace.run_result.tables["colocalization_1"])==6
                assert "Length" in workspace.run_result.tables["colocalization_2"]
                workspace.load_demo()
                workspace.measure()
                workspace.goto(4)
                app.processEvents()
                def choose_metric():
                    d=workspace.figure_choice
                    try:
                        click(d.cards[1])
                        assert d.options[1].isChecked() and d.column_box.isVisible()
                        d.column_box.setCurrentText("Count")
                        d.name.setText("Cell counts")
                        capture(d,"installed-figure-statistic")
                        click(next(b for b in d.findChildren(W.QPushButton) if b.text()=="Assign conditions"))
                    except BaseException as exc:
                        error.append(exc)
                        d.reject()
                C.QTimer.singleShot(50,choose_metric)
                click(next(b for b in workspace.findChildren(W.QPushButton)
                           if b.text()=="Open FigurePanelBuilder editor" and b.isVisible()))
                if error:
                    raise error[0]
                editor=workspace.figure_window
                end=time.monotonic()+20
                while not editor.figure_name:
                    app.processEvents()
                    assert time.monotonic()<end
                ready(editor)
                click(editor.steps[2])
                ready(editor)
                assert list(editor.plot.scores)==["Count"]
                capture(editor,"installed-figure-candidates")
                assert editor.ranking.currentText()=="Rank fields"
                check_group_images(editor,"0004 B")
                capture(editor,"installed-figure-group-b")
                editor.close()
                w.workspace.close()
            w.close()
            checked.append(True)
        except BaseException as exc:
            error.append(exc)
        finally:
            if checked or error:
                W.QApplication.instance().quit()

    class TestApplication(W.QApplication):
        def __init__(self,*args):
            super().__init__(*args)
            if os.name=="nt":
                for font in ("segoeui.ttf","segoeuib.ttf","consola.ttf"):
                    G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/font))
                self.setFont(G.QFont("Segoe UI",10))
            C.QTimer.singleShot(0,check)

    with tempfile.TemporaryDirectory() as tmp:
        original=C.QSettings
        def isolated(*args):
            return original(str(Path(tmp)/"prefs.ini"),original.IniFormat)
        C.QSettings=isolated
        W.QApplication=TestApplication
        runpy.run_module(module,run_name="__main__")
        if error:
            raise error[0]
        assert checked
        path=Path(sys.modules[module].__file__).resolve()
        assert "site-packages" in path.parts,path
        print(module,path,flush=True)


if __name__=="__main__":
    if len(sys.argv)==2:
        exercise(sys.argv[1])
    else:
        for module in ("FigurePanelBuilder","MacroBuilder","PyFLASH.imaging"):
            subprocess.run([sys.executable,"-I",str(Path(__file__).resolve()),module],
                           cwd=Path.home(),check=True,timeout=180,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))

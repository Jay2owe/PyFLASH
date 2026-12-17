"""Test registered widget on real napari layers without showing any window."""
import os
from pathlib import Path
import numpy as np
import pytest

if os.getenv("PYFLASH_HIDDEN_GL")=="1":
    os.environ["QT_QPA_PLATFORM"]="windows"
napari=pytest.importorskip("napari")
from PyFLASH.imaging import Project, demo_data, run_pipeline
from PyFLASH.imaging.napari_widget import ImagingDock


def test_dock(tmp_path):
    import npe2
    manifest=npe2.PluginManifest.from_file(Path(__file__).parents[2]/"PyFLASH/napari.yaml")
    assert manifest.contributions.commands[0].python_name.endswith(":ImagingDock")
    gpu=os.getenv("PYFLASH_HIDDEN_GL")=="1"
    if gpu:
        viewer=napari.Viewer(show=False)
    else:
        from qtpy.QtWidgets import QApplication
        from napari.components import ViewerModel
        app=QApplication.instance() or QApplication([])
        if os.name=="nt":
            from qtpy import QtGui as G
            for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
                G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
            app.setFont(G.QFont("Segoe UI",9))
        viewer=ViewerModel()
    try:
        field=demo_data()[0]
        for name,a in field.channels.items():
            viewer.add_image(a.copy(),name=name,scale=field.spacing_um)
        installed=os.getenv("PYFLASH_INSTALLED")=="1"
        if installed:
            import PyFLASH
            assert "site-packages" in PyFLASH.__file__
            manager=npe2.PluginManager.instance()
            manager.discover()
            plugin=manager.get_manifest("PyFLASH-analysis")
            assert plugin.contributions.commands[0].python_name==manifest.contributions.commands[0].python_name
        if installed and gpu:
            _,dock=viewer.window.add_plugin_dock_widget("PyFLASH-analysis","PyFLASH imaging")
        else:
            dock=ImagingDock(viewer)
        dock.subject.setText(field.subject)
        dock.condition.setText(field.condition)
        dock.calibration.setChecked(True)
        dock.method.setCurrentText("StarDist · 2D + TrackMate")
        opts=dock.project().settings
        assert opts["method"]=="stardist_trackmate" and opts["model_options"]["gap"]==1
        dock.method.setCurrentIndex(dock.method.count()-1)
        dock.model_settings.companion.setCurrentText("Signal")
        dock.refresh()
        assert dock.project().settings["model_options"]["companion_channel"]=="Signal"
        dock.method.setCurrentIndex(0)
        if not gpu:
            from qtpy import QtWidgets as W
            dock.show()
            dock.tabs.setCurrentIndex(2)
            dock.filters.min_size.setValue(5)
            assert dock.project().settings["min_size"]==5
            dock.filters.min_size.setValue(1)
            next(w for w in dock.findChildren(W.QPushButton) if w.text()=="Count into new labels").click()
            assert dock.tabs.currentIndex()==3,dock.status.text()
            labels=viewer.layers[dock.labels.currentText()]
            dest=os.getenv("BACKGROUND_CHECKS_OUTPUT")
            if dest:
                for width in (360,540):
                    dock.resize(width,570)
                    for i in range(dock.tabs.count()):
                        dock.tabs.setCurrentIndex(i)
                        app.processEvents()
                        app.processEvents()
                        assert dock.tabs.currentWidget().horizontalScrollBar().maximum()==0,dock.tabs.tabText(i)
                        assert dock.grab().save(str(Path(dest)/f"napari-{i}-{width}.png"))
        else:
            labels=dock.count()
        assert labels is not None,dock.status.text()
        assert len(dock.measure().objects)==2
        assert np.array_equal(labels.data,run_pipeline(field,threshold=100).segmentation[field.key].labels)
        if gpu:
            from qtpy.QtWidgets import QApplication
            if not installed:
                viewer.window.add_dock_widget(dock,name="PyFLASH")
            viewer.dims.set_current_step(0,2)
            viewer.reset_view()
            QApplication.processEvents()
            assert not viewer.window._qt_window.isVisible()
            dest=os.getenv("IMAGING_CAPTURE")
            if dest:
                from PIL import Image
                Image.fromarray(viewer.window._qt_viewer.canvas._scene_canvas.render()).save(Path(dest)/"napari.png")
        labels.data[labels.data==1]=0
        assert len(dock.measure().objects)==1
        snapshot=dock.project(True).save(tmp_path/"edited.zip")
        loaded=Project.load(snapshot)
        assert loaded.run().settings["before_review"]["signal"]=="Signal"
        assert len(loaded.run().objects)==1
        assert dock.preview() is not None,dock.status.text()
        labels.translate=(0,2,1)
        assert dock.measure() is None
        assert "positions" in dock.status.text()
    finally:
        if gpu:
            viewer.close()
        elif "dock" in locals():
            dock.close()

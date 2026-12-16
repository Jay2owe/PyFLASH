"""Exercise the visible editor rather than calling its callbacks."""
import os
import json
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.environ["QT_QPA_PLATFORM"] != "offscreen":
    pytest.skip("Requires offscreen Qt", allow_module_level=True)
pytest.importorskip("FigurePanelBuilder")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest


def wait(predicate, message):
    deadline = time.monotonic() + 30
    while not predicate():
        QTest.qWait(20)
        time.sleep(.015)
        assert time.monotonic() < deadline, message()


def click(widget):
    assert widget.isVisible() and widget.isEnabled(), widget.text()
    QTest.mouseClick(widget, Qt.LeftButton)
    QApplication.processEvents()


@pytest.mark.parametrize("embedded", [True, False])
def test_click_export(embedded, tmp_path):
    import FigurePanelBuilder as fpb
    from FigurePanelBuilder.desktop import Window
    from PyFLASH import imaging
    app = QApplication.instance() or QApplication([])
    if os.name == "nt":
        from PySide6.QtGui import QFontDatabase
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / face))
    host = None
    if embedded:
        host = imaging.launch()
        host.measure()
        assert host.run_result is not None, host.status.text()
        host.goto(4)
        app.processEvents()
        button = next(b for b in host.findChildren(QPushButton) if "Open FigurePanelBuilder" in b.text())
        click(button)
        windows = [w for w in app.topLevelWidgets() if isinstance(w, Window) and w.isVisible()]
        assert windows, host.status.text()
        w = windows[0]
    else:
        w = fpb.launch()
    def ready():
        QTest.qWait(250)
        wait(lambda: not w.job and not w.debounce.isActive(), w.status.text)
        app.processEvents()
    def shot(name):
        if os.getenv("IMAGING_CAPTURE"):
            assert w.grab().save(str(Path(os.environ["IMAGING_CAPTURE"]) / f"editor-{embedded}-{name}.png"))
    try:
        w.resize(1100, 720)
        ready()
        if embedded:
            wait(lambda: w.source_label.toolTip() == "PyFLASH whole fields", w.status.text)
            ready()
        shot("input")
        assert w.result is not None, w.status.text()
        click(w.next)
        table = w.channels
        pos = table.visualItemRect(table.item(0, 0)).center()
        QTest.mouseClick(table.viewport(), Qt.LeftButton, pos=pos)
        QTest.mouseDClick(table.viewport(), Qt.LeftButton, pos=pos)
        edit = app.focusWidget()
        QTest.keyClick(edit, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(edit, "Edited")
        QTest.keyClick(edit, Qt.Key_Return)
        ready()
        shot("channels")
        assert w.result and "Edited" in w.result.ranges, w.status.text()
        click(w.next)
        w.mode.setFocus()
        QTest.keyClick(w.mode, Qt.Key_Home)
        QTest.keyClick(w.mode, Qt.Key_Down)
        ready()
        assert len(w.result.selected) == 2, w.status.text()
        QTest.keyClick(w.mode, Qt.Key_Down)
        ready()
        assert w.picks.isEnabled()
        previous = list(w.result.selected)
        w.picks.setFocus()
        QTest.keyClick(w.picks, Qt.Key_Home, Qt.ControlModifier)
        QTest.keyClick(w.picks, Qt.Key_Space)
        ready()
        assert w.result.selected != previous
        shot("selection")
        click(w.next)
        w.gap.setFocus()
        w.gap.selectAll()
        QTest.keyClicks(w.gap, "17")
        QTest.keyClick(w.gap, Qt.Key_Return)
        ready()
        shot("layout")
        click(w.next)
        folder = tmp_path / "figure"
        w.destination.selectAll()
        QTest.keyClicks(w.destination, str(folder))
        click(w.next)
        ready()
        shot("export")
        assert (folder / "figure.png").is_file(), w.status.text()
        settings = json.loads((folder / "settings.json").read_text())
        assert "Edited" in str(settings) and "17" in str(settings), settings
        click(w.next)
        ready()
        assert "new output" in w.status.text()
    finally:
        ready()
        w.close()
        if host:
            host.close()

@pytest.mark.parametrize("folder", [False, True])
def test_load_and_switch(folder, tmp_path, monkeypatch):
    import FigurePanelBuilder as fpb
    import numpy as np
    import tifffile
    from PySide6.QtWidgets import QFileDialog
    app = QApplication.instance() or QApplication([])
    if os.name == "nt":
        from PySide6.QtGui import QFontDatabase
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / face))
    data = np.zeros((3, 2, 120, 180), dtype=np.uint16)
    data[1, 0, 20:60, 30:90] = 400
    data[2, 1, 45:85, 60:140] = 900
    for n in range(2):
        path = tmp_path / f"Sample_{n}.tif"
        tifffile.imwrite(path, data + n, imagej=True, metadata={"axes": "ZCYX"})
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    w = fpb.launch()
    try:
        w.resize(895, 615)
        wait(lambda: not w.job and w.result is not None, w.status.text)
        name = "Open folder" if folder else "Open TIFF"
        click(next(b for b in w.findChildren(QPushButton) if b.text() == name))
        wait(lambda: not w.job and not w.debounce.isActive(), w.status.text)
        assert w.result and len(w.result.images) == (2 if folder else 1), w.status.text()
        assert w.meta.item(0, 0).text().startswith("Sample_")
        assert len(w.result.ranges) == 2
        for i, target in [(3,w.rows), (1,w.channels), (2,w.picks), (4,w.destination), (0,w.meta)]:
            click(w.steps[i])
            QTest.qWait(60)
            assert w.pages.currentIndex() == i and target.isVisible()
            assert sum(s.isChecked() for s in w.steps) == 1
            assert all(w.pages.widget(j).isVisible() == (j == i) for j in range(5))
            if os.getenv("IMAGING_CAPTURE"):
                assert w.grab().save(str(Path(os.environ["IMAGING_CAPTURE"]) / f"editor-disk-{folder}-{i}.png"))
    finally:
        w.close()

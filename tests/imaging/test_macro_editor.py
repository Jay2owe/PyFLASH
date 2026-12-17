"""Real builder actions on a synthetic stack and shared branch outputs."""
import os
from pathlib import Path

import numpy as np
import pytest
import tifffile

from MacroBuilder import Macro


def test_nested_preview_and_named_roundtrip(tmp_path):
    raw = np.arange(36, dtype=float).reshape(6, 6)
    primary = Macro().gaussian(sigma=1).share(2)
    nested = Macro().gaussian(sigma=2)
    branch = Macro().combine("@node:2", branch=nested, operation="add").threshold(value=12)
    recipe = primary.combine("Red", operation="maximum", branch=branch, branch_name="Control")
    channels = {"Red": raw*2}
    expected = primary.run(raw)
    np.testing.assert_allclose(recipe.preview(raw, (1, 0, -1), channels=channels), expected)
    np.testing.assert_allclose(recipe.preview(raw, (1, 0, 0), channels=channels), nested.run(expected))
    np.testing.assert_allclose(recipe.preview(raw, (1, 0), channels=channels), nested.run(expected)+raw*2)
    np.testing.assert_allclose(recipe.preview(raw, (1,), channels=channels), recipe.run(raw, channels=channels))
    recipe.save(tmp_path/"named.json")
    assert Macro.load(tmp_path/"named.json").steps[1].branch_name == "Control"
    assert "branch_name='Control'" in recipe.to_python()
    with pytest.raises(ValueError):
        recipe.preview(raw, (0, 1))


@pytest.fixture
def studio():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] != "offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtGui as G, QtWidgets as W
    from MacroBuilder.desktop import Studio
    app = W.QApplication.instance() or W.QApplication([])
    if os.name == "nt":
        for face in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    window = Studio()
    window.show()
    app.processEvents()
    yield window
    window.close()
    app.processEvents()


def click(parent, key):
    from qtpy import QtCore as C, QtWidgets as W
    from qtpy.QtTest import QTest
    widget = next(b for b in parent.findChildren(W.QPushButton)
                  if b.text() == key and b.isVisible()) if isinstance(key, str) else key
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, C.Qt.LeftButton)
    W.QApplication.processEvents()


def capture(window, name):
    from qtpy import QtWidgets as W
    W.QApplication.processEvents()
    dest = os.environ.get("BACKGROUND_CHECKS_OUTPUT")
    if dest:
        assert window.grab().save(str(Path(dest)/(name+".png")))


def test_visual_branches(studio, monkeypatch):
    from qtpy import QtCore as C, QtWidgets as W
    from qtpy.QtTest import QTest
    e = studio.editor
    canvas = e.canvas
    e.set_recipe(Macro().gaussian(sigma=1).share(1), reset=True)
    e.search.setText("Gaussian Blur")
    e.inputs["sigma"].setValue(2)
    click(studio, "+ Add parallel branch")
    assert canvas.key == (1, -1)
    plus = next(b for b in canvas.diagram.findChildren(W.QPushButton)
                if b.accessibleName() == "Add step to Branch 2")
    click(studio, plus)
    assert e.recipe.steps[1].branch.steps[0].params["sigma"] == 2
    monkeypatch.setattr(W.QInputDialog, "getText", lambda *a, **k: ("Diffuse signal", True))
    QTest.mouseDClick(canvas.diagram.cards[(1, -1)], C.Qt.LeftButton)
    W.QApplication.processEvents()
    assert e.recipe.steps[1].branch_name == "Diffuse signal"
    node = canvas.diagram.cards[(1, 0)]
    QTest.mouseDClick(node, C.Qt.LeftButton)
    W.QApplication.processEvents()
    e.inputs["sigma"].setValue(3)
    click(studio, "Replace selected")
    click(studio, "Preview to selected point")
    np.testing.assert_allclose(studio.output, Macro().gaussian(sigma=3).run(studio.input))
    for width, height in ((810, 570), (1200, 790)):
        studio.resize(width, height)
        W.QApplication.processEvents()
        canvas.select((1, 0))
        capture(studio, f"macro-builder-{width}")
    click(studio, "Preview full filter")
    np.testing.assert_allclose(studio.output, e.recipe.run(studio.input))
    from qtpy import QtGui as G
    node = canvas.diagram.cards[(1, 0)]
    center = node.rect().center()
    event = G.QContextMenuEvent(G.QContextMenuEvent.Mouse, center, node.mapToGlobal(center))
    W.QApplication.sendEvent(node, event)
    menu = node.findChild(W.QMenu)
    assert menu and menu.isVisible()
    preview = next(a for a in menu.actions() if a.text()=="Preview to here")
    menu.close()
    preview.trigger()
    W.QApplication.processEvents()
    assert studio.prefix.isChecked()
    np.testing.assert_allclose(studio.output, Macro().gaussian(sigma=3).run(studio.input))
    click(studio, "Preview full filter")
    from MacroBuilder.variations import Variations
    variations = Variations(studio)
    variations.show()
    W.QApplication.processEvents()
    assert variations.node.currentText().startswith("2.1.")
    variations.values.setText("1,2,4")
    click(variations, "Generate")
    assert variations.grid.count() == 3
    variations.grid.setCurrentRow(2)
    click(variations, "Apply selected")
    assert canvas.key == (1, 0)
    assert e.recipe.steps[1].branch.steps[0].params["sigma"] == 4
    click(studio, "Undo")
    original = e.recipe.to_dict()
    canvas.drop((1, 0), (0,))
    assert e.recipe.steps[0].params["sigma"] == 3
    assert len(e.recipe.steps[-1].branch.steps) == 0
    QTest.keyClick(studio, C.Qt.Key_Z, C.Qt.ControlModifier)
    assert e.recipe.to_dict() == original
    canvas.select((1, 0))
    click(studio, "Remove")
    assert len(e.recipe.steps[1].branch.steps) == 0
    click(studio, "Undo")
    assert e.recipe.to_dict() == original
    e.set_recipe(Macro().gaussian(sigma=1).share(1).combine("@node:1", operation="maximum"))
    canvas.remove((0,))
    assert len(e.recipe.steps) == 2
    assert "earlier shared output" in studio.status.text()

    def merge():
        dialog = W.QApplication.activeModalWidget()
        try:
            next(w for w in dialog.findChildren(W.QComboBox) if w.findText("subtract") >= 0).setCurrentText("subtract")
            click(dialog, "Apply merge")
        finally:
            if dialog.isVisible():
                dialog.reject()
    C.QTimer.singleShot(0, merge)
    QTest.mouseDClick(canvas.diagram.cards[(1,)], C.Qt.LeftButton)
    assert e.recipe.steps[1].name == "subtract"
    studio.process()
    np.testing.assert_allclose(studio.output, 0)


def test_linked_preview_and_contrast(studio, tmp_path):
    from qtpy import QtWidgets as W
    image = np.asarray(studio.input, dtype=np.uint8)
    palette = np.zeros((3, 256), np.uint16)
    palette[1] = np.arange(256)*257
    path = tmp_path/"green.tif"
    tifffile.imwrite(path, image, photometric="palette", colormap=palette)
    studio.load(path)
    studio.editor.set_recipe(Macro().gaussian(sigma=1))
    studio.process()
    expected = studio.output.copy()
    click(studio, "Large view")
    big = studio.enlarged
    assert big.raw.pixmap() is not None and big.result.pixmap() is not None
    big.slice.setValue(1)
    assert studio.slice.value() == 1
    studio.slice.setValue(studio.slice.maximum())
    assert big.slice.value() == studio.slice.maximum()
    assert not big.raw.pixmap().toImage().isGrayscale()
    click(big, "Grey LUT")
    assert big.raw.pixmap().toImage().isGrayscale()
    click(big, "User LUT")
    click(big, "Brightness/Contrast")
    dialog = studio.limits
    source = studio.source_range
    output = studio.display_range
    dialog.result.controls[0][0].setValue(1200)
    assert studio.display_range != output and studio.source_range == source
    dialog.source.controls[3][0].setValue(5000)
    assert studio.source_range != source
    for width, height in ((810, 570), (1200, 790)):
        big.resize(width, height)
        W.QApplication.processEvents()
        capture(big, f"paired-preview-{width}")
    capture(dialog, "brightness")
    click(dialog.result, "Auto")
    click(dialog.source, "Reset")
    assert studio.source_range == source
    np.testing.assert_array_equal(expected, studio.output)
    click(dialog, "Close")
    click(big, "Close")

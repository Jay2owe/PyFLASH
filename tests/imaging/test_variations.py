"""Run the variation chooser using the same practice stack as the editor."""
import os
from pathlib import Path

import pytest
from PIL import Image


def test_variations(tmp_path,monkeypatch):
    if os.environ.setdefault("QT_QPA_PLATFORM","offscreen")!="offscreen":
        pytest.skip("Offscreen rendering required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W,QtCore as Q
    from qtpy.QtTest import QTest
    from MacroBuilder import Macro
    from MacroBuilder.desktop import Studio
    from MacroBuilder.variations import Variations
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        from qtpy.QtGui import QFontDatabase
        for face in ("segoeui.ttf","segoeuib.ttf"):
            QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    studio=Studio()
    studio.show()
    studio.editor.set_recipe(Macro().gaussian(sigma=1),reset=True)
    v=Variations(studio)
    v.show()
    def capture(widget,key):
        if "BACKGROUND_CHECKS_OUTPUT" in os.environ:
            for width,height in ((810,570),(1200,790)):
                widget.resize(width,height)
                app.processEvents()
                assert widget.grab().save(str(Path(os.environ["BACKGROUND_CHECKS_OUTPUT"])/f"{key}-{width}.png"))
    try:
        v.sampling.setCurrentIndex(2)
        v.minimum.setText("1")
        v.maximum.setText("8")
        QTest.mouseClick(v.generate_button,Q.Qt.LeftButton)
        assert len(v.variants)==4,v.info.text()
        assert [round(x.steps[0].params["sigma"],6) for x in v.variants]==[1,2,4,8]
        before=v.frames[0].toImage()
        v.slice.setValue(1)
        assert before!=v.frames[0].toImage()
        v.mip.click()
        assert not v.slice.isEnabled()
        v.shared.click()
        assert len(v.frames)==4
        v.shared.click()
        from qtpy.QtGui import QIcon
        icon=v.grid.item(0).icon()
        assert icon.pixmap(v.grid.iconSize(),QIcon.Selected).toImage()==icon.pixmap(v.grid.iconSize()).toImage()
        v.copy_ijm.click()
        blocks=W.QApplication.clipboard().text().split("// VARIANT: ")[1:]
        assert len(blocks)==4
        for label, block in zip(v.names, blocks):
            assert block.startswith(" ".join(label.splitlines())+"\n")
            assert 'run("Gaussian Blur..."' in block
        capture(v,"sweep")
        v.mip.click()
        v.grid.setCurrentRow(2)
        v.compare.click()
        compare=v.comparison
        assert compare.indexes==[0,2]
        compare.slider.setValue(3)
        assert v.slice.value()==3
        capture(compare,"compare")
        compare.flicker.click()
        assert compare.timer.isActive()
        compare.tick()
        assert compare.names.text()==v.names[2]
        compare.close()
        assert not compare.timer.isActive()
        dest=tmp_path/"montage.png"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(dest),""))
        v.montage.click()
        with Image.open(dest) as img:
            assert img.size==(680,576)
        if "BACKGROUND_CHECKS_OUTPUT" in os.environ:
            (Path(os.environ["BACKGROUND_CHECKS_OUTPUT"])/"montage.png").write_bytes(dest.read_bytes())
        dest.write_bytes(b"existing")
        v.montage.click()
        assert dest.read_bytes()==b"existing"
        v.mode.setCurrentIndex(1)
        assert v.grid.count()==0 and not v.use.isEnabled()
        item=next(v.swaps.item(i) for i in range(v.swaps.count()) if v.swaps.item(i).data(Q.Qt.UserRole)=="median")
        item.setCheckState(Q.Qt.Checked)
        v.swaps.scrollToItem(item)
        v.generate_button.click()
        assert len(v.variants)==2,v.info.text()
        capture(v,"swap")
        v.grid.setCurrentRow(1)
        v.use.click()
        assert studio.editor.recipe.steps[0].name=="median"
    finally:
        v.close()
        studio.close()

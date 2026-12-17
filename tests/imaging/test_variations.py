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
        assert len(v.frames)==5
        v.shared.click()
        tile=v.grid.itemWidget(v.grid.item(1))
        preview=tile.findChildren(W.QLabel)[1]
        original=preview.pixmap().toImage()
        v.grid.setCurrentRow(0)
        assert not v.use.isEnabled() and not v.save_button.isEnabled()
        assert original==preview.pixmap().toImage()
        v.grid.setCurrentRow(1)
        import numpy as np
        studio.source_range=(0,1)
        studio.palettes=[np.array([[0,i,0] for i in range(256)],dtype=np.uint8)]
        studio.grey=False
        v.refresh_planes()
        for frame in v.frames:
            rgb=frame.toImage().pixelColor(50,50)
            assert rgb.red()==rgb.blue()==0 and rgb.green()>0
        studio.source_range=None
        studio.palettes=[]
        studio.grey=True
        v.refresh_planes()
        v.copy_ijm.click()
        blocks=W.QApplication.clipboard().text().split("// VARIANT: ")[1:]
        assert len(blocks)==4
        for label, block in zip(v.names[1:], blocks):
            assert block.startswith(" ".join(label.splitlines())+"\n")
            assert 'run("Gaussian Blur..."' in block
        capture(v,"sweep")
        for width,height in ((810,570),(1200,790)):
            v.resize(width,height)
            app.processEvents()
            boxes=[v.grid.visualItemRect(v.grid.item(i)) for i in range(5)]
            assert boxes[0].top()==boxes[2].top()<boxes[3].top()
            assert boxes[3].left()==boxes[0].left()
            assert v.grid.viewport().rect().contains(boxes[-1]),boxes
        v.mip.click()
        assert v.names[0]=="RAW" and v.grid.count()==5
        for index,modifier in ((1,Q.Qt.NoModifier),(3,Q.Qt.ControlModifier)):
            item=v.grid.item(index)
            v.grid.scrollToItem(item)
            app.processEvents()
            thumbnail=v.grid.itemWidget(item).findChildren(W.QLabel)[1]
            QTest.mouseClick(thumbnail,Q.Qt.LeftButton,modifier)
        assert sorted(v.grid.row(item) for item in v.grid.selectedItems())==[1,3]
        v.compare.click()
        compare=v.comparison
        assert compare.indexes==[1,3]
        compare.slider.setValue(3)
        assert v.slice.value()==3
        capture(compare,"compare")
        assert compare.rate.value()==2 and compare.timer.interval()==250
        assert compare.slider.orientation()==Q.Qt.Vertical
        compare.rate.setValue(.5)
        assert compare.timer.interval()==1000
        QTest.keyClick(compare,Q.Qt.Key_Space)
        assert compare.timer.isActive() and compare.images[0].isVisible()
        assert not compare.images[1].isVisible()
        compare.tick()
        assert compare.images[1].isVisible() and not compare.images[0].isVisible()
        capture(compare,"flicker")
        QTest.keyClick(compare,Q.Qt.Key_Space)
        assert not compare.timer.isActive() and all(i.isVisible() for i in compare.images)
        compare.flicker.click()
        assert compare.active==0
        compare.rate.setValue(5)
        assert compare.timer.interval()==100
        for _ in range(30):
            QTest.qWait(10)
            if compare.active==1:
                break
        assert compare.active==1
        compare.flicker.click()
        saved=tmp_path/"chosen.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(saved),""))
        compare.save[1].click()
        assert Macro.load(saved).steps[0].params["sigma"]==4
        compare.promote[1].click()
        assert studio.editor.recipe.steps[0].params["sigma"]==4
        assert compare.isVisible() and not compare.promote[1].isEnabled()
        compare.promote[0].click()
        assert studio.editor.recipe.steps[0].params["sigma"]==1
        assert compare.promote[1].isEnabled()
        compare.flicker.click()
        compare.close()
        assert not compare.timer.isActive()
        dest=tmp_path/"montage.png"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(dest),""))
        v.montage.click()
        with Image.open(dest) as img:
            assert img.size==(1020,576)
        if "BACKGROUND_CHECKS_OUTPUT" in os.environ:
            (Path(os.environ["BACKGROUND_CHECKS_OUTPUT"])/"montage.png").write_bytes(dest.read_bytes())
        dest.write_bytes(b"existing")
        v.montage.click()
        assert dest.read_bytes()==b"existing"
        v.buttons[2][2].click()
        assert v.grid.count()==4 and "sigma = 2" not in v.names
        v.copy_ijm.click()
        copied=app.clipboard().text()
        assert copied.count("// VARIANT: ")==3 and "sigma = 2" not in copied
        v.slice.setValue(1)
        assert len(v.frames)==4
        dest=tmp_path/"shortlist.png"
        v.montage.click()
        with Image.open(dest) as img:
            assert img.size==(680,576)
        v.buttons[1][2].click()
        v.buttons[2][2].click()
        app.processEvents()
        assert v.comparison.isVisible() and v.comparison.indexes==[0,1]
        assert v.names==["RAW","sigma = 4"]
        capture(v.comparison,"survivor")
        v.comparison.close()
        v.buttons[1][2].click()
        assert v.grid.count()==1 and not v.compare.isEnabled() and not v.use.isEnabled()
        v.mode.setCurrentIndex(1)
        assert v.grid.count()==0 and not v.use.isEnabled()
        item=next(v.swaps.item(i) for i in range(v.swaps.count()) if v.swaps.item(i).data(Q.Qt.UserRole)=="median")
        item.setCheckState(Q.Qt.Checked)
        v.swaps.scrollToItem(item)
        v.generate_button.click()
        assert len(v.variants)==2,v.info.text()
        capture(v,"swap")
        for width,height in ((810,570),(1200,790)):
            v.resize(width,height)
            app.processEvents()
            boxes=[v.grid.visualItemRect(v.grid.item(i)) for i in range(3)]
            assert boxes[0].top()==boxes[1].top()<boxes[2].top(),boxes
            assert v.grid.viewport().rect().contains(boxes[-1]),boxes
        v.grid.setCurrentRow(2)
        v.use.click()
        assert studio.editor.recipe.steps[0].name=="median"
    finally:
        v.close()
        studio.close()

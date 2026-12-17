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



def test_fiji_editor_exchange(studio, tmp_path, monkeypatch):
    from qtpy import QtWidgets as W
    path = tmp_path/"exchange.ijm"
    editor = studio.editor
    original = Macro.preset("Diffuse objects (3D)").without(2)
    editor.set_recipe(original, reset=True)
    monkeypatch.setattr(W.QFileDialog, "getSaveFileName",
                        lambda *a: (str(path.with_suffix("")), "Fiji Macro Builder (*.ijm)"))
    editor.save()
    assert path.read_text().startswith("// @ihf-dag")
    editor.set_recipe(Macro().add(value=3), reset=True)
    monkeypatch.setattr(W.QFileDialog, "getOpenFileName", lambda *a: (str(path), ""))
    editor.load()
    image = np.arange(360.).reshape(4, 9, 10)
    np.testing.assert_allclose(editor.recipe.run(image), original.run(image))
    from qtpy.QtTest import QTest
    assert studio.timer.isActive()
    for _ in range(100):
        QTest.qWait(10)
        if not studio.timer.isActive():
            break
    assert not studio.timer.isActive()
    np.testing.assert_allclose(studio.output, original.run(studio.input))
    capture(studio, "fiji-reopened")


def test_fiji_edit_shared(studio,tmp_path,monkeypatch):
    from qtpy import QtWidgets as W
    from qtpy.QtTest import QTest
    path=tmp_path/"shared.ijm"
    original=(Macro().multiply(value=3).share(1)
              .combine("@input",operation="add",branch=Macro().add(value=12))
              .combine("@node:1",operation="add"))
    original.save(path)
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    click(studio,"Load")
    editor=studio.editor
    editor.canvas.edit((0,))
    editor.inputs["value"].setValue(2)
    click(studio,"Replace selected")
    QTest.qWait(250)
    expected=studio.input.astype(float)*5+12
    np.testing.assert_allclose(studio.output,expected)
    capture(studio,"filter-shared")
    recipe=editor.recipe
    again=Macro.from_imagej(recipe.to_imagej())
    np.testing.assert_allclose(again.run(studio.input),expected)
    assert again.steps[-1].channel=="@node:1"
    bad=tmp_path/"unsupported.ijm"
    bad.write_text('run("Median...", "radius=2");\nrun("Unknown Plugin");')
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(bad),""))
    click(studio,"Load")
    assert editor.recipe is recipe
    assert "line 2" in studio.status.text()
    intermediate=Macro().add(value=1).share(1).add(value=2).combine("@node:1",operation="add")
    linked=Macro.from_imagej(intermediate.to_imagej())
    assert linked.steps[-1].channel=="@node:1"
    np.testing.assert_allclose(linked.run(studio.input),intermediate.run(studio.input))


def test_filtered_shared_edit(studio,tmp_path,monkeypatch):
    from qtpy.QtTest import QTest
    from qtpy import QtWidgets as W
    path=tmp_path/"filtered.ijm"
    recipe=(Macro().multiply(value=3).share(1).add(value=7)
            .combine("@node:1",operation="add",branch=Macro().add(value=4),branch_name="Offset"))
    recipe.save(path)
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(path),""))
    click(studio,"Load")
    editor=studio.editor
    assert editor.recipe.steps[-1].channel=="@node:1"
    editor.canvas.edit((0,))
    editor.inputs["value"].setValue(2)
    click(studio,"Replace selected")
    QTest.qWait(250)
    expected=studio.input.astype(float)*4+11
    np.testing.assert_allclose(studio.output,expected)
    target=tmp_path/"edited.ijm"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a:(str(target),"Fiji Macro Builder (*.ijm)"))
    click(studio,"Save")
    assert "independently" in studio.status.text()
    capture(studio,"filtered-shared")
    reopened=Macro.load(target)
    assert reopened.steps[-1].branch_name=="Offset"
    np.testing.assert_allclose(reopened.run(studio.input),expected)


def test_multiple_shared_steps_on_secondary_channel():
    data=np.arange(30.).reshape(5,6)
    channels={"C2":data[::-1]+10}
    origin=Macro().add(value=2).share(9).multiply(value=3).share(12)
    recipe=(Macro().combine("C2",operation="add",branch=origin)
            .combine("@node:9",operation="subtract",branch=Macro().multiply(value=2).share(15))
            .combine("@node:12",operation="add")
            .combine("@node:15",operation="subtract",branch=Macro().add(value=1)))
    other=channels["C2"]+2
    expected=data+3*other-2*other+3*other-(2*other+1)
    for _ in range(2):
        recipe=Macro.from_imagej(recipe.to_imagej())
        assert recipe.steps[0].channel=="C2"
        assert [s.channel for s in recipe.steps[1:]]==["@node:1","@node:2","@node:3"]
        np.testing.assert_allclose(recipe.run(data,channels=channels),expected)


def test_edited_fiji_copy_is_independent():
    import json
    recipe=(Macro().add(value=4).share(1).multiply(value=2)
            .combine("@node:1",operation="subtract",branch=Macro().add(value=1)))
    header,encoded,_=recipe.to_imagej().split("\n",2)
    graph=json.loads(encoded[3:])
    graph["lines"][1]["ops"][0]["args"]="value=6 stack"
    edited=Macro.from_imagej(header+"\n// "+json.dumps(graph)+"\n")
    assert edited.steps[-1].channel=="@input"
    data=np.arange(30.).reshape(5,6)
    np.testing.assert_allclose(edited.run(data),data+1)
    with pytest.raises(ValueError,match="JSON"):
        (Macro().combine("@input",operation="add").share(1)
         .combine("@node:1",operation="add",branch=Macro().add(value=1))).to_imagej()


def test_fiji_graph_roundtrip(tmp_path):
    import json
    recipe = Macro.preset("Default").combine("C2", operation="subtract",
        branch=Macro().mean(radius=2), branch_name="Background")
    path = tmp_path/"filter.ijm"
    recipe.save(path)
    with pytest.raises(FileExistsError):
        recipe.save(path)
    first, data, body = path.read_text().split("\n", 2)
    graph = json.loads(data[3:])
    assert graph["lines"][0]["ops"][1]["args"] == "rolling=20 stack"
    assert 'imageCalculator("Subtract create 32-bit stack", mb_line_1, mb_line_2)' in body
    loaded = Macro.load(path)
    assert loaded.steps[-1].branch_name == "Background"
    image = np.arange(80.).reshape(8,10)
    channels = {"C2":image[::-1]}
    np.testing.assert_allclose(loaded.run(image, channels=channels), recipe.run(image, channels=channels))
    graph["lines"].append(dict(id="third", name="Third", sourceChannel=1, ops=[]))
    graph["combiners"][0]["inputs"].append("third")
    def translate():
        return Macro.from_imagej(first+"\n// "+json.dumps(graph)+"\nexit();")
    np.testing.assert_allclose(translate().run(image, channels=channels), loaded.run(image, channels=channels)-image)
    graph["lines"][0]["ops"][0]["type"] = "UNKNOWN"
    with pytest.raises(ValueError, match="Unsupported Fiji"):
        translate()
    for unsupported in (recipe.gaussian(), Macro().threshold(value=0), Macro().combine("Red", operation="add")):
        with pytest.raises(ValueError, match="JSON"):
            unsupported.save(tmp_path/"invalid.ijm")
        assert not (tmp_path/"invalid.ijm").exists()



def test_practice_threshold_exchange(tmp_path):
    from MacroBuilder import demo_data
    a = demo_data()
    for recipe in (Macro().gaussian(sigma=1).threshold(value=65),
                   Macro().threshold_range(low=12.5, high=80)):
        text = recipe.to_imagej()
        assert 'run("Convert to Mask", "stack");' in text
        np.testing.assert_array_equal(Macro.from_imagej(text).run(a),recipe.run(a))
    with pytest.raises(ValueError, match="foreground scaling"):
        Macro().threshold().multiply(value=255).save(tmp_path/"mask.ijm")
    assert not (tmp_path/"mask.ijm").exists()


def test_fiji_merge_pixels(tmp_path):
    import subprocess
    jar = os.environ.get("MACRO_BUILDER_JAR")
    home = os.environ.get("FIJI_HOME")
    if not jar or not home:
        pytest.skip("Set MACRO_BUILDER_JAR and FIJI_HOME to run the Fiji comparison")
    ij = next((Path(home)/"jars").glob("ij-1*.jar"))
    probe = tmp_path/"MergePixels.java"
    probe.write_text("""
import java.nio.file.*;
import macro.builder.image.dag.*;
import macro.builder.image.FilterExecutor;
import ij.ImagePlus;
import ij.process.FloatProcessor;
class MergePixels {
    public static void main(String[] args) throws Exception {
        for (String path : args) {
            DagIR graph = IjmToDagLoader.loadEmbeddedDag(Files.readString(Path.of(path)));
            FloatProcessor fp = new FloatProcessor(6,5);
            for(int i=0;i<30;i++) fp.setf(i,i);
            ImagePlus out = FilterExecutor.runDagThreadSafe(new ImagePlus("source",fp),graph);
            StringBuilder values = new StringBuilder();
            for(int i=0;i<30;i++) values.append(out.getProcessor().getf(i)).append(" ");
            Files.writeString(Path.of(path+".txt"),values);
            Files.writeString(Path.of(path+".ijm"),DagToIjmEmitter.emit(graph));
        }
        System.exit(0);
    }
}
""", encoding="utf8")
    cases = {}
    for op in ("subtract","difference","avg","and","or","add","minimum","maximum"):
        for pos in range(4):
            r = (Macro().multiply(value=3).combine("@input", operation=op,
                       branch=Macro().add(value=12), primary_position=pos)
                 .combine("@input",operation=op,branch=Macro().add(value=4))
                 .combine("@input",operation=op,branch=Macro().add(value=50),included=False))
            dest = tmp_path/f"{op}-{pos}.ijm"
            r.save(dest)
            cases[str(dest)] = r
    reused=(Macro().multiply(value=3).share(1)
            .combine("@input",operation="add",branch=Macro().add(value=12))
            .combine("@node:1",operation="subtract"))
    reused.save(tmp_path/"shared.ijm")
    cases[str(tmp_path/"shared.ijm")]=reused
    filtered=(Macro().multiply(value=3).share(1).add(value=7)
              .combine("@node:1",operation="add",branch=Macro().add(value=4)))
    copied=(Macro().add(value=1).share(1).multiply(value=3)
            .combine("@node:1",operation="subtract"))
    for name,item in (("filtered",filtered),("copied",copied)):
        dest=tmp_path/(name+".ijm")
        item.save(dest)
        cases[str(dest)]=item
    fixed = Macro().threshold_range(low=3,high=22)
    fixed.save(tmp_path/"mask.ijm")
    cases[str(tmp_path/"mask.ijm")] = fixed
    subprocess.run(["java", "-Djava.awt.headless=true", "-cp", os.pathsep.join([jar,str(ij)]),
                    str(probe), *cases], check=True, timeout=60,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    a = np.arange(30.).reshape(5,6)
    for path,recipe in cases.items():
        expected = np.loadtxt(path+".txt").reshape(a.shape)
        reopened = Macro.load(path+".ijm")
        if recipe is fixed:
            np.testing.assert_array_equal(recipe.run(a)*255,expected)
            np.testing.assert_array_equal(reopened.run(a)*255,expected)
            continue
        np.testing.assert_allclose(recipe.run(a),expected,rtol=1e-6,err_msg=path)
        if recipe in (reused,filtered,copied):
            assert reopened.steps[-1].channel=="@node:1"
            reopened=Macro.from_imagej(reopened.to_imagej())
        else:
            assert not reopened.steps[-1].included
        np.testing.assert_allclose(reopened.run(a),expected,rtol=1e-6,err_msg=path)


def test_released_fiji_loader(tmp_path):
    """Check actual Java import and re-export when the released jar is available."""
    import subprocess
    jar = os.environ.get("MACRO_BUILDER_JAR")
    if not jar:
        pytest.skip("Set MACRO_BUILDER_JAR for the released Fiji reader")
    probe = tmp_path/"ReadMacro.java"
    probe.write_text("""
import java.nio.file.*;
import macro.builder.image.dag.*;
class ReadMacro {
    public static void main(String[] args) throws Exception {
        DagIR graph = IjmToDagLoader.loadEmbeddedDag(Files.readString(Path.of(args[0])));
        if (graph == null || graph.lines.size()!=2 || graph.combiners.size()!=1 ||
            graph.lines.get(1).sourceChannel!=2 || graph.lines.get(0).ops.size()!=3 ||
            !graph.lines.get(1).name.equals("Reference")) throw new AssertionError();
        Files.writeString(Path.of(args[1]), DagToIjmEmitter.emit(graph));
    }
}
""", encoding="utf8")
    recipe = Macro.preset("Default").combine("C2", operation="subtract",
        branch=Macro().gaussian_3d(), branch_name="Reference")
    saved, reopened = tmp_path/"python.ijm", tmp_path/"fiji.ijm"
    recipe.save(saved)
    subprocess.run(["java", "-Djava.awt.headless=true", "-cp", jar, str(probe),
                    str(saved), str(reopened)], check=True, timeout=45,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert Macro.load(reopened).to_dict(resolved=True) == recipe.to_dict(resolved=True)


def test_merge_selection(studio, tmp_path):
    from qtpy import QtCore as C, QtWidgets as W
    from MacroBuilder.merge_inputs import MergeInputs
    e = studio.editor
    recipe = Macro().multiply(value=3).combine("@input", operation="subtract",
        branch=Macro().add(value=12), branch_name="First").combine("@input",
        operation="subtract", branch=Macro().add(value=4), branch_name="Second")
    e.set_recipe(recipe, reset=True)
    def edit(action):
        def select():
            dialog = W.QApplication.activeModalWidget()
            try:
                inputs = dialog.findChild(MergeInputs)
                apply = next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Apply merge")
                if action == "exclude":
                    inputs.boxes[-1].click()
                    inputs.boxes[1].click()
                    assert not apply.isEnabled()
                    inputs.boxes[1].click()
                elif action == "restore":
                    inputs.boxes[-1].click()
                    click(dialog, "Move up")
                    capture(dialog, "ordered-inputs")
                else:
                    inputs.boxes[1].click()
                    capture(dialog, "excluded-input")
                click(dialog, apply)
            finally:
                if dialog.isVisible():
                    dialog.reject()
        C.QTimer.singleShot(0, select)
        e.canvas.edit((1,))
    a = np.arange(30.).reshape(5,6)
    edit("exclude")
    np.testing.assert_allclose(e.recipe.run(a), 8)
    edit("restore")
    np.testing.assert_allclose(e.recipe.run(a), 8-3*a)
    edit("skip")
    np.testing.assert_allclose(e.recipe.run(a), 12-2*a)
    assert not e.recipe.steps[-1].included
    assert e.canvas.diagram.cards[(1,)] is e.canvas.diagram.cards[(2,)]
    from qtpy.QtTest import QTest
    for _ in range(100):
        QTest.qWait(10)
        if not studio.timer.isActive():
            break
    assert not studio.timer.isActive()
    np.testing.assert_allclose(studio.output, e.recipe.run(studio.input))
    assert e.canvas.horizontalScrollBar().maximum()==0
    capture(studio, "parallel-merge")
    e.recipe.save(tmp_path/"order.json")
    restored = Macro.load(tmp_path/"order.json")
    assert restored.to_dict() == e.recipe.to_dict()
    assert "included=False" in restored.to_python()
    e.undo()
    np.testing.assert_allclose(e.recipe.run(a), 8-3*a)


def test_input_order_calculation():
    a = np.arange(30.).reshape(5,6)
    def merged(operation, position):
        return (Macro().multiply(value=3).combine("@input", operation=operation,
                    branch=Macro().add(value=12), primary_position=position)
                .combine("C9", operation=operation, included=False)
                .combine("@input", operation=operation, branch=Macro().add(value=4)))
    from MacroBuilder.session import needs_channels
    for index, expected in enumerate((8, a-16, 8-3*a, 8-3*a)):
        r = merged("subtract", index)
        assert not needs_channels(r)
        np.testing.assert_allclose(r.run(a), expected)
        np.testing.assert_allclose(merged("avg", index).run(a), (5*a+16)/3 if index else a+8)
    with pytest.raises(ValueError, match="primary position"):
        merged("subtract",4).run(a)


def test_merge_order(studio):
    from qtpy import QtCore as C, QtWidgets as W
    e = studio.editor
    first = Macro().add(value=2)
    second = Macro().add(value=4)
    recipe = Macro().multiply(value=3).combine("@input", operation="subtract", branch=first,
                    branch_name="First").combine("@input", operation="subtract", branch=second,
                    branch_name="Second")
    e.set_recipe(recipe, reset=True)
    seen = []
    def order():
        dialog = W.QApplication.activeModalWidget()
        try:
            inputs = dialog.findChild(W.QListWidget)
            inputs.setCurrentRow(2)
            click(dialog, "Move up")
            seen.append(inputs.item(1).text())
            capture(dialog, "merge-order")
            click(dialog, "Apply merge")
        finally:
            if dialog.isVisible():
                dialog.reject()
    C.QTimer.singleShot(0, order)
    e.canvas.edit((2,))
    assert seen == ["Second (Original image)"]
    assert [s.branch_name for s in e.recipe.steps[1:]] == ["Second","First"]
    e.undo()
    assert e.recipe.to_dict() == recipe.to_dict()


def test_drag_slots_and_grouped_moves(studio):
    from qtpy import QtCore as C, QtGui as G, QtWidgets as W
    editor=studio.editor
    canvas=editor.canvas
    studio.resize(1200,790)
    start=Macro().add(value=1).multiply(value=2).add(value=3)
    editor.set_recipe(start,reset=True)
    studio.process()
    W.QApplication.processEvents()
    np.testing.assert_allclose(studio.output, start.run(studio.input))

    def drag(source,point,shot=None,cancel=False):
        diagram=canvas.diagram
        card=diagram.cards[source]
        from qtpy.QtTest import QTest
        local=card.mapFromParent(point)
        QTest.mousePress(card,C.Qt.LeftButton,pos=card.rect().center())
        event=G.QMouseEvent(C.QEvent.MouseMove,C.QPointF(local),C.QPointF(card.mapToGlobal(local)),
                            C.Qt.NoButton,C.Qt.LeftButton,C.Qt.NoModifier)
        W.QApplication.sendEvent(card,event)
        assert diagram.marker.isVisible()
        if shot:
            capture(studio,shot)
        if cancel:
            QTest.keyClick(card,C.Qt.Key_Escape)
        QTest.mouseRelease(card,C.Qt.LeftButton,pos=local)
        W.QApplication.processEvents()
        assert not canvas.diagram.marker.isVisible()

    def point(key,offset):
        rect=canvas.diagram.cards[key].geometry()
        return C.QPoint(rect.center().x(),rect.bottom()+offset)

    drag((0,),point((2,),6),cancel=True)
    assert editor.recipe.to_dict()==start.to_dict() and not editor.history
    drag((0,),point((2,),72),"macro-drag")
    assert [s.params["value"] for s in editor.recipe.steps]==[2,3,1]
    assert canvas.key==(2,)
    studio.process()
    expected=Macro().multiply(value=2).add(value=3).add(value=1).run(studio.input)
    np.testing.assert_allclose(studio.output,expected)
    assert not np.array_equal(studio.output,start.run(studio.input))
    drag((2,),point((0,),6))
    assert [s.params["value"] for s in editor.recipe.steps]==[2,1,3]
    drag((1,),point((0,),-18))
    assert editor.recipe.to_dict()==start.to_dict()
    grouped=(Macro().add(value=1)
             .combine("@input",operation="subtract",branch=Macro().add(value=2))
             .combine("@input",operation="subtract",branch=Macro().add(value=3))
             .multiply(value=4))
    editor.set_recipe(grouped,reset=True)
    W.QApplication.processEvents()
    assert canvas.diagram.destination((0,),point((0,),6)) is None
    assert canvas.diagram.destination((3,),point((1,),-12))[0]==(1,)
    canvas.select((0,))
    editor.move(1)
    assert [s.name for s in editor.recipe.steps]==["subtract","subtract","add","multiply"]
    assert canvas.key==(2,)
    editor.move(-1)
    assert editor.recipe.to_dict()==grouped.to_dict()
    W.QApplication.processEvents()
    drag((3,),point((1,0),6))
    assert canvas.key==(1,1)
    assert editor.recipe.steps[1].branch.steps[-1].name=="multiply"
    studio.process()
    np.testing.assert_allclose(studio.output,editor.recipe.run(studio.input))
    capture(studio,"macro-drag-branch")
    editor.undo()
    assert editor.recipe.to_dict()==grouped.to_dict()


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
    assert variations.grid.count() == 4
    variations.grid.setCurrentRow(3)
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


def test_plane_contrast(studio):
    raw = np.empty((2,32,32),dtype=np.uint16)
    raw[0].flat[:512]=101
    raw[0].flat[512:]=604
    raw[0,0,0]=0
    raw[0,-1,-1]=1000
    raw[1]=raw[0]+12000
    studio.load(raw)
    studio.editor.set_recipe(Macro())
    studio.process()
    studio.slice.setValue(1)
    click(studio,"Large view")
    click(studio.enlarged,"Brightness/Contrast")
    dialog=studio.limits
    assert dialog.source.domain==(0,1000)
    click(dialog.source,"Auto")
    first=(25*1000/256,155*1000/256)
    assert studio.source_range==first and studio.display_range==(0,1000)
    studio.enlarged.slice.setValue(2)
    assert studio.source_range==first
    assert dialog.source.plane_range==(12000,13000)
    click(dialog.result,"Auto")
    assert studio.display_range==tuple(n+12000 for n in first)
    click(dialog.source,"Reset")
    assert studio.source_range==(12000,13000)
    capture(dialog,"plane-contrast")
    np.testing.assert_array_equal(studio.output,raw)
    click(dialog,"Close")
    click(studio.enlarged,"Close")


def test_fiji_histogram_auto(studio,tmp_path):
    import subprocess
    jar=os.getenv("MACRO_BUILDER_JAR")
    ij=os.getenv("FPB_IMAGEJ_JAR")
    if not jar or not ij:
        pytest.skip("Set MACRO_BUILDER_JAR and FPB_IMAGEJ_JAR for the released contrast controls")
    probe=tmp_path/"CheckLimits.java"
    probe.write_text("""
import macro.builder.ui.MinMaxControlPanel;
import ij.ImagePlus;
import ij.process.FloatProcessor;
class CheckLimits {
    public static void main(String[] args) throws Exception {
        var panel=new MinMaxControlPanel(false);
        var auto=MinMaxControlPanel.class.getDeclaredMethod("calculateAutoDisplayRange");
        auto.setAccessible(true);
        for(int k=0;k<3;k++) {
            float[] data=new float[1024];
            for(int i=0;i<data.length;i++) data[i]=k==0 ? (i<512?101:604) : k==1 ? -7 : i/4f;
            if(k!=1){ data[0]=-20;data[1023]=1000; }
            panel.setImage(new ImagePlus("Plane",new FloatProcessor(32,32,data)));
            var range=(double[])auto.invoke(panel);
            System.out.println(range[0]+" "+range[1]);
        }
    }
}
""",encoding="utf8")
    reference=subprocess.run(["java","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2","-cp",
        os.pathsep.join([jar,ij]),str(probe)],capture_output=True,text=True,timeout=30,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert reference.returncode==0,reference.stderr
    ranges=np.loadtxt(reference.stdout.splitlines())
    assert ranges.shape==(3,2)
    planes=np.array([np.repeat([101,604],512),np.full(1024,-7),np.arange(1024)/4],dtype=np.float32)
    planes[[0,2],0]=-20
    planes[[0,2],-1]=1000
    studio.load(planes.reshape(3,32,32))
    click(studio,"Brightness/Contrast")
    for i,expected in enumerate(ranges,1):
        studio.slice.setValue(i)
        click(studio.limits.source,"Auto")
        np.testing.assert_allclose(studio.source_range,expected,rtol=0,atol=1e-9)
    click(studio.limits,"Close")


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

"""Compare the identity editor with the Fiji grammar interpreter."""
import json
import os

import numpy as np
import pytest
import tifffile
from test_imaging_parity import app,capture,click,Q,W
from PyFLASH.imaging.project_builder import Builder
from PyFLASH.imaging.naming_grammar import validate,resolve


def test_cleanup_matches_flash(tmp_path):
    from PyFLASH.imaging.project_inputs import similar_conditions
    values=["Control","control","Ctrl","Contol","Drug","Drgu","Control","","A","B","ABCD"]
    assert similar_conditions(values)==[["Control","control","Contol"],["Drug","Drgu"],["A","B"]]
    if not os.getenv("FLASH_JAR"):
        pytest.skip("FLASH reference not installed")
    import jpype as j
    from pathlib import Path
    jars=Path(os.environ["FIJI_HOME"])/"jars"
    for jar in [os.environ["FLASH_JAR"],*jars.glob("commons-text-*.jar"),
                *jars.glob("commons-lang3-*.jar"),*jars.glob("ij-1*.jar")]:
        j.addClassPath(str(jar))
    if not j.isJVMStarted():
        j.startJVM("-Djava.awt.headless=true")
    model=j.JClass("flash.pipeline.project.ProjectManifestTableModel")()
    for i,value in enumerate(values):
        model.addFile(j.java.io.File(str(tmp_path/f"animal_{i}.tif")))
        model.setValueAt(value,i,model.COL_CONDITION)
    groups=[[str(v) for v in g] for g in model.fuzzyConditionGroups("condition",2)]
    assert groups==similar_conditions(values)
    assert model.renameConditionValue("condition","Control","Vehicle")==2


def test_condition_menu(app,tmp_path,monkeypatch):
    from qtpy.QtTest import QTest
    from dataclasses import replace
    from PyFLASH.imaging.fields import demo_data
    from PyFLASH.imaging.project import Project
    b=Builder(None)
    values=["Control","Contol","Drug","Drgu","Control","control"]
    fields=[replace(f,condition_axes={"Treatment":value}) for f,value in zip(demo_data(),values)]
    b.restore(Project(fields,{}),tmp_path/"Practice.pyflash")
    b.root.setText("Fields")
    b.show()
    app.processEvents()
    def pick(row,label):
        def choose():
            menu=app.activePopupWidget()
            try:
                action=next(a for a in menu.actions() if a.text()==label)
                QTest.mouseClick(menu,Q.Qt.LeftButton,pos=menu.actionGeometry(action).center())
            finally:
                menu.close()
        Q.QTimer.singleShot(40,choose)
        b.menu(b.table.visualItemRect(b.table.item(row,8)).center())
    try:
        b.table.item(4,0).setCheckState(Q.Qt.Unchecked)
        before=b.condition_values(7)
        answers=[]
        def choose_group(parent,title,prompt,options,*args):
            answers.append(list(options))
            return options[0],len(answers)==1
        monkeypatch.setattr(W.QInputDialog,"getItem",choose_group)
        pick(1,"Merge similar values...")
        assert answers==[["Control","Contol","control"],["Drug","Drgu"]]
        assert b.condition_values(8)==["Control","Control","Drug","Drgu","Control","Control"]
        monkeypatch.setattr(W.QInputDialog,"getText",lambda *a,**k:("Vehicle",True))
        pick(5,"Rename condition value...")
        assert b.condition_values(8)==["Vehicle","Vehicle","Drug","Drgu","Vehicle","Vehicle"]
        assert b.condition_values(7)==before and b.table.item(4,0).checkState()==Q.Qt.Unchecked
        assert b.table.item(4,8).data(Q.Qt.UserRole)
        capture(b,"condition-cleanup",sizes=((1100,620),))
        monkeypatch.setattr(W.QMessageBox,"question",lambda *a:W.QMessageBox.Yes)
        pick(4,"Remove this condition axis")
        assert not b.axes and b.condition_values(7)==before
    finally:
        b.close()


def test_grammar(app,tmp_path,monkeypatch):
    b=Builder(None)
    b.show()
    try:
        paths=[]
        for name in ("M01_Left_Ctrl","M02_Right_Drug","M03_Left_Ctrl"):
            path=tmp_path/(name+".tif")
            tifffile.imwrite(path,np.ones((30,40),np.uint8))
            paths.append(path)
        b.resize(810,570)
        b.add(paths)
        for i in range(3):
            b.table.item(i,7).setText("Cohort A")
        b.table.item(2,0).setCheckState(Q.Qt.Unchecked)
        b.table.item(0,4).setText("Mouse 01")
        click(b,"Edit grammar...")
        d=b.dialog
        d.name.setText("Study groups")
        d.rules.cellWidget(0,3).setText(r"(M\d+)")
        click(d,"Add rule")
        d.rules.cellWidget(1,0).setCurrentText("Hemisphere")
        d.rules.cellWidget(1,2).setCurrentText("alias")
        d.rules.cellWidget(1,3).setText("LH=Left; RH=Right")
        monkeypatch.setattr(W.QInputDialog,"getText",lambda *args:("Treatment",True))
        click(d,"+ add condition axis")
        d.rules.cellWidget(2,3).setText("Control=Ctrl; Drug=Drug")
        click(d,"Update preview")
        assert d.ok.isEnabled(),d.status.text()
        assert d.grid.rowCount()==2 and "confirmed" in d.grid.item(0,1).text()
        assert not b.axes
        capture(d,"grammar")
        path=tmp_path/"study.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(path),""))
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(path),""))
        click(d,"Save...")
        doc=json.loads(path.read_text())
        assert resolve(validate(doc),paths[1].name)==dict(Animal="M02",Hemisphere="RH",Treatment="Drug")
        click(d,"Remove rule")
        assert d.rules.rowCount()==2
        click(d,"Cancel")
        assert not b.axes
        click(b,"Edit grammar...")
        d=b.dialog
        click(d,"Load...")
        assert d.document()==doc
        d.rules.cellWidget(2,3).setText("Control=Ctrl; Other=Ctr")
        click(d,"Update preview")
        assert "Ambiguous" in d.status.text() and not d.ok.isEnabled()
        click(d,"Load...")
        assert d.ok.isEnabled(),d.status.text()
        click(d,"OK")
        assert b.axes==["Treatment"],d.status.text()
        assert [b.table.item(i,8).text() for i in range(3)]==["Control","Drug",""]
        assert [b.table.item(i,4).text() for i in range(2)]==["Mouse 01","M02"]
        assert b.table.item(1,5).text()=="RH"
        b.root.setText("Practice images")
        b.name.setText("Study groups")
        app.processEvents()
        assert b.table.visualItemRect(b.table.item(0,8)).right()<b.table.viewport().width()
        capture(b,"grammar-applied")
        if os.getenv("FLASH_JAR"):
            import jpype as j
            if not j.isJVMStarted():
                j.startJVM("-Djava.awt.headless=true",classpath=[os.environ["FLASH_JAR"]])
            prefix="flash.pipeline.intelligence.identity."
            codec=j.JClass(prefix+"NamingGrammarCodec")
            java=codec.fromJson(path.read_text())
            native=validate(json.loads(str(codec.toJson(java))))
            for src in paths:
                identity=j.JClass(prefix+"GrammarInterpreter")().apply(java,src.name)
                assert resolve(native,src.name)==dict(Animal=str(identity.animal().value),
                    Hemisphere=str(identity.hemisphere().value),Treatment=str(identity.conditions().get("treatment").value))
    finally:
        b.close()


def test_named_series(app,tmp_path):
    path=tmp_path/"fields.ome.tif"
    with tifffile.TiffWriter(path,ome=True) as writer:
        for name in ("M01","M02"):
            writer.write(np.ones((14,20),np.uint8),metadata={"Name":name})
    b=Builder(None)
    try:
        b.add([path])
        b.grammar()
        d=b.dialog
        d.rules.cellWidget(0,3).setText(r"(M\d+)")
        d.preview()
        assert d.grid.item(1,0).text()=="fields.ome.tif - M02"
        d.commit()
        assert [b.table.item(i,4).text() for i,_,_ in b.rows()]==["M01","M02"]
    finally:
        b.close()


def test_ambiguous_capture():
    rules=validate(dict(name="Study",fields=[dict(type="ANIMAL",mode="capture",pattern=r"(M\d+)")]))
    with pytest.raises(ValueError,match="Ambiguous"):
        resolve(rules,"M1_M2.tif")
    for pattern in (r"(a+)+",r"(\w+)\1","("):
        with pytest.raises(ValueError):
            validate(dict(name="Study",fields=[dict(type="ANIMAL",mode="capture",pattern=pattern)]))

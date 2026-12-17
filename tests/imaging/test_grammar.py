"""Compare the identity editor with the Fiji grammar interpreter."""
import json
import os

import numpy as np
import pytest
import tifffile
from test_imaging_parity import app,capture,click,Q,W
from PyFLASH.imaging.project_builder import Builder
from PyFLASH.imaging.naming_grammar import validate,resolve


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
        click(d,"OK")
        assert b.axes==["Treatment"]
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
        assert [b.table.item(i,4).text() for i in range(2)]==["M01","M02"]
    finally:
        b.close()


def test_ambiguous_capture():
    rules=validate(dict(name="Study",fields=[dict(type="ANIMAL",mode="capture",pattern=r"(M\d+)")]))
    with pytest.raises(ValueError,match="Ambiguous"):
        resolve(rules,"M1_M2.tif")
    for pattern in (r"(a+)+",r"(\w+)\1","("):
        with pytest.raises(ValueError):
            validate(dict(name="Study",fields=[dict(type="ANIMAL",mode="capture",pattern=pattern)]))

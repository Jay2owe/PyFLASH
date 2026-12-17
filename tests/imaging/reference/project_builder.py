"""Exercise FLASH project and identity codecs without sharing a JVM with Qt or Bio-Formats."""
import json
import os
from pathlib import Path
import sys

import jpype as j


def start():
    jars=Path(os.environ["FIJI_HOME"])/"jars"
    classpath=[os.environ["FLASH_JAR"],*jars.glob("commons-text-*.jar"),
               *jars.glob("commons-lang3-*.jar"),*jars.glob("ij-1*.jar")]
    j.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=2",
               classpath=list(map(str,classpath)))


def grammar(doc,names):
    prefix="flash.pipeline.intelligence.identity."
    codec=j.JClass(prefix+"NamingGrammarCodec")
    java=codec.fromJson(json.dumps(doc))
    outputs=[]
    for name in names:
        identity=j.JClass(prefix+"GrammarInterpreter")().apply(java,name)
        outputs.append(dict(Animal=str(identity.animal().value),
                            Hemisphere=str(identity.hemisphere().value),
                            Treatment=str(identity.conditions().get("treatment").value)))
    return dict(document=json.loads(str(codec.toJson(java))),identities=outputs)


def project(folder,values):
    tmp_path=Path(folder)
    model_type=j.JClass("flash.pipeline.project.ProjectManifestTableModel")
    model=model_type()
    codec=j.JClass("flash.pipeline.project.ProjectFileCodec")
    model.addFile(j.java.io.File(str(tmp_path/"Sections.czi")))
    entries=j.java.util.ArrayList()
    for i in range(3):
        entries.add(model.SeriesEntry(i,f"Position {i+1}"))
    model.setSeriesEntries(0,entries)
    model.setExpanded(0,True)
    for i in range(1,4):
        model.setValueAt(f"{i:03}",i,model.COL_ANIMAL)
        model.setValueAt("Control",i,model.COL_CONDITION)
    model.setValueAt(j.java.lang.Boolean(False),2,model.COL_INCLUDE)
    saved=codec.encode(model.toProjectFile("Sections",str(tmp_path),"FLASH"))
    restored=model_type()
    restored.loadFromProjectFile(codec.decode(saved))
    restored.setExpanded(0,True)
    rows=range(1,restored.getRowCount())
    included=[bool(restored.getValueAt(i,model.COL_INCLUDE)) for i in rows]
    animals=[str(restored.getValueAt(i,model.COL_ANIMAL)) for i in rows]
    model=model_type()
    for i,value in enumerate(values):
        model.addFile(j.java.io.File(str(tmp_path/f"animal_{i}.tif")))
        model.setValueAt(value,i,model.COL_CONDITION)
    groups=[[str(v) for v in g] for g in model.fuzzyConditionGroups("condition",2)]
    return dict(included=included,animals=animals,groups=groups,
                renamed=int(model.renameConditionValue("condition","Control","Vehicle")))


if __name__=="__main__":
    start()
    result={"project":project,"grammar":grammar}[sys.argv[1]](**json.load(sys.stdin))
    print("REFERENCE",json.dumps(result))

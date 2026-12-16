"""Run the optional Object Colocalization Suite Java diagnostics on current labels."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def installation():
    prefix=Path(sys.prefix)
    home=os.getenv("FIJI_HOME") or os.getenv("FIJI_APP")
    if not home and (prefix/"fiji-home.txt").is_file():
        home=(prefix/"fiji-home.txt").read_text(encoding="utf8").strip()
    root=Path(home) if home else Path.home()/"Fiji.app"
    jars=list((root/"jars").glob("ij-[0-9]*.jar"))
    plugin=os.getenv("PYFLASH_OCS_JAR")
    plugins=[Path(plugin)] if plugin else list((root/"plugins").glob("Object_Colocalization_Suite*.jar"))
    if len(jars)!=1 or len(plugins)!=1 or not plugins[0].is_file():
        raise RuntimeError("Set FIJI_HOME and PYFLASH_OCS_JAR to use the Java method checks.")
    return [str(p.resolve()) for p in jars+plugins]


def diagnostics(field,seg,other,signals,selected,checks,options):
    import pandas as pd
    if checks["chance"] and field.roi is None:
        raise ValueError("Draw a region in every field for the chance test.")
    with TemporaryDirectory(prefix="ocs-") as directory:
        root=Path(directory)
        arrays=dict(a=seg.labels,b=other.labels,x=signals[0],y=signals[1])
        if field.roi is not None:
            mask=np.asarray(field.roi)
            if mask.ndim==3:
                if not np.all(mask==mask[0]):
                    raise ValueError("The Java chance test requires one region across slices.")
                mask=mask[0]
            arrays["roi"]=mask
        np.savez(root/"input.npz",**arrays)
        thresholds={method:options[key] for method,key in (
            ("volume-overlap","overlap"),("jaccard-dice","jaccard"),
            ("distance-tolerance","tolerance"),("containment","containment"))
            if key in options and method in selected}
        config=dict(jars=installation(),directory=directory,checks=checks,methods=selected,
                    spacing=field.spacing_um,thresholds=thresholds)
        proc=subprocess.run([sys.executable,"-I",str(Path(__file__).resolve())],input=json.dumps(config),
                            capture_output=True,text=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if proc.returncode:
            raise RuntimeError("Object Colocalization Suite checks failed. "+proc.stderr[-1200:])
        result=json.loads((root/"results.json").read_text(encoding="utf8"))
        return {"ocs_"+key:pd.DataFrame.from_records(values).rename(columns={"Image":"Suite image"})
                for key,values in result.items() if values}


def _execute(config):
    import jpype as j
    j.startJVM("-Djava.awt.headless=true","-Xmx512m","-XX:ActiveProcessorCount=2",
               classpath=config["jars"],convertStrings=True)
    cls=j.JClass
    root=Path(config["directory"])
    def items(values):
        out=j.java.util.ArrayList()
        for value in values:
            out.add(value)
        return out
    with np.load(root/"input.npz",allow_pickle=False) as data:
        def image(key):
            arr=data[key]
            if key in ("a","b") and arr.max()>2**24:
                raise ValueError("ImageJ cannot represent these label IDs exactly")
            h,w=arr.shape[-2:]
            stack=cls("ij.ImageStack")(w,h)
            for plane in arr.reshape(-1,h,w):
                pixels=j.JArray(j.JFloat)(np.asarray(plane,dtype=np.float32).ravel())
                stack.addSlice(cls("ij.process.FloatProcessor")(w,h,pixels))
            out=cls("ij.ImagePlus")(key,stack)
            spacing=config["spacing"]
            if spacing:
                cal=out.getCalibration()
                cal.pixelWidth,cal.pixelHeight=spacing[-1],spacing[-2]
                cal.pixelDepth=spacing[0] if len(spacing)==3 else 1.
                cal.setUnit("um")
            return out
        builder=cls("ocs.OCSParameters").builder(image("a"),image("b"))
        builder.methods(items(config["methods"])).intensityImages(items([image("x"),image("y")]))
        if "roi" in data:
            proc=image("roi").getProcessor()
            proc.setThreshold(1.,1.,2)
            region=cls("ij.plugin.filter.ThresholdToSelection")().convert(proc)
            if region is None:
                raise ValueError("The region is empty")
            builder.domain(items([region]))
        for method,value in config["thresholds"].items():
            builder.threshold(method,float(value))
        checks=config["checks"]
        builder.nullModel(checks["chance"]).agreement(checks["agreement"]).thresholdSweep(checks["sweep"])
        builder.discovery(checks["discovery"]).permutations(checks["shuffles"]).seed(checks["seed"])
        result=cls("ocs.OCS").run(builder.build())
    tables=cls("ocs.io.OCSTables")
    output={}
    for name,method in (("chance","nullModel"),("agreement","agreement"),("sweep","thresholdSensitivity"),
                        ("discovery","discovery"),("curves","curveSummary"),("skipped","skipped")):
        table=getattr(tables,method)(result)
        def cell(key,index):
            value=table.getValue(key,index)
            if np.isfinite(value):
                return value
            text=table.getStringValue(key,index)
            return None if text=="NaN" else text
        output[name]=[{key:cell(key,i) for key in table.getHeadings()} for i in range(table.size())]
    (root/"results.json").write_text(json.dumps(output,allow_nan=False),encoding="utf8")


if __name__=="__main__":
    _execute(json.load(sys.stdin))

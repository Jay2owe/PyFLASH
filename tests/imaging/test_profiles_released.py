"""Compare native profiles to Object Intensity Profiling 0.3.1 on the same pixels.

For the live check set OIP_JAR to the released plugin and FIJI_HOME to Fiji.app.
A separate, headless JVM avoids contamination by other plugin tests.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest


DIGEST="b37affdeaa9a0dc72153665a9ea333bb6b3125583a445eec1a4ed2542f833aff"
SPACING=(1.25,.39,.26)
FEATURES=["Gabor0","Gabor45","Gabor90","Gabor135","Wavelet1","Wavelet2","Wavelet3","Wavelet4"]
CONFIG=dict(reference="Marker",curve_bins=11,glcm=True,texture_levels=32,glcm_distance=2,
            profile_classes=True,profile_classes_k=3,profile_class_type="pc_major",
            texture_classes=True,texture_classes_k=3,zernike=True,zernike_degree=9)


CASES=("object","box","single","symmetric","tilted","fractional")


def sample(case="object"):
    z,y,x=np.indices((5,54,78))
    labels=np.zeros_like(x,dtype="uint16")
    for i in range(6):
        u=x-13-26*(i%3)
        v=y-13-27*(i//3)
        shape=((u+(z-2)*.6+v*.27)/(9+i%3))**2+((v-u*.22)/(8+i%2))**2+((z-2)/3.5)**2
        labels[(shape<=1)&((u+2*v<15)|(z<2))]=i+1
    labels[:,1:3,1:3]=9
    a=(8+x*2+y+z*z+((x%7)*y)%13).astype("uint16")
    b=(500-3*x-y+2*z+((x+3*y)%5)*8).astype("uint16")
    if case=="single":
        return labels[2],{"Signal":a[2],"Marker":b[2]}
    if case=="fractional":
        a=(a.astype("float32")*.375-42.25).astype("float32")
        b=(b.astype("float32")*.27-52.125).astype("float32")
    if case=="tilted":
        labels.fill(0)
        labels[(abs(x-y)<=3)&(x>=7)&(x<=22)]=1
        labels[(abs(x-y-26)<=4)&(y>=22)&(y<=38)]=2
        labels[(abs(x+y-44)<=2)&(x>=6)&(x<=23)&(labels==0)]=3
        b=np.full_like(b,17)
    if case=="symmetric":
        labels.fill(0)
        labels[:,3:21,3:21]=1
        labels[:,3:21,29:47]=2
        labels[2,30:49,4:23]=3
        labels[1,30:49,30:49]=4
        b=np.where(labels==1,0,50).astype("uint16")
    return labels,{"Signal":a,"Marker":b}


def released(path):
    import jpype
    jar=Path(os.environ["OIP_JAR"])
    assert hashlib.sha256(jar.read_bytes()).hexdigest()==DIGEST
    ij=next((Path(os.environ["FIJI_HOME"])/"jars").glob("ij-1*.jar"))
    jpype.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=1",
                   classpath=[str(jar),str(ij)])
    J=jpype.JClass

    def image(name,array):
        if array.ndim==2:
            array=array[None]
        stack=J("ij.ImageStack")(array.shape[2],array.shape[1])
        for plane in array:
            if plane.dtype.kind=="f":
                stack.addSlice("",jpype.JArray(jpype.JFloat)(plane.ravel()))
            else:
                stack.addSlice("",jpype.JArray(jpype.JShort)(plane.astype("int16").ravel()))
        result=J("ij.ImagePlus")(name,stack)
        cal=result.getCalibration()
        cal.pixelDepth,cal.pixelHeight,cal.pixelWidth=SPACING
        cal.setUnit("um")
        return result

    output=[]
    for case in CASES:
        labels,channels=sample(case)
        cfg=J("oip.profile.OipConfig")()
        cfg.resampleN=11
        cfg.doGlcm=cfg.doTextureClasses=cfg.doZernike=cfg.doProfileClasses=True
        cfg.glcmDistance=2
        cfg.profileClasses=cfg.textureClasses=3
        cfg.profileClassFamily=J("oip.profile.ProfileShapeClassifier$Family").PC_MAJOR
        if case=="box":
            cfg.region=J("oip.profile.OipConfig$Region").WHOLE_BOX
            cfg.boxPadPct=15.
        builder=J("oip.OipParameters").builder(image("Labels",labels)).config(cfg)
        for name,array in channels.items():
            builder.addRawImage(name,image(name,array))
        builder.referenceChannel("Marker")
        result=J("oip.ObjectIntensityProfiling").run(builder.build())
        rows={}
        for obj in result.getProfiles():
            for name in channels:
                p=obj.byPartner.get(name)
                row=dict(Label=obj.label,Channel=name,Elongation=obj.elongation,Flatness=obj.flatness,
                         PCMajorPolarity=p.pcMajorPolarity)
                for i,axis in enumerate(("pcMajor","pcMinor","pcThird"),1):
                    row[f"PC{i}"]=list(getattr(p,axis+"Raw"))
                    row[f"PC{i}Norm"]=list(getattr(p,axis+"Norm"))
                rows[obj.label,name]=row
        for item in result.getProfileClasses():
            row=rows[item.curve.label,str(item.curve.partner)]
            row.update(ProfileClass=item.classLabel+1 or np.nan,ProfileDistance=item.distance)
        for t in result.getTextures():
            row=rows[t.label,str(t.partnerChannel)]
            row.update(Contrast=t.contrast,ASM=t.asm,Correlation=t.correlation,Entropy=t.entropy,
                       Homogeneity=t.homogeneity,Pairs=t.coOccurrencePairs,GLCMReliable=bool(t.glcmReliable),
                       Suppressed=bool(t.suppressed),TextureClass=t.classLabel+1 or np.nan,
                       TextureDistance=t.classDistance)
            fv=t.featureVector
            row.update(zip(FEATURES,list(fv.features) if fv else [np.nan]*8))
            row.update(FeatureValid=bool(fv and fv.valid),FeatureReliable=bool(fv and fv.reliable))
            z=t.zernike
            row.update(ZernikeRadius=z.radius,ZernikeReliable=bool(z.valid and z.reliable))
            for n,m,mag,phase in zip(z.n,z.m,z.magnitude,z.phase):
                row[f"Zernike_{n}_{m}"]=mag
                row[f"Zernike_{n}_{m}_Phase"]=phase
        output.append(list(rows.values()))
    path.write_text(json.dumps(output),encoding="utf8")


@pytest.fixture(scope="module")
def java_rows(tmp_path_factory):
    if not all(os.getenv(key) for key in ("OIP_JAR","FIJI_HOME")):
        pytest.skip("Needs the released plugin and Fiji")
    pytest.importorskip("jpype")
    target=tmp_path_factory.mktemp("oip")/"profiles.json"
    child=subprocess.run([sys.executable,__file__,str(target)],timeout=75,capture_output=True,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert child.returncode==0,child.stderr.decode(errors="replace")
    return json.loads(target.read_text(encoding="utf8"))


def compare(objects,curves,rows):
    actual=objects.set_index(["Label","Channel"])
    axes=curves.set_index(["Label","Channel","Axis","Bin"]).sort_index()
    errors={}
    assert len(actual)==len(rows)
    for row in rows:
        key=row["Label"],row["Channel"]
        record=actual.loc[key]
        for metric,expected in row.items():
            if metric in ("Label","Channel"):
                continue
            if isinstance(expected,list):
                part=axes.loc[(*key,metric[:3])]
                value=part["Normalized" if metric.endswith("Norm") else "Mean"].to_numpy()
            else:
                value=record[metric]
            if metric.endswith("_Phase") and np.isfinite(expected):
                if row[metric[:-6]]<1e-11:
                    continue
                value=np.angle(np.exp(1j*(value-expected)))
                expected=0.
            tol=1e-6 if metric in FEATURES+["TextureDistance"] else 1e-8
            if not np.allclose(value,expected,rtol=tol,atol=tol,equal_nan=True):
                errors.setdefault(metric,(key,value,expected))
    assert not errors,"\n".join(f"{key}: {detail}" for key,detail in errors.items())


@pytest.mark.parametrize("case",CASES)
def test_released_profiles(java_rows,case):
    from ObjectIntensityProfiling import profile
    labels,channels=sample(case)
    options=dict(region="box",padding_percent=15.) if case=="box" else {}
    measured=profile(labels,channels,spacing_um=SPACING[-labels.ndim:],**CONFIG,**options)
    compare(measured.objects,measured.profiles,java_rows[CASES.index(case)])


def test_released_workflow(java_rows):
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    if os.environ["QT_QPA_PLATFORM"]!="offscreen":
        pytest.skip("Offscreen required")
    pytest.importorskip("qtpy")
    from qtpy import QtWidgets as W, QtGui as G
    from PyFLASH.imaging.desktop import Workspace
    from PyFLASH.imaging.project import Project
    from PyFLASH.imaging.fields import Field
    from PyFLASH.imaging.measurement_settings import MeasurementSettings
    from test_profile_ui import click, capture

    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    settings=dict(method="labels",signal="Signal",
                  measurements=dict(profiles=dict(CONFIG,channels=["Signal","Marker"])))
    w=Workspace()
    try:
        w.show()
        for case in ("object","box","single","tilted"):
            labels,channels=sample(case)
            field=Field("Rotation","01","Practice",channels,spacing_um=SPACING[-labels.ndim:],labels=labels)
            w.load(Project([field],settings),"Principal axis comparison")
            dialog=MeasurementSettings(w,2)
            dialog.show()
            assert any(label.text()=="Saved labels" for label in dialog.findChildren(W.QLabel))
            dialog.region.setCurrentIndex(int(case=="box"))
            if case=="box":
                dialog.padding.setValue(15)
            width,height=(810,570) if case=="object" else (1200,790)
            dialog.resize(width,height)
            if case in ("object","box"):
                capture(dialog,f"released-settings-{width}")
            click(dialog,"OK")
            w.goto(2)
            click(w,"Measure all fields")
            assert w.run_result is not None,w.status.text()
            tables=w.run_result.tables
            expected=java_rows[CASES.index(case)]
            compare(tables["profile_metrics"],tables["profiles"],expected)
            w.goto(4)
            w.table_name.setCurrentText("Profile_classes")
            assert w.table.rowCount()==len(expected)
            w.resize(width,height)
            if case in ("object","box"):
                capture(w,f"released-classes-{width}")
            if case in ("single","tilted"):
                w.table_name.setCurrentText("Profiles")
                app.processEvents()
                w.table.doItemsLayout()
                rows=tables["profiles"]
                axis,label=("PC3",1) if case=="single" else ("PC1",2)
                target=rows[(rows.Axis==axis)&(rows.Label==label)&(rows.Channel=="Signal")]
                position=int(target.index[len(target)//2])
                cell=w.table.item(position,rows.columns.get_loc("Axis"))
                assert cell.text()==axis
                w.table.scrollToItem(cell,W.QAbstractItemView.PositionAtCenter)
                app.processEvents()
                assert w.table.viewport().rect().contains(w.table.visualItemRect(cell).center())
                capture(w,f"released-{case}-plane")
            w.goto(0)
    finally:
        w.close()
        app.processEvents()


if __name__=="__main__":
    released(Path(sys.argv[1]))

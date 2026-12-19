"""Interaction checks for the Java-style imaging windows."""
import os
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
if os.environ["QT_QPA_PLATFORM"]!="offscreen":
    pytest.skip("Offscreen Qt required",allow_module_level=True)
pytest.importorskip("qtpy")
from qtpy import QtCore as Q, QtGui as G, QtWidgets as W
from qtpy.QtTest import QTest
from MacroBuilder.desktop import Studio
from PyFLASH.imaging.desktop import Workspace


@pytest.fixture
def app():
    app=W.QApplication.instance() or W.QApplication([])
    if os.name=="nt":
        for face in ("segoeui.ttf","segoeuib.ttf","seguisb.ttf"):
            G.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"])/"Fonts"/face))
    return app


def test_separate_object_regions(app,tmp_path):
    import pandas as pd
    from PyFLASH.imaging.project import Project
    from PyFLASH.imaging.workflow import run_pipeline
    from dataclasses import replace
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    try:
        fields=w.fields
        area=[[5,5],[40,5],[40,38],[5,38]]
        for key,indices in (("Left",[0,1,2]),("Overlap",[0,1])):
            w.region_sets[key]=dict(channel="Nuclei",included=[i in indices for i in range(6)],
                polygons=[[area] if i in indices else [] for i in range(6)],lines=[[] for f in fields])
        target=next(b for b in w.pipeline.findChildren(W.QPushButton)
                    if b.accessibleName()=="3D Object Analysis settings")
        QTest.mouseClick(target,Q.Qt.LeftButton)
        app.processEvents()
        d=w.pipeline.dialog
        d.scroll.ensureWidgetVisible(d.regions["Left"])
        click(d,"Clear")
        click(d,"Apply")
        assert "at least one region" in d.status.text()
        click(d,"Select all")
        assert "at least one region" not in d.status.text()
        d.scroll.verticalScrollBar().setValue(d.scroll.verticalScrollBar().maximum())
        capture(d,"object-regions")
        click(d,"Apply")
        w.measure()
        result=w.run_result
        assert result is not None,w.status.text()
        assert result.fields.Region.tolist()==["Left"]*3+["Overlap"]*2
        assert result.fields.Count.iloc[0]==result.fields.Count.iloc[3]==1
        assert result.summary.groupby("Region").Fields.sum().to_dict()=={"Left":3,"Overlap":2}
        assert len(result.subject_data("Left"))==2
        project=w.project()
        project.aggregation=dict(granularity="animal",output="raw")
        project.configuration=dict(windows=[[1,4]]*6)
        project.settings["measurements"]["planes"]=True
        regional=project.run()
        assert set(regional.tables["combined"].Region)=={"Left","Overlap"}
        assert regional.tables["planes"].z.max()==4
        project.settings["measurements"]["object_regions"]=["Overlap"]
        single=project.run()
        assert len(single.fields)==2 and single.subject_data().Region.unique().tolist()==["Overlap"]
        with pytest.raises(ValueError,match="region"):
            result.group_summary("MeanCount")
        w.show_pipeline(False)
        w.goto(3)
        w.region_view.setCurrentText("Overlap")
        assert w.displayed_field().region=="Overlap"
        capture(w,"review-region")
        w.field.setCurrentIndex(4)
        assert "Skipped" in w.count.text()
        w.field.setCurrentIndex(0)
        w.region_view.setCurrentText("Overlap")
        key=w.displayed_field().key
        lab=result.segmentation[key].labels
        z,y,x=np.argwhere(lab)[0]
        w.slice.setValue(int(z)+1)
        w.toggle_object(int(x),int(y))
        assert w.excluded[key]
        edited=w.current_result()
        assert edited.fields.Count.iloc[0]==1 and edited.fields.Count.iloc[3]==0
        saved=Project.load(w.reviewed().save(tmp_path/"review.pyflash"))
        reopened=saved.run(output=tmp_path/"out")
        assert pd.read_csv(tmp_path/"out"/"fields.csv").Count.tolist()==edited.fields.Count.tolist()
        assert len(list((tmp_path/"out").glob("labels-*.tif")))==5
        w.load(saved,"Reopened")
        w.measure()
        assert w.run_result.fields.Count.tolist()==edited.fields.Count.tolist(),w.status.text()
        w.statistics()
        s=w.statistics_dialog
        assert s.source.count()==2
        s.source.setCurrentIndex(1)
        assert set(s.summary.Region)=={"Overlap"}
        click(s,"Close")
        mixed=run_pipeline([replace(fields[i],region=name) for i,name in enumerate(("A","B"))],threshold=100)
        assert list(mixed.summary.Region)==["A","B"]
    finally:
        w.close()


def test_region_image_selection(app,tmp_path):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.fields=w.fields[:3]
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    try:
        click(w,"Draw ROIs")
        d=w.pipeline.dialog
        d.name.setText("Left")
        click(d,"Add region")
        d.table.cellWidget(1,0).setText("Right")
        d.table.cellWidget(1,1).setCurrentText("Signal")
        click(d,"Next")
        click(d,"Clear all")
        click(d,"Draw")
        assert "Choose at least" in d.error.text()
        for i,label in enumerate(("Left","RIGHT","Other")):
            d.picker.item(i,1).setText(label)
        click(d,"Reset to matches")
        assert d.picker.item(1,3).checkState()==Q.Qt.Checked
        d.picker.item(0,3).setCheckState(Q.Qt.Checked)
        assert not d.error.text()
        assert d.picker.item(0,0).text()!=d.picker.item(1,0).text()
        capture(d,"region-images")
        original=w.fields
        click(d,"Draw")
        assert d.route==[(0,0),(1,0),(1,1)]
        for j,i in d.route:
            assert (d.group_index,d.i)==(j,i)
            for x,y in [(5,5),(40,5),(40,38),(5,38)]:
                pos=d.canvas.mapFromScene(x+45*j+.5,y+.5)
                QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
            if not j:
                click(d,"Back")
                assert w.fields is original
                click(d,"Draw")
                assert d.points()[0]==[5,5]
            click(d,"Apply" if i else "Next")
        assert not d.isVisible(),d.error.text()
        assert w.fields[0].region=="Left" and w.fields[1].region=="Right"
        assert w.fields[2].roi is original[2].roi
        assert w.region_sets["Left"]["included"]==[True,False,False]
        assert w.region_sets["Right"]["included"]==[True,True,False]
        p=w.project()
        p.settings={"method":"intensity","signal":"Signal"}
        from PyFLASH.imaging.macro import Macro
        p.intensity=dict(regions=["Right","Left"],channels=[
            dict(recipe=Macro().to_dict(),binarize=False) for key in w.fields[0].channels])
        saved=Project.load(p.save(tmp_path/"regions.pyflash"))
        assert [f.anatomy for f in saved.fields]==["Left","RIGHT","Other"]
        out=saved.run().tables["intensity_fields"]
        a,b,c=[f.image for f in saved.fields]
        assert set(zip(out.Image,out.Region))=={(a,"Left"),(a,"Right"),(b,"Right")}
        assert len(out)==3*len(w.fields[0].channels)
        assert c not in set(out.Image)
        assert set(zip(out.AnimalName,out.Image,out.Region))=={
            (saved.fields[i].subject,saved.fields[i].image,key)
            for i,key in [(0,"Left"),(0,"Right"),(1,"Right")]}
        w.load(saved,"Reopened")
        w.show_pipeline(True)
        assert w.polygons[0][0]==[5,5] and w.polygons[1][0]==[50,5] and 2 not in w.polygons
        click(w,"Draw ROIs")
        d=w.pipeline.dialog
        d.choices[1].setChecked(True)
        d.existing.setCurrentText("Left")
        click(d,"Next")
        assert d.picker.item(0,2).checkState()==Q.Qt.Checked
        click(d,"Clear all")
        d.picker.item(2,2).setCheckState(Q.Qt.Checked)
        click(d,"Draw")
        assert d.route==[(0,2)]
        for x,y in [(5,5),(40,5),(40,38),(5,38)]:
            pos=d.canvas.mapFromScene(x+.5,y+.5)
            QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
        click(d,"Apply")
        assert w.region_sets["Left"]["included"]==[True,False,True]
        assert w.region_sets["Left"]["polygons"][0]==saved.region_sets["Left"]["polygons"][0]
        assert w.fields[1].region=="Right"
    finally:
        w.close()


def test_region_preview():
    from PyFLASH.imaging.region_dialog import region_preview
    for dtype in (np.uint8,np.uint16,np.float32):
        plane=np.arange(200,dtype=dtype).reshape(10,20)
        original=plane.copy()
        preview=region_preview(plane)
        assert preview.flat[1]==0 and preview.flat[-2]==1
        assert np.array_equal(plane,original)
    sparse=np.zeros((20,20),np.uint8)
    sparse[0,0]=32
    assert region_preview(sparse)[0,0]==32/255
    assert not region_preview(np.full((20,20),15,np.uint16)).any()
    assert not region_preview(np.full((20,20),np.nan,np.float32)).any()


def test_preview_java(tmp_path):
    import subprocess
    from PyFLASH.imaging.region_dialog import region_preview
    if not os.getenv("FPB_IMAGEJ_JAR"):
        pytest.skip("Needs ImageJ")
    source=tmp_path/"PreviewCheck.java"
    source.write_text("""
import ij.plugin.ContrastEnhancer;
import ij.process.*;
import java.awt.image.PixelGrabber;
class PreviewCheck {
    public static void main(String[] args) throws Exception {
        for (int auto=0;auto<2;auto++) for (int type=0;type<3;type++) for (int mode=0;mode<4;mode++) {
            ImageProcessor ip=type==0 ? new ByteProcessor(20,20) :
                type==1 ? new ShortProcessor(20,20) : new FloatProcessor(20,20);
            for(int i=0;i<400;i++) {
                float v=mode==0 ? i%200 : mode==1 ? (i==0 ? 32 : 0) :
                        mode==2 ? 12 : (i*31)%127;
                ip.setf(i,type==0 ? v : type==1 ? v*219+100 : v/7-5);
            }
            ip.resetMinAndMax();
            if (auto==1) new ContrastEnhancer().stretchHistogram(ip,1.0);
            int[] rgb=new int[400];
            if (!new PixelGrabber(ip.createImage(),0,0,20,20,rgb,0,20).grabPixels())
                throw new AssertionError();
            for (int p:rgb) System.out.print((p&255)+" ");
            System.out.println();
        }
    }
}
""","utf8")
    output=subprocess.check_output(["java","-XX:ActiveProcessorCount=2","-Djava.awt.headless=true",
        "-cp",os.environ["FPB_IMAGEJ_JAR"],str(source)],text=True,timeout=25,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    i=np.arange(400)
    lines=output.splitlines()
    assert len(lines)==24
    for n,line in enumerate(lines):
        v=(i%200,np.where(i==0,32,0),np.full_like(i,12),i*31%127)[n%4]
        plane=(v.astype(np.uint8),(v*219+100).astype(np.uint16),v.astype(np.float32)/7-5)[(n//4)%3]
        result=(region_preview(plane.reshape(20,20),automatic=n>=12)*255).astype(np.uint8)
        np.testing.assert_array_equal(result.ravel(),np.fromstring(line,sep=" "),err_msg=f"case {n}")


def test_orientation_java(tmp_path):
    import subprocess
    from itertools import product
    from PyFLASH.imaging.region_orientation import map_path,IDENTITY
    if not os.getenv("FLASH_JAR") or not os.getenv("FPB_IMAGEJ_JAR"):
        pytest.skip("Needs the FLASH and ImageJ jars")
    source=tmp_path/"OrientationCheck.java"
    source.write_text("""
import ij.ImagePlus;
import ij.process.ByteProcessor;
import flash.pipeline.image.OrientationOps;
class OrientationCheck {
    public static void main(String[] args) {
        for (int n=0; n<16; n++) {
            ByteProcessor plane=new ByteProcessor(7,5);
            for (int i=0; i<35; i++) plane.set(i,i);
            ImagePlus field=new ImagePlus("Coordinates",plane);
            field.getCalibration().pixelWidth=3;
            field.getCalibration().pixelHeight=2;
            OrientationOps.applyTransform(field,90*(n/4),(n&2)!=0,(n&1)!=0,"",null);
            System.out.print(field.getWidth()+" "+field.getHeight()+" "+(int)field.getCalibration().pixelWidth);
            for (int i=0; i<35; i++) System.out.print(" "+field.getProcessor().get(i));
            System.out.println();
        }
    }
}
""","utf8")
    cp=os.pathsep.join([os.environ["FLASH_JAR"],os.environ["FPB_IMAGEJ_JAR"]])
    output=subprocess.check_output(["java","-XX:ActiveProcessorCount=2","-Djava.awt.headless=true",
        "-cp",cp,str(source)],text=True,timeout=25,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    states=product(range(4),(False,True),(False,True))
    for state,line in zip(states,output.splitlines(),strict=True):
        w,h,pitch,*pixels=map(int,line.split())
        assert pitch==(2 if state[0]%2 else 3)
        points=[[i%7,i//7] for i in range(35)]
        mapped=map_path(points,(5,7),IDENTITY,state)
        assert [pixels[y*w+x] for x,y in mapped]==list(range(35))


def test_orientation_coordinates():
    from itertools import product
    from PyFLASH.imaging.region_orientation import map_path,IDENTITY
    source=np.arange(35).reshape(5,7)
    points=[[0,0],[3,1],[5,4]]
    states=list(product(range(4),(False,True),(False,True)))
    for state in states:
        out=np.rot90(source,-state[0])
        if state[1]:
            out=out[:,::-1]
        if state[2]:
            out=out[::-1]
        path=map_path(points,source.shape,IDENTITY,state)
        assert [out[y,x] for x,y in path]==[0,10,33]
        for target in states:
            assert map_path(path,source.shape,state,target)==map_path(points,source.shape,IDENTITY,target)


def test_region_orientation(app,tmp_path,monkeypatch):
    from copy import deepcopy
    from dataclasses import replace
    from PyFLASH.imaging.project import Project
    from PyFLASH.imaging.measurement import select_region
    w=Workspace()
    w.load_demo()
    w.configuration={"windows":[[2,4]]*3,"channels":{
        "Nuclei":dict(color="Green",range=[0,150]),"Signal":dict(color="Magenta",range=[0,100])}}
    original=[]
    outline=[[4,8],[52,8],[52,36],[4,36]]
    line=[[10,15],[50,35]]
    for f,hemisphere in zip(w.fields,["LH","RH","LH"]):
        channels={k:a[:,:65,:91] for k,a in f.channels.items()}
        labels=(next(iter(channels.values()))>100).astype("uint16")
        original.append(replace(f,channels=channels,hemisphere=hemisphere,labels=labels,
                                spacing_um=(2.,.2,.4),reviewed_regions={"Old":labels}))
    w.fields=original
    w.landmarks={"Border":[deepcopy(line) for _ in original]}
    w.region_sets={"Old":dict(channel="Signal",included=[True]*3,
                       polygons=[[deepcopy(outline)] for _ in original],lines=[deepcopy(line) for _ in original],
                       line_name="Border")}
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    def draw(name):
        click(w,"Draw ROIs")
        d=w.pipeline.dialog
        d.name.setText(name)
        d.subset.setCurrentIndex(1)
        d.draw_line.setChecked(True)
        click(d,"Next")
        click(d,"Select all")
        click(d,"Draw")
        return d
    def mark(d):
        for point in outline:
            d.add_point(*point)
        d.tool.setCurrentIndex(1)
        for point in line:
            d.add_point(*point)
        d.tool.setCurrentIndex(0)
    try:
        d=draw("New")
        assert np.array_equal(d.display_plane(),d.raw()[1:4].max(axis=0))
        assert not d.slice.isEnabled() and d.grey.isEnabled()
        def rendered():
            return next(item for item in d.canvas.scene().items() if hasattr(item,"pixmap")).pixmap().toImage()
        colored=rendered()
        click(d,"Grey LUT")
        assert rendered()!=colored
        click(d,"Green LUT")
        assert rendered()==colored
        d.maximum.click()
        d.slice.setValue(2)
        assert d.slice.isEnabled() and np.array_equal(d.display_plane(),d.raw()[1])
        d.maximum.click()
        click(d,"Adjust Brightness/Contrast")
        d.high.setValue(d.low.value())
        click(d,"Next")
        assert d.step==0 and "maximum" in d.error.text()
        d.high.setValue(900)
        assert rendered()!=colored
        click(d,"Adjust Brightness/Contrast")
        assert rendered()==colored
        mark(d)
        click(d,"Rotate right")
        assert d.points()[0]==[56,4] and d.lines[0][0]==[49,10]
        click(d,"All LH images")
        click(d,"Next")
        assert d.states[1]==(0,False,False)
        click(d,"Repeat last")
        assert d.states[1]==(1,False,False)
        click(d,"Reset")
        mark(d)
        click(d,"Next")
        assert d.states[2]==(1,False,False)
        click(d,"Cancel")
        assert w.fields is original and w.landmarks["Border"][0]==line
        assert w.region_sets["Old"]["polygons"][0]==[outline]
        d=draw("New")
        mark(d)
        click(d,"Rotate left")
        click(d,"Flip vertical")
        click(d,"Reset")
        assert d.points()==outline and d.lines[0]==line
        click(d,"Rotate right")
        monkeypatch.setattr(W.QInputDialog,"getText",lambda *args:("Quarter turn",True))
        click(d,"+ Save...")
        click(d,"Reset")
        click(d,"Use preset")
        click(d,"All, mirror L↔R")
        capture(d,"region-orient")
        click(d,"Next")
        assert d.states[1]==(1,True,False)
        mark(d)
        click(d,"Back")
        assert d.points()[0]==[56,4]
        click(d,"Next")
        assert d.points()==outline
        click(d,"This image")
        click(d,"Next")
        assert d.states[2]==(0,False,False)
        mark(d)
        click(d,"Apply")
        assert not d.isVisible(),d.error.text()
        assert w.fields[0].spacing_um==(2.,.4,.2)
        assert w.fields[2].spacing_um==(2.,.2,.4)
        for k in original[0].channels:
            assert np.array_equal(w.fields[0].channels[k],np.rot90(original[0].channels[k],-1,axes=(-2,-1)))
            assert np.array_equal(w.fields[1].channels[k],original[1].channels[k].swapaxes(-1,-2))
        mask=select_region(original[0],"New",outline).roi
        assert np.array_equal(w.fields[0].roi,np.rot90(mask,-1,axes=(-2,-1)))
        assert np.array_equal(w.fields[1].labels,original[1].labels.swapaxes(-1,-2))
        assert np.array_equal(w.fields[0].reviewed_regions["Old"],w.fields[0].labels)
        assert w.region_sets["Old"]["polygons"][0]==w.region_sets["New"]["polygons"][0]
        assert w.landmarks["Border"][0][0]==[49,10]
        assert w.landmarks["Border"][1][0]==[15,10]
        saved=Project.load(w.project().save(tmp_path/"oriented.pyflash"))
        assert saved.landmarks["Border"]==w.landmarks["Border"]
        assert saved.provenance["orientation_presets"]["Quarter turn"]==[1,False,False]
        assert len(saved.provenance["orientations"])==2
        assert np.array_equal(saved.fields[0].roi,w.fields[0].roi)
        w.load(saved,"Oriented")
        w.show_pipeline(True)
        d=draw("Again")
        assert d.preset.currentText()=="Quarter turn"
        click(d,"Use preset")
        assert d.states[0]==(1,False,False)
        click(d,"Cancel")
    finally:
        w.close()


def test_region_sets(app,tmp_path):
    from PyFLASH.imaging.project import Project
    from PyFLASH.imaging.region_dialog import transform_sets
    from roifile import ImagejRoi, ROI_TYPE, roiwrite
    w=Workspace()
    w.load_demo()
    w.fields=w.fields[:2]
    w.show()
    w.show_pipeline(True)
    app.processEvents()

    def open_regions():
        click(w,"Draw ROIs")
        return w.pipeline.dialog

    def draw(d,points):
        app.processEvents()
        for x,y in points:
            pos=d.canvas.mapFromScene(x+.5,y+.5)
            QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
            app.processEvents()
        assert d.points()==points

    points=[[5,5],[40,5],[40,38],[5,38]]
    d=open_regions()
    d.name.setText("Left")
    d.draw_line.setChecked(True)
    capture(d,"regions-start")
    click(d,"Next")
    click(d,"Select all")
    click(d,"Draw")
    for i in range(2):
        draw(d,points)
        d.tool.setCurrentIndex(1)
        draw(d,[[45,1],[45,76]])
        if not i:
            capture(d,"regions-drawn")
            click(d,"Next")
    click(d,"Apply")
    assert w.region_sets["Left"]["line_name"]=="Ventricle",d.error.text()
    assert len(w.lines)==2
    assert w.project().run().fields.Count.tolist()==[1,1]
    path=w.project().save(tmp_path/"left.pyflash")
    w.load(Project.load(path),"Imported")
    w.show_pipeline(True)
    assert w.lines[1]==[[45,1],[45,76]]
    original=w.fields
    d=open_regions()
    d.choices[1].setChecked(True)
    click(d,"Next")
    click(d,"Draw")
    draw(d,[[50,5],[85,5],[85,38],[50,38]])
    click(d,"Back")
    click(d,"Draw")
    assert d.points()[0]==[50,5]
    click(d,"Cancel")
    assert w.fields is original and len(w.region_sets["Left"]["polygons"][0])==1
    d=open_regions()
    d.choices[1].setChecked(True)
    click(d,"Next")
    click(d,"Draw")
    draw(d,[[50,5],[85,5],[85,38],[50,38]])
    click(d,"Next")
    click(d,"Apply")
    assert w.project().run().fields.Count.tolist()==[2,1],d.error.text()
    assert transform_sets(w.region_sets,w.fields,True)["Left"]["lines"][0][0]==[1,50]
    d=open_regions()
    d.choices[2].setChecked(True)
    d.name.setText("Imported")
    def archive(name,polys):
        path=tmp_path/name
        shapes=[]
        for j,p in enumerate(polys):
            r=ImagejRoi.frompoints(np.array(p),name=str(j))
            r.roitype=ROI_TYPE.POLYGON
            shapes.append(r)
        roiwrite(path,shapes)
        d.path.setText(str(path))
        click(d,"Next")
    archive("short.zip",[points])
    assert "Expected 2" in d.error.text(),d.error.text()
    archive("outside.zip",[points,[[1,1],[5,1],[5,200]]])
    assert "outside" in d.error.text(),d.error.text()
    archive("ok.zip",[points,points])
    assert d.pages.currentIndex()==1,d.error.text()
    click(d,"Next")
    click(d,"Apply")
    assert w.fields[0].region=="Imported" and len(w.region_sets)==2 and not w.lines
    measured=w.project().run().fields
    assert measured.loc[measured.Region=="Imported","Count"].tolist()==[1,1]
    assert measured.loc[measured.Region=="Left","Count"].tolist()==[2,1]
    w.close()


def test_statistics_reference_values():
    import pandas as pd
    from PyFLASH.imaging.subject_tests import compare_subjects
    def frame(groups,paired=False):
        return pd.DataFrame([(k,i if paired else i+k*10,x) for k,g in enumerate(groups)
                             for i,x in enumerate(g)],columns=["Condition","AnimalName","Mean"])
    tied=frame([[0,0,0],[0,1,1]])
    row=compare_subjects(tied,"Mean").iloc[0]
    assert row.Statistic==1.5 and row.P==pytest.approx(.11384630,abs=1e-7)
    assert row.MeanDifference==pytest.approx(2/3)
    paired=frame([[2,4,6,8,10],[3,5,5,9,12]],True)
    row=compare_subjects(paired.iloc[[0,1,2,3,4,8,7,6,9,5]],"Mean",1).iloc[0]
    assert row.Statistic==2.5 and row.P==.3125
    with pytest.raises(ValueError,match="Repeated"):
        compare_subjects(paired,"Mean")
    with pytest.raises(ValueError,match="every subject"):
        compare_subjects(paired.iloc[1:],"Mean",1)
    groups=[[10,17,5,17],[22,24,10,21],[27,29,15,22]]
    anova=compare_subjects(frame(groups,True),"Mean",1,1)
    assert anova.Statistic[0]==pytest.approx(18.)
    assert anova.P[0]==pytest.approx(.0029,abs=.0001)
    for correction in range(4):
        result=compare_subjects(frame(groups),"Mean",0,1 if correction==1 else 2,correction)
        assert len(result)==4 and result.P.between(0,1).all()
        assert result.AdjustedP.iloc[1:].isna().all()==(correction==3)


def test_statistics_dialog(app,tmp_path,monkeypatch):
    w=Workspace()
    w.load_demo()
    w.show()
    w.measure()
    w.show_pipeline(True)
    app.processEvents()
    click(w,"Statistical Analysis")
    d=w.statistics_dialog
    d.preset.setCurrentIndex(1)
    click(d,"Run")
    assert d.data is None and "every subject" in d.info.text()
    d.preset.setCurrentIndex(0)
    click(d,"Run")
    assert d.data is not None and d.table.rowCount()==1,d.info.text()
    capture(d,"statistics")
    path=tmp_path/"subjects.csv"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(path),""))
    click(d,"Save CSV")
    assert "MeanDifference" in path.read_text()
    click(d,"Save CSV")
    assert "exist" in d.info.text()
    d.measurement.setCurrentIndex(0)
    assert not d.export.isEnabled() and not d.table.rowCount()
    click(d,"Close")
    w.close()


def test_intensity_dialog(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project import Project
    import pandas as pd
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    w.region_sets={key:dict(polygons=[[points] for f in w.fields],lines=[[] for f in w.fields])
                   for key,points in (("Left",[[0,0],[47,0],[47,79],[0,79]]),
                                      ("Right",[[48,0],[95,0],[95,79],[48,79]]))}
    app.processEvents()

    def settings():
        b=next(b for b in w.pipeline.findChildren(W.QPushButton)
               if b.accessibleName()=="Fluorescence Intensity Analysis settings")
        QTest.mouseClick(b,Q.Qt.LeftButton)
        app.processEvents()
        return w.pipeline.dialog

    d=settings()
    assert d.roi.isChecked()
    d.choose_preset(3)
    assert all(b.isChecked() for b in d.binary)
    d.choose_preset(4)
    assert d.regions["Left"].isChecked() and not d.regions["Right"].isChecked()
    d.choose_preset(5)
    assert "No matching channel" in d.error.text()
    d.choose_preset(1)
    d.binary[0].setChecked(True)
    click(d,"Next")
    d.mask.setCurrentIndex(2)
    click(d,"Apply")
    assert "Enable Binarise" in d.error.text()
    click(d,"Cancel")
    assert w.intensity_settings is None and w.pipeline.selected()=={0}
    d=settings()
    d.binary[0].setChecked(True)
    saved=tmp_path/"mask.json"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *_:(str(saved),""))
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *_:(str(saved),""))
    click(d,"Save as preset...")
    assert saved.exists()
    d.choose_preset(1)
    assert not d.binary[0].isChecked()
    click(d,"Open preset...")
    assert d.binary[0].isChecked()
    capture(d,"intensity-filter")
    click(d,"Next")
    d.thresholds[0].setValue(105)
    d.mask.setCurrentIndex(1)
    d.preview_channel.setCurrentIndex(1)
    capture(d,"intensity-threshold")
    click(d,"Apply")
    assert w.pipeline.selected()=={0,1}
    w.pipeline.run()
    assert w.run_result is not None,w.status.text()
    assert w.run_result.fields.Count.sum()==17
    full=w.run_result.tables["planes"]
    assert len(full)==6*2*2*5
    w.statistics()
    app.processEvents()
    stats=w.statistics_dialog
    stats.source.setCurrentText("Right / Nuclei")
    stats.measurement.setCurrentText("MeanIntDen_binarized")
    click(stats,"Run")
    assert stats.data.Metric.iloc[0]=="MeanIntDen_binarized"
    assert stats.data.Region.iloc[0]=="Right" and stats.data.ChannelName.iloc[0]=="Nuclei"
    stats.source.setCurrentText("Right / Signal")
    assert stats.data is None and stats.measurement.findText("MeanIntDen_binarized")==-1
    stats.close()
    left=full[(full.Region=="Left")&(full.ChannelName=="Signal")].iloc[2]
    assert left.IntDen_Unfiltered>left.IntDen>0
    x=w.fields[0].channels["Signal"][2,:,:48]
    assert left.IntDen_Unfiltered==x.sum()*.25
    assert left.IntDen==x[x>5].sum()*.25
    assert full.loc[full.ChannelName=="Nuclei","IntDen_binarized"].sum()>0
    path=w.project().save(tmp_path/"dual.pyflash")
    replay=Project.load(path)
    pd.testing.assert_frame_equal(replay.run().tables["planes"],full)
    w.load(replay,"dual")
    w.show_pipeline(True)
    d=settings()
    assert d.mask.currentIndex()==1 and d.thresholds[0].value()==105
    click(d,"Next")
    click(d,"Clear")
    click(d,"Apply")
    assert d.isVisible() and "Choose at least" in d.error.text()
    d.regions["Right"].setChecked(True)
    click(d,"Apply")
    w.pipeline.checks[0].setChecked(False)
    w.pipeline.run()
    assert w.run_result is not None,w.status.text()
    assert w.run_result.settings["region"]=="Right" and not w.run_result.segmentation
    assert len(w.run_result.tables["intensity_subjects"])==8
    assert len(w.run_result.summary)==4
    w.goto(0)
    w.show_pipeline(True)
    d=settings()
    d.roi.setChecked(False)
    d.binary[0].setChecked(False)
    d.use_spatial.setChecked(True)
    click(d,"Next")
    spatial=d.spatial_dialog
    spatial.overlays.setChecked(True)
    click(spatial,"Apply")
    assert not d.isVisible()
    project=w.project()
    project.fields=project.fields[:1]
    project.configuration={"windows":[[2,4]]}
    out=tmp_path/"spatial"
    result=project.run(output=out)
    assert set(result.tables["planes"].z)=={2,3,4}
    assert set(result.tables["intensity_spatial"].z)<={0,2,3,4}
    assert result.overlays and list((out/"overlays").rglob("*.png"))
    assert (out/"intensity_subjects.csv").exists()
    w.close()


def test_intensity_preparation(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.fields=w.fields[:1]
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    click(w,"Set Up Configuration")
    setup=w.pipeline.dialog
    click(setup,"Next")
    click(setup,"Next")
    setup.all.setChecked(False)
    click(setup,"Next")
    click(setup,"Apply")
    w.pipeline.focus(1)
    d=w.pipeline.dialog
    click(d,"Apply")
    monkeypatch.setattr(W.QInputDialog,"getItem",lambda *a:("Restore detection channel",True))
    from PyFLASH.imaging.restoration_dialog import RestoreDialog
    def restore(dialog):
        import time
        dialog.iterations.setValue(2)
        for action in (dialog.preview,dialog.run_button):
            assert action.isEnabled(),dialog.status.text()
            action.click()
            deadline=time.monotonic()+15
            while dialog.worker is not None:
                app.processEvents()
                time.sleep(.01)
                assert time.monotonic()<deadline,dialog.status.text()
        return dialog.result()
    monkeypatch.setattr(RestoreDialog,"exec_",restore)
    w.prepare()
    assert len(w.fields[0].channels)==len(w.configuration["channels"])==3,w.status.text()
    assert len(w.intensity_settings["channels"])==3
    w.task.setCurrentIndex(1)
    w.signal.setCurrentIndex(0)
    click(w,"Settings...")
    d=w.pipeline.dialog
    assert d.deconvolved.isEnabled()
    d.deconvolved.setChecked(True)
    click(d,"Apply")
    restored=w.project().run().tables["planes"]
    w.pipeline.focus(1)
    d=w.pipeline.dialog
    d.deconvolved.setChecked(False)
    d.filters[0].setCurrentIndex(1)
    click(d,"Apply")
    path=w.project().save(tmp_path/"prepared.pyflash")
    raw=Project.load(path).run().tables["planes"]
    target=raw.ChannelName=="Nuclei"
    expected=w.fields[0].channels["Nuclei"].sum(axis=(1,2))
    assert np.allclose(raw.loc[target,"RawSum"],expected)
    assert not np.allclose(restored.loc[target,"RawSum"],expected)
    assert not np.allclose(raw.loc[target,"IntDen"],expected*.25)
    w.close()


def test_landmark_import(app,tmp_path,monkeypatch):
    from dataclasses import replace
    from zipfile import ZipFile
    from roifile import ImagejRoi, ROI_TYPE
    from PyFLASH.imaging.line_dialog import import_lines
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    archive=tmp_path/"Cortex.zip"
    with ZipFile(archive,"w") as z:
        for i in range(len(w.fields)):
            roi=ImagejRoi.frompoints([[40+i,1],[40+i,77]])
            roi.roitype=ROI_TYPE.POLYLINE
            if i==0:
                roi=ImagejRoi(roitype=ROI_TYPE.LINE,x1=40,y1=1,x2=40,y2=77)
            z.writestr(f"{100-i}.roi",roi.tobytes())
    a,b=w.fields[:2]
    paths,nums=import_lines(archive,[replace(a,region="Area 02"),replace(b,region="Region1")])
    assert nums==[2,1] and paths==[[[41,1],[41,77]],[[40,1],[40,77]]]
    with pytest.raises(ValueError,match="exactly one"):
        import_lines(archive,[a],by_region=False)
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *a:(str(archive),""))
    b=next(b for b in w.pipeline.findChildren(W.QPushButton)
           if b.accessibleName()=="Line Distance Analysis settings")
    QTest.mouseClick(b,Q.Qt.LeftButton)
    app.processEvents()
    d=w.pipeline.dialog
    click(d,"Import FLASH lines...")
    assert "region number" in d.error.text() and not d.library
    d.mapping.setCurrentIndex(1)
    click(d,"Import FLASH lines...")
    assert not w.landmarks
    click(d,"Next")
    assert d.review.count()==len(w.fields)+1
    assert w.fields[0].region in d.review.item(1).text()
    click(d,"Back")
    click(d,"Import FLASH lines...")
    assert len(d.checks)==1 and not d.error.text()
    click(d,"Next")
    capture(d,"line-import")
    click(d,"Apply")
    w.pipeline.run()
    table=w.run_result.tables["line_distance"]
    assert table.Landmark.unique().tolist()==["Cortex"]
    assert table.iloc[0].Distance==pytest.approx(9.)
    assert Project.load(w.project().save(tmp_path/"lines.pyflash")).landmarks==w.landmarks
    w.close()


def test_landmark_dialog(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()

    def open_lines():
        b=next(b for b in w.pipeline.findChildren(W.QPushButton)
               if b.accessibleName()=="Line Distance Analysis settings")
        QTest.mouseClick(b,Q.Qt.LeftButton)
        app.processEvents()
        return w.pipeline.dialog

    def draw(d,x):
        click(d,"Next")
        click(d,"Next")
        assert d.pages.currentIndex()==1 and "distinct" in d.error.text()
        for i in range(len(w.fields)):
            for y in (1,36,77):
                pos=d.canvas.mapFromScene(x+.5,y+.5)
                QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
            assert d.points[i]==[[x,1],[x,36],[x,77]]
            if i==0 and x==40:
                capture(d,"line-trace")
            click(d,"Next")
        assert d.pages.currentIndex()==2

    d=open_lines()
    draw(d,40)
    click(d,"Back")
    assert d.points[-1]==[[40,1],[40,36],[40,77]]
    click(d,"Next")
    click(d,"Cancel")
    assert not w.landmarks and w.pipeline.selected()=={0}
    d=open_lines()
    draw(d,40)
    click(d,"Apply")
    assert w.pipeline.selected()=={0,4}
    d=open_lines()
    d.new.setChecked(True)
    d.landmark.setCurrentText("Custom")
    d.custom.setText("Tissue border")
    capture(d,"line-settings")
    draw(d,50)
    click(d,"Apply")
    w.pipeline.run()
    assert w.run_result is not None,w.status.text()
    table=w.run_result.tables["line_distance"]
    assert len(table)==34
    assert set(table.Landmark)=={"Ventricle wall","Tissue border"}
    first=table[(table.AnimalName=="01")&(table.Label==1)]
    assert first.Distance.tolist()==pytest.approx([9.,14.])
    assert first.Unit.tolist()==["um","um"]
    w.goto(0)
    w.show_pipeline(True)
    d=open_lines()
    d.checks["Ventricle wall"].setChecked(False)
    click(d,"Next")
    click(d,"Apply")
    path=w.project().save(tmp_path/"landmarks.pyflash")
    w.load(Project.load(path),"Reopened")
    assert w.selected_landmarks==["Tissue border"]
    assert len(w.landmarks)==2
    before=w.project().run().tables["line_distance"]
    assert len(before)==17
    monkeypatch.setattr(W.QInputDialog,"getItem",lambda *a:("Rotate left",True))
    w.prepare()
    assert w.landmarks["Tissue border"][0][0]==[1,45]
    assert w.landmarks["Ventricle wall"][0][0]==[1,55]
    after=w.project().run().tables["line_distance"]
    assert np.allclose(sorted(after.Distance),sorted(before.Distance))
    w.close()


def test_aggregation_volume_and_pairing():
    from dataclasses import replace
    from PyFLASH.imaging import Project,demo_data
    from PyFLASH.imaging.aggregation import combine,relabel
    fields=demo_data()[1:3]
    shape=fields[0].channels["Nuclei"].shape
    mask=np.zeros(shape,bool)
    mask[:,:,:48]=True
    fields[0]=replace(fields[0],roi=mask)
    p=Project(fields,dict(threshold=100))
    r=p.run()
    table=combine(r,fields,dict(granularity="animal",output="normalized")).tables["combined"]
    assert "Count" not in table
    assert table.Count_permm3[0]==pytest.approx(r.fields.Count.sum()/(mask.sum()*3*.5e-9))
    paired=[fields[0],replace(fields[1],condition="B")]
    with pytest.raises(ValueError,match="merge"):
        relabel(r,paired,{("A","1"):"B"})
    split=combine(r,fields,dict(granularity="hemisphere",output="both",hemispheres=["LH","RH"]))
    assert split.tables["combined"].Hemisphere.tolist()==["LH","RH"]


def test_aggregation_ui(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project import Project
    from dataclasses import replace
    w=Workspace()
    w.load_demo()
    w.show()
    w.measure()
    w.show_pipeline(True)
    app.processEvents()
    first=next(iter(w.run_result.segmentation.values()))

    def setup():
        click(w,"Combine results per condition / animal")
        return w.pipeline.dialog

    d=setup()
    assert d.calibrated and d.output[0].isChecked()
    d.choose(1)
    click(d,"Combine")
    assert "LH or RH" in d.error.text()
    for i,item in enumerate(d.sides):
        item.setCurrentText("LH" if i%2==0 else "RH")
    assert not d.error.text() and "hemisphere" in d.preset.currentText()
    capture(d,"combine")
    click(d,"Cancel")
    assert "combined" not in w.run_result.tables
    d=setup()
    for key,boxes in d.assignments.items():
        box=boxes[0]
        box.selectAll()
        QTest.keyClicks(box,"Control" if key[0]=="A" else "Treated")
        assert all(peer.text()==box.text() for peer in boxes)
    click(d,"Combine")
    assert not d.isVisible(),d.error.text()
    assert w.table_name.currentText()=="Combined"
    assert next(iter(w.run_result.segmentation.values())) is first
    data=w.run_result.tables["combined"]
    assert len(data)==4 and data.Count.sum()==17
    assert set(data.Condition)=={"Control","Treated"}
    assert np.allclose(data.Count_permm3,data.Count/(data.Sections*80*96*5*.5e-9))
    assert set(w.run_result.objects.Condition)==set(data.Condition)
    replay=Project.load(w.project().save(tmp_path/"combined.pyflash"))
    assert replay.run().tables["combined"].equals(data)
    w.goto(0)
    w.show_pipeline(True)
    click(w,"Statistical Analysis")
    stats=w.statistics_dialog
    stats.source.setCurrentText("Combined / animal")
    stats.measurement.setCurrentText("Count_permm3")
    click(stats,"Run")
    assert w.latest_stats.Metric.iloc[0]=="Count_permm3"
    click(stats,"Close")
    d=setup()
    d.choose(3)
    click(d,"Combine")
    assert w.latest_stats is None and len(w.run_result.tables["combined"])==6
    assert "Volume_mm3" not in w.run_result.tables["combined"]
    w.load(Project([replace(f,spacing_um=None) for f in w.fields],dict(threshold=100)),"pixels")
    w.measure()
    w.show_pipeline(True)
    d=setup()
    assert not d.output[0].isEnabled() and d.output[1].isChecked()
    click(d,"Combine")
    assert len(w.run_result.tables["combined"])==4
    w.close()


def test_setup_score():
    from PyFLASH.imaging.setup_dialog import brightness
    a=np.zeros((11,10,15))
    a[0,0,0]=22
    a[-1,1,0]=10
    a[5,2,0]=100
    assert brightness(a,1,11)==16
    assert brightness(a,2,10)==50


def test_resume_setup(app,tmp_path,monkeypatch):
    from PyFLASH.imaging import setup_draft as drafts
    from PyFLASH.imaging.project import Project
    source=tmp_path/"practice.pyflash"
    original=Workspace()
    original.load_demo()
    original.project().save(source)
    original.close()
    before=source.read_bytes()
    locate=drafts.draft_file
    monkeypatch.setattr(drafts,"draft_file",lambda w:tmp_path/locate(w).name)
    def open_setup():
        w=Workspace()
        w.load(Project.load(source),source.name,root=tmp_path)
        w.show()
        w.show_pipeline(True)
        app.processEvents()
        click(w,"Set Up Configuration")
        QTest.qWait(40)
        return w,w.pipeline.dialog
    def shot(dialog,key):
        if os.getenv("BACKGROUND_CHECKS_OUTPUT"):
            QTest.qWait(35)
            dialog.grab().save(str(Path(os.environ["BACKGROUND_CHECKS_OUTPUT"])/(key+".png")))
    w,d=open_setup()
    d.names[0].setText("Nuclei")
    d.colors[0].setCurrentText("Green")
    click(d,"Next")
    d.limit.setChecked(True)
    click(d,"Next")
    d.mode.setCurrentIndex(1)
    d.count.setValue(2)
    click(d,"Next")
    d.windows[0][0].setValue(2)
    d.windows[0][1].setValue(4)
    click(d,"Apply to all")
    click(d,"Next")
    d.image.setCurrentIndex(1)
    d.channel.setCurrentIndex(1)
    d.z.setValue(4)
    d.cut.setValue(122)
    d.ranges[1][0].setValue(3)
    picks=[d.image.itemData(i) for i in range(d.image.count())]
    d.close()
    app.processEvents()
    assert d.isVisible()
    shot(d.prompt,"setup-leave")
    click(d.prompt,"Keep Working")
    assert d.isVisible() and d.pages.currentIndex()==4
    QTest.keyClick(d,Q.Qt.Key_Escape)
    app.processEvents()
    with monkeypatch.context() as patch:
        def fail(*_):
            raise OSError("Disk full")
        patch.setattr(drafts,"write_draft",fail)
        click(d.prompt,"Save && Exit")
        assert "Disk full" in d.error.text() and d.isVisible()
    click(d,"Cancel")
    click(d.prompt,"Save && Exit")
    assert not d.isVisible() and w.configuration is None,d.error.text()
    path=d.draft_path
    assert path.exists() and source.read_bytes()==before
    w.close()
    w,d=open_setup()
    shot(d.prompt,"setup-resume")
    click(d.prompt,"Start Over")
    click(d.prompt,"Keep Draft")
    click(d.prompt,"Cancel")
    assert not d.isVisible() and path.exists()
    w.close()
    w,d=open_setup()
    click(d.prompt,"Resume")
    assert d.pages.currentIndex()==4,d.error.text()
    assert d.z.value()==4 and d.channel.currentIndex()==1 and d.image.currentIndex()==1
    assert picks==[d.image.itemData(i) for i in range(d.image.count())]
    assert d.ranges[1][0].value()==3 and d.cut.value()==122
    assert d.names[0].text()=="Nuclei" and d.colors[0].currentText()=="Green"
    assert d.bounds(0)==(2,4)
    shot(d,"setup-restored")
    click(d,"Next")
    click(d,"Cancel")
    click(d.prompt,"Save && Exit")
    w.close()
    w,d=open_setup()
    click(d.prompt,"Resume")
    assert d.pages.currentIndex()==5,d.error.text()
    click(d,"Back")
    assert picks==[d.image.itemData(i) for i in range(d.image.count())]
    click(d,"Next")
    click(d,"Apply")
    assert not path.exists() and w.configuration["windows"][0]==[2,4],d.error.text()
    assert source.read_bytes()==before
    w.close()
    w,d=open_setup()
    d.names[0].setText(d.keys[1])
    click(d,"Cancel")
    click(d.prompt,"Save && Exit")
    assert d.isVisible() and "distinct" in d.error.text()
    d.names[0].setText("Abandoned")
    click(d,"Cancel")
    click(d.prompt,"Save && Exit")
    click(w,"Edit setup...")
    QTest.qWait(40)
    d=w.pipeline.dialog
    click(d.prompt,"Start Over")
    click(d.prompt,"Start Over")
    assert not path.exists() and d.names[0].text()!="Abandoned"
    click(d,"Cancel")
    click(d.prompt,"Discard Draft && Exit")
    w.close()


def test_flash_setup(app,tmp_path):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    original=w.fields
    click(w,"Set Up Configuration")
    d=w.pipeline.dialog
    d.names[0].setText("Discard")
    click(d,"Cancel")
    click(d.prompt,"Save && Exit")
    assert w.setup_draft and not d.isVisible()
    click(w,"Edit setup...")
    QTest.qWait(40)
    d=w.pipeline.dialog
    click(d.prompt,"Resume")
    assert d.names[0].text()=="Discard"
    click(d,"Cancel")
    click(d.prompt,"Discard Draft && Exit")
    assert not w.setup_draft
    assert w.fields is original and w.configuration is None
    click(w,"Edit setup...")
    d=w.pipeline.dialog
    d.names[0].setText(d.keys[1])
    click(d,"Next")
    assert d.error.text() and d.pages.currentIndex()==0
    d.names[0].setText("Nuclear")
    d.colors[0].setCurrentText("Green")
    capture(d,"setup-names")
    click(d,"Next")
    d.limit.setChecked(True)
    capture(d,'setup-scope')
    click(d,"Next")
    d.mode.setCurrentIndex(3)
    capture(d,"setup-settings")
    click(d,"Next")
    assert d.pages.currentIndex()==3
    d.windows[0][0].setValue(2)
    d.windows[0][1].setValue(3)
    click(d,"Apply to all")
    capture(d,"setup-stack")
    click(d,"Next")
    assert d.pages.currentIndex()==4,d.error.text()
    d.cut.setValue(105)
    capture(d,"setup-qc")
    before=d.inspect.pixmap().toImage()
    d.channel.setCurrentIndex(1)
    assert d.inspect.pixmap().toImage()!=before
    click(d,"Next")
    assert d.pages.currentIndex()==5,d.error.text()
    capture(d,"setup-review")
    click(d,"Back")
    assert d.cut.value()==105 and w.fields is original
    click(d,"Next")
    click(d,"Apply")
    assert not d.isVisible() and w.detection.currentText()=="Nuclear"
    assert w.threshold.value()==105
    sweep,_=w.sweep_input()
    assert not sweep[[0,3,4]].any() and sweep[1:3].any()
    w.preview_field()
    assert w.preview_result is not None,w.status.text()
    path=tmp_path/"checked.pyflash"
    w.project().save(path)
    project=Project.load(path)
    assert project.configuration["channels"]["Nuclear"]["color"]=="Green"
    result=project.run()
    assert np.array_equal(result.segmentation[w.current().key].labels,w.preview_result.labels)
    for f in project.fields:
        assert not result.segmentation[f.key].labels[[0,-1]].any()
        assert f.channels["Nuclear"].shape==original[0].channels[d.keys[0]].shape
    w.load(project,"checked")
    w.pipeline.set_selection({1})
    planes=w.project().run().tables["planes"]
    assert set(planes.z)=={2,3}
    w.show_pipeline(True)
    click(w,"Edit setup...")
    d=w.pipeline.dialog
    click(d,"Next")
    d.limit.setChecked(False)
    click(d,"Next")
    d.all.setChecked(False)
    click(d,"Next")
    click(d,"Apply")
    assert "windows" not in w.configuration
    assert w.project().run().tables["planes"].z.max()>3
    w.close()


def capture(w,name,sizes=((810,570),(1200,790))):
    for width,height in sizes:
        w.resize(width,height)
        QTest.qWait(50)
        if name=="linking":
            fields=[w.model_settings.selector,*w.model_settings.params.values()]
            assert all(a.geometry().bottom()<b.geometry().top() for a,b in zip(fields,fields[1:]))
        assert w.width()==width
        dest=os.getenv("IMAGING_CAPTURE") or os.getenv("BACKGROUND_CHECKS_OUTPUT")
        if dest:
            assert w.grab().save(str(Path(dest)/f"{name}-{width}.png"))


def click(w,text):
    target=next(b for b in w.findChildren(W.QPushButton) if b.text()==text and b.isVisible())
    QTest.mouseClick(target,Q.Qt.LeftButton)
    W.QApplication.processEvents()


def test_studio(app):
    w=Studio()
    w.show()
    try:
        capture(w,"builder")
        from MacroBuilder.branches import BranchGraph
        from MacroBuilder.commands import COMMANDS
        assert w.editor.catalog.count()==len(COMMANDS)
        first=next(b for b in w.editor.catalog.findChildren(W.QPushButton) if b.accessibleName()=="Add Gaussian Blur")
        first.click()
        assert len(w.editor.recipe.steps)==3
        click(w,"Undo")
        graph=BranchGraph(w.editor,add=True)
        graph.show()
        click(graph.editor,"Add step")
        click(graph,"+ Add parallel branch")
        graph.operation.setCurrentText("maximum")
        click(graph.editor,"Add step")
        graph.reuse.activated.emit(1)
        assert graph.channel.currentText()=="Shared output 1"
        capture(graph,"branches")
        click(graph,"Delete branch")
        click(graph,"Undo graph")
        click(graph,"Apply branches")
        assert w.editor.recipe.steps[-1].branch.steps[-1].name=="maximum"
        assert w.editor.recipe.steps[-1].branch.steps[-1].channel=="@node:1"
        assert w.editor.recipe.steps[0].node==1
        w.process()
        assert w.output is not None,w.status.text()
        click(w,"Undo")
        assert len(w.editor.recipe.steps)==2
        w.editor.steps.setCurrentRow(0)
        click(w,"Preview to selected point")
        assert w.output.dtype.kind=="f"
        click(w,"Preview full filter")
        from MacroBuilder.variations import Variations
        variants=Variations(w)
        variants.show()
        variants.values.setText("1,2,3")
        click(variants,"Generate")
        assert variants.names[0]=="RAW" and variants.grid.count()==4,variants.info.text()
        capture(variants,"variations")
        variants.grid.setCurrentRow(2)
        click(variants,"Apply selected")
        assert w.editor.recipe.steps[0].params["sigma"]==2
        click(w,"Undo")
        assert w.output.dtype.kind=="b"
        w.editor.search.setText("Scharr")
        click(w,"Add step")
        assert w.editor.recipe.steps[-1].name=="scharr"
        click(w,"Undo")
        assert w.editor.steps.model().moveRow(Q.QModelIndex(),1,Q.QModelIndex(),0)
        assert w.editor.recipe.steps[0].name=="threshold"
        click(w,"Undo")
        assert w.editor.recipe.steps[0].name=="gaussian"
    finally:
        w.close()


def test_counter_numbers(app,tmp_path):
    from dataclasses import replace
    import pandas as pd
    import tifffile
    from PyFLASH.imaging.project import Project
    w=Workspace()
    def numbers():
        return {i.text():(i.x(),i.y()) for i in w.canvas.scene().items()
                if isinstance(i,W.QGraphicsSimpleTextItem)}
    w.load_demo()
    w.show()
    try:
        field=w.fields[0]
        w.advanced["extended"]={"features":["morphology"],"limits":{}}
        w.goto(2)
        w.threshold.setValue(100)
        click(w,"Preview")
        assert set(numbers())=={"1","2"},w.status.text()
        w.numbers.click()
        assert not numbers()
        w.numbers.click()
        w.slice_number.setValue(1)
        assert not numbers()
        w.slice_number.setValue(3)
        w.view.setCurrentText("Signal")
        assert not numbers() and not w.numbers.isVisible()
        w.view.setCurrentText("Overlay")
        click(w,"Measure all fields")
        w.goto(3)
        app.processEvents()
        pos=w.canvas.mapFromScene(22.5,22.5)
        QTest.mouseClick(w.canvas.viewport(),Q.Qt.RightButton,pos=pos)
        assert not any(w.excluded.values())
        QTest.mouseClick(w.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
        assert w.excluded[field.key]=={1}
        assert set(numbers())=={"1","2"}
        capture(w,"review-numbers")
        edited=w.current_result()
        assert edited.segmentation[field.key].measurements.Label.tolist()==[2]
        assert edited.to_dataframe("morphology").iloc[0].Count==1
        saved=Project.load(w.reviewed().save(tmp_path/"numbered.pyflash"))
        w.load(saved,"Reopened")
        w.measure()
        w.goto(3)
        assert set(numbers())=={"2"},w.status.text()
        out=tmp_path/"numbers"
        w.current_result().export(out)
        assert pd.read_csv(out/"objects.csv").Label.iloc[0]==2
        assert set(np.unique(tifffile.imread(out/"labels-0001.tif")))=={0,2}
        labels=np.zeros_like(field.channels["Nuclei"],dtype=np.uint16)
        labels[1:3,4,2:4]=37
        signal=np.zeros_like(labels)
        signal[1,4,2]=10
        sparse=replace(field,labels=labels,channels={**field.channels,"Signal":signal})
        w.load(Project([sparse],dict(method="labels",signal="Signal",detection="Nuclei")),"Sparse")
        w.measure()
        w.goto(3)
        w.slice_number.setValue(3)
        assert numbers()=={"37":(3.5,4.5)},w.status.text()
        w.goto(2)
        w.outputs[1].setChecked(False)
        w.outputs[3].setChecked(True)
        assert not numbers()
        w.slice_number.setValue(2)
        assert numbers()=={"37":(2.5,4.5)},w.status.text()
    finally:
        w.close()


def test_counter_slice_and_threshold(app):
    from dataclasses import replace
    w=Workspace()
    w.load_demo()
    w.show()
    try:
        field=w.current()
        key=w.detection.currentText()
        data=field.channels[key].astype(np.uint16)*200
        data[0,0,0]=65535
        data[0,0,1]=0
        data[0,20,20]=30000
        w.fields[0]=replace(field,channels={**field.channels,key:data})
        w.select_field()
        w.goto(2)
        w.threshold.setValue(30000)
        assert w.threshold_slider.minimum()==0 and w.threshold_slider.maximum()==65535
        assert w.threshold_slider.value()==30000
        w.slice_number.selectAll()
        QTest.keyClicks(w.slice_number,"1")
        QTest.keyClick(w.slice_number,Q.Qt.Key_Return)
        assert w.slice.value()==1
        def pixel():
            item=next(item for item in w.canvas.scene().items() if hasattr(item,"pixmap"))
            return item.pixmap().toImage().pixelColor(20,20).getRgb()[:3]
        assert pixel()==(255,0,0)
        QTest.keyClick(w.threshold_slider,Q.Qt.Key_Right)
        assert w.threshold.value()==30001 and pixel()!=(255,0,0)
        QTest.keyClick(w.threshold_slider,Q.Qt.Key_Left)
        assert w.threshold.value()==30000 and pixel()==(255,0,0)
        click(w,"Preview")
        result=w.preview_result
        assert result is not None,w.status.text()
        QTest.keyClick(w.slice,Q.Qt.Key_Right)
        assert w.slice_number.value()==2 and w.preview_result is result
        QTest.keyClick(w.threshold_slider,Q.Qt.Key_Right)
        assert w.preview_result is None and not w.count.text()
        assert "Preview" in w.status.text()
        w.resize(810,570)
        app.processEvents()
        scroll=w.pages.currentWidget().findChild(W.QScrollArea).verticalScrollBar()
        for offset in (scroll.maximum(),0):
            scroll.setValue(offset)
            app.processEvents()
            for control in (w.preview_button,w.calculate):
                assert w.childAt(control.mapTo(w,control.rect().center())) is control
        capture(w,"counter-threshold")
        w.fields[0]=replace(field,channels={**field.channels,key:data.astype(float)/65535})
        w.select_field()
        w.threshold.setValue(.5)
        assert w.threshold_slider.value()==500
        w.threshold_slider.setValue(601)
        assert w.threshold.value()==.601
        w.fields[0]=replace(field,channels={name:a[0] for name,a in field.channels.items()},spacing_um=field.spacing_um[-2:])
        w.select_field()
        assert w.slice_number.value()==1 and not w.slice_number.isEnabled()
        w.load_demo()
        w.goto(2)
        w.threshold.setValue(100)
        capture(w,"threshold-demo")
        w.resize(810,570)
        app.processEvents()
        click(w,"Preview")
        assert w.preview_result.count==2
        capture(w,"objects-demo")
        w.resize(810,570)
        app.processEvents()
        click(w,"Measure all fields")
        assert w.run_result is not None,w.status.text()
    finally:
        w.close()


def test_counter_and_measurements(app,tmp_path,monkeypatch):
    w=Workspace()
    w.show()
    try:
        capture(w,"pipeline")
        click(w,"Clear selection")
        assert not w.next.isEnabled()
        click(w,"Run")
        assert w.run_result is None
        w.pipeline.checks[2].click()
        w.pipeline.checks[3].click()
        w.pipeline.checks[1].click()
        click(w,"Run")
        assert w.stage==3,w.status.text()
        assert {"planes","profiles","spatial"}<=set(w.run_result.tables)
        w.load_demo()
        capture(w,"images")
        w.nav[1].click()
        click(w,"Open Filter Builder...")
        click(w.builder,"Add step")
        click(w.builder,"Cancel")
        assert not w.editor.recipe.steps
        click(w,"Open Filter Builder...")
        click(w.builder,"Add step")
        click(w.builder,"Save Macro")
        assert len(w.editor.recipe.steps)==1
        w.editor.undo()
        w.nav[2].click()
        click(w,"Preview")
        assert w.preview_result.count==2,w.status.text()
        assert w.run_result is None
        for check in w.outputs:
            check.click()
        capture(w,"counter")
        from PyFLASH.imaging.sweep_dialog import SweepDialog
        dialog=SweepDialog(w)
        dialog.show()
        dialog.custom.setText("30,30")
        click(dialog,"Run")
        assert not dialog.apply.isEnabled()
        dialog.custom.setText("50,100,200,250")
        click(dialog,"Run")
        assert dialog.grid.count()==4,dialog.status.text()
        capture(dialog,"sweep")
        dialog.table.selectRow(2)
        click(dialog,"Use selected value")
        assert w.threshold.value()==200
        w.threshold_slider.setValue(800)
        assert w.preview_result is None
        w.load_demo()
        w.goto(2)
        w.method.setCurrentIndex(w.methods.index("stardist_trackmate"))
        w.model_settings.params["min_slices"].setValue(2)
        capture(w,"linking")
        assert w.project().settings["model_options"]["min_slices"]==2
        from ObjectSegmentation import models
        w.method.setCurrentIndex(w.methods.index("stardist_3d"))
        monkeypatch.setattr(models,"_predict",lambda data,params:((data>params["probability"]*255).astype("int32"),"test"))
        dialog=SweepDialog(w)
        dialog.show()
        dialog.axis.setCurrentText("probability")
        dialog.custom.setText("0.4,0.9")
        dialog.second.setCurrentText("nms")
        dialog.other.setText("0.2,0.5")
        click(dialog,"Run")
        assert dialog.grid.count()==4,dialog.status.text()
        assert dialog.table.item(1,2).text()=="0"
        capture(dialog,"model-sweep")
        dialog.table.selectRow(3)
        click(dialog,"Use selected value")
        assert w.model_settings.params["nms"].value()==.5
        assert w.model_settings.params["probability"].value()==.9
        w.load_demo()
        w.task.setCurrentIndex(2)
        from PyFLASH.imaging.measurement_settings import MeasurementSettings
        dialog=MeasurementSettings(w,2)
        dialog.show()
        dialog.raw[0].setCurrentText("Nuclei")
        dialog.reference.setCurrentIndex(1)
        dialog.outputs["angular"].setChecked(False)
        dialog.cuts["reference_threshold"].setValue(7)
        dialog.norm.setCurrentIndex(2)
        dialog.region.setCurrentIndex(1)
        dialog.padding.setValue(25)
        capture(dialog,"profile-settings")
        click(dialog,"Cancel")
        assert w.raw_channels[0].currentIndex()==0
        assert not (w.advanced.get("profiles") or {}).get("reference")
        dialog=MeasurementSettings(w,2)
        dialog.show()
        dialog.reference.setCurrentIndex(1)
        click(dialog,"OK")
        assert dialog.isVisible() and "reference" in dialog.message.text()
        dialog.raw[0].setCurrentText("Nuclei")
        dialog.outputs["angular"].setChecked(False)
        dialog.cuts["reference_threshold"].setValue(7)
        dialog.norm.setCurrentIndex(2)
        dialog.region.setCurrentIndex(1)
        dialog.padding.setValue(25)
        click(dialog,"OK")
        assert w.raw_channels[0].currentText()=="Nuclei"
        w.region_mode.setCurrentIndex(1)
        w.extra["margin"].setValue(1)
        w.extra["shells"].setValue(4)
        capture(w,"profiles")
        w.goto(2)
        click(w,"Measure all fields")
        assert len(w.run_result.tables["profile_metrics"])==34,w.status.text()
        assert set(w.run_result.tables["profile_metrics"].Reference)=={"Nuclei"}
        assert "angle" not in set(w.run_result.tables["profiles"].Axis)
        saved=w.project().save(tmp_path/"profiles.zip")
        from PyFLASH.imaging import Project
        w.load(Project.load(saved),"Profiles")
        assert w.raw_channels[0].currentText()=="Nuclei"
        assert w.extra["shells"].value()==4
        restored=MeasurementSettings(w,2)
        assert restored.reference.currentIndex()==1
        assert not restored.outputs["angular"].isChecked()
        assert restored.cuts["reference_threshold"].value()==7
        assert restored.norm.currentText()=="Z-score" and restored.padding.value()==0
        restored.reject()
        w.goto(0)
        w.task.setCurrentIndex(3)
        dialog=MeasurementSettings(w,3)
        dialog.show()
        def choose():
            menu=app.activeModalWidget()
            preset=menu.findChild(W.QComboBox)
            preset.setCurrentText("Object colocalization")
            checks=menu.findChildren(W.QCheckBox)
            chance=next(box for box in checks if "against chance" in box.text())
            assert not chance.isEnabled() and not chance.isChecked()
            assert next(box for box in checks if "how much" in box.text()).isChecked()
            preset.setCurrentText("Spatial arrangement")
            assert not next(box for box in checks if "how much" in box.text()).isChecked()
            preset.setCurrentText("Quick look")
            capture(menu,"methods")
            click(menu,"OK")
        Q.QTimer.singleShot(30,choose)
        dialog.method_button.click()
        assert dialog.methods==["cpc","volume-overlap"]
        mode=next(c for c in dialog.findChildren(W.QComboBox) if c.findText("Manual")>=0)
        mode.setCurrentText("Manual")
        capture(dialog,"spatial-settings")
        click(dialog,"OK")
        assert w.project().settings["measurements"]["spatial"]["thresholds"]==[0,0]
        w.territory.setChecked(False)
        w.extra["overlap"].setValue(45)
        capture(w,"comparison")
        w.goto(2)
        click(w,"Measure all fields")
        assert len(w.run_result.tables["spatial"])==34,w.status.text()
        assert "Coincident" in w.run_result.tables["spatial"] and "Dice" not in w.run_result.tables["spatial"]
        w.next.click()
        capture(w,"review")
        w.next.click()
        w.table_name.setCurrentText("Spatial")
        capture(w,"tables")
        assert w.table.rowCount()==34
    finally:
        w.close()


def test_min_slices(monkeypatch):
    from ObjectSegmentation import models
    data=np.zeros((3,8,8),dtype=np.uint16)
    data[0,2,2]=1
    data[2,2,2]=1
    data[0,5,5]=2
    monkeypatch.setattr(models,"_predict",lambda *a:(data,"fixture"))
    monkeypatch.setattr(models,"link_slices",lambda labels,**opts:(labels,{}))
    def run(n):
        return models.segment_model(data,method="stardist_trackmate",min_slices=n)
    assert run(1).count==2
    assert run(2).count==1
    assert run(3).count==0
    with pytest.raises(ValueError):
        run(0)

@pytest.mark.skipif(not os.getenv("PYFLASH_STARDIST3D_HOME"),reason="optional Fiji training workflow")
def test_training_controls(app,tmp_path):
    from PyFLASH.imaging.training import Training
    dialog=Training()
    dialog.show()
    def wait():
        import time
        deadline=time.monotonic()+55
        while dialog.job is not None and time.monotonic()<deadline:
            QTest.qWait(40)
        assert dialog.job is None,dialog.log.toPlainText()
    try:
        assert len(dialog.inputs)==19,dialog.log.toPlainText()
        dialog.output.setText(str(tmp_path/"examples"))
        click(dialog,"Create example")
        wait()
        assert Path(dialog.config_path.text()).is_file(),dialog.log.toPlainText()
        capture(dialog,"training")
        click(dialog,"Validate data")
        wait()
        assert "passed validation" in dialog.log.toPlainText()
        dialog.inputs["training.epochs"][0].setText("1000")
        click(dialog,"Load settings")
        assert dialog.inputs["training.epochs"][0].text()=="20"
    finally:
        dialog.close()


def test_optional_fiji_registry(app,monkeypatch):
    import sys
    from types import SimpleNamespace
    from MacroBuilder.editor import MacroEditor,fiji_commands
    names=["Gaussian Blur...","Third-party menu entry"]
    registry=SimpleNamespace(keySet=lambda:SimpleNamespace(toArray=lambda:names))
    host=SimpleNamespace(getInstance=lambda:object(),getCommands=lambda:registry)
    monkeypatch.setitem(sys.modules,"jpype",SimpleNamespace(isJVMStarted=lambda:True,JClass=lambda key:host))
    assert fiji_commands()=={"Gaussian Blur...":"gaussian","Third-party menu entry":None}
    editor=MacroEditor()
    editor.show()
    def pick():
        dialog=app.activeModalWidget()
        field=dialog.findChild(W.QLineEdit)
        field.setText("third-party")
        choose=next(b for b in dialog.findChildren(W.QPushButton) if b.text()=="Select filter")
        assert not choose.isEnabled()
        field.setText("blur")
        click(dialog,"Select filter")
    try:
        Q.QTimer.singleShot(20,pick)
        click(editor,"Fiji commands...")
        assert editor.command.currentData()=="gaussian"
    finally:
        editor.close()


def test_diagnostic_presets(app,monkeypatch):
    from dataclasses import replace
    from PyFLASH.imaging.measurement_settings import MeasurementSettings
    from PyFLASH.imaging import ocs_bridge
    monkeypatch.setattr(ocs_bridge,"installation",lambda:[])
    w=Workspace()
    try:
        w.load_demo()
        w.fields=[replace(f,roi=np.ones_like(f.channels["Nuclei"],dtype=bool)) for f in w.fields]
        w.task.setCurrentIndex(3)
        dialog=MeasurementSettings(w,3)
        dialog.show()
        def select():
            menu=app.activeModalWidget()
            menu.findChild(W.QComboBox).setCurrentText("Discovery - everything")
            count=menu.findChild(W.QSpinBox)
            assert count.isEnabled() and count.value()==1000
            count.setValue(19)
            capture(menu,"diagnostics")
            click(menu,"OK")
        Q.QTimer.singleShot(20,select)
        dialog.method_button.click()
        assert dialog.checks==dict(chance=True,agreement=True,sweep=True,discovery=True,
                                   shuffles=19,seed=20260812)
        dialog.radii.setText("1, 2, 5")
        click(dialog,"OK")
        assert w.project().settings["measurements"]["spatial"]["checks"]==dialog.checks
    finally:
        w.close()


@pytest.mark.skipif(not os.environ.get("FIJI_HOME"),reason="Needs ImageJ")
def test_presentation_contrast():
    import sys
    import subprocess
    code="""
import os, jpype, numpy as np
from pathlib import Path
from PyFLASH.imaging.display_export import automatic_limits
jpype.startJVM("-Djava.awt.headless=true","-Xmx192m","-XX:ActiveProcessorCount=1",
               classpath=[str(Path(os.environ["FIJI_HOME"])/"jars"/"*")])
J=jpype.JClass
for kind,dtype,scalar in [("Float",np.float32,jpype.JFloat),("Byte",np.uint8,jpype.JByte),
                          ("Short",np.uint16,jpype.JShort)]:
    data=np.linspace(0,201 if kind=="Byte" else 60001,4096,dtype=dtype)
    pixels=jpype.JArray(scalar)(data)
    proc=J("ij.process."+kind+"Processor")(64,64,pixels,None)
    image=J("ij.ImagePlus")("data",proc)
    for percent in (0,.35,5,25):
        J("ij.plugin.ContrastEnhancer")().stretchHistogram(image,percent)
        np.testing.assert_allclose(automatic_limits(data,percent),
                                   [image.getDisplayRangeMin(),image.getDisplayRangeMax()],rtol=1e-6)
"""
    proc=subprocess.run([sys.executable,"-c",code],capture_output=True,timeout=45,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert proc.returncode==0,proc.stderr.decode(errors="replace")


def test_object_dialog(app,tmp_path):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    target=next(b for b in w.pipeline.findChildren(W.QPushButton)
                if b.accessibleName()=="3D Object Analysis settings")
    QTest.mouseClick(target,Q.Qt.LeftButton)
    app.processEvents()
    d=w.pipeline.dialog
    assert not d.rows["Signal"][3].isEnabled()
    d.rows["Signal"][0].click()
    for key in ["inside","fill","box"]:
        d.methods[key].click()
    assert d.rows["Signal"][3].isEnabled()
    d.rows["Signal"][3].setValue(65)
    assert d.strictness.currentText()=="Standard (30%)"
    for index,value in ((1,10),(3,60),(2,30)):
        d.strictness.activated.emit(index)
        assert all(controls[2].value()==value for controls in d.rows.values())
        assert d.rows["Signal"][3].value()==65
    d.rows["Signal"][2].setValue(40)
    assert d.strictness.currentText()=="Custom"
    d.strictness.activated.emit(2)
    d.marker.setCurrentText("Nuclei")
    d.process.click()
    capture(d,"object-settings")
    click(d,"Apply")
    d.child.targets["Signal"].click()
    capture(d.child,"process")
    click(d.child,"Apply")
    click(w.pipeline,"Run")
    assert w.run_result is not None,w.status.text()
    first=w.run_result.tables["colocalization_1"]
    second=w.run_result.tables["colocalization_2"]
    assert len(first)==len(w.run_result.objects)==17
    assert "Signal_BBColoc65_Nuclei" in second
    assert second.Signal_HasMarker_Nuclei.sum()==17
    assert not second.Signal_IsCluster_Nuclei.any()
    assert second.Length.notna().all()
    assert first.Nuclei_BBCPCColoc_Signal.sum()==17
    project=w.project()
    path=tmp_path/"objects.pyflash"
    project.save(path)
    result=Project.load(path).run()
    assert result.tables["colocalization_1"].equals(first)
    assert project.review(result).run().tables["colocalization_1"].equals(first)
    w.goto(4)
    w.table_name.setCurrentText("Colocalization_1")
    assert w.table.rowCount()==17
    w.close()


@pytest.mark.skipif(not os.environ.get("FLASH_JAR"),reason="Needs FLASH")
def test_java_boxes():
    import sys
    import subprocess
    code="""
import os, jpype, numpy as np
from pathlib import Path
from PyFLASH.imaging.object_comparison import directional
jpype.startJVM("-Djava.awt.headless=true","-Xmx240m","-XX:ActiveProcessorCount=1",
               classpath=[os.environ["FLASH_JAR"],str(Path(os.environ["FIJI_HOME"])/"jars"/"*")])
J=jpype.JClass
C=J("flash.pipeline.objects.CpcUtils")
B=J("flash.pipeline.objects.BoundingBoxColoc")
from PyFLASH.imaging.object_comparison import skeleton
for mask in [np.random.default_rng(42).random((38,71))>.3,np.ones((18,26),bool)]:
    h,w=mask.shape
    pixels=jpype.JArray(jpype.JByte)((255*mask).astype(np.uint8).ravel())
    ip=J("ij.process.ByteProcessor")(w,h,pixels,None)
    ip.skeletonize(255)
    np.testing.assert_array_equal(skeleton(mask),np.asarray(ip.getPixels()).reshape(h,w)!=0)
def image(a):
    d,h,w=a.shape
    stack=J("ij.ImageStack")(w,h)
    for plane in a:
        stack.addSlice(J("ij.process.FloatProcessor")(w,h,jpype.JArray(jpype.JFloat)(plane.ravel())))
    return J("ij.ImagePlus")("objects",stack)
a=np.zeros((4,14,20),int)
a[:,1:6,1:5]=7
a[1:,7:11,5:15]=9
b=np.zeros_like(a)
b[0,1,1:8]=4
b[0,3,1:8]=4
b[2,2,2]=11
b[1:3,8:11,8:18]=38
cfg=dict(methods=["volume","centroid","box","inside","fill"],thresholds={"A":[40,50]})
for first,second in ((a,b),(b,a),(a,b*0)):
    from PyFLASH.imaging.region_filter import retain_centers
    from ObjectSegmentation import measure_objects
    roi=J("ij.gui.Roi")(0,0,5,10)
    original=image(first)
    J("flash.pipeline.roi.RegionMask").filterLabelsByCentroid(original,roi)
    java=np.stack([np.asarray(original.getStack().getProcessor(z+1).getPixels()).reshape(first.shape[1:])
                   for z in range(first.shape[0])])
    area=np.zeros(first.shape[1:],bool)
    area[:10,:5]=True
    measured=measure_objects(first)
    retain_centers(measured,area)
    np.testing.assert_array_equal(measured.labels,java)
    src=C.extractObjects(image(first))
    target=image(second)
    partners=C.extractObjects(target)
    df=directional(first,second,"A","B",cfg).set_index("Label")
    C.testBoundingBoxCoincidence(src,partners)
    contained=C.countCentroidsInBoxes(src,partners)
    for obj in src:
        row=df.loc[obj.label]
        best,total=B.fillPercent(target,obj)
        overlap=max([obj.bbIntersectionVolume(p) for p in partners],default=0)
        np.testing.assert_allclose([row.A_BBColoc_B,row.A_BBVolColoc_B,row.A_BBVolColocTotal_B],
                                   [100*overlap/obj.bbVolume(),best,total],rtol=1e-6)
        assert row.A_BBCPCColoc_B==int(obj.isColocalized())
        assert row.A_BBCPCContains_B==int(contained.get(jpype.JInt(obj.label)) or 0)
"""
    proc=subprocess.run([sys.executable,"-c",code],capture_output=True,timeout=45,
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert proc.returncode==0,proc.stderr.decode(errors="replace")


def test_centroid_region(app,tmp_path):
    from PyFLASH.imaging.fields import Field
    from PyFLASH.imaging.project import Project
    a=np.zeros((4,10,12),np.uint16)
    a[1:3,1:3,1:7]=100  # Centre 3.5 rounds to 4, kept in full
    a[1:3,6:8,3:9]=100  # Centre 5.5 rounds to 6, rejected
    a[0,:,:]=100  # Excluded slice would join both objects
    mask=np.zeros(a.shape[-2:],bool)
    mask[:,:5]=True
    field=Field("image","01","A",{"Nuclei":a,"Signal":a},roi=mask)
    project=Project([field],dict(threshold=50,centroid_roi=True),configuration={"windows":[[2,3]]})
    w=Workspace()
    w.load(project,"Boundary")
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    result=w.project().run()
    assert result.fields.Count.tolist()==[1]
    labels=result.segmentation[field.key].labels
    assert np.count_nonzero(labels)==24 and labels[2,1,6]>0
    assert result.fields.ForegroundFraction.iloc[0]==pytest.approx(.16)
    sweep=w.thresholds([50,80])
    assert sweep.table.Count.tolist()==[1,1]
    assert sweep.table.Foreground.tolist()==[24,24]
    frozen=project.review(result)
    path=tmp_path/"retained.pyflash"
    frozen.save(path)
    assert np.array_equal(Project.load(path).run().segmentation[field.key].labels,labels)
    w.pipeline.focus(0)
    d=w.pipeline.dialog
    app.processEvents()
    assert d.centroid.isChecked()
    d.centroid.click()
    click(d,"Cancel")
    assert w.project().settings["centroid_roi"]
    w.pipeline.focus(0)
    d=w.pipeline.dialog
    app.processEvents()
    d.centroid.click()
    click(d,"Apply")
    cropped=w.project().run()
    assert cropped.fields.Count.tolist()==[2]
    assert not cropped.segmentation[field.key].labels[:,:,5:].any()
    w.close()


def test_box_geometry():
    from PyFLASH.imaging.object_comparison import directional
    a=np.zeros((2,5,5),int)
    b=a.copy()
    a[:,1:4,1:4]=7
    b[0,1,1:4]=4
    b[0,3,1:4]=4
    b[1,2,2]=11
    cfg=dict(methods=["volume","centroid","box","inside","fill"],thresholds={"A":[40,50]})
    row=directional(a,b,"A","B",cfg).iloc[0]
    assert row.Label==7 and row.A_BBColoc_B==50 and row.A_BBColoc50_B==1
    assert row.A_BBCPCContains_B==2 and row.A_CPCColoc_B==1
    tagged=directional(a,b,"A","B",dict(cfg,marker="B",targets=["A"])).iloc[0]
    assert tagged.A_OverlapCount_B==2 and tagged.A_IsCluster_B==1
    assert row.A_BBVolColoc_B==pytest.approx(100/3)
    assert row.A_BBVolColocTotal_B==pytest.approx(700/18)
    assert row.A_BBVolColoc50_B==0
    assert row.A_VolColoc40_B==0
    assert directional(a,b*0,"A","B",cfg).iloc[0,1:].sum()==0


def test_presentation(app,tmp_path,monkeypatch):
    import tifffile
    from PIL import Image
    from PyFLASH.imaging.display_export import export,projections
    w=Workspace()
    w.load_demo()
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    click(w,"Make Presentation Images")
    d=w.pipeline.dialog
    assert len(d.controls)==2
    a,b=d.names
    f=w.fields[0]
    before=f.channels[a].copy()
    method,sat,low,high,color=d.controls[a]
    method.setCurrentIndex(1)
    assert not sat.isEnabled() and high.isEnabled()
    low.setValue(90)
    high.setValue(160)
    color.setCurrentText("Magenta")
    click(d,"Preview")
    assert not d.preview.pixmap().isNull(),d.status.text()
    capture(d,"presentation")
    d.advanced.click()
    d.extra.setText("2-3")
    click(d,"Preview")
    assert "channel numbers" in d.status.text()
    d.extra.setText("2-1")
    assert not d.status.text()
    d.background.setCurrentIndex(2)
    d.ome.click()
    d.tile.click()
    d.bar.click()
    d.label.setCurrentIndex(1)
    cfg=d.options()
    images,planes,spacing=projections(f,cfg)
    assert np.array_equal(planes[0],np.maximum(before.astype(float)-f.channels[b],0).max(axis=0))
    assert np.array_equal(images["Merge"],images["Merge_2-1"])
    assert np.array_equal(images[a][...,0],images[a][...,2])
    app.processEvents()
    d.scroll.verticalScrollBar().setValue(d.scroll.verticalScrollBar().maximum())
    capture(d,"presentation-controls")
    path=tmp_path/"Slides"
    monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *a,**k:(str(path),""))
    click(d,"Make images...")
    assert d.path==path,d.status.text()
    assert len(list(path.rglob("Merge.png")))==6
    sheet=Image.open(path/"Presentation_Overview_Animal.png")
    assert sheet.size==(1040,1716)
    if os.getenv("IMAGING_CAPTURE"):
        sheet.save(Path(os.environ["IMAGING_CAPTURE"])/"presentation-output.png")
    with tifffile.TiffFile(path/"Field-001"/"Composite.ome.tif") as tif:
        assert "PhysicalSizeX" in tif.ome_metadata
        np.testing.assert_allclose(tif.asarray(),planes)
    with pytest.raises(FileExistsError):
        export(w.fields,cfg,path)
    assert np.array_equal(f.channels[a],before)
    w.close()


def test_multiple_region_channels(app,tmp_path):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.fields=w.fields[:1]
    w.show()
    w.show_pipeline(True)
    app.processEvents()
    original=w.fields
    try:
        for cancel in (True,False):
            click(w,"Draw ROIs")
            d=w.pipeline.dialog
            d.name.setText("Left")
            click(d,"Add region")
            d.table.cellWidget(1,0).setText("Right")
            d.table.cellWidget(1,1).setCurrentText("Signal")
            click(d,"Add region")
            d.table.cellWidget(2,0).setText("right")
            assert d.region_specs()==[("Left","Nuclei"),("Right","Signal")]
            click(d,"Remove selected")
            assert d.table.rowCount()==2
            capture(d,"region-channels")
            click(d,"Next")
            for offset,key in [(0,"Nuclei"),(45,"Signal")]:
                assert d.raw() is original[0].channels[key]
                for x,y in [(5,5),(40,5),(40,38),(5,38)]:
                    pos=d.canvas.mapFromScene(x+offset+.5,y+.5)
                    QTest.mouseClick(d.canvas.viewport(),Q.Qt.LeftButton,pos=pos)
                if not offset:
                    click(d,"Next")
            capture(d,"region-second")
            click(d,"Back")
            assert d.points()[0]==[5,5]
            click(d,"Next")
            assert d.points()[0]==[50,5]
            click(d,"Cancel" if cancel else "Apply")
            if cancel:
                assert w.fields is original and not w.region_sets
        assert w.fields[0].region=="Left"
        assert w.fields[0].roi[2,20,20] and not w.fields[0].roi[2,20,60]
        path=w.project().save(tmp_path/"two.pyflash")
        w.load(Project.load(path),"Reopened")
        w.show_pipeline(True)
        assert w.region_sets["Left"]["channel"]=="Nuclei"
        assert w.region_sets["Right"]["channel"]=="Signal"
        click(w,"Draw ROIs")
        d=w.pipeline.dialog
        d.choices[1].setChecked(True)
        d.existing.setCurrentText("Right")
        assert d.channel.currentText()=="Signal"
        click(d,"Next")
        click(d,"Apply")
        assert not w.fields[0].roi[2,20,20] and w.fields[0].roi[2,20,60]
    finally:
        w.close()


def test_fix_conditions_in_statistics(app,tmp_path,monkeypatch):
    from PyFLASH.imaging.project import Project
    w=Workspace()
    w.show()
    w.measure()
    w.apply_conditions({f.key[:2]:"Unknown" for f in w.fields})
    w.statistics()
    d=w.statistics_dialog
    app.processEvents()
    try:
        click(d,"Run")
        assert d.data is None and "two conditions" in d.info.text()
        click(d,"Assign conditions...")
        assignments=d.conditions_dialog
        for i,(_,animal) in enumerate(assignments.subjects):
            assignments.table.item(i,1).setText("A" if animal in ("01","1") else "B")
        capture(assignments,"stat-groups")
        click(assignments,"Save conditions")
        assert not assignments.isVisible(),assignments.error.text()
        assert w.latest_stats is None and not d.export.isEnabled()
        click(d,"Run")
        assert d.data is not None and d.data.Subjects.iloc[0]=="A (2), B (2)",d.info.text()
        capture(d,"stat-fixed")
        path=tmp_path/"paired.json"
        monkeypatch.setattr(W.QFileDialog,"getSaveFileName",lambda *args:(str(path),""))
        monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(path),""))
        d.design.setCurrentIndex(1)
        d.distribution.setCurrentIndex(2)
        d.post.setCurrentIndex(3)
        click(d,"Save preset...")
        d.preset.setCurrentIndex(0)
        click(d,"Save preset...")
        assert "exist" in d.info.text()
        click(d,"Close")
        saved=w.project().save(tmp_path/"assigned.pyflash")
        w.load(Project.load(saved),"Reopened")
        w.measure()
        w.statistics()
        app.processEvents()
        d=w.statistics_dialog
        assert set(d.summary.Condition)=={"A","B"}
        click(d,"Open preset...")
        assert [c.currentIndex() for c in d.controls]==[1,2,3]
        assert d.preset.currentText()=="Saved / paired"
        click(d,"Run")
        assert d.data is None and "every subject" in d.info.text()
        click(d,"Close")
    finally:
        w.close()

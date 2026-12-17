"""Compare label pixels and whole-object membership with the released Fiji plugin."""
import os
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from roifile import ImagejRoi, ROI_TYPE
from PyFLASH.imaging.profile_roi import roi_map, select_centres


def archive(path,*rois):
    with ZipFile(path,"w") as out:
        for i,r in enumerate(rois):
            out.writestr(f"{99-i}.roi",r.tobytes())
    return path


def area(x,y,w,h,z=0,kind=ROI_TYPE.RECT):
    return ImagejRoi(roitype=kind,left=x,top=y,right=x+w,bottom=y+h,z_position=z)


def sample(folder):
    polygon=ImagejRoi.frompoints([[15,11],[22,10],[28,14],[19,21],[14,17]])
    polygon.roitype=ROI_TYPE.POLYGON
    polygon.position=2
    objects=archive(folder/"Cells.zip",area(2,2,6,6),area(7,4,6,6,3),
                    area(20,1,9,7,0,ROI_TYPE.OVAL),polygon,area(30,20,2,2))
    region=archive(folder/"Selected.zip",area(0,0,14,11,2),area(31,21,1,1,2))
    return objects,region


def test_non_area_spline_and_incomplete_curve(tmp_path):
    spline=ImagejRoi.frompoints([[1,1],[9,2],[5,7]])
    spline.roitype=ROI_TYPE.POLYLINE
    spline.options|=1
    with pytest.raises(ValueError,match="spline"):
        roi_map(archive(tmp_path/"Spline.zip",spline),(12,12))
    path=np.array([0,1,1,2,3,2,4],np.float32)
    curved=ImagejRoi(roitype=ROI_TYPE.RECT,left=1,top=1,right=5,bottom=4,
                     shape_roi_size=len(path),multi_coordinates=path)
    with pytest.raises(ValueError,match="last coordinate"):
        roi_map(archive(tmp_path/"Curved.zip",curved),(12,12))


def test_regions(tmp_path):
    objects,region=sample(tmp_path)
    labels=roi_map(objects,(3,24,34))
    assert list(labels[:,5,7])==[1,1,2]
    assert np.unique(select_centres(labels,region)).tolist()==[0,1,5]
    one=tmp_path/"One.roi"
    one.write_bytes(area(1,2,3,4).tobytes())
    assert roi_map(one,(10,10)).sum()==12
    one.write_bytes(area(1,2,3,4,2).tobytes())
    with pytest.raises(ValueError,match="slice 2"):
        roi_map(one,(10,10))
    one.write_bytes(area(1,2,3,4,kind=ROI_TYPE.LINE).tobytes())
    with pytest.raises(ValueError,match="area"):
        roi_map(one,(10,10))


@pytest.mark.skipif(not os.getenv("OIP_JAR"),reason="Set OIP_JAR and FIJI_HOME for the reference")
def test_released_roi(tmp_path):
    import jpype
    ij=next((Path(os.environ["FIJI_HOME"])/"jars").glob("ij-1*.jar"))
    if not jpype.isJVMStarted():
        jpype.startJVM("-Djava.awt.headless=true","-Xmx256m","-XX:ActiveProcessorCount=1",
                       classpath=[os.environ["OIP_JAR"],str(ij)])
    J=jpype.JClass
    inputs=J("oip.OipRoiInputs")
    ref=J("ij.IJ").createImage("Reference","8-bit black",34,24,3)
    # Use Fiji's own encoder, including absolute coordinates with a nonzero origin.
    shape=J("ij.gui.ShapeRoi")
    rectangle=J("ij.gui.Roi")
    composite=shape(rectangle(2,3,16,14))
    composite.not_(shape(rectangle(5,6,9,5)))
    composite.or_(shape(rectangle(20,7,8,12)))
    saved=tmp_path/"Composite.roi"
    J("ij.io.RoiEncoder")(str(saved)).write(composite)
    encoded=archive(tmp_path/"Composite.zip",ImagejRoi.frombytes(saved.read_bytes()))
    image=inputs.labelsFromRoiSet(ref,str(encoded))
    expected=np.stack([np.asarray(image.getStack().getPixels(z)).reshape(24,34)
                       for z in (1,2,3)])
    assert expected[0].sum()==16*14-9*5+8*12
    np.testing.assert_array_equal(roi_map(saved,expected.shape),expected)
    path=J("java.awt.geom.Path2D$Float")()
    path.moveTo(2,11)
    path.quadTo(4,1,17,3)
    path.curveTo(29,2,33,16,24,19)
    path.quadTo(8,24,2,11)
    path.closePath()
    for hole in (False,True):
        curved=shape(path)
        if hole:
            curved.not_(shape(J("java.awt.geom.Ellipse2D$Float")(8,7,10,9)))
        saved=tmp_path/f"Curve{hole}.roi"
        J("ij.io.RoiEncoder")(str(saved)).write(curved)
        encoded=archive(tmp_path/"Curve.zip",ImagejRoi.frombytes(saved.read_bytes()))
        image=inputs.labelsFromRoiSet(ref,str(encoded))
        expected=np.stack([np.asarray(image.getStack().getPixels(z)).reshape(24,34)
                           for z in (1,2,3)])
        assert bool(expected[0,11,12])!=hole
        np.testing.assert_array_equal(roi_map(saved,expected.shape),expected)
        np.testing.assert_array_equal(roi_map(encoded,expected.shape,region=True),expected>0)
    from PyFLASH.imaging.profile_roi import _polygon
    from itertools import product
    def check_outline(roi,decoded):
        outline=decoded.getFloatPolygon()
        xy=np.column_stack((outline.xpoints,outline.ypoints))[:outline.npoints]
        np.testing.assert_allclose(_polygon(roi),xy,atol=.0001)

    for scale,kind in product((1,9),(rectangle.POLYGON,rectangle.FREEROI,rectangle.TRACED_ROI)):
        vertices=np.array([[5,9],[10,4],[18,6],[28,10],[26,17],[11,19]])*scale
        if kind==rectangle.TRACED_ROI:
            vertices=np.array([[6,5],[26,5],[26,13],[20,13],[20,19],[6,19]])*scale
        fitted=J("ij.gui.PolygonRoi")(jpype.JArray(jpype.JInt)(vertices[:,0]),
            jpype.JArray(jpype.JInt)(vertices[:,1]),len(vertices),kind)
        fitted.fitSpline()
        saved=tmp_path/f"Spline{kind}-{scale}.roi"
        J("ij.io.RoiEncoder")(str(saved)).write(fitted)
        roi=ImagejRoi.frombytes(saved.read_bytes())
        decoded=J("ij.io.RoiDecoder")(str(saved)).getRoi()
        assert roi.roitype.name=={2:"POLYGON",3:"FREEHAND",4:"TRACED"}[kind]
        assert decoded.isSplineFit()
        check_outline(roi,decoded)
        integer=ImagejRoi.frompoints(vertices)
        integer.roitype=roi.roitype
        integer.options|=1
        plain=tmp_path/f"Integer{kind}-{scale}.roi"
        plain.write_bytes(integer.tobytes())
        integer=ImagejRoi.frombytes(plain.read_bytes())
        assert integer.subpixel_coordinates is None
        check_outline(integer,J("ij.io.RoiDecoder")(str(plain)).getRoi())
        if kind==rectangle.TRACED_ROI:
            integer.roitype=ROI_TYPE.POLYGON
            plain.write_bytes(integer.tobytes())
            check_outline(integer,J("ij.io.RoiDecoder")(str(plain)).getRoi())
        encoded=archive(tmp_path/"Spline.zip",roi)
        canvas=J("ij.IJ").createImage("Spline","8-bit black",34*scale,24*scale,1)
        image=inputs.labelsFromRoiSet(canvas,str(encoded))
        expected=np.asarray(image.getProcessor().getPixels()).reshape(24*scale,34*scale)
        np.testing.assert_array_equal(roi_map(saved,expected.shape),expected)
        from PyFLASH.imaging.colocalization_region import Region
        domain=Region(saved,expected.shape,None)
        box=J("ij.io.RoiDecoder")(str(saved)).getRoi().getBounds()
        assert domain.lo.tolist()==[box.y,box.x]
        assert domain.hi.tolist()==[box.y+box.height,box.x+box.width]
    objects,region=sample(tmp_path)
    result=inputs.labelsFromRoiSet(ref,str(objects))
    expected=np.stack([np.asarray(result.getStack().getPixels(z)).reshape(24,34)
                       for z in (1,2,3)])
    labels=roi_map(objects,expected.shape)
    np.testing.assert_array_equal(labels,expected)
    kept=inputs.insideRegion(J("oip.profile.LabelObjects").extract(result),inputs.regionRois(str(region)))
    assert sorted(int(obj.label) for obj in kept)==np.unique(select_centres(labels,region))[1:].tolist()
    import tifffile
    from PyFLASH.imaging.profile_batch import profile_field,profile_project
    raw=np.arange(labels.size,dtype=np.uint16).reshape(labels.shape)
    tifffile.imwrite(tmp_path/"Signal.tif",raw,photometric="minisblack",metadata={"axes":"ZYX"})
    marker=(raw%13)*6
    tifffile.imwrite(tmp_path/"Marker.tif",marker,photometric="minisblack",metadata={"axes":"ZYX"})
    field=profile_field("cells",[objects,tmp_path/"Signal.tif",tmp_path/"Marker.tif"],
                        ["Signal","Marker"],"Single image",True,region)
    run=profile_project([field],["Signal","Marker"]).run()
    profiles=run.tables["profiles"]
    stack=J("ij.ImageStack")(34,24)
    for plane in raw:
        stack.addSlice("",jpype.JArray(jpype.JShort)(plane.astype("int16").ravel()))
    builder=J("oip.OipParameters").builder(result)
    builder.addRawImage("Signal",J("ij.ImagePlus")("Signal",stack))
    second=J("ij.ImageStack")(34,24)
    for plane in marker:
        second.addSlice("",jpype.JArray(jpype.JShort)(plane.astype("int16").ravel()))
    builder.addRawImage("Marker",J("ij.ImagePlus")("Marker",second))
    builder.referenceChannel("Signal")
    builder.regionRois(inputs.regionRois(str(region)))
    measured=J("oip.ObjectIntensityProfiling").run(builder.build()).getProfiles()
    assert {int(obj.label) for obj in measured}==set(profiles.Label)=={1,5}
    for obj in measured:
        radial=profiles[(profiles.Label==obj.label)&(profiles.Axis=="radial")&(profiles.Channel=="Signal")]
        expected=obj.byPartner.get("Signal")
        np.testing.assert_allclose(radial.Mean,list(expected.radialRaw),atol=1e-8)
        np.testing.assert_allclose(radial.Normalized,list(expected.radialNorm),atol=1e-8)
    from PyFLASH.imaging.profile_figures import panels
    aggregate=J("oip.profile.ProfileAggregator")()
    for obj in measured:
        aggregate.addAll(obj,"cells")
    curves={(str(a.partner),str(a.profileType).lower()):a for a in aggregate.results()}
    figures=list(panels(run))
    assert len(figures)==10 and len(curves)==20
    for _,title,axis,stem,data in figures:
        for channel,part in data.groupby("Series"):
            curve=curves[channel,title.lower().replace(" ","")]
            for col,expected in (("Position",curve.x),("Value",curve.mean),("SEM",curve.sem),("Count",curve.n)):
                np.testing.assert_allclose(part[col],list(expected),atol=1e-8,err_msg=f"{axis} {channel} {col}")

    if os.getenv("IMAGING_CAPTURE"):
        import pandas as pd
        from PyFLASH.imaging.profile_figures import save_panels
        folder=Path(os.environ["IMAGING_CAPTURE"])
        save_panels(run,folder)
        saved=pd.read_csv(folder/"OIP_0001__Radial.csv")
        assert saved.SEM.max()>0
        np.testing.assert_allclose(saved.Value,figures[0][-1].Value,atol=1e-8)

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
    field=profile_field("cells",[objects,tmp_path/"Signal.tif"],["Signal"],"Single image",True,region)
    profiles=profile_project([field],["Signal"]).run().tables["profiles"]
    stack=J("ij.ImageStack")(34,24)
    for plane in raw:
        stack.addSlice("",jpype.JArray(jpype.JShort)(plane.astype("int16").ravel()))
    builder=J("oip.OipParameters").builder(result)
    builder.addRawImage("Signal",J("ij.ImagePlus")("Signal",stack))
    builder.regionRois(inputs.regionRois(str(region)))
    measured=J("oip.ObjectIntensityProfiling").run(builder.build()).getProfiles()
    assert {int(obj.label) for obj in measured}==set(profiles.Label)=={1,5}
    for obj in measured:
        radial=profiles[(profiles.Label==obj.label)&(profiles.Axis=="radial")]
        expected=obj.byPartner.get("Signal")
        np.testing.assert_allclose(radial.Mean,list(expected.radialRaw),atol=1e-8)
        np.testing.assert_allclose(radial.Normalized,list(expected.radialNorm),atol=1e-8)

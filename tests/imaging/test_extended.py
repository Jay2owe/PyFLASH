"""Compare the optional columns with the installed 3D Objects Counter Plus."""
import os
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest
from ObjectSegmentation import measure_objects,objects_counter_3d_plus


def masks():
    z,y,x=np.mgrid[-6:7,-18:19,-19:20]
    cross=((x==0)&(z==0))|((y==0)&(z==0))|((x==0)&(y==0))
    from scipy.ndimage import binary_dilation
    irregular=binary_dilation(cross | ((x==y)&(z==1)&(x>0)),iterations=2)
    return [cross,binary_dilation(cross),irregular, (x/10)**2+(y/8)**2+(z/4)**2<=1,
            (abs(x)<=8)&(abs(y)<=7)&(abs(z)<=3)]


def test_extended_selection():
    a=masks()[0].astype(np.uint16)*61
    r=measure_objects(a,extended=["skeleton_endpoints","sholl_critical_radius_um"])
    assert r.measurements.Label.item()==61
    assert r.measurements.skeleton_endpoints.item()==6
    assert np.isnan(r.measurements.sholl_critical_radius_um.item())
    assert "ri" not in r.measurements
    assert objects_counter_3d_plus(a,threshold=1,extended=True).count==1
    with pytest.raises(ValueError,match="Unknown"):
        measure_objects(a,extended="unknown")


def test_counter_java():
    pytest.importorskip("jpype")
    if not os.getenv("FIJI_HOME") or not os.getenv("COUNTER_JAR"):
        pytest.skip("Set FIJI_HOME and COUNTER_JAR")
    subprocess.run([sys.executable,"-c","import runpy; runpy.run_path("+repr(str(Path(__file__).resolve()))+")['compare']()"],
        check=True,timeout=35,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def compare():
    import jpype as jp
    home=Path(os.environ["FIJI_HOME"])
    jp.startJVM("-Xmx256m","-Djava.awt.headless=true","-XX:ActiveProcessorCount=2",
                classpath=[os.environ["COUNTER_JAR"],str(home/"jars/*"),str(home/"plugins/*"),
                           str(home/"plugins/mcib3d-suite/*")])
    cls=lambda s:jp.JClass("sc.fiji.oc3dplus.engine.extended."+s)
    engine=jp.JClass("sc.fiji.oc3dplus.engine.LabelFeatureAccumulator")
    weight=engine.class_.getDeclaredMethod("correctedSurfaceWeight",*([jp.JBoolean.class_]*6))
    weight.setAccessible(True)
    import itertools
    weights={bits:weight.invoke(None,*[jp.JBoolean(b) for b in bits]) for bits in itertools.product((False,True),repeat=6)}
    mismatches=[]
    for i,mask in enumerate(masks()):
        data=mask.astype(np.uint8)
        z,y,x=data.shape
        obj=cls("ObjectMask3D")(jp.JArray(jp.JByte)(data.ravel()),x,y,z)
        fract=cls("FractalXYMeasurements").compute(obj)
        cal=jp.JClass("ij.measure.Calibration")()
        cal.setUnit("um")
        cal.pixelDepth=2.
        arbor=cls("arbor.ObjectArborization").compute(obj,cal)
        assert arbor.valid,arbor.unavailableReason
        stack=jp.JClass("ij.ImageStack")(x,y)
        for plane in data:
            stack.addSlice("",jp.JArray(jp.JByte)(plane.ravel()))
        imp=jp.JClass("ij.ImagePlus")("objects",stack)
        imp.setCalibration(cal)
        inp=cls("CompositeInputMeasurements").measure(imp).get(jp.JInt(1))
        r=measure_objects(data,spacing_um=(2,1,1),extended=True).measurements.iloc[0]
        padded=np.pad(mask,1)
        points=np.argwhere(padded)
        exposed=np.stack([~padded[tuple((points+sign*d).T)] for d in np.eye(3,dtype=int) for sign in (-1,1)],axis=1)
        area=sum(weights[tuple(row)] for row in exposed)
        sphere=np.cbrt(36*np.pi*float(data.sum())**2)/area
        comp=cls("CompositeShapeMeasurements").compute(sphere,inp.distanceMean,inp.distanceStandardDeviation,
                    inp.spareness,inp.elongation,inp.flatness,inp.feretDiameter,inp.volume,int(data.sum()))
        expected=dict(fractal_dim_xy=fract.fractalDimension(),fractal_r2_xy=fract.rSquared(),
           lacunarity_mean_xy=fract.lacunarityMean(),lacunarity_spread_xy=fract.lacunaritySpread(),
           skeleton_branches=arbor.skeletonBranches,skeleton_junctions=arbor.skeletonJunctions,
           skeleton_endpoints=arbor.skeletonEndpoints,skeleton_voxels=arbor.skeletonVoxels,
           sholl_critical_radius_um=arbor.shollCriticalRadiusUm,sholl_critical_intersections=arbor.shollCriticalIntersections,
           sholl_primary_branches=arbor.shollPrimaryBranches,sholl_schoenen_index=arbor.shollSchoenenIndex,
           ri=comp.ramificationIndex(),sri=comp.surfaceRoughnessIndex(),pb=comp.processBurden(),mp=comp.morphologicalPolarity(),
           vsd=comp.volumeSpanDiscrepancy())
        for key,value in expected.items():
            if not np.isclose(r[key],value,equal_nan=True,rtol=1e-6):
                mismatches.append((i,key,float(r[key]),float(value)))
    assert not mismatches,mismatches

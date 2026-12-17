import os
from pathlib import Path
import numpy as np
import pytest
from MacroBuilder import Macro
from MacroBuilder.local_threshold import METHODS


def test_saved_bernsen_and_puncta():
    data=np.arange(256,dtype=np.uint8).reshape(16,16)
    old=Macro.from_dict({"schema":"pyflash-macro/1","steps":[{"command":"auto_local_threshold",
                        "parameters":{"radius":2,"contrast":15,"midpoint":128}}]})
    assert old.run(data).dtype==bool
    m=Macro.preset(next(name for name in Macro.presets() if "Puncta" in name))
    end=next(i for i,s in enumerate(m.steps) if s.name=="gaussian_3d")
    assert set(np.unique(m.run(data,until=end)))=={0,255}
    with pytest.raises(ValueError,match="8-bit"):
        Macro().auto_local_threshold().run(data.astype(float)+.2)
    with pytest.raises(ValueError,match="method"):
        Macro.from_imagej('run("Auto Local Threshold", "method=Invalid white");')


def test_local_fiji():
    import subprocess
    import sys
    pytest.importorskip("jpype")
    if not os.getenv("FIJI_HOME"):
        pytest.skip("Set FIJI_HOME to compare local thresholds")
    subprocess.run([sys.executable,"-c",
        "import runpy; runpy.run_path("+repr(str(Path(__file__).resolve()))+")['compare']()"],
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),check=True,timeout=35)


def compare():
    import jpype as jp
    home=Path(os.environ["FIJI_HOME"])
    jars=[next((home/"jars").glob("ij-1*.jar")),next((home/"plugins").glob("Auto_Local_Threshold*.jar"))]
    if not jp.isJVMStarted():
        jp.startJVM("-Djava.awt.headless=true","-XX:ActiveProcessorCount=2","-Xmx192m",classpath=list(map(str,jars)))
    else:
        for jar in jars:
            jp.addClassPath(str(jar))
    plugin=jp.JClass("fiji.threshold.Auto_Local_Threshold")()
    bp=jp.JClass("ij.process.ByteProcessor")
    imp=jp.JClass("ij.ImagePlus")
    rng=np.random.default_rng(43)
    errors=[]
    data=rng.integers(0,256,(21,23),dtype=np.uint8)
    data[:7,:8]=0
    data[12:,12:]=128
    for a,r,p,q in [(data,3,0,0),(rng.integers(20,207,data.shape,dtype=np.uint8),2,0,0),(data,4,3,2),
                    (data,5,.35,.6),(data,1,0,0),(data,15,0,0)]:
        for method in METHODS:
            for white in (True,False):
                pixels=jp.JArray(jp.JByte)(a.view(np.int8).ravel())
                proc=bp(a.shape[1],a.shape[0],pixels,None)
                plugin.exec_(imp("test",proc),method,r,p,q,white)
                ref=np.asarray(proc.getPixels()).view(np.uint8).reshape(a.shape)
                recipe=Macro().auto_local_threshold(method=method,radius=r,parameter_1=p,parameter_2=q,white=white)
                result=recipe.run(a)
                bad=np.count_nonzero(ref!=result)
                if bad:
                    errors.append((method,white,r,bad))
    jp.JClass("ij.util.ThreadUtil").threadPoolExecutor.shutdownNow()
    assert not errors,str(errors)

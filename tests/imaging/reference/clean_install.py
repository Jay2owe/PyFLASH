"""Build and exercise isolated candidate wheels with no checkout on the import path."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import zipfile


def run(*args,cwd=None):
    subprocess.run(args,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),cwd=cwd)


def check(archive):
    for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS"):
        os.environ[key]="1"
    os.environ.pop("PYTHONPATH",None)
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        root=Path(tmp)
        src=root/"src"
        with zipfile.ZipFile(archive) as z:
            z.extractall(src)
        dist=root/"wheels"
        dist.mkdir()
        python=root/("env/Scripts/python.exe" if os.name=="nt" else "env/bin/python")
        import shutil
        if shutil.which("uv"):
            run("uv","venv","--seed","--python","3.12",root/"env")
        else:
            run(sys.executable,"-m","venv",root/"env")
        pip=[python,"-m","pip","--disable-pip-version-check"]
        packages=["MacroBuilder","ObjectSegmentation","ObjectIntensityProfiling","ObjectColocalizationSuite"]
        run(*pip,"wheel","--no-deps","--wheel-dir",dist,*(src/p for p in packages),src)
        wheels=sorted(dist.glob("*.whl"))
        assert len(wheels)==5
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as z:
                assert any(n.endswith("/LICENSE") for n in z.namelist())
                assert not any(n.startswith("tests/") for n in z.namelist())
                if wheel.name.lower().startswith("pyflash"):
                    assert "PyFLASH/napari.yaml" in z.namelist()
                    assert "PyFLASH/imaging/desktop.py" in z.namelist()
        def wheel(name):
            return next(w for w in wheels if w.name.lower().startswith(name.lower()))
        run(*pip,"install",*map(wheel,packages))
        run(python,"-I","-c","import ObjectSegmentation as s,ObjectIntensityProfiling as p,ObjectColocalizationSuite as c; assert len(p.profile(*p.demo_data()).objects)==4; assert len(c.compare(*c.demo_data()).objects)==8")
        run(python,"-I","-c","import sys, MacroBuilder as m; assert m.Macro().gaussian().run(m.demo_data()).shape==m.demo_data().shape and 'PyFLASH' not in sys.modules")
        run(*pip,"install",str(wheel("pyflash"))+"[imaging]",*map(wheel,packages))
        run(*pip,"check")
        run(python,"-I","-c","import sys; from PyFLASH import imaging as im; r=im.run_pipeline(im.demo_data(),threshold=100); assert r.fields.Count.sum()==17 and len(r.summary)==4; assert 'napari' not in sys.modules and 'qtpy' not in sys.modules; print('Clean installation OK',im.__file__)")
        run(python,"-I","-c","from PyFLASH.image_actions import measure; import tempfile; from pathlib import Path; t=tempfile.TemporaryDirectory(); d=Path(t.name)/'demo'; a=measure(destination=d); b=measure(project_file=d/'project.pyflash'); assert a['tables']['summary']==b['tables']['summary']; t.cleanup()")
        run(*pip,"install",str(wheel("pyflash"))+"[desktop,napari]",*map(wheel,packages))
        run(*pip,"check")
        os.environ["QT_QPA_PLATFORM"]="offscreen"
        os.environ["QT_API"]="pyside6"
        run(python,"-I","-c","import npe2; pm=npe2.PluginManager.instance(); pm.discover(); assert pm.get_manifest('PyFLASH-analysis').display_name=='PyFLASH'; from PyFLASH.imaging.desktop import Workspace; from qtpy.QtWidgets import QApplication; app=QApplication([]); w=Workspace(); w.measure(); assert len(w.run_result.objects)==17; w.close()")
        if "--models" in sys.argv:
            run(*pip,"install","pooch")
            run(python,"-I",src/"tests/imaging/reference/check_models.py",src/"docs/wiki/trained-models.md")
        print("Passed:",[w.name for w in wheels],flush=True)


if __name__=="__main__":
    import shutil
    if "--models" in sys.argv and "--runtime-root" in sys.argv:
        home=Path(sys.argv[sys.argv.index("--runtime-root")+1]).resolve()
        py=home/".models"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        os.environ["PYFLASH_MODEL_PYTHON"]=str(py)
        os.environ["FIJI_HOME"]=str(home/"model-source")
        if not shutil.which("java"):
            os.environ["JAVA_HOME"]=subprocess.check_output([py,"-c","import jdk4py;print(jdk4py.JAVA_HOME)"],text=True).strip()
    check(sys.argv[1])

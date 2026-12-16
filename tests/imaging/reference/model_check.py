"""Exercise actual pretrained CPU models in an isolated preview environment."""
from pathlib import Path
import os, subprocess, sys, shutil

def setup():
    for key in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS","OMP_NUM_THREADS","TF_NUM_INTRAOP_THREADS","TF_NUM_INTEROP_THREADS"):
        os.environ[key]="2"
    os.environ["CUDA_VISIBLE_DEVICES"]="-1"
    os.environ["TF_CPP_MIN_LOG_LEVEL"]="2"
    os.environ.pop("PYTHONPATH",None)
    if shutil.disk_usage(".").free < 8*1024**3:
        raise RuntimeError("Reserve 8 GB for the model environment")
    env=Path(".models")
    python=env/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    def run(*args):
        p=subprocess.run(args,capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        print((p.stderr+p.stdout).decode(errors="replace")[-4000:].encode("ascii","replace").decode(),flush=True)
        if p.returncode:
            raise SystemExit(p.returncode)
    if not python.exists():
        run("uv","venv","--seed","--python","3.12",env)
    run("uv","pip","install","--python",python,"numpy==1.26.4","scipy==1.15.3","opencv-python-headless<4.12","tensorflow==2.18.1","stardist==0.9.1","cellpose==3.1.1.2","torch==2.6.0","torchvision==0.21.0","pandas<3","scikit-image<0.26","csbdeep>=0.8.1","imagecodecs<2025","fastremap","pooch","setuptools<81","jpype1")
    run("uv","pip","check","--python",python)
    if Path("models.zip").exists():
        import zipfile
        with zipfile.ZipFile("models.zip") as archive:
            archive.extractall("model-source")
        os.environ["FIJI_HOME"]=str(Path("model-source").resolve())
        if not shutil.which("java"):
            run("uv","pip","install","--python",python,"jdk4py")
            os.environ["JAVA_HOME"]=subprocess.check_output([python,"-c","import jdk4py;print(jdk4py.JAVA_HOME)"],text=True).strip()
        run(python,"model-source/tests/imaging/reference/infer.py")
    else:
        run(python,"-c","from _inference import _load; _load('2D_versatile_fluo',False); _load('3D_demo',False)")
        run(python,"-c","from cellpose.models import CellposeModel; CellposeModel(gpu=False,model_type='cyto3'); CellposeModel(gpu=False,model_type='nuclei')")

if __name__=="__main__":
    setup()

"""Check the optional Cellpose 4 environment independently of Cellpose 3."""
import os,subprocess,shutil
from pathlib import Path

for key in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS","NUMEXPR_NUM_THREADS"):
    os.environ[key]="2"
if shutil.disk_usage(".").free<9*1024**3:
    raise RuntimeError("Insufficient room for the optional Cellpose 4 check")
env=Path(".sam")
py=env/("Scripts/python.exe" if os.name=="nt" else "bin/python")

def run(*cmd):
    p=subprocess.run(cmd,capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    print((p.stderr+p.stdout).decode(errors="replace")[-1350:].encode("ascii","replace").decode(),flush=True)
    if p.returncode:
        raise SystemExit(p.returncode)

if not py.exists():
    run("uv","venv","--python","3.12",env)
run("uv","pip","install","--python",py,"cellpose>=4,<5","torch==2.6.0","torchvision==0.21.0","numpy<2","pandas<3","opencv-python-headless<4.12","scikit-image<0.26","pooch","imagecodecs<2025","setuptools<81")
run(py,"-c","""import sys
sys.path.insert(0,'model-source')
from ObjectSegmentation import segment
from skimage.data import cells3d
r=segment(cells3d()[29,1],method='cellpose',model='cpsam')
print('Cellpose SAM',r.count,r.settings)
assert r.count>0
""")

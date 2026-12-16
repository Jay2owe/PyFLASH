"""Use the installed Fiji StarDist3D workflow in its own Python process."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def installation():
    """Trusted local installation settings never come from image projects."""
    explicit=os.environ.get("PYFLASH_STARDIST3D_HOME")
    if explicit:
        return Path(explicit).resolve()
    registered=Path(sys.prefix)/"stardist3d-home.txt"
    if registered.is_file():
        return Path(registered.read_text(encoding="utf8").strip()).resolve()
    config=Path(sys.prefix)/"fiji-home.txt"
    root=os.environ.get("FIJI_HOME") or (config.read_text().strip() if config.is_file() else None)
    if root:
        jars=sorted((Path(root)/"plugins").glob("*[Ss]tar[Dd]ist*.jar"))
        for jar in reversed(jars):
            with ZipFile(jar) as archive:
                if "python/oc3d_stardist3d/registry.json" in archive.namelist():
                    return jar
    raise ValueError("Choose the StarDist plugin JAR or its Python folder.")


def registry():
    source=installation()
    if source.is_dir():
        path=source/"oc3d_stardist3d"/"registry.json"
        return json.loads(path.read_text(encoding="utf8"))
    with ZipFile(source) as archive:
        return json.loads(archive.read("python/oc3d_stardist3d/registry.json"))


def interpreter():
    explicit=os.environ.get("PYFLASH_STARDIST3D_PYTHON")
    if explicit:
        return explicit
    env=Path.home()/".local/share/appose/oc3d-stardist3d-cpu/.pixi/envs/default"
    python=env/("python.exe" if os.name=="nt" else "bin/python")
    return str(python) if python.is_file() else sys.executable


def run(action,parameters,progress=lambda message:None,cancelled=lambda:False):
    """Keep model libraries out of the desktop, including when training is cancelled."""
    import threading
    source=installation()
    with TemporaryDirectory(prefix="stardist-worker-") as folder:
        if not source.is_dir():
            with ZipFile(source) as archive:
                package=Path(folder)/"oc3d_stardist3d"
                package.mkdir()
                for file in ("__init__.py","api.py","config.py","data.py","engine.py","registry.json"):
                    (package/file).write_bytes(archive.read("python/oc3d_stardist3d/"+file))
            source=Path(folder)
        path=Path(folder)/"request.json"
        path.write_text(json.dumps([action,parameters],allow_nan=False),encoding="utf8")
        command=[interpreter(),"-I","-u",str(Path(__file__).resolve()),str(source),str(path)]
        env=dict(os.environ,CUDA_VISIBLE_DEVICES="-1",TF_CPP_MIN_LOG_LEVEL="2")
        with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                              cwd=folder,env=env,encoding="utf8",errors="replace",
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as child:
            done=threading.Event()
            def watch():
                while not done.wait(.2):
                    if cancelled():
                        path.with_suffix(".cancel").touch()
                        return
            watcher=threading.Thread(target=watch,daemon=True)
            watcher.start()
            tail=[]
            try:
                for line in child.stdout:
                    tail.append(line.strip())
                    tail=tail[-8:]
                    if line.startswith("progress:"):
                        progress(line[9:].strip())
                code=child.wait()
            finally:
                done.set()
                watcher.join()
            if code:
                raise RuntimeError("\n".join(tail))
            return json.loads(path.with_suffix(".result").read_text(encoding="utf8"))


def predict(image,folder,settings,spacing_um):
    import numpy as np
    import tifffile
    with TemporaryDirectory(prefix="stardist-predict-") as directory:
        path=Path(directory)/"input.tif"
        tifffile.imwrite(path,np.asarray(image,dtype=np.float32),photometric="minisblack",metadata={"axes":"ZYX"})
        config={"data":{"unit":"um" if spacing_um else "pixel","lower_percentile":settings["low"],
                        "upper_percentile":settings["high"]}}
        result=run("predict",dict(model=str(folder),image=str(path),output=directory,
                                  spacing_zyx=list(spacing_um or (1,1,1)),unit=config["data"]["unit"],
                                  probability=settings["probability"],overlap=settings["nms"],config=config))
        receipt=result["receipt"]
        settings["weights_sha256"]=receipt["weights_sha256"]
        labels=tifffile.imread(Path(directory)/"labels.tif")
        return labels.astype(np.int32),receipt["versions"]["stardist"]


if __name__=="__main__":
    sys.path.insert(0,sys.argv[1])
    path=Path(sys.argv[2])
    action,params=json.loads(path.read_text(encoding="utf8"))
    config=params.get("config",{})
    threads=str(config.get("runtime",{}).get("threads",2) if isinstance(config,dict) else 2)
    for name in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","TF_NUM_INTRAOP_THREADS","TF_NUM_INTEROP_THREADS"):
        os.environ[name]=threads
    from oc3d_stardist3d.api import dispatch
    if action=="model_info":
        from oc3d_stardist3d.engine import model_metadata
        folder,weights,metadata=model_metadata(params["model"])
        if metadata is None and (folder/"thresholds.json").is_file():
            limits=json.loads((folder/"thresholds.json").read_text(encoding="utf8"))
            metadata={"thresholds":{"probability":limits.get("prob",.5),"overlap":limits.get("nms",.4)}}
        result={"model":str(folder),"metadata":metadata}
    else:
        result=dispatch(action,params,lambda line:print("progress:"+str(line)),path.with_suffix(".cancel").exists)
    path.with_suffix(".result").write_text(json.dumps(result),encoding="utf8")

"""Use the installed Fiji TrackMate Sparse LAP implementation in a private JVM."""
import json
import os
from pathlib import Path
import subprocess
import sys


def _track(config):
    import jpype as j
    jars=Path(config["jars"])
    j.startJVM("-Djava.awt.headless=true","-Xmx512m","-XX:ActiveProcessorCount=2",
               classpath=[str(p) for p in sorted(jars.glob("*.jar"))])
    cls=lambda name:j.JClass("fiji.plugin.trackmate."+name)
    factory=cls("tracking.jaqaman.SparseLAPTrackerFactory")()
    settings=factory.getDefaultSettings()
    settings.put("LINKING_MAX_DISTANCE",j.JDouble(config["distance"]))
    settings.put("GAP_CLOSING_MAX_DISTANCE",j.JDouble(config["gap_distance"]))
    settings.put("MAX_FRAME_GAP",j.JInt(config["gap"]))
    settings.put("ALLOW_GAP_CLOSING",j.JBoolean(config["gap"]>0))
    settings.put("ALLOW_TRACK_SPLITTING",j.JBoolean(False))
    settings.put("ALLOW_TRACK_MERGING",j.JBoolean(False))
    spots=cls("SpotCollection")()
    Spot=cls("Spot")
    ids={}
    for i,(z,x,y,r) in enumerate(config["spots"]):
        spot=Spot(x,y,0.,r,1.)
        spot.putFeature("POSITION_T",j.JDouble(z))
        spots.add(spot,j.JInt(z))
        ids[int(spot.ID())]=i
    occupied={item[0] for item in config["spots"]}
    for frame in range(min(occupied),max(occupied)+1):
        if frame not in occupied:
            spots.put(frame,j.java.util.ArrayList())
    spots.setVisible(True)
    tracker=factory.create(spots,settings)
    tracker.setNumThreads(2)
    if not tracker.checkInput() or not tracker.process():
        raise RuntimeError(str(tracker.getErrorMessage()))
    graph=tracker.getResult()
    return [(ids[int(graph.getEdgeSource(e).ID())],ids[int(graph.getEdgeTarget(e).ID())])
            for e in graph.edgeSet()]


def link_slices(labels, *, distance=5.,gap_distance=5.,gap=1,spacing_um=None,return_info=False):
    """Treat Z as synthetic time, preserving original detection masks and unlinked objects."""
    import numpy as np
    from . import _image,_spacing
    a=_image(labels)
    if a.ndim!=3 or a.dtype.kind not in "ui" or a.min()<0:
        raise ValueError("Provide ZYX nonnegative integer instance labels")
    if type(gap)!=int or gap<0 or not all(np.isfinite(x) and x>=0 for x in (distance,gap_distance)):
        raise ValueError("Use finite nonnegative distances and a whole maximum frame gap")
    sy,sx=_spacing(a.shape,spacing_um)[-2:]
    spots=[]
    index=np.zeros(a.shape,np.int32)
    for z,plane in enumerate(a):
        y,x=np.nonzero(plane)
        if not x.size:
            continue
        _,inv=np.unique(plane[y,x],return_inverse=True)
        count=np.bincount(inv)
        index[z,y,x]=len(spots)+1+inv
        spots.extend((z,float(cx),float(cy),float(r)) for cx,cy,r in zip(
            sx*np.bincount(inv,x)/count,sy*np.bincount(inv,y)/count,np.sqrt(count*sx*sy/np.pi)))
    edges=[]
    info=dict(tracker="TrackMate Sparse LAP",distance=distance,gap_distance=gap_distance,gap=gap,
              units="um" if spacing_um is not None else "px",detections=len(spots))
    if len({s[0] for s in spots})>1:
        root=os.getenv("FIJI_HOME") or os.getenv("FIJI_APP")
        configured=Path(sys.prefix)/"fiji-home.txt"
        if not root and configured.is_file():
            root=configured.read_text(encoding="utf8").strip()
        jars=Path(root)/"jars" if root else Path.home()/"Fiji.app"/"jars"
        candidates=list(jars.glob("TrackMate-[0-9]*.jar"))
        if len(candidates)!=1:
            raise RuntimeError("Set FIJI_HOME to a Fiji.app with one TrackMate installation in jars")
        info["trackmate"]=candidates[0].name
        data=dict(jars=str(jars.resolve()),spots=spots,distance=distance,gap_distance=gap_distance,gap=gap)
        p=subprocess.run([sys.executable,"-I",str(Path(__file__).resolve())],input=json.dumps(data),
                         capture_output=True,text=True,timeout=600,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if p.returncode or "TRACKS=" not in p.stdout:
            raise RuntimeError("TrackMate requires Java and JPype1. "+p.stderr[-950:])
        edges=json.loads(p.stdout.split("TRACKS=")[-1].splitlines()[0])
    parent=list(range(len(spots)))
    def root_of(n):
        while parent[n]!=n:
            parent[n]=parent[parent[n]]
            n=parent[n]
        return n
    for u,v in edges:
        u,v=root_of(u),root_of(v)
        parent[max(u,v)]=min(u,v)
    _,ids=np.unique([root_of(i) for i in range(len(spots))],return_inverse=True)
    linked=np.r_[0,ids+1].astype(np.int32)[index]
    info.update(links=len(edges),objects=int(linked.max()))
    return (linked,info) if return_info else linked


if __name__=="__main__":
    # Sparse LAP retains non-daemon executors. End only this dedicated worker.
    try:
        print("TRACKS="+json.dumps(_track(json.load(sys.stdin))),flush=True)
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    os._exit(0)

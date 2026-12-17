"""Direct two-to-five channel colocalization without re-segmenting labels."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import json

import numpy as np
import pandas as pd

from .fields import read_tiff
from .method_catalog import outputs


def read_channels(labels,signals):
    """Read one map per channel and either a complete raw series or none."""
    paths=[Path(path) for path in labels]
    names=[p.stem for p in paths]
    if not 2<=len(paths)<=5 or len({n.casefold() for n in names})!=len(names):
        raise ValueError("Choose two to five label images with distinct filenames.")
    if signals and len(signals)!=len(paths):
        raise ValueError("Choose one intensity image per channel or leave all blank.")
    shape=None
    spacing=None
    arrays=[]
    for i,path in enumerate([*paths,*map(Path,signals)]):
        try:
            field=read_tiff(path,subject="Sample",condition="Comparison",channels=["Image"])
        except Exception as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        data=field.channels["Image"]
        if i==0:
            shape=data.shape
            spacing=field.spacing_um
        if data.shape!=shape:
            raise ValueError(f"{path.name} has shape {data.shape}. Channel 1 has shape {shape}.")
        if field.spacing_um and spacing and not np.allclose(field.spacing_um,spacing):
            raise ValueError(f"{path.name}: pixel spacing differs from channel 1.")
        if i<len(paths):
            if data.min()<0 or (data.dtype.kind=="f" and
                                (data.max()>2147483647 or np.any(data!=np.floor(data)))):
                raise ValueError(f"{path.name}: labels must be whole nonnegative numbers.")
            if data.dtype.kind=="f":
                data=data.astype(np.int32)
        arrays.append(data)
    return names,arrays[:len(paths)],arrays[len(paths):],spacing


def native_tables(names,labels,signals,spacing,methods,options):
    from ObjectColocalizationSuite import compare
    options=dict(options)
    region=options.pop("region",None)
    if region:
        from .colocalization_region import Region
        domain=Region(region,labels[0].shape,spacing)
        radii=options.pop("radii",None)
    box=options.pop('box_overlap',30)
    frames={}
    for i,j in combinations(range(len(names)),2):
        pair=(signals[i],signals[j]) if signals else None
        result=compare(labels[i],labels[j],spacing_um=spacing,signals=pair,
                       territory=not region and "territory-occupancy" in methods,**options)
        if region:
            domain.apply(result,(labels[i],labels[j]),pair,methods,radii)
        for key,frame in outputs(result,methods).items():
            if frame.empty:
                continue
            data=frame.copy()
            forward=data.pop("Direction")=="A to B"
            data.insert(0,"Target Channel",np.where(forward,names[j],names[i]))
            data.insert(0,"Source Channel",np.where(forward,names[i],names[j]))
            frames.setdefault(key,[]).append(data)
    tables={k:pd.concat(v,ignore_index=True) for k,v in frames.items()}
    if "spatial" in tables:
        data=tables["spatial"]
        if "BoxOverlap" in data:
            data["BoxPass"]=data.BoxOverlap>=box
        if "Containment" in data:
            data["Contained"]=data.Containment.isin(["source_inside_target","target_inside_source"])
        metrics={"cpc":("Coincident","Coincident"),"volume-overlap":("VolumeOverlap","OverlapPass"),
                 "jaccard-dice":("Jaccard","JaccardPass"),"containment":("Contained","Contained"),
                 "bounding-box":("BoxOverlap","BoxPass"),"distance-tolerance":("Distance","Near"),
                 "per-object-intensity":("Pearson",None),"territory-occupancy":("Occupancy",None)}
        rows=[]
        for (source,target),group in data.groupby(["Source Channel","Target Channel"],sort=False):
            row={"Source Channel":source,"Target Channel":target,"n Objects":len(group)}
            for method in methods:
                if method not in metrics:
                    continue
                score,flag=metrics[method]
                if flag:
                    row[method+" % Coincident"]=100*group[flag].mean()
                row[method+" Mean"]=group[score].mean()
                row[method+" SD"]=group[score].std()
            rows.append(row)
        tables["summary"]=pd.DataFrame(rows)
    return tables


def save_tables(tables,settings,destination):
    from .recipes import check_destination
    path=Path(destination)
    if path.exists():
        raise FileExistsError("Choose a new output folder. Existing files are protected.")
    check_destination(path.parent)
    with TemporaryDirectory(dir=path.parent) as tmp:
        out=Path(tmp)/"results"
        out.mkdir()
        for key,data in tables.items():
            if not key.replace("-","").replace("_","").isalnum():
                raise ValueError("Invalid result table name.")
            data.to_csv(out/(key+".csv"),index=False)
        (out/"settings.json").write_text(json.dumps(settings,indent=2,allow_nan=False),encoding="utf8")
        out.rename(path)

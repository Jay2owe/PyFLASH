"""Run selected measurements on the same fields and reviewed object IDs."""
from dataclasses import replace
import numpy as np
import pandas as pd

from .workflow import ImagingResult, IDENTITY
from .measurement import measure_intensity, line_distance


def intensity_only(fields,signal,z_range=None):
    from .fields import Field
    fields=[fields] if isinstance(fields,Field) else list(fields)
    planes=measure_intensity(fields,channels=signal,z_range=z_range)
    if len({f.region for f in fields})>1:
        raise ValueError("Use the same region name for each field")
    table=planes.groupby(IDENTITY,sort=False,as_index=False).agg(
        Pixels=("Pixels","sum"),RawSum=("RawSum","sum"),Integrated=("IntDen_Unfiltered","sum"))
    table["MeanIntensity"]=table.RawSum/table.Pixels.replace(0,np.nan)
    summary=table.groupby(IDENTITY[:2],as_index=False,sort=False).agg(
        Fields=("Image","size"),FieldsMeasured=("MeanIntensity","count"),MeanIntensity=("MeanIntensity","mean"))
    result=ImagingResult(pd.DataFrame(columns=IDENTITY+["Label"]),table,summary,{},
                         dict(task="intensity",signal=signal,z_range=z_range,aggregation="equal_field_means"))
    result.tables["planes"]=planes
    return result


def analyze(fields,result,*,profiles=None,spatial=None,lines=None,planes=False):
    """Attach independent outputs without modifying the original result."""
    from collections import defaultdict
    from ObjectIntensityProfiling import profile
    from ObjectColocalizationSuite import compare
    from ObjectSegmentation import segment
    extra=defaultdict(list)
    settings=dict(result.settings)
    settings["measurements"]=dict(profiles=profiles,spatial=spatial,lines=lines,planes=planes)
    signal=result.settings["signal"]
    from .fields import Field
    fields=[fields] if isinstance(fields,Field) else list(fields)
    if list(result.segmentation)!=[f.key for f in fields]:
        raise ValueError("Supply the original fields in the same order")
    if lines is not None and len(lines)!=len(fields):
        raise ValueError("Supply one reference line per field")
    if planes:
        extra["planes"].append(measure_intensity(fields))
    partners={}
    for index,f in enumerate(fields):
        def add(name,table):
            if not len(table.columns):
                return
            table=table.copy()
            for key,value in reversed(list(zip(IDENTITY,f.key))):
                table.insert(0,key,value)
            extra[name].append(table)
        seg=result.segmentation[f.key]
        if profiles is not None:
            p=profile(seg,{signal:f.channels[signal]},**profiles)
            add("profiles",p.profiles)
            add("profile_metrics",p.objects)
            add("profile_means",p.aggregate)
        if lines is not None:
            add("line_distance",line_distance(seg,lines[index]))
        if spatial is not None:
            opts=dict(spatial)
            primary=opts.pop("primary",result.settings.get("detection"))
            partner=opts.pop("channel",signal)
            if primary is None:
                raise ValueError("Choose the raw primary channel for spatial analysis")
            target=f.channels[partner]
            if f.roi is not None:
                target=np.where(f.roi,target,0)
            detection=dict(opts.pop("segmentation",{"method":"otsu"}))
            other=segment(target,spacing_um=f.spacing_um,**detection)
            partners[f.key]=other
            comparison=compare(seg,other,signals=(f.channels[primary],f.channels[partner]),roi=f.roi,**opts)
            add("spatial",comparison.objects)
            add("pairs",comparison.pairs)
            add("curves",comparison.curves)
            add("whole",comparison.whole)
            add("partners",other.measurements)
            settings.setdefault("spatial_fields",[]).append(dict(skipped=comparison.skipped,
                        settings=comparison.settings,segmentation=other.settings,
                        partner_file=f"partner-{index+1:04}.tif",key=f.key))
    tables={**result.tables,**{k:pd.concat(v,ignore_index=True) for k,v in extra.items()}}
    return replace(result,settings=settings,tables=tables,partners=partners)

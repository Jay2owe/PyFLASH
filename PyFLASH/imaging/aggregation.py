"""Combine measured fields without repeating segmentation or changing source images."""
from dataclasses import replace
import numpy as np
import pandas as pd

from .workflow import IDENTITY


def volumes(fields):
    values=[]
    for f in fields:
        shape=next(iter(f.channels.values())).shape
        if len(shape)!=3 or f.spacing_um is None or len(f.spacing_um)!=3:
            return None
        voxels=np.prod(shape) if f.roi is None else np.count_nonzero(f.roi)
        if not voxels:
            return None
        values.append(float(voxels*np.prod(f.spacing_um)/1e9))
    return values


def combine(result,fields,settings):
    granularity=settings["granularity"]
    output=settings["output"]
    if output not in ("raw","both","normalized"):
        raise ValueError("Choose raw values, densities or both.")
    groups=["Condition","AnimalName"]
    groups+=dict(animal=[],hemisphere=["Hemisphere"],region=["Region"],section=["Image","Region"])[granularity]
    if (result.fields.Region.nunique()>1 or result.settings.get("object_regions")) and "Region" not in groups:
        groups.append("Region")
    source=result.fields.copy()
    keys=[f.key for f in fields]
    if len(keys)!=len(source) or set(keys)!=set(source[IDENTITY].itertuples(index=False,name=None)):
        raise ValueError("The current fields and analysis do not match.")
    order={k:i for i,k in enumerate(keys)}
    indices=[order[k] for k in source[IDENTITY].itertuples(index=False,name=None)]
    if granularity=="hemisphere":
        sides=settings["hemispheres"]
        if len(sides)!=len(fields) or any(k not in ("LH","RH") for k in sides):
            raise ValueError("Assign LH or RH to each image before grouping by hemisphere.")
        source["Hemisphere"]=[sides[i] for i in indices]
    volume=volumes(fields) if result.segmentation else None
    if output!="raw" and volume is None:
        raise ValueError("Density needs a calibrated 3D volume for every field. Choose Raw only.")
    aggregations={"Sections":("Image","size")}
    if result.segmentation:
        source["Volume_mm3"]=[volume[i] for i in indices] if volume else np.nan
        if output!="normalized":
            aggregations.update(Count=("Count","sum"),MeanCount=("Count","mean"))
        if output!="raw":
            aggregations.update(Volume_mm3=("Volume_mm3","sum"),Count_permm3=("Count","sum"))
        aggregations.update(MeanObjectIntensity=("ObjectMean","mean"),
                            MeanForegroundFraction=("ForegroundFraction","mean"))
    aggregations["MeanIntensity"]=("MeanIntensity","mean")
    totals=source.groupby(groups,sort=False,as_index=False).agg(**aggregations)
    if output!="raw":
        totals["Count_permm3"]/=totals.Volume_mm3
    tables={**result.tables,"combined":totals}
    if "intensity_fields" in result.tables:
        per_channel=result.tables["intensity_fields"].copy()
        if "Hemisphere" in groups:
            by_image={f.key[:3]:s for f,s in zip(fields,settings["hemispheres"])}
            per_channel["Hemisphere"]=[by_image[k] for k in
                per_channel[IDENTITY[:3]].itertuples(index=False,name=None)]
        cols=[*groups,"ChannelName"]
        names=[k for k in ("MeanIntensity","IntDen","IntDen_Unfiltered","IntDen_binarized","ForegroundMean")
               if k in per_channel]
        tables["combined_intensity"]=per_channel.groupby(cols,sort=False,as_index=False)[names].mean()
    return replace(result,tables=tables,settings=dict(result.settings,aggregation=settings))


def axis_assignments(fields,axis):
    """Require one value per measured animal. Never pool separate observations silently."""
    mapping={}
    for f in fields:
        key=f.key[:2]
        value=f.condition if axis=="Condition" else f.condition_axes.get(axis)
        if not value or mapping.setdefault(key,value)!=value:
            raise ValueError(f"Check {axis} for {f.subject}. Supply one value across all its fields.")
    if len({(v,k[1]) for k,v in mapping.items()})!=len(mapping):
        raise ValueError(f"{axis} would merge repeated animal identifiers. Choose a different grouping.")
    return mapping


def relabel(result,fields,assignments):
    """Change a complete subject assignment consistently across all result tables."""
    by_id={f.key[:2]:assignments.get(f.key[:2],f.condition).strip() for f in fields}
    if not all(by_id.values()):
        raise ValueError("Every animal needs a condition.")
    if len({(name,key[1]) for key,name in by_id.items()})!=len(by_id):
        raise ValueError("That assignment would merge repeated identifiers in one condition.")
    def key(k):
        return (by_id[tuple(k[:2])],*k[1:])
    def table(data):
        if not {"Condition","AnimalName"}.issubset(data.columns):
            return data
        values=data.copy()
        values["Condition"]=[by_id[(c,s)] for c,s in zip(data.Condition,data.AnimalName)]
        return values
    updated=[replace(f,condition=by_id[f.key[:2]]) for f in fields]
    settings=result.settings.copy()
    if "fields" in settings:
        settings["fields"]=[dict(d,Condition=by_id[d["Condition"],d["AnimalName"]]) for d in settings["fields"]]
    if "spatial_fields" in settings:
        settings["spatial_fields"]=[dict(d,key=key(d["key"])) for d in settings["spatial_fields"]]
    return updated,replace(result,settings=settings,fields=table(result.fields),objects=table(result.objects),
        summary=table(result.summary),tables={k:table(v) for k,v in result.tables.items()},
        segmentation={key(k):v for k,v in result.segmentation.items()},
        partners={key(k):v for k,v in result.partners.items()})

"""Per-channel FLASH intensity measurements in source slice coordinates."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from .macro import Macro
from .measurement import measure_intensity
from .workflow import IDENTITY, ImagingResult


def region_fields(project,selection):
    """Resolve a saved set without replacing the region used for object analysis."""
    if selection is None:
        return [("active",project.fields)]
    if not selection:
        return [("whole",[replace(f,roi=None,region="Whole image") for f in project.fields])]
    from .measurement import select_region
    output=[]
    for key in selection:
        if key is None:
            output.append(("active",project.fields))
            continue
        saved=(project.region_sets or {}).get(key)
        if not saved or len(saved["polygons"])!=len(project.fields):
            raise ValueError(f"Missing intensity ROI set {key}")
        fields=[]
        included=saved.get("included",[True]*len(project.fields))
        if len(included)!=len(project.fields) or not any(included):
            raise ValueError(f"Check the selected images for {key}.")
        for f,paths,use in zip(project.fields,saved["polygons"],included):
            if not use:
                fields.append(None)
                continue
            if not paths:
                raise ValueError(f"No region in {key} for {f.image}")
            mask=np.logical_or.reduce([select_region(f,key,p).roi for p in paths])
            fields.append(replace(f,roi=mask,region=key))
        output.append((key,fields))
    return output


def stack(a):
    return a if a.ndim==3 else a[None]


def source_channels(field,options):
    raw=dict(field.channels)
    if options.get("deconvolved"):
        names=list(raw)
        for original,restored in options.get("restored",{}).items():
            raw[names[int(original)]]=field.channels[names[restored]]
    return raw


def prepare(channels,options):
    """Filters choose the foreground. Original intensities supply masked sums."""
    if len(channels)!=len(options["channels"]):
        raise ValueError("Reconfigure intensity settings for these channels.")
    filtered={}
    masks={}
    for (key,raw),spec in zip(channels.items(),options["channels"]):
        recipe=Macro.from_dict(spec["recipe"])
        image=recipe.run(raw,channels=channels) if recipe.steps else raw
        if image.shape!=raw.shape:
            raise ValueError(f"Choose a filter that keeps the dimensions of {key}.")
        filtered[key]=stack(image)
        if spec["binarize"]:
            threshold=spec["threshold"]
            if not np.isfinite(threshold):
                raise ValueError("Use finite thresholds.")
            masks[key]=filtered[key]>=threshold
    shell_masks=masks
    partner=options.get("mask")
    if partner is not None:
        if type(partner)!=int or not 0<=partner<len(channels) or list(channels)[partner] not in masks:
            raise ValueError("Enable Binarise on the Channel ROI channel.")
        shared=masks[list(channels)[partner]]
        filtered={k:np.where(shared,a,0) for k,a in filtered.items()}
        masks={k:m & shared for k,m in masks.items()}
    return filtered,masks,shell_masks


def measure_configured(project,result=None):
    options=project.intensity
    regions=region_fields(project,options.get("regions"))
    windows=(project.configuration or {}).get("windows")
    spatial=options.get("spatial")
    rows=[]
    metrics=[]
    files={}
    for i,original in enumerate(project.fields):
        raw=source_channels(original,options)
        depth=stack(next(iter(raw.values()))).shape[0]
        first,last=windows[i] if windows else project.settings.get("z_range") or (1,depth)
        section=slice(first-1,last)
        selected={k:(a[section] if a.ndim==3 else a) for k,a in raw.items()}
        filtered,masks,shell_masks=prepare(selected,options)
        for j,(_,fields) in enumerate(regions):
            if fields[i] is None:
                continue
            f=replace(fields[i],channels=raw)
            full=next(iter(filtered.values()))
            roi=stack(f.roi)[section] if f.roi is not None else np.ones(full.shape,bool)
            if not roi.any():
                raise ValueError(f"No pixels in {f.image} inside {f.region} for these slices.")
            area=float(np.prod(f.spacing_um[-2:])) if f.spacing_um else 1.
            for record in measure_intensity(f,z_range=(first,last)).to_dict("records"):
                k,z=record["ChannelName"],record["z"]-first
                inside=roi[z]
                values=filtered[k][z][inside]
                record["IntDen"]=values.sum(dtype=float)*area
                record["%Area"]=100*np.count_nonzero(values)/values.size if values.size else np.nan
                if k in masks:
                    masked=stack(selected[k])[z][inside & masks[k][z]]
                    record["IntDen_binarized"]=masked.sum(dtype=float)*area
                    record["%Area_binarized"]=100*np.count_nonzero(masked)/values.size if values.size else np.nan
                    record["ForegroundPixels"]=masked.size
                    record["ForegroundMean"]=masked.mean(dtype=float) if masked.size else np.nan
                rows.append(record)
            if spatial:
                from .intensity_spatial import measure_spatial
                with TemporaryDirectory() as temp:
                    root=Path(temp)
                    prefix=f"field-{i+1:04d}/region-{j+1:03d}"
                    images={name:stack(data) for name,data in selected.items()}
                    measured=measure_spatial(images,masks,f.spacing_um,spatial,roi=roi,shell_masks=shell_masks,
                                              image_id=str(f.image),roi_label=str(f.region),
                                              overlay_dir=root if spatial.get("overlays") else None)
                    for item in measured:
                        z=item["z"]
                        metrics.append({**dict(zip(IDENTITY,f.key)),**item,
                                        "z":z+first-1 if z else 0,"FirstSlice":first,
                                        "OverlayFolder":prefix if spatial.get("overlays") else ""})
                    for path in root.rglob("*"):
                        if path.is_file():
                            files[prefix+"/"+path.relative_to(root).as_posix()]=path.read_bytes()
    planes=pd.DataFrame(rows)
    ids=[*IDENTITY,"ChannelName"]
    summed=["Pixels","RawSum","IntDen_Unfiltered","IntDen"]
    if "IntDen_binarized" in planes:
        summed.extend(["ForegroundPixels","IntDen_binarized"])
    table=planes.groupby(ids,sort=False,as_index=False)[summed].sum(min_count=1)
    table["MeanIntensity"]=table.RawSum/table.Pixels.replace(0,np.nan)
    if "ForegroundPixels" in table:
        totals=planes.assign(total=planes.ForegroundMean*planes.ForegroundPixels).groupby(
            ids,sort=False).total.sum(min_count=1).to_numpy()
        table["ForegroundMean"]=totals/table.ForegroundPixels.replace(0,np.nan)
    subjects=table.groupby(["Condition","AnimalName","Region","ChannelName"],sort=False,as_index=False)
    means=subjects.agg(Fields=("MeanIntensity","size"),FieldsMeasured=("MeanIntensity","count"),
                       MeanIntensity=("MeanIntensity","mean"))
    for name in ("IntDen","IntDen_Unfiltered","IntDen_binarized","ForegroundMean"):
        if name in table:
            title="MeanForeground" if name=="ForegroundMean" else "Mean"+name
            means[title]=subjects[name].mean()[name]
    if result is None:
        # Keep the standard subject table unambiguous for existing consumers.
        signal=project.settings["signal"]
        primary=table.Region.iloc[0]
        def select(df):
            return df[(df.ChannelName==signal)&(df.Region==primary)].reset_index(drop=True)
        fields=select(table).rename(columns={"IntDen_Unfiltered":"Integrated"})
        summary=select(means)
        result=ImagingResult(pd.DataFrame(columns=IDENTITY+["Label"]),fields,summary,{},
            dict(task="intensity",signal=signal,region=primary,aggregation="equal_field_means"))
    result.tables.update(planes=planes,intensity_fields=table,intensity_subjects=means)
    if metrics:
        result.tables["intensity_spatial"]=pd.DataFrame(metrics)
    result.overlays=files
    result.settings["intensity"]=options
    return result

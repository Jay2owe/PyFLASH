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
    groups=IDENTITY[:2]+(["Region"] if planes.Region.nunique()>1 else [])
    table=planes.groupby(IDENTITY,sort=False,as_index=False).agg(
        Pixels=("Pixels","sum"),RawSum=("RawSum","sum"),Integrated=("IntDen_Unfiltered","sum"))
    table["MeanIntensity"]=table.RawSum/table.Pixels.replace(0,np.nan)
    summary=table.groupby(groups,as_index=False,sort=False).agg(
        Fields=("Image","size"),FieldsMeasured=("MeanIntensity","count"),MeanIntensity=("MeanIntensity","mean"))
    result=ImagingResult(pd.DataFrame(columns=IDENTITY+["Label"]),table,summary,{},
                         dict(task="intensity",signal=signal,z_range=z_range,aggregation="equal_field_means"))
    result.tables["planes"]=planes
    return result


def analyze(fields,result,*,profiles=None,spatial=None,lines=None,planes=False,object_comparison=None):
    """Attach independent outputs without modifying the original result."""
    from collections import defaultdict
    from ObjectIntensityProfiling import profile
    from ObjectColocalizationSuite import compare
    from ObjectSegmentation import segment
    extra=defaultdict(list)
    settings=dict(result.settings)
    settings["measurements"]=dict(profiles=profiles,spatial=spatial,lines=lines,planes=planes)
    if object_comparison:
        settings["measurements"]["object_comparison"]=object_comparison
    signal=result.settings["signal"]
    from .fields import Field
    fields=[fields] if isinstance(fields,Field) else list(fields)
    if list(result.segmentation)!=[f.key for f in fields]:
        raise ValueError("Supply the original fields in the same order")
    named=isinstance(lines,dict)
    paths_by_name=lines if named else {} if lines is None else {None:lines}
    if named and (not lines or any(not isinstance(k,str) or not k.strip() for k in lines)):
        raise ValueError("Give each line set a name")
    if any(len(paths)!=len(fields) for paths in paths_by_name.values()):
        raise ValueError("Supply one reference line per field")
    if planes:
        extra["planes"].append(measure_intensity(fields))
    partners={}
    overlays=dict(result.overlays)
    if profiles is not None:
        config=dict(profiles)
        channels=config.pop("channels",[signal])
        config.pop("save_figures",None)
        save_maps=config.pop("save_texture_maps",True)
        if (not isinstance(channels,(tuple,list)) or not channels or len(set(channels))!=len(channels)
                or any(k not in f.channels for k in channels for f in fields)):
            raise ValueError("Choose distinct raw profile channels present in every field")
        if config.get("glcm"):
            ranges=dict(config.get("quantization_ranges") or {})
            for k in channels:
                if k not in ranges:
                    ranges[k]=[min(float(f.channels[k].min()) for f in fields),
                               max(float(f.channels[k].max()) for f in fields)]
            config["quantization_ranges"]=ranges
            settings["profile_ranges"]=ranges
    for index,f in enumerate(fields):
        def add(name,table):
            if not len(table.columns):
                return
            table=table.copy()
            for key,value in reversed(list(zip(IDENTITY,f.key))):
                table.insert(0,key,value)
            extra[name].append(table)
        seg=result.segmentation[f.key]
        if object_comparison:
            from .object_comparison import compare_objects
            primary=result.settings.get("detection") or object_comparison["primary"]
            for number,(source,table) in enumerate(compare_objects(
                    f,seg,primary,object_comparison,result.settings.get("centroid_roi",False)),1):
                table.insert(0,"Channel",source)
                add(f"colocalization_{number}",table)
        if profiles is not None:
            p=profile(seg,{k:f.channels[k] for k in channels},**config)
            add("profiles",p.profiles)
            add("profile_metrics",p.objects)
            add("profile_means",p.aggregate)
            if hasattr(p,"shell_overlap") and not p.shell_overlap.empty:
                add("shell_overlap",p.shell_overlap)
        for landmark,paths in paths_by_name.items():
            distances=line_distance(seg,paths[index])
            if named:
                distances.insert(0,"Landmark",landmark)
            add("line_distance",distances)
        if spatial is not None:
            opts=dict(spatial)
            from .method_catalog import METHODS,CURVES,outputs
            selected=opts.pop("methods",None)
            checks=opts.pop("checks",None)
            run_checks=checks and any(checks[name] for name in ("chance","agreement","sweep","discovery"))
            java_curves=bool(run_checks and selected and set(selected)&CURVES.keys() and
                             f.roi is not None and not np.all(f.roi))
            if selected is not None:
                if not selected or set(selected)-set(METHODS):
                    raise ValueError("Choose supported colocalization methods.")
                opts["territory"]="territory-occupancy" in selected
                if java_curves or not set(selected)&CURVES.keys():
                    opts["radii"]=None
                elif not opts.get("radii"):
                    raise ValueError("Specify XY radii for the selected spatial curves.")
                if "whole-image-intensity" not in selected:
                    opts["permutations"]=0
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
            native=[key for key in selected if key not in CURVES] if java_curves else selected
            for name,table in outputs(comparison,native).items():
                add(name,table)
            if run_checks:
                from .ocs_bridge import diagnostics
                tables=diagnostics(f,seg,other,(f.channels[primary],f.channels[partner]),
                                   selected or METHODS,checks,opts)
                for name,table in tables.items():
                    add(name,table)
            add("partners",other.measurements)
            settings.setdefault("spatial_fields",[]).append(dict(skipped=comparison.skipped,
                        settings=comparison.settings,segmentation=other.settings,
                        partner_file=f"partner-{index+1:04}.tif",key=f.key))
    tables={**result.tables,**{k:pd.concat(v,ignore_index=True) for k,v in extra.items()}}
    if profiles and (profiles.get("profile_classes") or profiles.get("texture_classes")):
        from ObjectIntensityProfiling.classes import assign, class_means
        metrics=tables["profile_metrics"]
        assign(metrics,tables["profiles"],profiles,IDENTITY)
        columns=[*IDENTITY,"Label","Channel"]
        if profiles.get("profile_classes"):
            family=profiles.get("profile_class_type","radial")
            tables["profile_class_means"]=class_means(metrics,tables["profiles"],family,IDENTITY)
            columns.extend(["ProfileClass","ProfileDistance"])
        if profiles.get("texture_classes"):
            columns.extend(["TextureClass","TextureDistance"])
            if save_maps and not metrics.empty:
                from ObjectIntensityProfiling.texture import class_map
                for number,(key,seg) in enumerate(result.segmentation.items(),1):
                    subset=metrics[(metrics[IDENTITY]==list(key)).all(axis=1)]
                    for slot,channel in enumerate(channels,1):
                        group=subset[subset.Channel==channel]
                        if group.TextureClass.notna().any():
                            name=f"texture-classes/field-{number:04}-raw-{slot}.tif"
                            overlays[name]=class_map(seg.labels,group,seg.calibration)
        tables["profile_classes"]=metrics[columns].copy()
    return replace(result,settings=settings,tables=tables,partners=partners,overlays=overlays)

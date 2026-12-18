"""Image measurements with explicit field and subject units."""
from dataclasses import dataclass, field
from pathlib import Path
import json
import tempfile

import numpy as np
import pandas as pd

import ObjectSegmentation as segmentation
from .fields import Field
from .macro import Macro


def companion_macro(recipe):
    """Require a valid filter that keeps the second image registered."""
    macro=Macro.from_dict(recipe)
    macro.validate_graph()
    if macro.changes_geometry:
        raise ValueError("Companion filters must preserve alignment. Remove geometry steps.")
    return macro


def model_inputs(field,detection,options):
    """Resolve names against this field, including after project cropping."""
    settings=dict(options or {})
    channel=settings.pop("companion_channel",None)
    preset=settings.pop("companion_filter",None)
    recipe=settings.pop("companion_recipe",None)
    if (preset=="Custom") != (recipe is not None):
        raise ValueError("Choose Custom with a saved companion recipe")
    if "companion" in settings:
        raise ValueError("Select a named companion_channel in a project")
    if channel is None:
        if preset is not None:
            raise ValueError("Select a companion channel for its filter")
        return settings
    if not isinstance(channel,str) or channel==detection or channel not in field.channels:
        raise ValueError(f"Choose a different aligned companion channel for {field.image}")
    second=field.channels[channel]
    if preset=="Custom":
        second=companion_macro(recipe).run(second,channels=field.channels)
        if second.shape!=field.channels[channel].shape:
            raise ValueError("The companion filter changed the image dimensions")
    elif preset not in (None,"Raw"):
        if preset not in Macro.presets():
            raise ValueError("Choose an available companion filter")
        second=Macro.preset(preset).run(second,channels=field.channels)
    return dict(settings,companion=second)


IDENTITY = ["Condition","AnimalName","Image","Region"]


@dataclass
class ImagingResult:
    """One row per object, field and subject in the corresponding DataFrames."""
    objects: pd.DataFrame
    fields: pd.DataFrame
    summary: pd.DataFrame
    segmentation: dict
    settings: dict
    tables: dict = field(default_factory=dict)
    partners: dict = field(default_factory=dict)
    overlays: dict = field(default_factory=dict,repr=False)

    @property
    def table_names(self):
        base=("summary","fields","objects") if self.segmentation else ("summary","fields")
        return (*base,*self.tables)

    def to_dataframe(self, table="summary"):
        if table in self.tables:
            return self.tables[table].copy()
        if table not in self.table_names:
            raise ValueError(f"Choose from {self.table_names}")
        return getattr(self,table).copy()

    def to_csv(self, path=None, *, table="summary"):
        return self.to_dataframe(table).to_csv(path,index=False,mode="x")

    def subject_data(self,region=None):
        if "Region" not in self.summary:
            if region is not None and set(self.fields.Region)!={region}:
                raise ValueError("Choose a measured region.")
            return self.summary.copy()
        if region is None and self.summary.Region.nunique()==1:
            return self.summary.copy()
        data=self.summary.loc[self.summary.Region==region]
        if data.empty:
            raise ValueError("Choose one measured region with region= before comparing animals.")
        return data.copy()

    def to_experiment(self, *, region=None, **kwargs):
        from PyFLASH import from_dataframe
        return from_dataframe(self.subject_data(region), group_col="Condition",
                              subject_col="AnimalName", preserve_subject_text=True, **kwargs)

    def group_summary(self, measurement, *, region=None):
        from PyFLASH import run_group_summary_pipeline
        return run_group_summary_pipeline(self.subject_data(region), measurement=measurement)

    def compare_groups(self, measurement, **options):
        """Use the PyFLASH independent-groups pipeline on subject means, without plots by default."""
        from PyFLASH import group_comparison
        region=options.pop('region',None)
        if self.subject_data(region).AnimalName.duplicated().any():
            raise ValueError("Use a paired design for subjects measured across conditions")
        if measurement not in self.summary.select_dtypes(include="number"):
            raise ValueError("Choose a numeric subject measurement")
        defaults=dict(save=False,write_manifest=False,montage=False,plot_volcano=False,
                      plot_forest=False,plot_stats_matrix=False,plot_bars=False,plot_superplots=False)
        defaults.update(options)
        return group_comparison(self.to_experiment(region=region),data_cols=[measurement],**defaults)

    def export(self, folder, *, excel=False):
        folder = Path(folder)
        if any(not name.isidentifier() or len(name)>31 or name in ("objects","summary","fields") for name in self.tables):
            raise ValueError("Additional tables require distinct, safe worksheet names")
        if folder.exists():
            raise FileExistsError("Choose a new results directory")
        folder.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as work:
            out = Path(work)/"results"
            out.mkdir()
            for name in self.table_names:
                self.to_csv(out/(name+".csv"), table=name)
            profiles=(self.settings.get("measurements") or {}).get("profiles") or {}
            if profiles.get("save_figures",False):
                from .profile_figures import save_panels
                save_panels(self,out/"Figures")
            if excel:
                with pd.ExcelWriter(out/"tables.xlsx", engine="xlsxwriter",
                    engine_kwargs={"options":{"strings_to_formulas":False, "strings_to_urls":False}}) as writer:
                    for name in self.table_names:
                        self.to_dataframe(name).to_excel(writer,sheet_name=name,index=False)
            for i, result in enumerate(self.segmentation.values()):
                result.save_labels(out/f"labels-{i+1:04}.tif")
            for i, result in enumerate(self.partners.values()):
                result.save_labels(out/f"partner-{i+1:04}.tif")
            for name,data in self.overlays.items():
                path=out/"overlays"/name
                if not path.resolve().is_relative_to((out/"overlays").resolve()):
                    raise ValueError("Invalid overlay path")
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open("xb") as handle:
                    handle.write(data)
            (out/"settings.json").write_text(json.dumps(self.settings,indent=2,allow_nan=False),encoding="utf8")
            out.rename(folder)
        return folder


@segmentation.model_session()
def run_pipeline(fields, *, detection="Nuclei", signal="Signal", threshold=None, macro=None,
                 method="3d_objects_counter_plus", min_size=1, max_size=None,
                 exclude_xy_edges=False, connectivity=None, output=None, measurements=None, model_options=None,
                 centroid_roi=False):
    """Measure raw signal inside objects. Each subject contributes once per condition.

    By default, a region clips foreground before labelling. Set centroid_roi=True
    for whole classical objects with a rounded XY centre inside the region.
    Slice limits still apply before counting. Saved label inputs retain
    identifiers. A subject summary gives equal weight to each field, including
    zero counts. Mean object signal excludes empty fields and reports coverage.
    """
    from PyFLASH import __version__
    fields = [fields] if isinstance(fields,Field) else list(fields)
    if not fields or not all(isinstance(f,Field) for f in fields):
        raise ValueError("Provide one or more image fields")
    if len({f.key for f in fields})!=len(fields):
        raise ValueError("Duplicate condition, subject, image and region")
    by_region=len({f.region for f in fields})>1
    if macro is None:
        macro=Macro()
    if not isinstance(macro,Macro):
        raise TypeError("Supply a Macro")
    if macro.changes_geometry:
        raise ValueError("Orient every aligned channel and region together before measuring")
    labels_only=all(f.labels is not None for f in fields)
    if any(f.labels is not None for f in fields) and not labels_only:
        raise ValueError("Provide labels for every field or use raw channels throughout")
    filters = dict(min_size=min_size,max_size=max_size,exclude_xy_edges=exclude_xy_edges,
                   connectivity=connectivity)
    if model_options is not None and (method not in segmentation.MODELS or labels_only):
        raise ValueError("Select a named model for model_options")
    if model_options is not None and (not isinstance(model_options,dict) or model_options.keys() & {"method","roi","image","spacing_um","intensity",*filters}):
        raise ValueError("Use model parameters only in model_options")
    if labels_only:
        if (threshold is not None or macro.steps or min_size!=1 or max_size is not None
                or exclude_xy_edges or connectivity is not None or method not in ("labels","3d_objects_counter_plus")):
            raise ValueError("Saved labels bypass detection. Remove segmentation settings.")
    elif method in ("3d_objects_counter_plus","watershed"):
        if threshold is None:
            raise ValueError("Set a detection threshold")
        filters["threshold"]=threshold
    elif threshold is not None or method=="labels":
        raise ValueError("Use threshold only for the counter or watershed and provide labels for label mode")
    measurements=dict(measurements or {})
    extended=measurements.pop("extended",None)
    inputs=measurements.pop("object_input",None)
    if inputs:
        from .object_comparison import object_field
        fields=[object_field(f,inputs) for f in fields]
    from .execution import active, report
    session=active.get()
    tables,rows,results,records=[],[],{},[]
    for index,f in enumerate(fields):
        report(f"Measuring {f.image} ({index+1} of {len(fields)})",index,len(fields))
        raw=f.channels[signal]
        mask=f.roi
        from .region_filter import split_region,retain_centers
        crop,area=split_region(mask,centroid_roi and method not in segmentation.MODELS)
        if labels_only:
            lab = f.labels if crop is None else np.where(crop,f.labels,0)
            result = segmentation.measure_objects(lab,raw,spacing_um=f.spacing_um)
        else:
            im=(session.cache.filtered(macro,f.channels,detection) if session else
                macro.run(f.channels[detection],channels=f.channels))
            if crop is not None:
                im=np.where(crop,im,0)
            if method in segmentation.MODELS:
                filters.update(model_inputs(f,detection,model_options),roi=mask)
            if session:
                report(f"Detecting objects in {f.image}",index,len(fields))
                result=session.cache.segment(segmentation,im,method,f.spacing_um,raw,filters)
            else:
                result=segmentation.segment(im,method=method,spacing_um=f.spacing_um,
                                            intensity=raw,**filters)
        if model_options and "companion_channel" in model_options:
            result.settings.update(companion_channel=model_options["companion_channel"],
                                   companion_filter=model_options.get("companion_filter","Raw"))
        retain_centers(result,area)
        if extended:
            from ObjectSegmentation.extended import apply_extended
            apply_extended(result,**extended)
        values=raw if mask is None else raw[mask]
        identity=dict(zip(IDENTITY,f.key))
        results[f.key]=result
        table=result.to_dataframe()
        for col in reversed(IDENTITY):
            table.insert(0,col,identity[col])
        tables.append(table)
        rows.append(dict(**identity,Frame=f.frame,Count=result.count,MeanIntensity=float(values.mean(dtype=float)),
                         IntDen=float(values.sum(dtype=float)),ObjectMean=table.Mean.mean(),
                         ForegroundFraction=float((result.mask if mask is None else result.mask[mask]).sum()/values.size),
                         LabelFile=f"labels-{len(rows)+1:04}.tif"))
        records.append(dict(**identity,Frame=f.frame,shape=list(raw.shape),segmentation=result.settings))
    report("Combining measurements",len(fields),len(fields))
    field_table=pd.DataFrame(rows)
    subject_keys=["Condition","AnimalName"]+(["Region"] if by_region else [])
    summary=field_table.groupby(subject_keys,sort=False,as_index=False).agg(
        Fields=("Image","size"),FieldsWithObjects=("ObjectMean","count"),
        MeanCount=("Count","mean"),MeanIntensity=("MeanIntensity","mean"),
        MeanObjectIntensity=("ObjectMean","mean"),MeanForegroundFraction=("ForegroundFraction","mean"))
    settings=dict(version=__version__,segmentation_version=segmentation.__version__,
                  detection=None if labels_only else detection,signal=signal,fields=records,centroid_roi=centroid_roi,
                  macro=macro.to_dict(resolved=True),aggregation="equal_field_means")
    run=ImagingResult(pd.concat(tables,ignore_index=True),field_table,summary,results,settings)
    if extended and "sphericity" in run.objects:
        # Keep the Counter+ means for each field separate from the subject summary.
        counter=[]
        for key,result in results.items():
            table=result.measurements
            names={"sphericity":"MeanSphericity","compactness":"MeanCompactness",
                   "elongation":"MeanElongation","feret_diameter_max":"MeanFeretDiameter",
                   "Voxels":"MeanVoxels","Mean":"MeanObjectIntensity","Max":"MeanMaxIntensity"}
            means={title:table[c].mean() for c,title in names.items() if c in table}
            means.update({"Mean "+c:table[c].mean() for c in table
                          if c.startswith(("Volume (","Area (","Surface (","Perimeter ("))})
            counter.append(dict(zip(IDENTITY,key),Count=result.count,**means,
                            DistanceUnit="µm" if result.calibration is not None else "px",
                            Signal=signal,Detection=None if labels_only else detection,
                            Threshold=result.settings.get("threshold"),
                            MinSize=None if labels_only else min_size,MaxSize=None if labels_only else max_size))
        run.tables["morphology"]=pd.DataFrame(counter)
    if measurements:
        from .analysis import analyze
        run=analyze(fields,run,**measurements)
    if extended:
        run.settings.setdefault("measurements",{})["extended"]=extended
    if inputs:
        run.settings.setdefault("measurements",{})["object_input"]=inputs
    if output is not None:
        run.export(output)
    return run

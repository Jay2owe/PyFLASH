"""Portable local projects. Arrays and JSON only. No pickle or executable steps."""
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

import numpy as np

from .fields import Field
from .macro import Macro
from .workflow import run_pipeline


def _array_bytes(a):
    buf = io.BytesIO()
    np.save(buf, a, allow_pickle=False)
    return buf.getvalue()


@dataclass
class Project:
    """In-memory fields, current detection workflow and optional reviewed labels."""
    fields: list
    settings: dict
    provenance: dict | None = None

    configuration: dict | None = None
    region_sets: dict | None = None
    intensity: dict | None = None
    landmarks: dict | None = None
    aggregation: dict | None = None
    selection: dict | None = None

    def object_scope(self):
        """Return one field per included image/region pair and the original image indices."""
        from dataclasses import replace
        from .intensity import region_fields
        names=(self.settings.get("measurements") or {}).get("object_regions")
        if names is None:
            return self.fields,list(range(len(self.fields)))
        if not isinstance(names,list) or not names or any(not isinstance(n,str) for n in names):
            raise ValueError("Select at least one saved region for object analysis.")
        if len(set(names))!=len(names):
            raise ValueError("Select each region only once.")
        fields,indices=[],[]
        for name,group in region_fields(self,names):
            for i,f in enumerate(group):
                if f is None:
                    continue
                if f.reviewed_regions:
                    if name not in f.reviewed_regions:
                        raise ValueError(f"No reviewed labels for {name} on {f.image}.")
                    f=replace(f,labels=f.reviewed_regions[name])
                fields.append(f)
                indices.append(i)
        return fields,indices

    def object_inputs(self):
        from dataclasses import replace
        fields,indices=self.object_scope()
        config=dict(self.configuration or {})
        if config.get("windows") is not None:
            config["windows"]=[config["windows"][i] for i in indices]
        return replace(self,fields=fields,configuration=config).scoped_fields(),indices,config.get("windows")

    def aggregate(self,result,options):
        from .aggregation import combine
        if not result.segmentation:
            return combine(result,self.scoped_fields(),options)
        fields,indices,_=self.object_inputs()
        sides=options.get("hemispheres")
        if options.get("granularity")=="hemisphere" and sides:
            options=dict(options,hemispheres=[sides[i] for i in indices])
        return combine(result,fields,options)

    def scoped_fields(self):
        """Intersect each region with its selected planes, retaining source coordinates."""
        from dataclasses import replace
        windows=(self.configuration or {}).get("windows")
        if windows is None:
            return self.fields
        if len(windows)!=len(self.fields):
            raise ValueError("Supply one slice range per image")
        fields=[]
        for f,(start,end) in zip(self.fields,windows):
            shape=next(iter(f.channels.values())).shape
            depth=shape[0] if len(shape)==3 else 1
            if type(start)!=int or type(end)!=int or not 1<=start<=end<=depth:
                raise ValueError(f"Invalid slice selection for {f.image}")
            if (start,end)==(1,depth):
                fields.append(f)
                continue
            mask=np.zeros(shape,bool)
            mask[start-1:end]=True
            if f.roi is not None:
                mask &= f.roi
            if not mask.any():
                raise ValueError(f"No region inside the selected slices for {f.image}")
            fields.append(replace(f,roi=mask))
        return fields

    def spectral_tables(self):
        """Return the last spectral preparation report, before region or slice selection."""
        import pandas as pd
        history=self.provenance
        while isinstance(history,dict):
            cfg=history.get("spectral")
            if cfg is not None:
                fields,objects=[],[]
                for record in cfg["results"]:
                    info=dict(Image=record["image"],AnimalName=record["subject"],
                              Condition=record["condition"],Region=record["region"],
                              Target=cfg["target"],Frame=record.get("frame",1))
                    fields.append({**info,**record["metrics"]})
                    objects.extend({**info,**score} for score in record["scores"])
                tables={"spectral_fields":pd.DataFrame(fields)}
                if objects:
                    tables["spectral_objects"]=pd.DataFrame(objects)
                return tables
            history=history.get("previous",history.get("before_review"))
        return {}

    def run(self, *, output=None):
        windows=(self.configuration or {}).get("windows")
        fields=self.fields
        only=self.settings.get("method")=="intensity"
        if self.intensity and only:
            from .intensity import measure_configured
            result=measure_configured(self)
        elif only:
            fields=self.scoped_fields()
            if self.settings.keys()-{"signal","z_range","method","macro"} or getattr(self.settings.get("macro"),"steps",()):
                raise ValueError("Raw intensity mode accepts only signal and z_range")
            from .analysis import intensity_only
            result=intensity_only(fields,self.settings["signal"],self.settings.get("z_range"))
        else:
            settings=self.settings.copy()
            if self.intensity:
                settings["measurements"]=dict(settings.get("measurements") or {},planes=False)
            fields,indices,windows=self.object_inputs()
            measurements=dict(settings.get("measurements") or {})
            names=measurements.pop("object_regions",None)
            if names and measurements.get("lines"):
                lines=measurements["lines"]
                def remap(paths):
                    return [paths[i] for i in indices]
                measurements["lines"]=({k:remap(v) for k,v in lines.items()}
                                       if isinstance(lines,dict) else remap(lines))
            settings["measurements"]=measurements
            result=run_pipeline(fields, **settings)
            if names:
                result.settings["object_regions"]=names
                if "Region" not in result.summary:
                    result.summary.insert(2,"Region",names[0])
            if self.intensity:
                from .intensity import measure_configured
                result=measure_configured(self,result)
        if self.configuration:
            result.settings["configuration"]=self.configuration
            if windows and not self.intensity and "planes" in result.tables:
                from .workflow import IDENTITY
                limits={f.key:r for f,r in zip(fields,windows)}
                table=result.tables["planes"]
                def included(row):
                    start,end=limits[tuple(row[:-1])]
                    return start<=row[-1]<=end
                keep=[included(row) for row in table[[*IDENTITY,"z"]].itertuples(index=False,name=None)]
                result.tables["planes"]=table.loc[keep].reset_index(drop=True)
        if self.aggregation:
            result=self.aggregate(result,self.aggregation)
        if self.provenance is not None:
            result.settings["before_review"]=self.provenance
            result.tables.update(self.spectral_tables())
        if output is not None:
            result.export(output)
        return result

    def review(self, results, edits=None):
        """Freeze all object IDs with optional manual replacements by field key."""
        from dataclasses import replace
        edits = {} if edits is None else edits
        fields,indices=self.object_scope()
        if {f.key for f in fields} != set(results.segmentation) or set(edits)-set(results.segmentation):
            raise ValueError("Labels and field identities do not agree")
        by_image=[{} for _ in self.fields]
        for f,i in zip(fields,indices):
            by_image[i][f.region]=edits.get(f.key,results.segmentation[f.key].labels).copy()
        if (self.settings.get("measurements") or {}).get("object_regions"):
            reviewed=[replace(f,reviewed_regions=labels) for f,labels in zip(self.fields,by_image)]
        else:
            reviewed=[replace(f,labels=labels[f.region]) for f,labels in zip(self.fields,by_image)]
        return Project(reviewed,dict(signal=self.settings.get("signal","Signal"),method="labels",
                        detection=self.settings.get("detection",results.settings.get("detection") or next(iter(self.fields[0].channels))),
                        centroid_roi=self.settings.get("centroid_roi",False),
                        measurements=self.settings.get("measurements")),results.settings,self.configuration,self.region_sets,self.intensity,self.landmarks,self.aggregation,self.selection)

    def save(self, path):
        """Save a new self-contained project including fields, regions and reviewed labels."""
        from PyFLASH import __version__
        dest = Path(path)
        if not self.fields:
            raise ValueError("Cannot save an empty project")
        if dest.exists():
            raise FileExistsError(dest)
        settings=self.settings.copy()
        macro=settings.pop("macro",None)
        records=[]
        meta=dict(schema="pyflash-images/1", version=__version__, settings=settings, fields=records, provenance=self.provenance, configuration=self.configuration, region_sets=self.region_sets, intensity=self.intensity, landmarks=self.landmarks, aggregation=self.aggregation,
                  macro=(macro if macro is not None else Macro()).to_dict(resolved=True))
        if self.selection is not None:
            meta["selection"]=self.selection
        dest.parent.mkdir(exist_ok=True,parents=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            file = Path(tmp)/"snapshot.zip"
            with zipfile.ZipFile(file,"w",compression=zipfile.ZIP_DEFLATED,allowZip64=True) as archive:
                def store(name, a):
                    if a is None:
                        return None
                    raw = _array_bytes(a)
                    archive.writestr(name,raw)
                    return {"path": name,"sha256":hashlib.sha256(raw).hexdigest()}
                for i,f in enumerate(self.fields):
                    records.append(dict(image=f.image,frame=f.frame,subject=f.subject,condition=f.condition,
                        region=f.region,anatomy=f.anatomy,spacing_um=f.spacing_um,
                        condition_axes=dict(f.condition_axes),hemisphere=f.hemisphere,notes=f.notes,
                        channels={name:store(f"{i}/c{j}.npy",a) for j,(name,a) in enumerate(f.channels.items())},
                        reviewed_regions={name:store(f"{i}/review-{j}.npy",a)
                                          for j,(name,a) in enumerate(f.reviewed_regions.items())},
                        labels=store(f"{i}/labels.npy",f.labels),roi=store(f"{i}/roi.npy",f.roi)))
                archive.writestr("project.json",json.dumps(meta,allow_nan=False,indent=2))
            # Publish only complete archives. Refuse to overwrite a concurrent save.
            with file.open("rb") as src,dest.open("xb") as target:
                import shutil
                shutil.copyfileobj(src,target)
        return dest

    @classmethod
    def load(cls,path):
        from PyFLASH.image_io import _observe_read
        _observe_read(path)
        with zipfile.ZipFile(path) as archive:
            meta=json.loads(archive.read("project.json"))
            if meta.get("schema")!="pyflash-images/1":
                raise ValueError("Unknown project format")
            settings=meta["settings"]
            if settings.keys()-{"detection","signal","threshold","method","min_size","max_size",
                                "exclude_xy_edges","connectivity","measurements","z_range","model_options","centroid_roi"}:
                raise ValueError("Unknown project settings")
            settings["macro"]=Macro.from_dict(meta["macro"])
            def read(ref):
                if ref is None:
                    return None
                raw=archive.read(ref["path"])
                if hashlib.sha256(raw).hexdigest()!=ref["sha256"]:
                    raise ValueError("Array checksum mismatch")
                return np.load(io.BytesIO(raw),allow_pickle=False)
            fields=[]
            for record in meta["fields"]:
                channels={name:read(ref) for name,ref in record.pop("channels").items()}
                reviewed={name:read(ref) for name,ref in record.pop("reviewed_regions",{}).items()}
                fields.append(Field(channels=channels,reviewed_regions=reviewed,labels=read(record.pop("labels")),
                                    roi=read(record.pop("roi")),**record))
            return cls(fields,settings,meta.get("provenance"),meta.get("configuration"),meta.get("region_sets"),meta.get("intensity"),meta.get("landmarks"),meta.get("aggregation"),meta.get("selection"))

    @staticmethod
    def replay_script(path):
        """Return a script which recreates results from the supplied snapshot."""
        return ("from PyFLASH.imaging import Project\n\n"
                f"project = Project.load({os.fspath(path)!r})\n"
                "result = project.run()\nprint(result.summary)\n")

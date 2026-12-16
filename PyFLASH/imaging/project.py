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

    def run(self, *, output=None):
        if self.settings.get("method")=="intensity":
            if self.settings.keys()-{"signal","z_range","method","macro"} or getattr(self.settings.get("macro"),"steps",()):
                raise ValueError("Raw intensity mode accepts only signal and z_range")
            from .analysis import intensity_only
            result=intensity_only(self.fields,self.settings["signal"],self.settings.get("z_range"))
        else:
            result=run_pipeline(self.fields, **self.settings)
        if self.provenance is not None:
            result.settings["before_review"]=self.provenance
        if output is not None:
            result.export(output)
        return result

    def review(self, results, edits=None):
        """Freeze all object IDs with optional manual replacements by field key."""
        from dataclasses import replace
        edits = {} if edits is None else edits
        if {f.key for f in self.fields} != set(results.segmentation) or set(edits)-set(results.segmentation):
            raise ValueError("Labels and field identities do not agree")
        return Project([replace(f,labels=edits.get(f.key,results.segmentation[f.key].labels).copy())
                        for f in self.fields],dict(signal=self.settings.get("signal","Signal"),method="labels",
                        detection=self.settings.get("detection",results.settings.get("detection") or next(iter(self.fields[0].channels))),
                        measurements=self.settings.get("measurements")),results.settings)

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
        meta=dict(schema="pyflash-images/1", version=__version__, settings=settings, fields=records, provenance=self.provenance,
                  macro=(macro if macro is not None else Macro()).to_dict(resolved=True))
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
                        region=f.region,spacing_um=f.spacing_um,
                        channels={name:store(f"{i}/c{j}.npy",a) for j,(name,a) in enumerate(f.channels.items())},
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
                                "exclude_xy_edges","connectivity","measurements","z_range","model_options"}:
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
                fields.append(Field(channels=channels,labels=read(record.pop("labels")),
                                    roi=read(record.pop("roi")),**record))
            return cls(fields,settings,meta.get("provenance"))

    @staticmethod
    def replay_script(path):
        """Return a script which recreates results from the supplied snapshot."""
        return ("from PyFLASH.imaging import Project\n\n"
                f"project = Project.load({os.fspath(path)!r})\n"
                "result = project.run()\nprint(result.summary)\n")

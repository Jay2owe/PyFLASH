"""Spectral presets, subject assignments and export of a new run."""
import csv
import json
from pathlib import Path
import re

from . import spectral as sp


ROLES = dict(bleed="bleedThroughChannelIndexes",auto="autofluorescenceChannelIndexes",
             excluded="excludedChannelIndexes")
METRIC_IDS = dict(zip(sp.METRICS,("positive_volume","object_count","quiet_pool_p999",
                                  "quiet_pool_p9999","target_to_contaminant_ratio")))
AF = dict(quiet_target_percentile="af_quiet_percentile")
LOCAL = dict(AF,window_radius="af_window_radius")
PARAMS = {
    sp.LINEAR:dict(weight_scale="strength",fit_percentile="fit_percentile"),
    sp.SIZE:dict(min_size_voxels="size_min",max_size_voxels="size_max"),
    sp.THRESHOLD:dict(threshold_percentile="mask_percentile"),
    sp.GLOBAL:AF, sp.LOCAL:dict(LOCAL,write_parameter_map="write_maps",min_window_fit_pixels="min_local_fit_pixels"),
    sp.FULL:dict(LOCAL,source_quiet_percentile="source_quiet_percentile",source_bright_percentile="source_bright_percentile",
                 min_local_fit_pixels="min_local_fit_pixels",min_bleed_fit_pixels="min_bleed_fit_pixels",write_parameter_maps="write_maps"),
    sp.ENVELOPE:dict(dominant_contaminant_percentile="dominant_percentile",envelope_percentile="envelope_percentile",
                     bin_count="bin_count",min_bin_pixels="min_bin_pixels"),
    sp.ROC:dict(metric="metric",allowed_false_positive_rate="roc_fpr",threshold_min="threshold_min",
                threshold_max="threshold_max",threshold_step="threshold_step",target_min_threshold="target_min_threshold")
}


def infer(subject):
    text = subject.strip()
    for m in re.finditer(r"\d+",text):
        a,b = text[:m.start()],text[m.end():]
        if any(c.isalpha() for c in a) and (not b or b.lstrip("-_")[:1].isalpha()):
            sep = a[-1] if a[-1] in "-_" else b[:1] if b[:1] in "-_" else ""
            return a.rstrip("-_")+(sep+b.lstrip("-_") if b else "")
    return re.match(r"[^\W\d_]+(?:[-_][^\W\d_]*)*",text).group() if text[:1].isalpha() else text


def assignments(path,fields):
    mapping = {}
    with Path(path).open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            row = {k.strip().casefold():(v or "").strip() for k,v in row.items() if k}
            subject = row.get("animalname") or row.get("animal") or row.get("subject")
            if not subject or not row.get("condition"):
                raise ValueError("Include AnimalName and Condition columns in the CSV.")
            if mapping.setdefault(subject,row["condition"])!=row["condition"]:
                raise ValueError(f"Conflicting assignments for {subject}.")
    if any(f.subject not in mapping for f in fields):
        raise ValueError("Assign every subject in the conditions file.")
    return [mapping[f.subject] for f in fields]


def preset(cfg,names,title):
    payload = dict(name=title,libraryVersion="1",goal=sp.GOAL_KEYS[cfg["goal"]],
                   targetChannelIndex=names.index(cfg["target"]),controlConditionNames=cfg["controls"],
                   experimentalConditionNames=cfg["experimental"],correctionPresetId="custom",
                   expertMode=cfg["expert"],correctionFeatureIds=cfg["stack"],featureSettings={},
                   pyflashChannels=names,pyflashConditions=cfg["conditions"])
    for k,key in ROLES.items():
        payload[key] = [names.index(c) for c in cfg[k]]
    for key in cfg["stack"]:
        options = {}
        for name,k in PARAMS.get(key,{}).items():
            v = cfg[k]
            options[name] = METRIC_IDS[v] if k=="metric" else str(v).lower()
        if options:
            payload["featureSettings"][key] = options
    return payload


def saved_settings(root):
    """Discover existing project files without creating a FLASH workspace."""
    if not root:
        return {}
    flash = Path(root)/"FLASH"
    folder = flash/".settings"/"Presets"/"Spectral Decontamination"
    runs = flash/"Results"/"Run Records"/"runs"
    files = {f"Project preset - {p.stem}":p for p in sorted(folder.glob("*.json"))}
    for path in sorted(runs.glob("*_SpectralDecontaminationAnalysis_*.jsonl"),reverse=True):
        files["Run - "+path.stem.replace("_SpectralDecontaminationAnalysis_"," - ")] = path
    return files


def read_settings(path,fields):
    path = Path(path)
    if path.suffix.lower()!=".jsonl":
        return load_preset(json.loads(path.read_text(encoding="utf-8-sig")),fields)
    latest = None
    with path.open(encoding="utf-8-sig") as file:
        for line in file:
            try:
                snapshot = json.loads(line)
            except ValueError:
                continue
            if isinstance(snapshot,dict) and snapshot.get("parameters"):
                latest = snapshot
    return load_preset(latest,fields)


def load_preset(data,fields):
    if not isinstance(data,dict):
        raise ValueError("Select a spectral preset or run record.")
    if "parameters" in data:
        if data.get("analysis")!="SpectralDecontaminationAnalysis":
            raise ValueError("Select a spectral decontamination run.")
        data = data["parameters"]

    cfg = sp.defaults(fields)
    channels = list(fields[0].channels)
    names = data.get("pyflashChannels",channels)
    if not isinstance(names,list) or not all(isinstance(n,str) for n in names):
        raise ValueError("Invalid channel list.")
    def channel(index):
        if type(index)!=int or not 0<=index<len(names) or names[index] not in channels:
            raise ValueError("Preset channels do not match the open project.")
        return names[index]
    cfg["target"] = channel(data["targetChannelIndex"])
    for k,key in ROLES.items():
        cfg[k] = [channel(i) for i in data[key]]
    cfg["goal"] = {v:k for k,v in sp.GOAL_KEYS.items()}[data["goal"]]
    cfg["expert"] = bool(data.get("expertMode"))
    cfg["stack"] = list(data["correctionFeatureIds"])
    if set(cfg["stack"])-sp.FEATURES.keys():
        raise ValueError("Unsupported correction feature.")
    for feature,params in data.get("featureSettings",{}).items():
        for name,value in params.items():
            if name=="threshold_mode" and value=="percentile":
                continue
            if name not in PARAMS.get(feature,{}):
                raise ValueError(f"Unsupported preset parameter {name}.")
            k = PARAMS[feature][name]
            if k=="metric":
                cfg[k] = {v:k for k,v in METRIC_IDS.items()}[value]
            elif type(cfg[k]) is bool:
                cfg[k] = str(value).lower()=="true"
            else:
                cfg[k] = type(cfg[k])(value)
    conditions = data.get("pyflashConditions",[])
    if isinstance(conditions,list) and len(conditions)==len(fields) and all(isinstance(c,str) for c in conditions):
        cfg["conditions"] = conditions
    if data.get("controlConditionNames"):
        cfg["controls"] = list(data["controlConditionNames"])
        cfg["experimental"] = list(data["experimentalConditionNames"])
    if not all(isinstance(c,str) for c in cfg["controls"]+cfg["experimental"]):
        raise ValueError("Invalid condition names.")
    return cfg


def export_run(path,states,settings):
    from tifffile import imwrite
    path = Path(path)
    path.mkdir(exist_ok=False)
    payload = preset(settings,list(states[0].source.channels),path.name)
    (path/"spectral.json").write_text(json.dumps(payload,indent=2),encoding="utf8")
    (path/"results.json").write_text(json.dumps(settings,indent=2,allow_nan=False),encoding="utf8")
    metrics,scores = [],[]
    for i,(s,record) in enumerate(zip(states,settings["results"]),1):
        row = {k:v for k,v in record.items() if k not in ("metrics","scores")}
        row["field"] = i
        metrics.append({**row,**s.metrics})
        scores.extend({**row,**r} for r in s.scores)
        maps = dict(s.maps)
        if settings["goal"]=="image":
            maps["cleaned"] = s.corrected
        elif settings["goal"]=="mask":
            maps["mask"] = s.mask.astype("uint8")*255
        for key,a in maps.items():
            imwrite(path/f"{i:04d}-{key}.tif",a,photometric="minisblack",
                    metadata={"axes":"ZYX" if a.ndim==3 else "YX"})
    for filename,rows in (("metrics.csv",metrics),("objects.csv",scores)):
        if rows:
            with (path/filename).open("w",encoding="utf8",newline="") as file:
                writer = csv.DictWriter(file,fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)

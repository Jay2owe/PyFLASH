"""Spectral Decontamination setup, correction stacks, previews and field results."""
from dataclasses import dataclass, field, replace
import numpy as np

from . import spectral_models as model


GOALS = {"image":"Cleaned image", "mask":"Cleaned mask", "score":"Score objects", "measure":"Measure only"}
GOAL_KEYS = dict(zip(GOALS, ("create_cleaned_image","create_cleaned_mask","score_existing_objects",
                             "measure_cleaned_signal_only")))
SAT = "saturation_exclusion"
LINEAR = "linear_unmixing"
THRESHOLD = "threshold_corrected_target"
SIZE = "size_filter"
GLOBAL = "global_ratio_correction"
LOCAL = "local_k_correction"
GATE = "quiet_channel_gate"
HARD = "hard_veto"
CORR = "local_correlation_veto"
ROC = "roc_threshold_search"
FULL = "full_forward_model"
ENVELOPE = "envelope_correction"
VETO = "veto_masks"
FEATURES = {SAT:"Saturation exclusion", LINEAR:"Linear unmixing", THRESHOLD:"Threshold corrected target",
            SIZE:"Size filter", GLOBAL:"Global ratio correction", LOCAL:"Local k correction",
            GATE:"Quiet channel gate", HARD:"Hard veto", CORR:"Local correlation veto",
            ROC:"ROC threshold search", FULL:"Full forward model", ENVELOPE:"Envelope correction",
            VETO:"Veto masks"}
PRESETS = {"Basic":[LINEAR,THRESHOLD,SIZE], "Autofluorescence":[LOCAL,GATE,CORR,VETO,SIZE],
           "Bleed-through":[LINEAR,GATE,SIZE], "ROC threshold search":[LINEAR,ROC,SIZE],
           "Expert":[FULL,THRESHOLD,SIZE]}
STOCK = {
    "Bleed-through removal (standard)":("image",[SAT,LINEAR,THRESHOLD,SIZE]),
    "Broad autofluorescence (global)":("mask",[SAT,GLOBAL,THRESHOLD,SIZE]),
    "Combined correction (aggressive forward model)":("image",[SAT,FULL,THRESHOLD,SIZE]),
    "Combined correction (standard)":("image",[SAT,LINEAR,THRESHOLD,SIZE]),
    "Control-calibrated mask (ROC)":("mask",[SAT,GLOBAL,ROC,SIZE]),
    "Patchy autofluorescence (local)":("mask",[SAT,LOCAL,CORR,THRESHOLD,VETO,SIZE]),
    "Score existing 3D objects":("score",[])}
METRICS = ("Positive volume","Object count","P99.9 target signal in quiet pool",
           "P99.99 target signal in quiet pool","Target-to-contaminant ratio")
IMAGE = {LINEAR,GLOBAL,LOCAL,FULL}
MASK = {THRESHOLD,GATE,ROC}


def defaults(fields, target=None):
    fields = list(fields)
    if not fields:
        raise ValueError("Open a field before spectral decontamination.")
    channels = list(fields[0].channels)
    conditions = [f.condition for f in fields]
    unique = list(dict.fromkeys(conditions))
    return dict(goal="image",target=target or channels[0],bleed=[],auto=[],excluded=[],
                conditions=conditions,controls=unique[:1],experimental=unique[1:],
                expert=False,stack=[],strength=1.,fit_percentile=50.,af_quiet_percentile=85.,
                af_window_radius=2,min_local_fit_pixels=9,source_quiet_percentile=85.,
                source_bright_percentile=90.,min_bleed_fit_pixels=12,write_maps=False,
                dominant_percentile=90.,envelope_percentile=98.,bin_count=16,min_bin_pixels=8,
                mask_percentile=90.,size_min=1,size_max=0,metric=METRICS[0],roc_fpr=.05,
                threshold_min=0.,threshold_max=65535.,threshold_step=512.,target_min_threshold=1.)


def available(cfg, prefix):
    used = set(prefix)
    corrected, mask = bool(used & IMAGE), bool(used & MASK)
    result = []
    for key in FEATURES:
        if key in used or (key in (FULL,ENVELOPE) and not cfg["expert"]):
            continue
        if key in MASK and mask and not cfg["expert"]:
            continue
        if key in MASK | {CORR,ENVELOPE} and not corrected:
            continue
        if key in (SIZE,VETO) and not mask:
            continue
        if key == VETO and not used & {HARD,CORR}:
            continue
        if key in (GLOBAL,LOCAL,FULL,CORR) and not cfg["auto"]:
            continue
        if key == FULL and not cfg["bleed"]:
            continue
        if key in (LINEAR,GATE,HARD,ENVELOPE) and not (cfg["bleed"] or cfg["auto"]):
            continue
        if key == ROC and not (cfg["controls"] and cfg["experimental"]):
            continue
        result.append(key)
    return result


def recommended(cfg):
    if cfg["bleed"] and cfg["auto"]:
        return "Basic"
    if cfg["auto"]:
        return "Autofluorescence"
    return "Bleed-through" if cfg["bleed"] else "Custom"


def validate(fields, cfg, stage=2):
    target = cfg["target"]
    contaminants = set(cfg["bleed"]+cfg["auto"])
    selected = contaminants | set(cfg["excluded"]) | {target}
    if not all(selected <= f.channels.keys() for f in fields):
        raise ValueError("Select channels present in every field.")
    if target in contaminants or (contaminants | {target}) & set(cfg["excluded"]):
        raise ValueError("Keep the target and excluded channels separate from contaminants.")
    if cfg["goal"] == "score":
        if not all(f.labels is not None for f in fields):
            raise ValueError("Scoring requires existing object labels for every field.")
    elif not contaminants:
        raise ValueError("Select a bleed-through or autofluorescence channel.")
    if stage == 0:
        return
    conditions = set(cfg["conditions"])
    controls, experimental = set(cfg["controls"]), set(cfg["experimental"])
    if len(cfg["conditions"])!=len(fields) or any(not c.strip() for c in conditions):
        raise ValueError("Assign a condition to every field.")
    if not controls or (len(conditions)>1 and not experimental):
        raise ValueError("Select a control and, for multiple conditions, an experimental condition.")
    if controls & experimental or not (controls | experimental) <= conditions:
        raise ValueError("Choose distinct control and experimental conditions.")
    if stage == 1:
        return
    stack = cfg["stack"]
    for index, key in enumerate(stack):
        if key not in available(cfg,stack[:index]):
            raise ValueError(f"Feature {index+1} is unavailable for these channels or this feature order.")
    if cfg["goal"] in ("image","measure") and not IMAGE.intersection(stack):
        raise ValueError("Add a feature that produces a corrected image.")
    if cfg["goal"] == "mask" and not MASK.intersection(stack):
        raise ValueError("Add a feature that creates a mask.")
    if cfg["size_max"] and cfg["size_max"] < cfg["size_min"]:
        raise ValueError("Maximum size must be zero or at least the minimum.")
    if cfg["metric"] not in METRICS or cfg["goal"] not in GOALS:
        raise ValueError("Choose a supported goal and calibration metric.")
    for k,v in cfg.items():
        if isinstance(v,(int,float)) and (not np.isfinite(v) or v<0):
            raise ValueError(f"Invalid value for {k}.")
        if k.endswith("percentile") and v>100:
            raise ValueError("Percentiles must be in the range 0 to 100.")
    if cfg["bin_count"]<4 or cfg["min_bin_pixels"]<2 or cfg["min_local_fit_pixels"]<1 or cfg["min_bleed_fit_pixels"]<1:
        raise ValueError("Choose at least four bins, two pixels per bin and positive fit counts.")
    if cfg["roc_fpr"]>1 or cfg["size_min"]<1 or cfg["af_window_radius"]<1:
        raise ValueError("Check the false-positive rate, minimum size and local window radius.")


@dataclass
class State:
    source: object
    condition: str
    target: np.ndarray
    bleed: list
    auto: list
    contaminants: list
    corrected: np.ndarray = None
    mask: np.ndarray = None
    veto: np.ndarray = None
    metrics: dict = field(default_factory=dict)
    maps: dict = field(default_factory=dict)
    scores: list = field(default_factory=list)


def _start(f, cfg, condition):
    channels = {}
    for name in [cfg["target"],*cfg["bleed"],*cfg["auto"]]:
        a = f.channels[name]
        if np.min(a)<0 or np.max(a)>65535 or (a.dtype.kind=="f" and not np.equal(a,np.floor(a)).all()):
            raise ValueError(f"{name} needs whole detector values from 0 to 65535. No rescaling was applied.")
        channels[name] = a.astype(np.uint16,copy=False)
    return State(f,condition,channels[cfg["target"]],[channels[k] for k in cfg["bleed"]],
                 [channels[k] for k in cfg["auto"]],list(channels.values())[1:])


def _apply(s, key, cfg, calibration):
    raw = s.target
    if key == SAT:
        all_sources = [raw,*s.contaminants]
        s.metrics["saturated_fraction"] = float(np.mean([np.mean(a==65535) for a in all_sources]))
    elif key == LINEAR:
        quiet = raw<=model.percentile(raw,cfg["fit_percentile"])
        weights = model.fit(raw,s.contaminants,quiet,strict=True)*cfg["strength"]
        s.corrected = model.subtract(raw,s.contaminants,weights)
        s.metrics["weights"] = weights.tolist()
    elif key in (FULL,GLOBAL,LOCAL):
        if key==FULL:
            s.corrected,coeff,maps,weights,n = model.forward_model(raw,s.auto,s.bleed,cfg)
            s.metrics.update(bleed_fit_pixels=n,bleed_weights=weights.tolist())
        else:
            s.corrected,coeff,maps = model.correct_af(raw,s.auto,cfg,key==LOCAL)
        s.metrics["autofluorescence_weights"] = coeff.tolist()
        if cfg["write_maps"]:
            for index,values in enumerate(maps,1):
                s.maps[f"af-{index}"] = values.astype(np.float32)
    elif key == ENVELOPE:
        s.corrected = model.envelope(s.corrected,s.contaminants,cfg)
    elif key in (THRESHOLD,GATE):
        threshold = model.percentile(s.corrected, cfg["mask_percentile"] if key==THRESHOLD else 90)
        s.metrics["threshold"] = threshold
        s.mask = s.corrected>=threshold
        if key == GATE:
            for source in s.contaminants:
                s.mask &= source<=np.median(source)
    elif key in (HARD,CORR):
        veto = (model.correlations(s.corrected,s.auto)>=.6 if key==CORR else
                np.logical_or.reduce([a>=model.percentile(a,99) for a in s.contaminants]))
        s.veto = veto if s.veto is None else s.veto | veto
    elif key == VETO:
        s.mask &= ~s.veto
    elif key == SIZE:
        s.mask = model.size_filter(s.mask,cfg["size_min"],cfg["size_max"])
    elif key == ROC:
        s.metrics.update(calibration)
        if cfg["metric"]=="Target-to-contaminant ratio":
            ratio = s.corrected / np.maximum(1,np.maximum.reduce(s.contaminants))
            s.mask = (s.corrected>=cfg['target_min_threshold'])&(ratio>=calibration["threshold"])
        else:
            s.mask = s.corrected>=calibration["threshold"]


def _score(s):
    def overlap(images):
        if not images:
            return np.zeros_like(s.target,bool)
        return np.logical_or.reduce([(a>0)&(a>=model.percentile(a,99)) for a in images])
    bleed, auto = overlap(s.bleed), overlap(s.auto)
    kept = np.zeros_like(s.source.labels)
    ids,first = np.unique(s.source.labels,return_index=True)
    for label in ids[np.argsort(first)]:
        if label == 0:
            continue
        mask = s.source.labels==label
        avg = float(s.target[mask].mean())
        peak = model.percentile(s.target[mask],99)
        def maximum(sources):
            return max((float(a[mask].mean()) for a in sources),default=None)
        highest = maximum(s.contaminants)
        bmax,amax = maximum(s.bleed),maximum(s.auto)
        ratio = avg/max(1,highest) if highest is not None else None
        b,a = float(bleed[mask].mean()),float(auto[mask].mean())
        corrected = float(s.corrected[mask].mean()) if s.corrected is not None else None
        retention = corrected/max(1,avg) if corrected is not None and avg>0 else None
        flags = []
        if ratio is not None and ratio<1:
            flags.append("low_target_to_contaminant_ratio")
        if b>=.5:
            flags.append("high_bleed_through_overlap")
        if a>=.5:
            flags.append("high_autofluorescence_overlap")
        if retention is not None and retention<.25:
            flags.append("low_corrected_target_retention")
        score = max(b,a,0 if ratio is None else 1-ratio,0 if retention is None else 1-retention/.25)
        if not flags:
            kept[mask] = label
        s.scores.append(dict(Label=int(label),Voxels=int(mask.sum()),TargetMean=avg,TargetP99=peak,
                             MaxContaminantMean=highest,MaxBleedThroughMean=bmax,MaxAutofluorescenceMean=amax,
                             TargetToBleedThroughRatio=None if bmax is None else avg/max(1,bmax),
                             TargetToAutofluorescenceRatio=None if amax is None else avg/max(1,amax),
                             BrightTailScore=max(0,(peak-avg)/max(1,avg)),
                             CorrectedP99=None if corrected is None else model.percentile(s.corrected[mask],99),
                             TargetToContaminantRatio=ratio,HighBleedOverlap=b,HighAutofluorescenceOverlap=a,
                             CorrectedMean=corrected,Retention=retention,Score=score,Keep=not flags,
                             Reasons=";".join(flags)))
    s.maps["cleaned-objects"] = kept
    s.metrics.update(objects_kept=sum(r["Keep"] for r in s.scores),objects_total=len(s.scores))


def run_spectral(fields, settings, *, cancel=None):
    """Apply a single ordered stack. Calibrate threshold searches across the selected fields."""
    cfg = {**defaults(fields),**settings}
    validate(fields,cfg)
    def check_cancel():
        if cancel and cancel():
            raise InterruptedError("Cancelled")
    states = []
    for f,c in zip(fields,cfg["conditions"]):
        check_cancel()
        states.append(_start(f,cfg,c))
    for key in cfg["stack"]:
        calibration = model.roc_threshold(states,cfg) if key==ROC else None
        for s in states:
            check_cancel()
            _apply(s,key,cfg,calibration)
    for s in states:
        check_cancel()
        if cfg["goal"]=="score":
            _score(s)
        cleaned = s.target if s.corrected is None else s.corrected
        s.metrics.update(raw_mean=float(s.target.mean()),corrected_mean=float(cleaned.mean()),
                         corrected_sum=float(cleaned.sum()),positive_fraction=float(
                             s.mask.mean() if s.mask is not None else (cleaned>0).mean()))
    return states


def prepare(states, cfg):
    """Keep original channels, labels and condition assignments in the PyFLASH field."""
    suffix = {"image":" cleaned","mask":" cleaned mask"}.get(cfg["goal"])
    output = cfg["target"] + suffix if suffix else ""
    if output and any(output in s.source.channels for s in states):
        raise ValueError(f"{output} already exists. Use the original fields.")
    results, records = [], []
    for s in states:
        channels = dict(s.source.channels)
        if output:
            channels[output] = s.corrected if cfg["goal"]=="image" else s.mask.astype(np.uint8)*255
        results.append(replace(s.source,channels=channels))
        records.append(dict(image=s.source.image,subject=s.source.subject,condition=s.condition,
                            region=s.source.region,frame=s.source.frame,metrics=s.metrics,scores=s.scores))
    return results,dict(cfg,output=output,results=records)


def preview_groups(states,cfg):
    for name in cfg["controls"]+cfg["experimental"]:
        group = [s for s in states if s.condition==name]
        if not group:
            continue
        scores = [(model.percentile(s.target,99),
                   max((model.percentile(a,99) for a in s.auto),default=0.),
                   max((model.percentile(a,99) for a in s.bleed),default=0.)) for s in group]
        risk = [sum(row) for row in scores]
        median = np.median(risk)
        indices = range(len(group))
        chosen = sorted(indices,key=lambda i:abs(risk[i]-median))[:2]
        control = name in cfg["controls"]
        chosen.append(max(indices,key=lambda i:scores[i][0 if control else 1]))
        if cfg["bleed"]:
            chosen.append(max(indices,key=lambda i:scores[i][2]))
        yield name+(" (control)" if control else " (experimental)"),[group[i] for i in dict.fromkeys(chosen)]

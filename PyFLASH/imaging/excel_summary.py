"""Create new FLASH Excel workbooks from the reviewed animal-level results."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import uuid

import numpy as np
import pandas as pd


def _preset(name, description, sheets, detail, highlight, headers, stars):
    return dict(name=name, description=description, libraryVersion="1",
                includeExperimentalConditionsSheet="C" in sheets,
                includeDataSummarySheet="D" in sheets, includePerMetricSheets="M" in sheets,
                includeStatisticsSheet="S" in sheets, includeMethodsAppendix="A" in sheets,
                significanceHighlight=highlight, headerStyle=headers, significanceStars=stars,
                metricSheetDetail=detail, includeTextureFeatures=False)


PRESETS = (
    _preset('Exploratory (default - all sheets, raw values)',
            'All sheets; per-metric sheets show raw values; yellow highlight for p < 0.05. Matches legacy output.',
            'CDMS', 'raw_values', 'yellow', 'standard', False),
    _preset('Supervisor review (conditions + statistics only)',
            'Trim per-metric sheets; keep significance-highlighted stats for a quick PI read-through.',
            'CS', 'raw_values', 'yellow', 'standard', True),
    _preset('Figure-ready supplement',
            'Per-metric sheets show summary statistics only (n, mean, SEM, median, IQR; not for pasting into Prism), figure-ready headers, p-gradient highlight, significance stars column.',
            'CMS', 'summary_statistics', 'p_gradient', 'figure_ready', True),
    _preset('Collaborator handoff (raw, no stats)',
            'Per-metric raw values plus data summary, no statistics sheet. Share raw numbers without implying any conclusions.',
            'CDM', 'raw_values', 'off', 'standard', False),
    _preset('Methods supplement (macros + data summary)',
            'Methods appendix on; data summary prominent. Suitable for the methods section of a manuscript.',
            'CDA', 'raw_values', 'off', 'standard', False),
    _preset('Minimal (metric sheets only)',
            'Skip conditions, data summary, and statistics sheets. Just the per-metric data tables.',
            'M', 'raw_values', 'off', 'standard', False),
    _preset('Archive (everything + methods + gradient)',
            'Every sheet; per-metric raw values from A1 (paste straight into GraphPad Prism) with summary statistics beside them; methods appendix on; figure-ready headers; p-gradient; significance stars.',
            'CDMSA', 'both', 'p_gradient', 'figure_ready', True),
)

# FLASH ExcelNameMap column templates.
_OBJECTS = ("Using 3D Object Counter, confocal image stacks were segmented "
            "into individual 3D objects based on a threshold.\n")
_COLOC = ("Using 3D MultiColoc, the co-occurence colocalization between "
          "segmented <ab> and <ab2> objects was then quantified.\n")
_NAMES = (
    ('<ab>_Pearson_t_<ab2>Mean', '<ab>-<ab2> Costes Pearson',
     'For each <ab>/<ab2> channel pair, Pearson correlation was recomputed only on voxels above the Costes auto-thresholds.'),
    ('<ab>_Pearson_<ab2>Mean', '<ab>-<ab2> Pearson r',
     'For each <ab>/<ab2> channel pair, raw Pearson correlation was computed across the analysis volume.'),
    ('<ab>_Manders_M1_<ab2>Mean', '<ab> Manders M1 vs <ab2>',
     'For each <ab>/<ab2> channel pair, Manders M1 measured the fraction of <ab> signal colocated with Costes-thresholded <ab2> signal.'),
    ('<ab>_Manders_M2_<ab2>Mean', '<ab2> Manders M2 vs <ab>',
     'For each <ab>/<ab2> channel pair, Manders M2 measured the fraction of <ab2> signal colocated with Costes-thresholded <ab> signal.'),
    ('<ab>_Costes_Ta_<ab2>Mean', '<ab>-<ab2> Costes Ta',
     'The Costes auto-threshold for the <ab> channel in each <ab>/<ab2> channel pair.'),
    ('<ab>_Costes_Tb_<ab2>Mean', '<ab>-<ab2> Costes Tb',
     'The Costes auto-threshold for the <ab2> channel in each <ab>/<ab2> channel pair.'),
    ('<ab>_Costes_p_<ab2>Mean', '<ab>-<ab2> Costes p',
     'The Costes randomization p-value for the <ab>/<ab2> channel pair. FLASH shuffles 3-pixel blocks with an explicit per-image, per-channel, per-mode child seed derived from the configured base seed, then applies the matching 3-pixel Gaussian smoothing. The effective seed is recorded with each spatial result.'),
    ('<ab>_VolColocCount<ab2>%', '% <ab2>+<ab> per <ab>',
     _OBJECTS + _COLOC + 'The % of segmented <ab> objects with a greater than 30% overlap by <ab2> objects was then quantified.'),
    ('<ab>_VolColocCount<ab2>', '<ab2>+<ab> Count',
     _OBJECTS + _COLOC + 'The number of segmented <ab> objects with a greater than 30% overlap by <ab2> objects was then quantified.'),
    ('<ab>_VolColoc<ab2>Mean', '<ab2> Overlap per <ab>',
     _OBJECTS + _COLOC + 'The mean % voxel overlap of each segmented <ab> object by <ab2> was then quantified.'),
    ('<ab>_DistToClosest_<ab2>Mean', '<ab> Mean Nearest <ab2>',
     _OBJECTS + "Using euclidean distance calculations and the objects' centre of masses, the closest <ab2> object was identified and the distance calculated.\n" + 'The mean distance for each <ab> object was then quantified.'),
    ('<ab>_VolContains_<ab2>Mean', '<ab> Mean # Internal <ab2>',
     _OBJECTS + _COLOC + 'The mean number of colocalising <ab2> objects contained per <ab> object was then quantified.'),
    ('<ab>_VolNonColocCount<ab2>', '<ab2>-<ab> Count',
     _OBJECTS + _COLOC + 'The number of segmented <ab> objects with less than 30% overlap by <ab2> objects was then quantified.'),
    ('<ab>_Count', '<ab> Count',
     _OBJECTS + 'The number of segmented <ab> objects was summed.'),
    ('<ab>_IntDenTotal', '<ab> IntDen Total (A.U.)',
     _OBJECTS + 'The integrated density across all segmented <ab> objects was summed.'),
    ('<ab>_VolumeTotal', '<ab> Volume Total (µm³)',
     _OBJECTS + 'The volume of all segmented <ab> objects was summed.'),
    ('<ab>_SurfaceTotal', '<ab> SA Total (µm²)',
     _OBJECTS + 'The surface area of all segmented <ab> objects was summed.'),
    ('<ab>_IntDenMean', '<ab> Mean IntDen (A.U.)',
     _OBJECTS + 'The mean integrated density per segmented <ab> object was then quantified.'),
    ('<ab>_VolumeMean', '<ab> Mean Volume (µm³)',
     _OBJECTS + 'The mean volume per segmented <ab> object was then quantified.'),
    ('<ab>_SurfaceMean', '<ab> Mean SA (µm²)',
     _OBJECTS + 'The mean surface area per segmented <ab> object was then quantified.'),
    ('<ab>_SAtoVolumeRatioMean', '<ab> Mean SA-Vol',
     _OBJECTS + 'The mean surface-area-to-volume ratio per segmented <ab> object was then quantified.'),
    ('<ab>_MeanIntDenMean', '<ab> Mean Pixel IntDen',
     _OBJECTS + 'The mean integrated density of each segmented <ab> object was then normalized by the number of <ab> objects.'),
    ('<ab>_RawYMMean', '<ab> Mean YM (µms)',
     _OBJECTS + 'The mean Y-coordinate of <ab> objects was then quantified in physical units.'),
    ('<ab>_RawXMMean', '<ab> Mean XM',
     _OBJECTS + 'The mean X-coordinate of <ab> objects was then quantified in physical units.'),
    ('<ab>_ROI_IntDenMean', '<ab> ROI IntDen (A.U.)',
     'The total integrated density of <ab> signal within the ROI was quantified and then adjusted by the volume of the ROI.'),
    ('<ab>_ROI_IntDen_binarizedMean', '<ab> ROI Binarized IntDen (A.U.)',
     'The total integrated density of thresholded <ab>-positive signal within the ROI was quantified and then averaged per section.'),
    ('<ab>_ROI_IntDen_UnfilteredMean', '<ab> ROI Unfiltered IntDen (A.U.)',
     'The total integrated density of unfiltered <ab> signal within the ROI was quantified and then averaged per section.'),
    ('<ab>_ROI_%AreaMean', '<ab> %Area',
     'The percentage of ROI area occupied by thresholded <ab>-positive signal.'),
    ('<ab>_ROI_%Area_binarizedMean', '<ab> Binarized %Area',
     'The percentage of ROI area occupied by thresholded <ab>-positive signal was quantified from the binarized mask.'),
    ('<ab>_DistToVentricle', '<ab> Mean Ventricle Distance',
     _OBJECTS + 'Using euclidean distance calculations and the centre of mass of <ab> objects, the distance to the ventricular boundary was calculated.\nThe mean distance of each <ab> object to the ventricle was then quantified.'),
    ('<ab>_Morph_CompactnessMean', '<ab> Mean Compactness',
     _OBJECTS + 'The mean 3D compactness (corrected) per <ab> object. Range 0-1. Compactness = Sphericity³.'),
    ('<ab>_Morph_ElongationMean', '<ab> Mean Elongation',
     _OBJECTS + 'The mean elongation (R1/R2 ellipsoid radii) per <ab> object. ≥1, 1 = equiaxial.'),
    ('<ab>_Morph_FlatnessMean', '<ab> Mean Flatness',
     _OBJECTS + 'The mean flatness (R2/R3 ellipsoid radii) per <ab> object. ≥1, 1 = equiaxial.'),
    ('<ab>_Morph_SparenessMean', '<ab> Mean Spareness',
     _OBJECTS + 'Mean fraction of fitted ellipsoid envelope filled by <ab> object. Range 0-1.'),
    ('<ab>_Morph_Feret3D_umMean', '<ab> Mean 3D Feret (µm)',
     _OBJECTS + 'The mean 3D maximum caliper distance per <ab> object.'),
    ('<ab>_Morph_MajorRadius_umMean', '<ab> Mean Major Radius (µm)',
     _OBJECTS + 'The mean major ellipsoid semi-axis radius per <ab> object.'),
    ('<ab>_Morph_DistCenter_Mean_umMean', '<ab> Mean Radial Dist (µm)',
     _OBJECTS + 'The mean of centroid-to-surface distance means per <ab> object.'),
    ('<ab>_Morph_DistCenter_SD_umMean', '<ab> Mean Radial SD (µm)',
     _OBJECTS + 'The mean of centroid-to-surface distance SDs per <ab> object.'),
    ('<ab>_Morph_RIMean', '<ab> Mean Ramification Idx',
     _OBJECTS + 'Mean Ramification Index per <ab> object. RI = 1/Sphericity. ≥1, 1 = sphere. Higher values indicate more complex surface morphology.'),
    ('<ab>_Morph_SRIMean', '<ab> Mean Surface Roughness',
     _OBJECTS + 'Mean Surface Roughness Index (CV of centroid-to-surface distances) per <ab> object. Dimensionless, scale-independent.'),
    ('<ab>_Morph_PBMean', '<ab> Mean Process Burden',
     _OBJECTS + 'Mean Process Burden per <ab> object. PB = 1 - Spareness. Range 0-1. 0 = compact, 1 = mostly empty envelope.'),
    ('<ab>_Morph_MPMean', '<ab> Mean Morph. Polarity',
     _OBJECTS + 'Mean Morphological Polarity per <ab> object. Range 0-1: 0 = disc/oblate, 0.5 = isotropic, 1 = rod/prolate.'),
    ('<ab>_Morph_VSDMean', '<ab> Mean Vol-Span Discr.',
     _OBJECTS + 'Mean Volume-Span Discrepancy per <ab> object. VSD = log10(Feret³ / Volume). Higher = more extended.'),
    ('<ab>_Morph_ShollCriticalRadius_umMean', '<ab> Mean Sholl Crit. Radius',
     _OBJECTS + 'Mean radius at which centroid-based 3D Sholl intersections peak per <ab> object.'),
    ('<ab>_Morph_ShollCriticalIntersectionsMean', '<ab> Mean Sholl Crit. Value',
     _OBJECTS + 'Mean maximum centroid-based 3D Sholl intersection count per <ab> object.'),
    ('<ab>_Morph_ShollSchoenenIndexMean', '<ab> Mean Schoenen Index',
     _OBJECTS + 'Mean Schoenen ramification index per <ab> object, computed as critical intersections divided by the first non-zero Sholl intersection count.'),
    ('<ab>_Morph_ShollPrimaryBranchesMean', '<ab> Mean Sholl Primary Proxy',
     _OBJECTS + 'Mean first non-zero centroid-based Sholl intersection count per <ab> object.'),
    ('<ab>_Morph_SkeletonBranchesMean', '<ab> Mean Skeleton Branches',
     _OBJECTS + 'Mean AnalyzeSkeleton-style branch count per <ab> object.'),
    ('<ab>_Morph_SkeletonJunctionsMean', '<ab> Mean Skeleton Junctions',
     _OBJECTS + 'Mean AnalyzeSkeleton-style junction count per <ab> object.'),
    ('<ab>_Morph_SkeletonEndpointsMean', '<ab> Mean Skeleton Endpoints',
     _OBJECTS + 'Mean AnalyzeSkeleton-style endpoint count per <ab> object.'),
    ('<ab>_Morph_CMSMean', '<ab> Mean Composite Score',
     _OBJECTS + 'Mean Composite Morphological Score per <ab> object. Population-normalised weighted sum of shape, roughness, burden, volume. Range 0-1.'),
    ('<ab>_Morph_IMDIMean', '<ab> Mean Dissociation Idx',
     _OBJECTS + 'Mean Intensity-Morphology Dissociation Index per <ab> object. Higher values = intensity and morphological complexity disagree.'),
    ('<ab>_Morph_SMSDMean', '<ab> Mean Shape Distance',
     _OBJECTS + 'Mean Shape Moment Signature Distance per <ab> object. Morphological deviation from population mean shape in 3D moment space.'),
    ('<ab>_Morph_TDRMean', '<ab> Mean Territorial Dom.',
     _OBJECTS + 'Mean Territorial Dominance Ratio per <ab> object. 1 = fair share, >1 = sparse region, <1 = crowded cluster.'),
    ('<ab>_Morph_FEV_MagMean', '<ab> Mean Feret Eccentric.',
     _OBJECTS + 'Mean Feret Eccentricity Vector magnitude per <ab> object. Feret/(2×MajorRadius). ~1 = smooth elongation, >>1 = dominant extension.'),
    ('<ab>_MorphTexture_GLCMContrastMean', '<ab> GLCM contrast',
     _OBJECTS + 'Mean per-object GLCM contrast for <ab> objects.'),
    ('<ab>_MorphTexture_GLCMASMMean', '<ab> GLCM energy',
     _OBJECTS + 'Mean per-object GLCM angular second moment (energy) for <ab> objects.'),
    ('<ab>_MorphTexture_GLCMCorrelationMean', '<ab> GLCM correlation',
     _OBJECTS + 'Mean per-object GLCM correlation for <ab> objects.'),
    ('<ab>_MorphTexture_GLCMEntropyMean', '<ab> GLCM entropy',
     _OBJECTS + 'Mean per-object GLCM entropy for <ab> objects.'),
    ('<ab>_MorphTexture_GLCMHomogeneityMean', '<ab> GLCM homogeneity',
     _OBJECTS + 'Mean per-object GLCM homogeneity for <ab> objects.'),
    ('<ab>_MorphTexture_GLCM3DContrastMean', '<ab> GLCM contrast (3D)',
     _OBJECTS + 'Mean native-3D per-object GLCM contrast for <ab> objects.'),
    ('<ab>_MorphTexture_GLCM3DASMMean', '<ab> GLCM ASM (3D)',
     _OBJECTS + 'Mean native-3D per-object GLCM angular second moment for <ab> objects.'),
    ('<ab>_MorphTexture_GLCM3DCorrelationMean', '<ab> GLCM correlation (3D)',
     _OBJECTS + 'Mean native-3D per-object GLCM correlation for <ab> objects.'),
    ('<ab>_MorphTexture_GLCM3DEntropyMean', '<ab> GLCM entropy (3D)',
     _OBJECTS + 'Mean native-3D per-object GLCM entropy for <ab> objects.'),
    ('<ab>_MorphTexture_GLCM3DHomogeneityMean', '<ab> GLCM homogeneity (3D)',
     _OBJECTS + 'Mean native-3D per-object GLCM homogeneity for <ab> objects.'),
    ('<ab>_MorphTexture_FractalDimMean', '<ab> Fractal dimension',
     _OBJECTS + 'Mean per-object box-counting fractal dimension for <ab> objects.'),
    ('<ab>_MorphTexture_FractalDim_R2Mean', '<ab> Fractal fit R2',
     _OBJECTS + 'Mean R2 goodness-of-fit for per-object fractal dimension estimates.'),
    ('<ab>_MorphTexture_LacunarityMeanMean', '<ab> Lacunarity mean',
     _OBJECTS + 'Mean per-object lacunarity averaged across box scales.'),
    ('<ab>_MorphTexture_LacunaritySpreadMean', '<ab> Lacunarity spread',
     _OBJECTS + 'Mean per-object spread of lacunarity across box scales.'),
    ('<ab>_MorphTexture_ClassLabelMode', '<ab> Texture class mode',
     _OBJECTS + 'Most common per-object texture class for <ab> objects in the aggregation group.'),
    ('<ab>_MorphTexture_ClassDistanceMean', '<ab> Texture class distance',
     _OBJECTS + 'Mean distance from each <ab> object to its assigned texture-class centroid.'),
    ('<ab>_MorphTexture_Class3DLabelMode', '<ab> Texture class (3D)',
     _OBJECTS + 'Most common native-3D per-object texture class for <ab> objects in the aggregation group.'),
    ('<ab>_MorphTexture_Class3DDistanceMean', '<ab> Texture-class centroid distance (3D)',
     _OBJECTS + 'Mean distance from each <ab> object to its assigned native-3D texture-class centroid.'),
)

_RULES = [(re.compile(re.escape(key).replace("<ab>", r"(?P<ab>[A-Za-z0-9_-]+)")
                      .replace("<ab2>", r"(?P<ab2>[A-Za-z0-9_-]+)")), label, description)
          for key, label, description in _NAMES]
# Match more specific ROI and pair names before a marker consumes their prefix.
_RULES.sort(key=lambda entry: len(entry[0].pattern), reverse=True)
_TEXTURE = re.compile(r"(?:(.+)_)?(MorphTexture_F(?:3D)?\d+)(?:Mean)?(?:_permm3)?")
_STRATA = ("Hemisphere", "Region", "Image")
_SKIP = {"Condition", "AnimalName", "run_id", "source_run_id", "numSections", "numZSlices",
         "Sections", "Fields", "ChannelName", *_STRATA}
_RESERVED = {"Experimental Conditions", "Data Summary", "Statistics", "Methods Appendix", "History"}
CHOICES = dict(metricSheetDetail=("raw_values", "summary_statistics", "both"),
               headerStyle=("standard", "figure_ready"),
               significanceHighlight=("off", "yellow", "p_gradient"))


def preset_settings(data):
    if not isinstance(data, dict):
        raise ValueError("Choose an Excel export preset.")
    cfg = {**PRESETS[0], **data}
    for key, default in PRESETS[0].items():
        if not isinstance(cfg[key], type(default)) or (key in CHOICES and cfg[key] not in CHOICES[key]):
            raise ValueError(f"Invalid Excel preset option {key}.")
    return cfg


def _sheet_name(text, used):
    base = re.sub(r"[\[\]:*?/\\\x00-\x1f]", "-", text).strip().strip("'")[:31].rstrip("'")
    name = base
    i = 1
    while not name or name.casefold() in used:
        suffix = f"_{i}"
        name = base[:31-len(suffix)] + suffix
        i += 1
    used.add(name.casefold())
    return name


def _spatial_description(metric, marker):
    if metric.startswith("Intensity_HotspotSeed"):
        return ("The exact integer child seed used for hotspot permutations was recorded "
                f"with each {marker} spatial result. It is derived from the configured "
                "base seed plus image, channel, ROI, slice, output mode, and raw/binarized identity.")
    if metric.startswith("Intensity_HotspotP"):
        return ("The hotspot permutation p-value was computed with an explicit per-image, "
                "per-channel, per-mode child seed. The effective seed is recorded in the "
                "matching Hotspot Seed result.")
    if metric.startswith("Intensity_"):
        return f"Pixel-level spatial-intensity metric {metric} was averaged for {marker} within each ROI."
    if "_CostesSeed" in metric:
        return ("The exact integer child seed used for Costes block shuffling was recorded "
                "with each cross-channel spatial result. It is derived from the configured "
                "base seed plus image, source/partner channels, ROI, slice, output mode, "
                "dimensionality, and raw/binarized identity.")
    if "_CostesP_" in metric or "_CostesP3D_" in metric:
        return ("The Costes randomization p-value used deterministic 3-pixel block shuffling "
                "and matching 3-pixel Gaussian smoothing with an explicit per-context child "
                "seed. The effective seed is recorded in the matching Costes Seed result.")
    return f"Cross-channel pixel-level spatial-intensity metric {metric} was averaged within each ROI."


def _label(column, channel, detection):
    texture = _TEXTURE.fullmatch(column)
    if texture:
        return texture[1] or detection, "Object", texture[2], f"Raw MorphTexture feature-vector aggregate column: {column}."
    density = column.endswith("_permm3")
    base = column[:-7] if density else column
    suffix = " per mm\u00b3" if density else ""
    normalization = " Values are normalized per mm\u00b3 of tissue volume." if density else ""
    for rule, label, description in _RULES:
        match = rule.fullmatch(base)
        if match:
            for key, value in match.groupdict().items():
                label = label.replace(f"<{key}>", value)
                description = description.replace(f"<{key}>", value)
            return match["ab"], "ROI" if "_ROI_" in base else "Object", label + suffix, description + normalization
    fraction = re.fullmatch(r"(.+)_MorphTexture_(Class3DLabel|ClassLabel)_Fraction_(\d+)", base)
    if fraction:
        marker, token, index = fraction.groups()
        mode = "3D " if token == "Class3DLabel" else ""
        kind = "native-3D texture class" if mode else "texture class"
        description = _OBJECTS + (f"Fraction of segmented {marker} objects assigned to "
                                  f"{kind} {index} in the aggregation group.")
        return marker, "Object", f"{marker} Texture class {mode}{index} fraction" + suffix, description + normalization
    if "_ROI_" in base:
        marker, name = base.split("_ROI_", 1)
        kind = "ROI" if name.startswith("Intensity_") else "ROI Pair"
        description = _spatial_description(name.removesuffix("Mean"), marker)
        name = name.removeprefix("Intensity_").removesuffix("Mean").replace("_binarized", " Binarized")
        name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name.replace("_", " "))
        name = re.sub(r"([A-Za-z])([0-9])", r"\1 \2", name)
        name = re.sub(r"([0-9])([A-Za-z])", r"\1 \2", name)
        return marker, "ROI", f"{marker} {kind} {name}" + suffix, description + normalization
    description = _DEFINITIONS.get(column, "Each value represents one animal per group.")
    if channel is not None:
        return channel, "ROI", channel + " " + base + suffix, description
    return detection, "ROI" if base in ("Volume_mm3", "MeanIntensity") else "Object", base + suffix, description


def _finite(value):
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _summary(values):
    n = len(values)
    if not n:
        return (None,) * 5
    scale = max(map(abs, values)) or 1
    reduced = [v / scale for v in values]
    mean = math.fsum(reduced) / n
    sem = None if n < 2 else math.sqrt(math.fsum((v-mean)**2 for v in reduced) / (n*(n-1))) * scale
    q1, median, q3 = np.quantile(reduced, [.25, .5, .75]).tolist()
    return n, mean * scale, sem, median * scale, _finite((q3-q1) * scale)


@dataclass
class Metric:
    sheet: str
    marker: str
    analysis: str
    description: str
    values: dict


def _groups(data):
    keys = ["Condition", *[c for c in _STRATA if c in data]]
    groups = {}
    for key, indices in data.groupby(keys, sort=False, dropna=False, observed=True).indices.items():
        key = key if isinstance(key, tuple) else (key,)
        label = " / ".join(map(str, key))
        if label in groups:
            raise ValueError("Two groups share the same Excel heading. Review the condition labels.")
        groups[label] = indices
    return groups


def summary_table(result):
    return result.tables.get("combined", result.summary)


def metrics(result, texture=False):
    sources = [(None, summary_table(result))]
    intensity = result.tables.get("combined_intensity")
    if "combined" not in result.tables:
        intensity = result.tables.get("intensity_subjects")
        if intensity is not None and result.settings.get("task") == "intensity":
            # The default summary is already one subset of this full channel table.
            sources.clear()
    if intensity is not None:
        sources.extend((str(name), group) for name, group in intensity.groupby("ChannelName", sort=False))
    used = {name.casefold() for name in _RESERVED}
    detection = str(result.settings.get("detection") or "Objects")
    items = []
    for channel, data in sources:
        groups = _groups(data)
        for column in data.columns:
            if column in _SKIP or column.startswith("Condition_"):
                continue
            if not texture and _TEXTURE.fullmatch(column):
                continue
            series = data[column]
            if not pd.api.types.is_numeric_dtype(series) and not pd.to_numeric(series, errors="coerce").notna().any():
                continue
            marker, analysis, title, description = _label(column, channel, detection)
            numbers = [_finite(v) for v in series]
            values = {group: [numbers[i] for i in idx if numbers[i] is not None]
                      for group, idx in groups.items()}
            items.append(Metric(_sheet_name(title, used), marker, analysis, description, values))
    return items


def _content(value):
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, indent=2)


def _analysis_settings(cfg, kind):
    if kind == "ROI":
        return _content(cfg.get("intensity", cfg.get("aggregation", "")))
    methods = {_content(field["segmentation"]) for field in cfg.get("fields", [])
               if "segmentation" in field}
    if len(methods) == 1:
        return methods.pop()
    if methods:
        return "Segmentation settings vary by image. See the per-field settings in the Methods Appendix."
    return _content(cfg.get("segmentation", cfg.get("aggregation", "")))


_DEFINITIONS = {
    "Count": "Total number of detected objects across the measured fields.",
    "Count_permm3": "Total number of detected objects divided by the measured tissue volume in cubic millimetres.",
    "Volume_mm3": "Total measured tissue volume in cubic millimetres.",
    "MeanCount": "Mean number of detected objects per field.",
    "MeanObjectIntensity": "Average of the field means of object intensity, excluding fields without objects.",
    "MeanForegroundFraction": "Mean fraction of the measured field occupied by detected objects.",
    "MeanIntensity": "Mean of the field intensities with equal weight per field.",
    "FieldsWithObjects": "Number of fields with a measured object intensity.",
    "FieldsMeasured": "Number of fields with a measured signal.",
    "MeanForeground": "Mean of the field intensities inside the threshold mask.",
    "ForegroundMean": "Mean of the field intensities inside the threshold mask.",
    "MeanIntDen": "Mean integrated density across measured fields.",
    "IntDen": "Mean integrated density across measured fields.",
    "MeanIntDen_Unfiltered": "Mean integrated density of the unfiltered signal across measured fields.",
    "IntDen_Unfiltered": "Mean integrated density of the unfiltered signal across measured fields.",
    "MeanIntDen_binarized": "Mean integrated density inside the threshold mask across measured fields.",
    "IntDen_binarized": "Mean integrated density inside the threshold mask across measured fields.",
}


def _stars(p):
    if p is None:
        return ""
    return next((s for cutoff, s in ((.0001, "****"), (.001, "***"), (.01, "**"), (.05, "*"))
                 if p < cutoff), "ns")


def _gradient(p):
    depth = min(1, -math.log10(max(1e-6, p)) / 3)
    shade = math.floor(255 - 225 * depth + .5)
    return f"#FF{shade:02X}{shade:02X}"


class _Workbook:
    def __init__(self, book, cfg, result):
        self.book = book
        self.cfg = cfg
        self.result = result
        self.run = str(result.settings.get("run_id") or uuid.uuid4())
        self.formats = {}
        figure = cfg["headerStyle"] == "figure_ready"
        self.header = book.add_format(dict(bold=True, align="center", valign="vcenter",
                                           border=2 if figure else 1, font_size=12 if figure else 11,
                                           bg_color="#C8C8C8" if figure else "#C0C0C0"))
        self.body = self.style()
        self.center = self.style(True)
        self.label = book.add_format(dict(italic=True, align="right"))
        self.desc = book.add_format(dict(italic=True, text_wrap=True, font_color="#555555", valign="vcenter"))
        self.wrap = book.add_format(dict(border=1, text_wrap=True, valign="vcenter"))
        self.macro = book.add_format(dict(border=1, text_wrap=True, font_size=7, valign="vcenter"))

    def style(self, center=False, fill=None, bold=False):
        key = center, fill, bold
        if key not in self.formats:
            opts = dict(border=1, valign="vcenter", bold=bold)
            if fill:
                opts["bg_color"] = fill
            if center:
                opts["align"] = "center"
            self.formats[key] = self.book.add_format(opts)
        return self.formats[key]

    @staticmethod
    def cell(sheet, row, col, value, style):
        if value is None or pd.isna(value):
            return
        if isinstance(value, (float, int, np.number)):
            if _finite(value) is None:
                return
            status = sheet.write_number(row, col, float(value), style)
        else:
            text = str(value)
            if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
                text = "'" + text
            status = sheet.write_string(row, col, text, style)
        if status != 0:
            raise ValueError(f"Value exceeds Excel's limits in {sheet.name}, row {row+1}.")

    def sheet(self, name, headers, widths, row=0):
        sheet = self.book.add_worksheet(name)
        for i, title in enumerate(headers):
            self.cell(sheet, row, i, title, self.header)
            sheet.set_column(i, i, widths[i])
        return sheet

    def conditions(self, data):
        axes = [c for c in data if c.startswith("Condition_")]
        if len(axes) < 2:
            axes = []
        headers = [*(c.removeprefix("Condition_") for c in axes), "Combined group" if axes else "Condition", "Animals", "run_id"]
        sheet = self.sheet("Experimental Conditions", headers, [20]*(1+len(axes)) + [60, 28])
        for row, (_, group) in enumerate(data.groupby("Condition", sort=False, dropna=False, observed=True), 1):
            names = ", ".join(map(str, group.AnimalName.unique()))
            values = [*(group[c].iloc[0] for c in axes), group.Condition.iloc[0], names, self.run]
            for i, value in enumerate(values):
                self.cell(sheet, row, i, str(value), self.wrap)

    def data_summary(self, items):
        sheet = self.sheet("Data Summary", ["Marker", "Analysis", "Data", "Filter Macro", "Analysis Macro",
                                           "run_id"], [16, 10, 40, 50, 50, 28], 1)
        sheet.merge_range(0, 0, 0, 5, "Tip: Use View \u2192 Navigation (Ctrl+F5) to search for specific columns across all sheets.", self.desc)
        sheet.set_row(0, 32)
        groups = {}
        for item in items:
            groups.setdefault(item.marker, {}).setdefault(item.analysis, []).append(item.sheet)
        cfg = self.result.settings
        row = 2
        for marker, analyses in groups.items():
            for i, (kind, names) in enumerate(analyses.items()):
                method = _analysis_settings(cfg, kind)
                values = [marker if not i else "", kind, ", ".join(names), _content(cfg.get("macro", "")),
                          method, self.run]
                for j, value in enumerate(values):
                    self.cell(sheet, row, j, value, self.macro if j in (3, 4) else self.wrap)
                row += 1

    def metric(self, item):
        sheet = self.book.add_worksheet(item.sheet)
        detail = self.cfg["metricSheetDetail"]
        width = len(item.values)
        offset = width+1 if detail == "both" else 0
        bottom = 0
        for i, (group, values) in enumerate(item.values.items()):
            if detail != "summary_statistics":
                self.cell(sheet, 0, i, group, self.header)
                sheet.set_column(i, i, max(12, len(group)+4))
                for row, number in enumerate(values, 1):
                    self.cell(sheet, row, i, number, self.body)
                bottom = max(bottom, len(values))
            if detail != "raw_values":
                self.cell(sheet, 0, i+offset, group, self.header)
                sheet.set_column(i+offset, i+offset, max(12, len(group)+4))
                for row, number in enumerate(_summary(values), 1):
                    self.cell(sheet, row, i+offset, number, self.center if row == 1 else self.body)
                bottom = max(bottom, 5)
        if detail != "raw_values":
            sheet.set_column(offset+width, offset+width, 14)
            if offset:
                self.cell(sheet, 0, offset+width, "Summary", self.label)
            for row, title in enumerate(("n", "mean", "SEM", "median", "IQR"), 1):
                self.cell(sheet, row, offset+width, title, self.label)
        desc = item.description
        if width > 1:
            sheet.merge_range(bottom+2, 0, bottom+2, width-1, "", self.desc)
        self.cell(sheet, bottom+2, 0, desc, self.desc)
        sheet.set_row(bottom+2, min(400, 15*(1+len(desc)//max(12, width*12))))

    def statistics(self, stats):
        labels = list(stats.columns)
        keys = [re.sub("[^a-z]", "", name.lower()) for name in labels]
        primary = next((i for i, k in enumerate(keys) if k in ("p", "pvalue")), None)
        probs = {i for i, k in enumerate(keys) if k in ("p", "adjustedp") or k.endswith("pvalue")}
        stars = self.cfg["significanceStars"]
        headers = labels + (["Stars"] if stars else [])
        sheet = self.sheet("Statistics", headers, [max(16, len(name)+4) for name in headers])
        mode = self.cfg["significanceHighlight"]
        for row, record in enumerate(stats.itertuples(index=False, name=None), 1):
            values = list(record)
            for i in probs:
                p = _finite(values[i])
                values[i] = p if p is not None and 0 <= p <= 1 else None
            p = values[primary] if primary is not None else None
            hit = p is not None and p < .05
            if primary is None and "significant" in keys:
                hit = "*" in str(values[keys.index("significant")])
            fill = None
            if hit and mode == "yellow":
                fill = "#FFFF00"
            elif p is not None and mode == "p_gradient":
                fill = _gradient(p)
            for i, v in enumerate(values):
                sig = keys[i] == "significant"
                if sig and primary is not None and not hit:
                    continue
                style = self.style(sig or i in probs, fill, sig and mode == "yellow" and hit and "*" in str(v))
                self.cell(sheet, row, i, v, style)
            if stars and p is not None:
                self.cell(sheet, row, len(values), _stars(p), self.center)

    def methods(self):
        sheet = self.sheet("Methods Appendix", ["Marker", "Analysis Type", "Source File", "Section",
                                                "Content", "run_id"], [16, 14, 32, 20, 80, 28])
        row = 1
        if not self.result.settings:
            self.cell(sheet, row, 0, "No Analysis Details files were found.", self.desc)
            self.cell(sheet, row, 5, self.run, self.body)
        for section, value in self.result.settings.items():
            text = _content(value)
            for start in range(0, max(1, len(text)), 30000):
                kind = {"intensity": "ROI", "fields": "Object", "macro": "Filter"}.get(section, "PyFLASH")
                marker = self.result.settings.get("signal" if kind == "ROI" else "detection") or "All"
                values = [marker, kind, "Run settings",
                          section, text[start:start+30000], self.run]
                for i, item in enumerate(values):
                    self.cell(sheet, row, i, item, self.wrap)
                row += 1


def export_summary(path, result, stats=None, settings=None):
    """Build a complete workbook before publishing it to an unused filename."""
    from xlsxwriter.exceptions import XlsxWriterException
    cfg = preset_settings(PRESETS[0] if settings is None else settings)
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Choose an Excel workbook name ending in .xlsx.")
    if path.exists():
        raise FileExistsError(f"{path.name} already exists. Choose a new name.")
    items = metrics(result, cfg["includeTextureFeatures"])
    try:
        _write_new(path, cfg, result, stats, items)
    except XlsxWriterException as exc:
        raise ValueError(f"Could not create Excel workbook. {exc}") from exc
    return path


def _write_new(path, cfg, result, stats, items):
    from xlsxwriter import Workbook
    with TemporaryDirectory(dir=path.parent) as temp:
        source = Path(temp)/"workbook.xlsx"
        with Workbook(str(source), {"strings_to_formulas": False, "strings_to_urls": False}) as book:
            writer = _Workbook(book, cfg, result)
            if cfg["includeExperimentalConditionsSheet"]:
                writer.conditions(summary_table(result))
            if cfg["includeDataSummarySheet"]:
                writer.data_summary(items)
            if cfg["includePerMetricSheets"]:
                for item in items:
                    writer.metric(item)
            if cfg["includeStatisticsSheet"] and stats is not None and not stats.empty:
                writer.statistics(stats)
            if cfg["includeMethodsAppendix"]:
                writer.methods()
            if not book.worksheets():
                raise ValueError("Select at least one sheet with available data.")
        try:
            os.link(source, path)
        except FileExistsError:
            raise
        except OSError:
            # Network drives may not support hard links. Never replace a file that appeared mid-export.
            with source.open("rb") as incoming, path.open("xb") as out:
                shutil.copyfileobj(incoming, out)

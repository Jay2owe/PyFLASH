"""
Experiment class — imports CSVs, processes markers, builds summaries.
"""

import os
import copy
import re
import time
import zipfile
import numpy as np
import pandas as pd
from pathlib import Path
from functools import reduce
from collections import defaultdict
from collections.abc import Mapping
from read_roi import read_roi_zip

from PyFLASH._logging import logger as _log
try:
    from roifile import roiread as roifile_read
except Exception:
    roifile_read = None

from PyFLASH.config import Config, check_directory
from PyFLASH.markers import (
    Attribute, Antibody, COLOC_FAMILY_CONFIGS, cellMarker, objectMarker, stainColors,
)
from PyFLASH.utils import (
    get_columns, get_nonobject_columns, adjust_for_volumemm,
    add_coloc_percentages, filter_dict,
    replace_cropped, add_scn_num, replace_week_int,
    normalize_image_roi_name, normalize_animal_name,
    extract_region_base, normalize_hemisphere,
    ProgressTracker, format_elapsed, convert_pixels_to_microns,
    NOT_INCLUDED_SENTINEL,
)
from PyFLASH._summary_math import grouped_mean
from PyFLASH.export import format_summary_for_display, _grouped_column_table

# Maps subfolder names to marker class types
ATTRIBUTE_DICT = {
    "Objects": objectMarker,
    "Cells": cellMarker,
    "ROI Intensities": Antibody,
    "Intensity": Antibody,
    "Attributes": Attribute,
    "ROIs": Attribute,
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
BASE_IMAGE_COLUMNS = [
    "Experiment",
    "AnimalName",
    "Marker",
    "ROI",
    "ImageName",
    "ImagePath",
    "Extension",
]
LEGACY_DATA_DIR = "Data Analysis"
RESULTS_DIR = "Results"
RESULTS_TABLES_DIR = os.path.join(RESULTS_DIR, "Tables")
NEW_RESULTS_TABLE_DIRS = {"Objects", "Intensity", "ROIs"}
IGNORED_IMPORT_DIRS = {
    ".settings",
    "Config",
    "Project Summary",
    "Run Records",
    "QC",
    "Presentation Images",
    "Analysis Images",
}
IMPORT_METADATA_COLUMNS = {
    "Atlas Key",
    "AtlasKey",
    "Region ID",
    "RegionID",
    "Region Acronym",
    "RegionAcronym",
    "Region Name",
    "RegionName",
    "run_id",
    "source_run_id",
}


def _empty_image_table() -> pd.DataFrame:
    return pd.DataFrame(columns=[c for c in BASE_IMAGE_COLUMNS if c != "Experiment"])


def _unique_paths(paths) -> list[str]:
    out = []
    seen = set()
    for path in paths:
        if path is None:
            continue
        path_s = os.fspath(path)
        key = os.path.normcase(os.path.abspath(path_s))
        if key in seen:
            continue
        seen.add(key)
        out.append(path_s)
    return out


def _contains_importable_data(path: str) -> bool:
    if not os.path.isdir(path):
        return False
    try:
        contents = os.listdir(path)
    except OSError:
        return False
    if any(
        name in ATTRIBUTE_DICT
        and name not in IGNORED_IMPORT_DIRS
        and os.path.isdir(os.path.join(path, name))
        for name in contents
    ):
        return True
    return any(
        os.path.isfile(os.path.join(path, name))
        and name.casefold().endswith(".csv")
        and name != "Condition Labels.csv"
        for name in contents
    )


def _infer_experiment_root(data_path: str) -> str:
    base = os.path.basename(os.path.normpath(data_path)).casefold()
    parent = os.path.dirname(os.path.normpath(data_path))
    parent_base = os.path.basename(parent).casefold()
    if base == "tables" and parent_base == RESULTS_DIR.casefold():
        return os.path.dirname(parent)
    if base == LEGACY_DATA_DIR.casefold():
        return parent
    return parent


def _infer_layout_name(data_path: str) -> str:
    # Both exports can contain Objects, Intensity and ROIs. An explicit
    # legacy Data Analysis directory owns its layout regardless of those names.
    if os.path.basename(os.path.normpath(data_path)).casefold() == LEGACY_DATA_DIR.casefold():
        return "legacy"
    try:
        contents = set(os.listdir(data_path))
    except OSError:
        contents = set()
    if contents & NEW_RESULTS_TABLE_DIRS or os.path.basename(os.path.normpath(data_path)).casefold() == "tables":
        return "imagej-results"
    return "legacy"


def resolve_experiment_paths(path: str) -> dict | None:
    """Resolve an experiment folder to the importable data folder and root.

    Supported inputs are:
    - legacy experiment root containing ``Data Analysis/``;
    - legacy ``Data Analysis/`` directly;
    - new ImageJ root containing ``Results/Tables/``;
    - new ``Results/`` or ``Results/Tables/`` directly.
    """
    if path is None:
        return None

    resolved = check_directory(path) or os.fspath(path)
    candidates = [
        os.path.join(resolved, LEGACY_DATA_DIR),
        os.path.join(resolved, RESULTS_TABLES_DIR),
        os.path.join(resolved, "Tables"),
        resolved,
    ]
    for data_path in _unique_paths(candidates):
        if not _contains_importable_data(data_path):
            continue
        root = _infer_experiment_root(data_path)
        return {
            "data_path": data_path,
            "root_path": root,
            "layout": _infer_layout_name(data_path),
        }
    return None


def resolve_experiment_data_path(path: str) -> str | None:
    paths = resolve_experiment_paths(path)
    if paths is None:
        return None
    return paths["data_path"]


def is_experiment_folder(path: str) -> bool:
    return resolve_experiment_paths(path) is not None


def _summarize_name_list(names, limit=3) -> str:
    cleaned = [str(name) for name in names if str(name).strip() != ""]
    if len(cleaned) == 0:
        return ""
    if len(cleaned) <= limit:
        return ", ".join(cleaned)
    return ", ".join(cleaned[:limit]) + f", +{len(cleaned) - limit} more"


def _image_marker_names(experiment) -> list[str]:
    names = set()
    for obj in getattr(experiment, "data", {}).values():
        if isinstance(obj, (objectMarker, cellMarker, Antibody)):
            names.add(str(obj.name).split("_ROI")[0])
    if len(names) == 0:
        names.update([str(m).split("_ROI")[0] for m in getattr(experiment, "markers", set())])
    return sorted(names, key=lambda s: (-len(str(s)), str(s)))


def _parse_image_name(image_name: str, marker_names) -> tuple[str, str]:
    image_name = str(image_name)
    for marker in marker_names:
        marker_s = str(marker)
        if image_name == marker_s:
            return marker_s, ""
        prefix = f"{marker_s}_"
        if image_name.startswith(prefix):
            return marker_s, image_name[len(prefix):]
    if "_" in image_name:
        marker, roi = image_name.split("_", 1)
        return marker, roi
    return image_name, ""


def _build_images_dict(image_df: pd.DataFrame) -> dict:
    if not isinstance(image_df, pd.DataFrame) or image_df.empty:
        return {}

    lookup = {}
    for row in image_df.itertuples(index=False):
        animal = str(getattr(row, "AnimalName", ""))
        marker = str(getattr(row, "Marker", ""))
        roi = str(getattr(row, "ROI", "") or getattr(row, "ImageName", ""))
        path = str(getattr(row, "ImagePath", ""))
        lookup.setdefault(animal, {}).setdefault(marker, {})[roi] = path
    return lookup


def _iter_source_order_objects(source, marker_names=None):
    data_dict = getattr(source, "data", {})
    if not isinstance(data_dict, Mapping) or len(data_dict) == 0:
        return []

    items = list(data_dict.items())
    marker_items = [
        item for item in items
        if isinstance(item[1], (objectMarker, cellMarker, Antibody))
    ]
    if len(marker_items) > 0:
        items = marker_items

    def _marker_label(item):
        key, value = item
        raw = str(getattr(value, "name", key)).strip()
        return raw.split("_ROI")[0].strip()

    if marker_names is None:
        return items

    if isinstance(marker_names, str):
        marker_iter = [marker_names]
    else:
        try:
            marker_iter = list(marker_names)
        except TypeError:
            marker_iter = [marker_names]

    requested = [
        str(marker).strip().casefold()
        for marker in marker_iter
        if str(marker).strip() != ""
    ]
    if len(requested) == 0:
        return items

    ordered = []
    used_idx = set()
    for marker in requested:
        for idx, item in enumerate(items):
            if idx in used_idx:
                continue
            if _marker_label(item).casefold() == marker:
                ordered.append(item)
                used_idx.add(idx)
    ordered.extend(item for idx, item in enumerate(items) if idx not in used_idx)
    return ordered


def _source_panel_order_rows(source, marker_names=None) -> pd.DataFrame:
    records = []
    seen_regions = set()
    group_counts = defaultdict(int)

    for key, value in _iter_source_order_objects(source, marker_names=marker_names):
        df = getattr(value, "df", None)
        if (
            not isinstance(df, pd.DataFrame)
            or df.empty
            or "AnimalName" not in df.columns
            or "ImageROI" not in df.columns
        ):
            continue

        if "Experiment" in df.columns:
            exp_values = df["Experiment"].fillna("").astype(str)
        else:
            exp_name = str(
                getattr(getattr(value, "experiment", None), "name", "")
                or getattr(source, "name", "")
            ).strip()
            exp_values = pd.Series(exp_name, index=df.index, dtype="object")

        region_values = (
            df["Region"].fillna("").astype(str)
            if "Region" in df.columns
            else pd.Series("", index=df.index, dtype="object")
        )

        frame = pd.DataFrame({
            "Experiment": exp_values,
            "AnimalName": df["AnimalName"].fillna("").astype(str),
            "Region": region_values,
            "ImageROI": df["ImageROI"].fillna("").astype(str),
        }, index=df.index)

        for row in frame.itertuples(index=False):
            exp_name = str(getattr(row, "Experiment", "")).strip()
            animal_name = str(getattr(row, "AnimalName", "")).strip()
            region_name = str(getattr(row, "Region", "")).strip()
            image_roi = normalize_image_roi_name(getattr(row, "ImageROI", ""))
            if animal_name == "" or region_name == "" or image_roi == "":
                continue

            exp_key = exp_name.casefold()
            animal_key = normalize_animal_name(animal_name).casefold()
            region_key = region_name.casefold()
            dedup_key = (exp_key, animal_key, region_key)
            if dedup_key in seen_regions:
                continue
            seen_regions.add(dedup_key)

            group_key = (exp_key, animal_key)
            order_idx = group_counts[group_key]
            group_counts[group_key] = order_idx + 1
            records.append({
                "Experiment": exp_name,
                "AnimalName": animal_name,
                "Region": region_name,
                "ImageROI": image_roi,
                "__source_order__": int(order_idx),
            })

    if len(records) == 0:
        return pd.DataFrame(columns=["Experiment", "AnimalName", "Region", "ImageROI", "__source_order__"])
    return pd.DataFrame.from_records(records)


def _sort_image_table(image_df: pd.DataFrame, source=None, marker_names=None) -> pd.DataFrame:
    """Sort image tables in ROI drawing order: LHSCN, RHSCN, LHSCN2, RHSCN2."""
    if not isinstance(image_df, pd.DataFrame) or image_df.empty:
        return image_df

    out = image_df.copy()
    sort_cols = []

    if "Experiment" in out.columns:
        sort_cols.append("Experiment")
    if "Condition" in out.columns:
        sort_cols.append("Condition")
    if "AnimalName" in out.columns:
        sort_cols.append("AnimalName")

    if "ROI" in out.columns:
        roi_norm = out["ROI"].map(normalize_image_roi_name)

        if source is not None and "AnimalName" in out.columns:
            order_rows = _source_panel_order_rows(source, marker_names=marker_names)
            if not order_rows.empty:
                order_map = order_rows.copy()
                order_map["__AnimalNameKey__"] = order_map["AnimalName"].map(normalize_animal_name)
                order_map["__ImageROIKey__"] = order_map["ImageROI"].map(normalize_image_roi_name)
                merge_cols = ["__AnimalNameKey__", "__ImageROIKey__"]
                out["__AnimalNameKey__"] = out["AnimalName"].map(normalize_animal_name)
                out["__ImageROIKey__"] = roi_norm
                if "Experiment" in out.columns and "Experiment" in order_map.columns:
                    order_map["__ExperimentKey__"] = order_map["Experiment"].fillna("").astype(str).str.casefold()
                    out["__ExperimentKey__"] = out["Experiment"].fillna("").astype(str).str.casefold()
                    merge_cols = ["__ExperimentKey__"] + merge_cols
                order_map = order_map[merge_cols + ["__source_order__"]].drop_duplicates(
                    subset=merge_cols,
                    keep="first",
                )
                out = out.merge(order_map, on=merge_cols, how="left")
                out["__source_missing__"] = out["__source_order__"].isna().astype(int)
                sort_cols.extend(["__source_missing__", "__source_order__"])

        def _roi_group(value):
            v = str(value).strip().upper()
            # Match hemisphere-prefixed region: LHSCN1, RHOC2, etc.
            match = re.fullmatch(r"(?:LH|RH)?(\w+?)(\d+)", v)
            if match is None:
                return float("inf")
            return int(match.group(2))

        def _roi_side(value):
            v = str(value).strip().upper()
            if v.startswith("LH"):
                return 0
            if v.startswith("RH"):
                return 1
            return 99

        out["__roi_group__"] = roi_norm.map(_roi_group)
        out["__roi_side__"] = roi_norm.map(_roi_side)
        out["__roi_norm__"] = roi_norm
        sort_cols.extend(["__roi_group__", "__roi_side__", "__roi_norm__", "ROI"])

    sort_cols.extend([c for c in ["Marker", "ImageName"] if c in out.columns])
    sort_cols = [c for idx, c in enumerate(sort_cols) if c not in sort_cols[:idx]]
    if len(sort_cols) == 0:
        return out

    out = out.sort_values(sort_cols, kind="stable").reset_index(drop=True)
    return out.drop(
        columns=[
            "__roi_group__", "__roi_side__", "__roi_norm__",
            "__AnimalNameKey__", "__ImageROIKey__", "__ExperimentKey__",
            "__source_order__", "__source_missing__",
        ],
        errors="ignore",
    )


def _extract_literal_factor(values, escaped_names):
    """Keep nullable text and canonical object missing labels after extraction."""
    if values.empty and not isinstance(values.dtype, pd.StringDtype):
        values = values.astype(object)
    labels = values.str.extract(f'({escaped_names})', expand=False)
    return labels.where(labels.notna(), np.nan) if labels.dtype == object else labels


def _image_summary_meta(experiment, image_columns=()):
    summary = getattr(experiment, "summary", None)
    if not isinstance(summary, pd.DataFrame) or summary.empty:
        return None
    if "AnimalName" not in summary.columns:
        if "AnimalName" not in summary.index.names:
            return None
        summary = summary.reset_index(level="AnimalName")
    keys = ["AnimalName"]
    if "Experiment" in summary.columns and "Experiment" in image_columns:
        keys.insert(0, "Experiment")
    cols = list(keys)
    for col in ["Condition", *getattr(experiment, "factor", [])]:
        if col in summary.columns and col not in cols:
            cols.append(col)
    if len(cols) == len(keys):
        return None
    return summary[cols].drop_duplicates(subset=keys)

def _attach_image_metadata(experiment, image_df):
    if not isinstance(image_df, pd.DataFrame):
        return _empty_image_table()
    if image_df.empty:
        return image_df.copy()
    meta = _image_summary_meta(experiment, image_df.columns)
    if meta is None:
        return image_df.copy()
    keys = ["AnimalName"]
    if "Experiment" in meta.columns and "Experiment" in image_df.columns:
        keys.insert(0, "Experiment")
    out = image_df.copy()
    refresh_cols = [c for c in meta.columns if c not in keys and c in out.columns]
    if refresh_cols:
        out = out.drop(columns=refresh_cols)
    out = out.merge(meta, on=keys, how="left")
    out.attrs = copy.deepcopy(image_df.attrs)
    return out


def _get_image_table(experiment, include_summary=True):
    image_df = getattr(experiment, "images", None)
    if not isinstance(image_df, pd.DataFrame):
        image_df = experiment.importImages(progress=False)
    if not isinstance(image_df, pd.DataFrame):
        image_df = _empty_image_table()
    if include_summary:
        if not image_df.empty:
            image_df = _attach_image_metadata(experiment, image_df)
            experiment.images = image_df
        return image_df.copy()

    base_cols = [c for c in BASE_IMAGE_COLUMNS if c in image_df.columns]
    return image_df[base_cols].copy()


def _candidate_image_folders(experiment) -> list[str]:
    file_path = getattr(experiment, "filePath", None)
    source_root = getattr(experiment, "source_root", None)
    legacy_parent = os.path.dirname(file_path) if isinstance(file_path, str) else None
    candidates = []
    if source_root:
        candidates.extend([
            os.path.join(source_root, "Images"),
            os.path.join(source_root, "Results", "Presentation Images", "Images"),
            os.path.join(source_root, "Results", "Analysis Images", "Segmentation"),
        ])
    if legacy_parent:
        candidates.append(os.path.join(legacy_parent, "Images"))
    return _unique_paths(candidates)


def _resolve_image_folder(experiment) -> str | None:
    for folder in _candidate_image_folders(experiment):
        if os.path.isdir(folder):
            return folder
    return None


def _parse_roi_name_from_zip_key(roi_key: str) -> str:
    roi_key_s = replace_week_int(str(roi_key).strip())
    if roi_key_s == "":
        return ""

    parts = [part.strip() for part in roi_key_s.split("_") if part.strip() != ""]
    if len(parts) <= 1:
        return roi_key_s

    roi_parts = parts[1:]
    while len(roi_parts) > 0 and roi_parts[-1].casefold().startswith("cropped"):
        roi_parts = roi_parts[:-1]
    if len(roi_parts) == 0:
        roi_parts = parts[1:]
    return "_".join(roi_parts)


def _uncropped_roi_zip_key(roi_key: str) -> str:
    return re.sub(r"_Cropped(?=(?:-\d+)?$)", "", str(roi_key).strip(), flags=re.IGNORECASE)


def _cropped_roi_zip_key(source_key: str) -> str:
    source = str(source_key).strip()
    match = re.search(r"-(\d+)$", source)
    if match is None:
        return f"{source}_Cropped"
    suffix = match.group(1)
    base = source[:-(len(suffix) + 1)]
    return f"{base}_Cropped-{suffix}"


def _scn_name_from_roi_keys(roi_key: str, source_key: str | None = None) -> tuple[str, str, str]:
    """Build stable AnimalName / SCN / raw-ROI labels from ROI zip keys."""
    roi_key_s = replace_week_int(str(roi_key).strip())
    source_key_s = replace_week_int(str(source_key).strip()) if source_key is not None else _uncropped_roi_zip_key(roi_key_s)

    parts = [part.strip() for part in roi_key_s.split("_") if part.strip() != ""]
    animal_name = parts[0] if len(parts) > 0 else ""

    source_roi_name = _parse_roi_name_from_zip_key(source_key_s)
    roi_name_raw = source_roi_name if source_roi_name != "" else _parse_roi_name_from_zip_key(roi_key_s)

    if len(parts) >= 2:
        scn_name = replace_week_int(parts[0]) + parts[1] + replace_cropped(parts[-1])
        scn_name = add_scn_num(scn_name, roi_key_s)
    else:
        scn_name = f"{animal_name}{roi_name_raw}" if animal_name != "" and roi_name_raw != "" else roi_name_raw
    return animal_name, scn_name, roi_name_raw


def _roi_info_value(info, key, default=None):
    if isinstance(info, Mapping):
        return info.get(key, default)
    return getattr(info, key, default)


def _build_roi_records_from_map(roi_map, *, include_cropped=True):
    if not isinstance(roi_map, Mapping) or len(roi_map) == 0:
        return None

    records = {}
    for roi_key, info in roi_map.items():
        roi_key_s = str(roi_key).strip()
        is_cropped = "cropped" in roi_key_s.casefold()
        if bool(include_cropped) != bool(is_cropped):
            continue

        if include_cropped:
            source_key = _uncropped_roi_zip_key(roi_key_s)
            scn_key = roi_key_s
        else:
            source_key = roi_key_s
            scn_key = _cropped_roi_zip_key(source_key)

        source_info = roi_map.get(source_key, info)
        animal_name, scn_name, roi_name_raw = _scn_name_from_roi_keys(scn_key, source_key=source_key)
        current_extents = _roi_extent_values(info)
        source_extents = _roi_extent_values(source_info)

        record = {
            "name": roi_key_s,
            "x": _roi_info_value(info, "x"),
            "y": _roi_info_value(info, "y"),
            "left": _roi_info_value(info, "left", current_extents.get("min_x")),
            "top": _roi_info_value(info, "top", current_extents.get("min_y")),
            "right": _roi_info_value(info, "right", current_extents.get("max_x")),
            "bottom": _roi_info_value(info, "bottom", current_extents.get("max_y")),
            "width": _roi_info_value(info, "width", current_extents.get("width")),
            "height": _roi_info_value(info, "height", current_extents.get("height")),
            "ImageMinX": source_extents.get("min_x"),
            "ImageMinY": source_extents.get("min_y"),
            "ImageMaxX": source_extents.get("max_x"),
            "ImageMaxY": source_extents.get("max_y"),
            "ImageLeft": _roi_info_value(source_info, "left", source_extents.get("min_x")),
            "ImageTop": _roi_info_value(source_info, "top", source_extents.get("min_y")),
            "ImageRight": _roi_info_value(source_info, "right", source_extents.get("max_x")),
            "ImageBottom": _roi_info_value(source_info, "bottom", source_extents.get("max_y")),
            "ImageWidth": _roi_info_value(source_info, "width", source_extents.get("width")),
            "ImageHeight": _roi_info_value(source_info, "height", source_extents.get("height")),
            "ROIKey": roi_key_s,
            "SourceROIKey": source_key,
            "SCN": scn_name,
            "AnimalName": animal_name,
            "ROINameRaw": roi_name_raw,
        }
        records[roi_key_s] = record

    return records if len(records) > 0 else None


def _roifile_coordinates(roi) -> np.ndarray | None:
    for attr in ["coordinates", "subpixel_coordinates", "integer_coordinates"]:
        value = getattr(roi, attr, None)
        if value is None:
            continue
        if callable(value):
            try:
                value = value()
            except Exception:
                continue
        try:
            arr = np.asarray(value)
        except Exception:
            continue
        if arr.ndim == 2 and arr.shape[1] >= 2 and arr.size > 0:
            return arr[:, :2]
    return None


def _roi_extent_values(info) -> dict:
    """Summarize an ROI into a bounding frame using polygon coordinates first."""
    if isinstance(info, Mapping):
        x_vals = info.get("x", None)
        y_vals = info.get("y", None)
        left = info.get("left", None)
        top = info.get("top", None)
        right = info.get("right", None)
        bottom = info.get("bottom", None)
    else:
        x_vals = getattr(info, "x", None)
        y_vals = getattr(info, "y", None)
        left = getattr(info, "left", None)
        top = getattr(info, "top", None)
        right = getattr(info, "right", None)
        bottom = getattr(info, "bottom", None)

    out = {
        "min_x": None,
        "min_y": None,
        "max_x": None,
        "max_y": None,
        "width": None,
        "height": None,
    }

    try:
        if x_vals is not None and y_vals is not None:
            xs = np.asarray(x_vals, dtype=float).ravel()
            ys = np.asarray(y_vals, dtype=float).ravel()
            xs = xs[np.isfinite(xs)]
            ys = ys[np.isfinite(ys)]
            if xs.size > 0 and ys.size > 0:
                out["min_x"] = float(xs.min())
                out["min_y"] = float(ys.min())
                out["max_x"] = float(xs.max())
                out["max_y"] = float(ys.max())
    except Exception:
        pass

    try:
        left_f = None if left is None else float(left)
        top_f = None if top is None else float(top)
        right_f = None if right is None else float(right)
        bottom_f = None if bottom is None else float(bottom)
    except Exception:
        left_f, top_f, right_f, bottom_f = None, None, None, None

    if out["min_x"] is None and left_f is not None:
        out["min_x"] = left_f
    if out["min_y"] is None and top_f is not None:
        out["min_y"] = top_f
    if out["max_x"] is None and right_f is not None:
        out["max_x"] = right_f
    if out["max_y"] is None and bottom_f is not None:
        out["max_y"] = bottom_f

    if out["min_x"] is not None and out["max_x"] is not None:
        out["width"] = float(out["max_x"] - out["min_x"])
    if out["min_y"] is not None and out["max_y"] is not None:
        out["height"] = float(out["max_y"] - out["min_y"])
    return out


def _read_roi_zip_with_bounds(file_path: str):
    if roifile_read is None:
        return None

    try:
        rois = roifile_read(file_path)
    except Exception:
        return None
    if not isinstance(rois, list):
        rois = [rois]

    try:
        with zipfile.ZipFile(file_path) as zf:
            entry_names = [
                Path(name).stem
                for name in zf.namelist()
                if str(name).lower().endswith(".roi")
            ]
    except Exception:
        return None

    if len(entry_names) != len(rois):
        return None

    roifile_map = {}
    for entry_name, roi in zip(entry_names, rois):
        coords = _roifile_coordinates(roi)
        x_vals = None if coords is None else np.asarray(coords[:, 0], dtype=float)
        y_vals = None if coords is None else np.asarray(coords[:, 1], dtype=float)
        left = getattr(roi, "left", None)
        top = getattr(roi, "top", None)
        right = getattr(roi, "right", None)
        bottom = getattr(roi, "bottom", None)
        try:
            left = None if left is None else float(left)
            top = None if top is None else float(top)
            right = None if right is None else float(right)
            bottom = None if bottom is None else float(bottom)
        except Exception:
            left, top, right, bottom = None, None, None, None
        extents = _roi_extent_values({
            "x": x_vals,
            "y": y_vals,
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
        })
        roifile_map[entry_name] = {
            "x": x_vals,
            "y": y_vals,
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "min_x": extents.get("min_x"),
            "min_y": extents.get("min_y"),
            "max_x": extents.get("max_x"),
            "max_y": extents.get("max_y"),
            "width": extents.get("width"),
            "height": extents.get("height"),
        }

    return _build_roi_records_from_map(roifile_map, include_cropped=True)


def _read_full_roi_zip_with_bounds(file_path: str):
    if roifile_read is None:
        return None

    try:
        rois = roifile_read(file_path)
    except Exception:
        return None
    if not isinstance(rois, list):
        rois = [rois]

    try:
        with zipfile.ZipFile(file_path) as zf:
            entry_names = [
                Path(name).stem
                for name in zf.namelist()
                if str(name).lower().endswith(".roi")
            ]
    except Exception:
        return None

    if len(entry_names) != len(rois):
        return None

    roifile_map = {}
    for entry_name, roi in zip(entry_names, rois):
        coords = _roifile_coordinates(roi)
        x_vals = None if coords is None else np.asarray(coords[:, 0], dtype=float)
        y_vals = None if coords is None else np.asarray(coords[:, 1], dtype=float)
        left = getattr(roi, "left", None)
        top = getattr(roi, "top", None)
        right = getattr(roi, "right", None)
        bottom = getattr(roi, "bottom", None)
        try:
            left = None if left is None else float(left)
            top = None if top is None else float(top)
            right = None if right is None else float(right)
            bottom = None if bottom is None else float(bottom)
        except Exception:
            left, top, right, bottom = None, None, None, None
        extents = _roi_extent_values({
            "x": x_vals,
            "y": y_vals,
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
        })
        roifile_map[entry_name] = {
            "x": x_vals,
            "y": y_vals,
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "min_x": extents.get("min_x"),
            "min_y": extents.get("min_y"),
            "max_x": extents.get("max_x"),
            "max_y": extents.get("max_y"),
            "width": extents.get("width"),
            "height": extents.get("height"),
        }

    return _build_roi_records_from_map(roifile_map, include_cropped=False)


def _finalize_roi_name_labels(roi_df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(roi_df, pd.DataFrame) or roi_df.empty:
        return pd.DataFrame(columns=["AnimalName", "Region", "ImageROI"])

    out = roi_df.copy()

    # If Hemisphere column is populated, construct ImageROI directly
    has_hemisphere = (
        "Hemisphere" in out.columns
        and out["Hemisphere"].fillna("").astype(str).str.strip().ne("").any()
    )

    if has_hemisphere:
        hemisphere = out["Hemisphere"].fillna("").astype(str).str.strip()
        region = out["Region"].fillna("").astype(str).str.strip()
        out["ImageROI"] = hemisphere + region
    else:
        # Old format fallback: assign LH/RH by alternating order per subject
        base = out.get("ROINameRaw", out["Region"]).fillna("").astype(str).str.strip()
        fallback = out["Region"].fillna("").astype(str).str.strip()
        base = base.where(base != "", fallback)
        out["ImageROI"] = [normalize_image_roi_name(value) for value in base]

        # Assign hemisphere by alternating LH/RH within each animal
        for animal, group in out.groupby("AnimalName", sort=False):
            idxs = group.index.tolist()
            for i, idx in enumerate(idxs):
                side = "LH" if i % 2 == 0 else "RH"
                region_val = out.loc[idx, "Region"]
                out.loc[idx, "ImageROI"] = f"{side}{region_val}"

    out["__dup_index__"] = out.groupby(["AnimalName", "ImageROI"]).cumcount() + 1
    out["__dup_size__"] = out.groupby(["AnimalName", "ImageROI"])["ImageROI"].transform("size")
    dup_mask = out["__dup_size__"] > 1
    suffix_mask = dup_mask & (out["__dup_index__"] > 1)
    out.loc[suffix_mask, "ImageROI"] = (
        out.loc[suffix_mask, "ImageROI"]
        + "_"
        + out.loc[suffix_mask, "__dup_index__"].astype(str)
    )
    out = out.drop(columns=["__dup_index__", "__dup_size__"], errors="ignore")
    return out


def _image_roi_name_from_panel_index(index: int) -> str:
    panel_index = max(0, int(index))
    pair_index = (panel_index // 2) + 1
    side = "LH" if (panel_index % 2) == 0 else "RH"
    suffix = "" if pair_index == 1 else str(pair_index)
    return f"{side}SCN{suffix}"


def _align_image_roi_to_master_order(master_region: pd.DataFrame) -> pd.DataFrame:
    if (
        not isinstance(master_region, pd.DataFrame)
        or master_region.empty
        or "AnimalName" not in master_region.columns
        or "Region" not in master_region.columns
    ):
        return pd.DataFrame(columns=["AnimalName", "Region", "ImageROI"])

    records = []
    for animal_name, group in master_region.groupby("AnimalName", sort=False, dropna=False):
        ordered = group.reset_index(drop=True)
        for idx, row in ordered.iterrows():
            region_base = extract_region_base(row["Region"])
            panel_index = max(0, int(idx))
            pair_index = (panel_index // 2) + 1
            side = "LH" if (panel_index % 2) == 0 else "RH"
            suffix = str(pair_index) if pair_index > 1 else ""
            records.append({
                "AnimalName": row["AnimalName"],
                "Region": row["Region"],
                "ImageROI": f"{side}{region_base}{suffix}",
            })
    return pd.DataFrame.from_records(records)


def _normalize_region_key_series(values) -> pd.Series:
    """Canonicalize region identifiers for safe joins across mixed dtypes."""
    series = pd.Series(values, copy=False)
    out = series.fillna("").astype(str).str.strip()
    out = out.str.replace(r"\.0+$", "", regex=True)
    numeric_mask = out.str.fullmatch(r"\d+", na=False)
    out.loc[numeric_mask] = "SCN" + out.loc[numeric_mask]
    out = out.str.replace(r"^(SCN)\.0+$", r"\1", regex=True)
    out = out.str.replace(r"^(SCN\d+)\.0+$", r"\1", regex=True)
    return out


def _region_sort_frame(values, index=None) -> pd.DataFrame:
    region = pd.Series(values, copy=False).fillna("").astype(str).str.strip()
    match = region.str.extract(r"^(?P<base>.*?)(?P<num>\d+)$")
    base = match["base"].fillna(region)
    num = pd.to_numeric(match["num"], errors="coerce")
    missing_num = num.isna().astype(int)
    return pd.DataFrame({
        "__region_base__": base,
        "__region_num_missing__": missing_num,
        "__region_num__": num.fillna(np.inf),
        "__region_text__": region,
    }, index=index if index is not None else region.index)


def _apply_roi_name_map(df: pd.DataFrame, roi_name_map: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df, pd.DataFrame):
        return df
    if (
        not isinstance(roi_name_map, pd.DataFrame)
        or roi_name_map.empty
        or "AnimalName" not in df.columns
        or "Region" not in df.columns
    ):
        return df

    preserved_image_roi = None
    if "ImageROI" in df.columns:
        preserved_image_roi = df["ImageROI"].copy()

    image_roi_cols = [c for c in df.columns if str(c).startswith("ImageROI")]
    base = df.drop(columns=image_roi_cols, errors="ignore").copy()
    base["__AnimalNameKey__"] = base["AnimalName"].map(normalize_animal_name)
    base["__RegionKey__"] = _normalize_region_key_series(base["Region"])
    roi_map = roi_name_map[["AnimalName", "Region", "ImageROI"]].drop_duplicates(
        subset=["AnimalName", "Region"], keep="first"
    ).copy()
    roi_map["__AnimalNameKey__"] = roi_map["AnimalName"].map(normalize_animal_name)
    roi_map["__RegionKey__"] = _normalize_region_key_series(roi_map["Region"])
    roi_map = roi_map.drop(columns=["AnimalName", "Region"], errors="ignore")
    out = base.merge(
        roi_map,
        on=["__AnimalNameKey__", "__RegionKey__"],
        how="left",
    ).drop(columns=["__AnimalNameKey__", "__RegionKey__"], errors="ignore")
    if "ImageROI" in out.columns:
        roi_name = out["ImageROI"].fillna("").astype(str).str.strip()
        if preserved_image_roi is not None and len(preserved_image_roi) == len(out):
            prev_roi = preserved_image_roi.fillna("").astype(str).str.strip()
            roi_name = roi_name.where(roi_name != "", prev_roi)
        region_vals = out["Region"].fillna("").astype(str).str.strip()
        out["ImageROI"] = roi_name.where(roi_name != "", region_vals)
    return out


def _replace_not_included_with_nan(df: pd.DataFrame, columns=None, sentinel=NOT_INCLUDED_SENTINEL):
    """Convert sentinel-like string cells to NaN for numeric-safe aggregation."""
    out = df.copy()
    cols = list(columns) if columns is not None else list(out.columns)
    for col in cols:
        if col not in out.columns:
            continue
        s = out[col]
        if (
            pd.api.types.is_object_dtype(s)
            or pd.api.types.is_string_dtype(s)
            or pd.api.types.is_categorical_dtype(s)
        ):
            mask = s.astype(str).str.contains(str(sentinel), na=False)
            if mask.any():
                out.loc[mask, col] = np.nan
    return out


def _to_numeric_series_excluding_sentinel(series: pd.Series, sentinel=NOT_INCLUDED_SENTINEL) -> pd.Series:
    """Convert a Series to numeric while treating sentinel tokens as missing."""
    s = series.copy()
    if (
        pd.api.types.is_object_dtype(s)
        or pd.api.types.is_string_dtype(s)
        or pd.api.types.is_categorical_dtype(s)
    ):
        mask = s.astype(str).str.contains(str(sentinel), na=False)
        if mask.any():
            s = s.mask(mask)
    return pd.to_numeric(s, errors='coerce')


def _fill_missing_behavior_with_sentinel(
    summary: pd.DataFrame,
    behavior_cols,
    behavior_animals=None,
    sentinel=NOT_INCLUDED_SENTINEL,
) -> pd.DataFrame:
    """Fill missing behaviour cells and absent behaviour rows with sentinel text."""
    out = summary.copy()
    cols = [
        col for col in list(behavior_cols or [])
        if col in out.columns and col != "AnimalName"
    ]
    if len(cols) == 0:
        return out

    animals = {
        str(animal)
        for animal in (behavior_animals or [])
        if pd.notna(animal)
    }
    if "AnimalName" in out.columns:
        animal_series = out["AnimalName"].astype(str)
    else:
        animal_series = pd.Series(out.index.astype(str), index=out.index)

    if len(animals) > 0:
        absent_animals = ~animal_series.isin(animals)
    else:
        absent_animals = pd.Series(False, index=out.index, dtype=bool)

    for col in cols:
        series = out[col].astype("object")
        series_str = series.astype("string")
        sentinel_mask = series_str.str.contains(str(sentinel), na=False)
        blank_mask = series_str.fillna("").str.strip().eq("")
        missing_mask = series.isna() | blank_mask | sentinel_mask | absent_animals
        if missing_mask.any():
            series.loc[missing_mask] = sentinel
            out[col] = series

    return out


def _log1p_nonnegative(series: pd.Series) -> pd.Series:
    """Log-normalize with log1p after dropping negative values."""
    s = pd.to_numeric(series, errors='coerce')
    s = s.where(s >= 0, np.nan)
    with np.errstate(invalid='ignore'):
        return np.log1p(s)


def _zscore_series(series: pd.Series) -> pd.Series:
    """Z-score a numeric series; constant series become 0 for valid rows."""
    s = pd.to_numeric(series, errors='coerce')
    mu = s.mean(skipna=True)
    sigma = s.std(skipna=True, ddof=0)
    if sigma == 0 and s.nunique(dropna=True) > 1:
        # Rescale before squaring subnormal differences; original values stay intact.
        scale = s.abs().max(skipna=True)
        if np.isfinite(scale) and scale > 0:
            s = s / scale
            mu = s.mean(skipna=True)
            sigma = s.std(skipna=True, ddof=0)
    if not np.isfinite(sigma):
        return pd.Series(np.nan, index=s.index, dtype=float)
    if sigma == 0:
        out = pd.Series(np.nan, index=s.index, dtype=float)
        out.loc[s.notna()] = 0.0
        return out
    return (s - mu) / sigma


def _coerce_binary_indicator(series: pd.Series) -> pd.Series:
    """Coerce mixed-type indicator series to boolean with NaN -> False."""
    s = series.copy()
    if pd.api.types.is_bool_dtype(s):
        return s.fillna(False).astype(bool)
    if pd.api.types.is_numeric_dtype(s):
        return s.fillna(0).ne(0)
    text = s.astype(str).str.strip().str.lower()
    mapped = text.map({
        "1": True, "0": False,
        "true": True, "false": False,
        "yes": True, "no": False,
        "y": True, "n": False,
        "t": True, "f": False,
    })
    numeric = pd.to_numeric(text, errors="coerce")
    fallback = numeric.fillna(0).ne(0)
    mapped = mapped.where(mapped.notna(), fallback)
    return mapped.fillna(False).astype(bool)


def _family_spec(family_name: str) -> dict:
    try:
        return COLOC_FAMILY_CONFIGS[str(family_name)]
    except KeyError as exc:
        raise ValueError(f"Unknown coloc family '{family_name}'.") from exc


def _all_family_names() -> list[str]:
    return list(COLOC_FAMILY_CONFIGS.keys())


def _family_any_indicator_columns(df: pd.DataFrame, marker_name: str, family_name: str) -> list[str]:
    family_cfg = _family_spec(family_name)
    prefix = f"{str(marker_name)}_{family_cfg['any']}_"
    return [str(col) for col in df.columns if str(col).startswith(prefix)]


def _family_combo_indicator_columns(df: pd.DataFrame, marker_name: str, family_name: str) -> list[str]:
    family_cfg = _family_spec(family_name)
    prefixes = [
        f"{str(marker_name)}_{family_cfg['combo']}_",
        f"{str(marker_name)}_{family_cfg['combo_any']}_",
    ]
    metric_suffixes = ("_Count", "_Count%", "_CountRaw", "_IntDenTotal", "_MeanIntDen")
    out = []
    for col in df.columns:
        col_s = str(col)
        if not any(col_s.startswith(prefix) for prefix in prefixes):
            continue
        if any(col_s.endswith(suffix) for suffix in metric_suffixes):
            continue
        out.append(col_s)
    return out


def _legacy_combo_indicator_columns(df: pd.DataFrame, marker_name: str) -> list[str]:
    marker_s = str(marker_name)
    prefixes = [f"{marker_s}_Combo_", f"{marker_s}_ComboAny_"]
    metric_suffixes = ("_Count", "_Count%", "_CountRaw", "_IntDenTotal", "_MeanIntDen")
    out = []
    for col in df.columns:
        col_s = str(col)
        if not any(col_s.startswith(prefix) for prefix in prefixes):
            continue
        if any(col_s.endswith(suffix) for suffix in metric_suffixes):
            continue
        out.append(col_s)
    return out


def _all_family_precomputed_columns(df: pd.DataFrame, marker_name: str) -> list[str]:
    out = []
    for family_name in _all_family_names():
        out.extend(_family_any_indicator_columns(df, marker_name, family_name))
        out.extend(_family_combo_indicator_columns(df, marker_name, family_name))
    out.extend(_legacy_combo_indicator_columns(df, marker_name))
    return list(dict.fromkeys(out))


def _all_family_combo_columns(df: pd.DataFrame, marker_name: str) -> list[str]:
    out = []
    for family_name in _all_family_names():
        out.extend(_family_combo_indicator_columns(df, marker_name, family_name))
    out.extend(_legacy_combo_indicator_columns(df, marker_name))
    return list(dict.fromkeys(out))


def _build_family_any_indicator_columns(stain_df: pd.DataFrame, marker_name: str, family_name: str) -> pd.DataFrame:
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    coloc_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['count']))}(?P<m2>.+)$")
    contains_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['contains']))}_(?P<m2>.+)$")

    coloc_cols = {}
    contains_cols = {}
    for col in stain_df.columns:
        col_s = str(col)
        m = coloc_rx.match(col_s)
        if m is not None:
            coloc_cols[str(m.group("m2"))] = col_s
            continue
        m = contains_rx.match(col_s)
        if m is not None:
            contains_cols[str(m.group("m2"))] = col_s

    targets = sorted(set(coloc_cols) | set(contains_cols))
    if len(targets) == 0:
        return pd.DataFrame(index=stain_df.index)

    any_df = pd.DataFrame(index=stain_df.index)
    for target in targets:
        pooled = pd.Series(False, index=stain_df.index)
        if target in coloc_cols:
            pooled = pooled | _coerce_binary_indicator(stain_df[coloc_cols[target]])
        if target in contains_cols:
            pooled = pooled | _coerce_binary_indicator(stain_df[contains_cols[target]])
        any_df[f"{marker_s}_{family_cfg['any']}_{target}"] = pooled.astype(np.int8)
    return any_df


def _build_family_detected_binary_indicator_summaries(
    stain_df: pd.DataFrame,
    marker_name: str,
    *,
    family_name: str,
    detected,
) -> pd.DataFrame:
    return _build_binary_indicator_count_summaries(
        stain_df,
        marker_name,
        family_name=family_name,
        detected=detected,
    )


def _build_family_coloc_count_summaries(stain_df: pd.DataFrame, marker_name: str, family_name: str) -> pd.DataFrame:
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    coloc_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['count']))}(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = coloc_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_family_detected_binary_indicator_summaries(
        stain_df,
        marker_name,
        family_name=family_cfg["raw"],
        detected=detected,
    )


def _build_family_contains_count_summaries(stain_df: pd.DataFrame, marker_name: str, family_name: str) -> pd.DataFrame:
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    contains_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['contains']))}_(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = contains_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_family_detected_binary_indicator_summaries(
        stain_df,
        marker_name,
        family_name=family_cfg["contains"],
        detected=detected,
    )


def _build_family_any_count_summaries(stain_df: pd.DataFrame, marker_name: str, family_name: str) -> pd.DataFrame:
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    any_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['any']))}_(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = any_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_family_detected_binary_indicator_summaries(
        stain_df,
        marker_name,
        family_name=family_cfg["any"],
        detected=detected,
    )


def _rename_family_coloc_mean_summary_columns(mean_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    if not isinstance(mean_df, pd.DataFrame) or mean_df.empty:
        return mean_df

    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    rename_map = {}

    patterns = []
    for family_name in _all_family_names():
        family_cfg = _family_spec(family_name)
        patterns.append((
            re.compile(rf"^{esc}_{re.escape(str(family_cfg['raw']))}_(?P<m2>.+)Mean$"),
            family_cfg["raw"],
        ))
    patterns.extend([
        (re.compile(rf"^{esc}_Coloc_(?P<m2>.+)Mean$"), "VolColoc"),
        (re.compile(rf"^{esc}_Coloc(?P<m2>[^_].+)Mean$"), "VolColoc"),
    ])

    for col in mean_df.columns:
        col_s = str(col)
        for rx, family_prefix in patterns:
            m = rx.match(col_s)
            if m is None:
                continue
            rename_map[col_s] = f"{marker_s}_{family_prefix}_{str(m.group('m2'))}_Mean"
            break

    if len(rename_map) == 0:
        return mean_df
    return mean_df.rename(columns=rename_map)


def _build_family_coloc_combo_summaries(stain_df: pd.DataFrame, marker_name: str, family_name: str):
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    patterns = [
        (family_cfg["count"], re.compile(rf"^{esc}_{re.escape(str(family_cfg['count']))}(?P<m2>.+)$")),
        (family_cfg["contains"], re.compile(rf"^{esc}_{re.escape(str(family_cfg['contains']))}_(?P<m2>.+)$")),
    ]
    kind_rank = {family_cfg["count"]: 0, family_cfg["contains"]: 1}

    detected = []
    for c in stain_df.columns:
        c_s = str(c)
        for kind, rx in patterns:
            m = rx.match(c_s)
            if m is None:
                continue
            marker2 = str(m.group("m2"))
            token = f"{marker2}+" if kind == family_cfg["count"] else f"w{marker2}"
            detected.append((marker2, kind_rank[kind], c_s, token))
            break

    return _build_combo_summaries_from_detected(
        stain_df,
        marker_name,
        family_name=family_cfg["combo"],
        detected=detected,
    )


def _build_family_any_combo_summaries(stain_df: pd.DataFrame, marker_name: str, family_name: str):
    family_cfg = _family_spec(family_name)
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    any_rx = re.compile(rf"^{esc}_{re.escape(str(family_cfg['any']))}_(?P<m2>.+)$")

    detected = []
    for c in stain_df.columns:
        c_s = str(c)
        m = any_rx.match(c_s)
        if m is not None:
            marker2 = str(m.group("m2"))
            detected.append((marker2, 0, c_s, f"{marker2}+"))

    return _build_combo_summaries_from_detected(
        stain_df,
        marker_name,
        family_name=family_cfg["combo_any"],
        detected=detected,
    )


def _is_family_or_legacy_mean_excluded_column(colname: str, marker_name: str) -> bool:
    marker_s = str(marker_name)
    col_s = str(colname)
    if "Count" in col_s:
        return False

    family_prefixes = []
    for family_name in _all_family_names():
        family_cfg = _family_spec(family_name)
        family_prefixes.extend([
            family_cfg["contains"],
            family_cfg["any"],
            family_cfg["combo"],
            family_cfg["combo_any"],
            family_cfg["numcoloc"],
        ])

    legacy_prefixes = ["Contains", "Any", "Combo", "ComboAny", "NumColoc"]
    for prefix in family_prefixes + legacy_prefixes:
        if col_s.startswith(f"{marker_s}_{prefix}_"):
            return True
    return False


def _is_family_or_legacy_coloc_count_column(colname: str, marker_name: str) -> bool:
    marker_s = str(marker_name)
    col_s = str(colname)
    patterns = [rf"^{re.escape(marker_s)}_ColocCount.+$"]
    for family_name in _all_family_names():
        family_cfg = _family_spec(family_name)
        patterns.append(rf"^{re.escape(marker_s)}_{re.escape(str(family_cfg['count']))}.+$")
    return any(re.match(pattern, col_s) for pattern in patterns)


def _legacy_alias_columns_to_ignore_in_summary(df: pd.DataFrame, marker_name: str) -> list[str]:
    marker_s = str(marker_name)
    patterns = [
        re.compile(rf"^{re.escape(marker_s)}_ColocCount.+$"),
        re.compile(rf"^{re.escape(marker_s)}_NonColocCount.+$"),
        re.compile(rf"^{re.escape(marker_s)}_Contains_.+$"),
        re.compile(rf"^{re.escape(marker_s)}_Any_.+$"),
        re.compile(rf"^{re.escape(marker_s)}_NumColoc_.+$"),
        re.compile(rf"^{re.escape(marker_s)}_Combo_.+$"),
        re.compile(rf"^{re.escape(marker_s)}_ComboAny_.+$"),
    ]
    out = []
    for col in df.columns:
        col_s = str(col)
        for rx in patterns:
            if rx.match(col_s):
                out.append(col_s)
                break
    return out


def _any_indicator_columns(df: pd.DataFrame, marker_name: str) -> list[str]:
    """Derived per-object pooled coloc/contains indicator columns."""
    prefix = f"{str(marker_name)}_Any_"
    return [str(col) for col in df.columns if str(col).startswith(prefix)]


def _build_any_indicator_columns(stain_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    """Build per-object pooled indicators where Any = ColocCount OR Contains."""
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    coloc_rx = re.compile(rf"^{esc}_ColocCount(?P<m2>.+)$")
    contains_rx = re.compile(rf"^{esc}_Contains_(?P<m2>.+)$")

    coloc_cols = {}
    contains_cols = {}
    for col in stain_df.columns:
        col_s = str(col)
        m = coloc_rx.match(col_s)
        if m is not None:
            coloc_cols[str(m.group("m2"))] = col_s
            continue
        m = contains_rx.match(col_s)
        if m is not None:
            contains_cols[str(m.group("m2"))] = col_s

    targets = sorted(set(coloc_cols) | set(contains_cols))
    if len(targets) == 0:
        return pd.DataFrame(index=stain_df.index)

    any_df = pd.DataFrame(index=stain_df.index)
    for target in targets:
        pooled = pd.Series(False, index=stain_df.index)
        if target in coloc_cols:
            pooled = pooled | _coerce_binary_indicator(stain_df[coloc_cols[target]])
        if target in contains_cols:
            pooled = pooled | _coerce_binary_indicator(stain_df[contains_cols[target]])
        any_df[f"{marker_s}_Any_{target}"] = pooled.astype(np.int8)
    return any_df


def _build_binary_indicator_count_summaries(
    stain_df: pd.DataFrame,
    marker_name: str,
    *,
    family_name: str,
    detected,
) -> pd.DataFrame:
    """Build per-subject standalone binary-indicator counts and percentages."""
    if "AnimalName" not in stain_df.columns:
        return pd.DataFrame()
    if len(detected) == 0:
        return pd.DataFrame()

    marker_s = str(marker_name)
    detected = sorted(detected, key=lambda t: (str(t[0]), str(t[1])))
    indicator_cols = [c for _, c in detected]
    rename_map = {
        c: f"{marker_s}_{family_name}_{target}_Count"
        for target, c in detected
    }

    base_count_col = f"{marker_s}_Count"
    if base_count_col in stain_df.columns:
        base_count = _to_numeric_series_excluding_sentinel(stain_df[base_count_col]).fillna(0.0)
        base_count = base_count.where(base_count > 0, 0.0)
        base_count = base_count.where(base_count <= 1, 1.0)
    else:
        base_count = pd.Series(1.0, index=stain_df.index, dtype=float)

    valid_mask = base_count > 0
    if not bool(valid_mask.any()):
        return pd.DataFrame()

    work = stain_df.loc[valid_mask, ["AnimalName"] + indicator_cols].copy()
    work_animals = work["AnimalName"].astype(str)
    indicator_numeric = pd.DataFrame(index=work.index)
    for col in indicator_cols:
        indicator_numeric[col] = _coerce_binary_indicator(work[col]).astype(float)

    out_count_df = pd.concat([work[["AnimalName"]], indicator_numeric], axis=1)
    out_count_df = out_count_df.groupby("AnimalName")[indicator_cols].sum().rename(columns=rename_map)

    denom = base_count.loc[valid_mask].groupby(work_animals).sum().replace(0, np.nan)
    out_pct_df = out_count_df.div(denom, axis=0) * 100.0
    out_pct_df = out_pct_df.rename(columns={
        col: f"{str(col)}%"
        for col in out_count_df.columns
    })

    return pd.concat([out_count_df, out_pct_df], axis=1)


def _build_any_count_summaries(stain_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    """Build per-subject standalone Any counts and percentages."""
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    any_rx = re.compile(rf"^{esc}_Any_(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = any_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_binary_indicator_count_summaries(
        stain_df,
        marker_name,
        family_name="Any",
        detected=detected,
    )


def _build_coloc_count_summaries(stain_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    """Build per-subject standalone Coloc counts and percentages."""
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    coloc_rx = re.compile(rf"^{esc}_ColocCount(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = coloc_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_binary_indicator_count_summaries(
        stain_df,
        marker_name,
        family_name="Coloc",
        detected=detected,
    )


def _build_contains_count_summaries(stain_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    """Build per-subject standalone Contains counts and percentages."""
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    contains_rx = re.compile(rf"^{esc}_Contains_(?P<m2>.+)$")

    detected = []
    for col in stain_df.columns:
        col_s = str(col)
        m = contains_rx.match(col_s)
        if m is not None:
            detected.append((str(m.group("m2")), col_s))

    return _build_binary_indicator_count_summaries(
        stain_df,
        marker_name,
        family_name="Contains",
        detected=detected,
    )


def _rename_legacy_coloc_mean_summary_columns(mean_df: pd.DataFrame, marker_name: str) -> pd.DataFrame:
    """Rename raw coloc mean summaries to canonical `<marker>_Coloc_<target>_Mean`."""
    if not isinstance(mean_df, pd.DataFrame) or mean_df.empty:
        return mean_df

    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    canonical_raw_rx = re.compile(rf"^{esc}_Coloc_(?P<m2>.+)Mean$")
    legacy_rx = re.compile(rf"^{esc}_Coloc(?P<m2>[^_].+)Mean$")
    rename_map = {}
    for col in mean_df.columns:
        col_s = str(col)
        m = canonical_raw_rx.match(col_s)
        if m is not None:
            rename_map[col_s] = f"{marker_s}_Coloc_{str(m.group('m2'))}_Mean"
            continue

        m = legacy_rx.match(col_s)
        if m is not None:
            rename_map[col_s] = f"{marker_s}_Coloc_{str(m.group('m2'))}_Mean"

    if len(rename_map) == 0:
        return mean_df
    return mean_df.rename(columns=rename_map)


def _resolve_combo_intden_column(stain_df: pd.DataFrame, marker_name: str) -> str | None:
    """Pick the best per-object IntDen source column for combo IntDen totals."""
    exact = f"{marker_name}_IntDen"
    if exact in stain_df.columns:
        return exact

    esc = re.escape(str(marker_name))
    candidates = [
        str(c) for c in stain_df.columns
        if str(c).startswith(f"{marker_name}_")
        and ("IntDen" in str(c))
        and all(tok not in str(c) for tok in [
            "MeanIntDen", "StdDev", "Median", "Min", "Max",
            "Coloc", "Contains", "ClosestTo", "NumColoc", "NumClosestTo",
            "DistTo", "Ratio", "ROI",
        ])
    ]
    if len(candidates) == 0:
        return None

    def _rank(col: str):
        s = str(col)
        if s == f"{marker_name}_IntDen":
            return (0, len(s), s)
        if re.match(rf"^{esc}_IntDen(?:$|_)", s):
            return (1, len(s), s)
        return (2, len(s), s)

    candidates = sorted(candidates, key=_rank)
    return candidates[0]


def _resolve_combo_mean_intden_column(stain_df: pd.DataFrame, marker_name: str) -> str | None:
    """Pick a per-object MeanIntDen source column for combo mean-intensity summaries."""
    exact = f"{marker_name}_MeanIntDen"
    if exact in stain_df.columns:
        return exact

    esc = re.escape(str(marker_name))
    candidates = [
        str(c) for c in stain_df.columns
        if str(c).startswith(f"{marker_name}_")
        and ("MeanIntDen" in str(c))
        and all(tok not in str(c) for tok in [
            "Coloc", "Contains", "ClosestTo", "NumColoc", "NumClosestTo",
            "DistTo", "Ratio", "ROI",
        ])
    ]
    if len(candidates) == 0:
        return None

    def _rank(col: str):
        s = str(col)
        if s == f"{marker_name}_MeanIntDen":
            return (0, len(s), s)
        if re.match(rf"^{esc}_MeanIntDen(?:$|_)", s):
            return (1, len(s), s)
        return (2, len(s), s)

    candidates = sorted(candidates, key=_rank)
    return candidates[0]


def _combo_indicator_columns(
    df: pd.DataFrame,
    marker_name: str,
    family_name: str = "Combo",
) -> list[str]:
    """Derived per-object combo membership columns stored on marker dataframes."""
    prefix = f"{str(marker_name)}_{str(family_name)}_"
    metric_suffixes = ("_Count", "_Count%", "_IntDenTotal", "_MeanIntDen")
    out = []
    for col in df.columns:
        col_s = str(col)
        if not col_s.startswith(prefix):
            continue
        if any(col_s.endswith(suf) for suf in metric_suffixes):
            continue
        out.append(col_s)
    return out


def _build_combo_summaries_from_detected(
    stain_df: pd.DataFrame,
    marker_name: str,
    family_name: str,
    detected,
):
    """Build per-object combo indicators and per-subject combo summaries."""
    if "AnimalName" not in stain_df.columns:
        return pd.DataFrame(index=stain_df.index), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    if len(detected) == 0:
        return pd.DataFrame(index=stain_df.index), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    marker_s = str(marker_name)
    detected = sorted(detected, key=lambda t: (str(t[0]), int(t[1]), str(t[2]), str(t[3])))
    indicator_cols = [c for _, _, c, _ in detected]
    indicator_tokens = [token for _, _, _, token in detected]

    base_count_col = f"{marker_s}_Count"
    if base_count_col in stain_df.columns:
        base_count = _to_numeric_series_excluding_sentinel(stain_df[base_count_col]).fillna(0.0)
        base_count = base_count.where(base_count > 0, 0.0)
        base_count = base_count.where(base_count <= 1, 1.0)
    else:
        base_count = pd.Series(1.0, index=stain_df.index, dtype=float)

    valid_mask = base_count > 0
    if not bool(valid_mask.any()):
        return pd.DataFrame(index=stain_df.index), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    work = stain_df.loc[valid_mask, ["AnimalName"] + indicator_cols].copy()
    work_animals = work["AnimalName"].astype(str)
    weight = base_count.loc[valid_mask].astype(float)

    bool_df = pd.DataFrame(index=work.index)
    for c in indicator_cols:
        bool_df[c] = _coerce_binary_indicator(work[c])

    signatures = []
    for row in bool_df.itertuples(index=False, name=None):
        parts = []
        for value, token in zip(row, indicator_tokens):
            if not bool(value):
                continue
            # Negative states (e.g., marker-, woMarker) are intentionally
            # omitted from combo names as requested.
            parts.append(str(token))
        signatures.append("_".join(parts) if len(parts) > 0 else "None")
    combo_series = pd.Series(signatures, index=work.index, name="_combo")
    combo_indicator_df = pd.get_dummies(combo_series)
    combo_indicator_df = combo_indicator_df.reindex(
        columns=sorted(combo_indicator_df.columns.tolist()),
        fill_value=0,
    ).astype(np.int8)
    combo_indicator_df = combo_indicator_df.rename(
        columns={sig: f"{marker_s}_{family_name}_{str(sig)}" for sig in combo_indicator_df.columns}
    )
    combo_indicator_df = combo_indicator_df.reindex(stain_df.index, fill_value=0)

    count_input = pd.DataFrame({
        "AnimalName": work_animals,
        "_combo": combo_series,
        "_w": weight,
    })
    combo_count = count_input.groupby(["AnimalName", "_combo"])["_w"].sum().unstack(fill_value=0.0)
    count_cols = {
        c: f"{marker_s}_{family_name}_{str(c)}_Count"
        for c in combo_count.columns
    }
    combo_count = combo_count.rename(columns=count_cols)

    denom = weight.groupby(work_animals).sum().replace(0, np.nan)
    combo_pct = combo_count.div(denom, axis=0) * 100.0
    combo_pct = combo_pct.rename(columns={
        c: f"{str(c)}%"
        for c in combo_count.columns
    })
    combo_count_df = pd.concat([combo_count, combo_pct], axis=1)

    intden_col = _resolve_combo_intden_column(stain_df, marker_s)
    if intden_col is None:
        combo_intden = pd.DataFrame()
    else:
        intden = _to_numeric_series_excluding_sentinel(stain_df[intden_col]).loc[valid_mask].fillna(0.0)
        intden_input = pd.DataFrame({
            "AnimalName": work_animals,
            "_combo": combo_series,
            "_intden": intden,
        })
        combo_intden = intden_input.groupby(["AnimalName", "_combo"])["_intden"].sum().unstack(fill_value=0.0)
        combo_intden = combo_intden.rename(columns={
            c: f"{marker_s}_{family_name}_{str(c)}_IntDenTotal"
            for c in combo_intden.columns
        })

    mean_intden_col = _resolve_combo_mean_intden_column(stain_df, marker_s)
    if mean_intden_col is None:
        combo_mean_intden = pd.DataFrame()
    else:
        mean_intden = _to_numeric_series_excluding_sentinel(stain_df[mean_intden_col]).loc[valid_mask]
        mean_intden_input = pd.DataFrame({
            "AnimalName": work_animals,
            "_combo": combo_series,
            "_mean_intden": mean_intden,
        })
        combo_mean_intden = mean_intden_input.groupby(["AnimalName", "_combo"])["_mean_intden"].mean().unstack()
        combo_mean_intden = combo_mean_intden.rename(columns={
            c: f"{marker_s}_{family_name}_{str(c)}_MeanIntDen"
            for c in combo_mean_intden.columns
        })

    return combo_indicator_df, combo_count_df, combo_intden, combo_mean_intden


def _build_coloc_combo_summaries(stain_df: pd.DataFrame, marker_name: str):
    """
    Build detailed per-object combo indicators and per-subject combo summaries.

    This keeps `ColocCount` and `Contains` as separate positive states.
    """
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    patterns = [
        ("ColocCount", re.compile(rf"^{esc}_ColocCount(?P<m2>.+)$")),
        ("Contains", re.compile(rf"^{esc}_Contains_(?P<m2>.+)$")),
    ]
    kind_rank = {"ColocCount": 0, "Contains": 1}

    detected = []
    for c in stain_df.columns:
        c_s = str(c)
        for kind, rx in patterns:
            m = rx.match(c_s)
            if m is not None:
                marker2 = str(m.group("m2"))
                token = f"{marker2}+" if kind == "ColocCount" else f"w{marker2}"
                detected.append((marker2, kind_rank[kind], c_s, token))
                break

    return _build_combo_summaries_from_detected(
        stain_df,
        marker_name,
        family_name="Combo",
        detected=detected,
    )


def _build_any_combo_summaries(stain_df: pd.DataFrame, marker_name: str):
    """
    Build pooled per-object combo indicators and per-subject combo summaries.

    This uses derived `Any` columns where Any = ColocCount OR Contains.
    """
    marker_s = str(marker_name)
    esc = re.escape(marker_s)
    any_rx = re.compile(rf"^{esc}_Any_(?P<m2>.+)$")

    detected = []
    for c in stain_df.columns:
        c_s = str(c)
        m = any_rx.match(c_s)
        if m is not None:
            marker2 = str(m.group("m2"))
            detected.append((marker2, 0, c_s, f"{marker2}+"))

    return _build_combo_summaries_from_detected(
        stain_df,
        marker_name,
        family_name="ComboAny",
        detected=detected,
    )


def _all_sources_are_sentinel(df: pd.DataFrame, cols, sentinel=NOT_INCLUDED_SENTINEL) -> pd.Series:
    """Row-wise mask: True when all provided source columns are sentinel-like strings."""
    valid_cols = [c for c in cols if c in df.columns]
    if len(valid_cols) == 0:
        return pd.Series(False, index=df.index)

    masks = []
    for col in valid_cols:
        s = df[col]
        if (
            pd.api.types.is_object_dtype(s)
            or pd.api.types.is_string_dtype(s)
            or pd.api.types.is_categorical_dtype(s)
        ):
            m = s.astype(str).str.contains(str(sentinel), na=False)
        else:
            m = pd.Series(False, index=df.index)
        masks.append(m)

    combined = masks[0].copy()
    for m in masks[1:]:
        combined = combined & m
    return combined


def _ensure_animalname_column(df: pd.DataFrame) -> pd.DataFrame:
    """Guarantee a merge-ready `AnimalName` column exists."""
    if not isinstance(df, pd.DataFrame):
        return pd.DataFrame(columns=["AnimalName"])

    out = df.copy()
    if "AnimalName" in out.columns:
        return out

    if out.index.nlevels == 1:
        idx_name = out.index.name
        out = out.reset_index()
        if idx_name is None and "index" in out.columns:
            out = out.rename(columns={"index": "AnimalName"})
        elif idx_name is not None and idx_name in out.columns and idx_name != "AnimalName":
            out = out.rename(columns={idx_name: "AnimalName"})
        if "AnimalName" not in out.columns:
            first_col = out.columns[0] if len(out.columns) > 0 else None
            if first_col is not None:
                out = out.rename(columns={first_col: "AnimalName"})
    else:
        out = out.reset_index()
        if "AnimalName" not in out.columns:
            first_col = out.columns[0] if len(out.columns) > 0 else None
            if first_col is not None:
                out = out.rename(columns={first_col: "AnimalName"})
    return out


def _condition_from_animal_name(values) -> pd.Series:
    """Derive condition token by keeping alphabetic chars from AnimalName."""
    s = pd.Series(values).astype(str)
    return s.map(lambda x: "".join(filter(str.isalpha, x)))


def _fill_intden_totals_with_zero(summary: pd.DataFrame, sentinel=NOT_INCLUDED_SENTINEL) -> pd.DataFrame:
    """
    Ensure IntDenTotal-like columns are zero-filled (never NaN), while preserving
    NOT_INCLUDED sentinel cells as sentinel strings.
    """
    if not isinstance(summary, pd.DataFrame) or summary.empty:
        return summary

    out = summary.copy()
    intden_cols = [c for c in out.columns if "IntDenTotal" in str(c)]
    for col in intden_cols:
        s = out[col]
        if (
            pd.api.types.is_object_dtype(s)
            or pd.api.types.is_string_dtype(s)
            or pd.api.types.is_categorical_dtype(s)
        ):
            sent_mask = s.astype(str).str.contains(str(sentinel), na=False)
            num = pd.to_numeric(s.mask(sent_mask), errors="coerce").fillna(0.0)
            if sent_mask.any():
                mixed = num.astype(object)
                mixed.loc[sent_mask] = sentinel
                out[col] = mixed
            else:
                out[col] = num
        else:
            out[col] = pd.to_numeric(s, errors="coerce").fillna(0.0)
    return out


def _add_marker_scores(summary: pd.DataFrame) -> pd.DataFrame:
    """
    Add marker-level burden and fragmentation scores to summary.

    - burdenScore: mean of z-scored(log1p(feature)) across:
      IntDenTotal, VolumeTotal, SA/SurfaceTotal, and %AreaMean.
    - fragmentationScore: z-scored(log1p(Count / VolumeTotal)).
    """
    if not isinstance(summary, pd.DataFrame) or summary.empty:
        return summary

    out = summary.copy()
    col_set = set(out.columns)
    marker_names = set()

    # Detect marker roots from relevant summary metric columns.
    patterns = [
        re.compile(r"^(?P<marker>.+)_IntDenTotal$"),
        re.compile(r"^(?P<marker>.+)_VolumeTotal$"),
        re.compile(r"^(?P<marker>.+)_(?:SA|Surface)Total$"),
        re.compile(r"^(?P<marker>.+)_Count$"),
        re.compile(r"^(?P<marker>.+)_%AreaMean$"),
    ]
    for col in out.columns:
        col_s = str(col)
        for rx in patterns:
            m = rx.match(col_s)
            if not m:
                continue
            marker = m.group("marker")
            if marker.endswith("_ROI"):
                marker = marker[:-4]
            marker_names.add(marker)
            break

    for marker in sorted(marker_names):
        intden_col = f"{marker}_IntDenTotal"
        volume_col = f"{marker}_VolumeTotal"
        surface_col = (
            f"{marker}_SATotal" if f"{marker}_SATotal" in col_set
            else f"{marker}_SurfaceTotal" if f"{marker}_SurfaceTotal" in col_set
            else None
        )
        area_col = (
            f"{marker}_ROI_%AreaMean" if f"{marker}_ROI_%AreaMean" in col_set
            else f"{marker}_%AreaMean" if f"{marker}_%AreaMean" in col_set
            else None
        )
        count_col = f"{marker}_Count"

        burden_sources = [c for c in [intden_col, volume_col, surface_col, area_col] if c in col_set]
        if len(burden_sources) > 0:
            burden_parts = []
            for col in burden_sources:
                raw = _to_numeric_series_excluding_sentinel(out[col])
                burden_parts.append(_zscore_series(_log1p_nonnegative(raw)))
            burden_df = pd.concat(burden_parts, axis=1)
            burden_score = burden_df.mean(axis=1, skipna=True)
            sentinel_mask = _all_sources_are_sentinel(out, burden_sources)
            if sentinel_mask.any():
                burden_score = burden_score.astype(object)
                burden_score.loc[sentinel_mask] = NOT_INCLUDED_SENTINEL
            out[f"{marker}_burdenScore"] = burden_score

        if count_col in col_set and volume_col in col_set:
            count_s = _to_numeric_series_excluding_sentinel(out[count_col])
            volume_s = _to_numeric_series_excluding_sentinel(out[volume_col])
            denom = volume_s.where(volume_s > 0, np.nan)
            # Compute log1p(count/volume) without overflowing the intermediate ratio.
            with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
                frag_log = np.logaddexp(0., np.log(count_s) - np.log(denom))
            frag_score = _zscore_series(frag_log)
            sentinel_mask = _all_sources_are_sentinel(out, [count_col, volume_col])
            if sentinel_mask.any():
                frag_score = frag_score.astype(object)
                frag_score.loc[sentinel_mask] = NOT_INCLUDED_SENTINEL
            out[f"{marker}_fragmentationScore"] = frag_score

    return out


def _standardize_csv_columns_legacy(df):
    """Standardize CSV format: ensure Region/Hemisphere columns exist.

    New format: has Hemisphere + Region columns.
    Old format: has SCN column — convert to Region, add empty Hemisphere.
    Also drops pre-computed marker-specific columns from new-format CSVs.
    """
    cols = set(df.columns)

    if 'Region' in cols:
        # New format — normalize hemisphere and drop pre-computed columns
        if 'Hemisphere' in cols:
            df['Hemisphere'] = df['Hemisphere'].fillna('').apply(normalize_hemisphere)
        else:
            df['Hemisphere'] = ''
        if 'ROI' not in cols:
            df['ROI'] = 'SCN'
        # Drop pre-computed volumetric/helper columns that the pipeline will
        # recompute, while preserving incoming CPC columns from the CSV schema.
        def _should_drop_precomputed(colname):
            col_s = str(colname)
            if col_s.endswith('_um'):
                return True
            if '_DistToClosest_' in col_s or '_ClosestTo_' in col_s or '_NumClosestTo_' in col_s:
                return True
            if '_VolNumColoc_' in col_s or '_VolContains_' in col_s:
                return True
            if '_NumColoc_' in col_s and '_CPCNumColoc_' not in col_s:
                return True
            if '_Contains_' in col_s and '_CPCContains_' not in col_s:
                return True
            if '_VolAny_' in col_s or '_CPCAny_' in col_s or '_Any_' in col_s:
                return True
            if '_VolCombo_' in col_s or '_VolComboAny_' in col_s:
                return True
            if '_CPCCombo_' in col_s or '_CPCComboAny_' in col_s:
                return True
            if '_Combo_' in col_s or '_ComboAny_' in col_s:
                return True
            if re.match(r'^.+_VolColocCount.+$', col_s):
                return True
            if re.match(r'^.+_CPCColocCount.+$', col_s):
                return True
            if re.match(r'^.+_ColocCount.+$', col_s):
                return True
            if re.match(r'^.+_NonColocCount.+$', col_s):
                return True
            return False

        drop_cols = [c for c in df.columns if _should_drop_precomputed(c)]
        if drop_cols:
            df = df.drop(columns=drop_cols)
        # Drop legacy SCN column if both exist
        if 'SCN' in cols:
            df = df.drop(columns=['SCN'])
    elif 'SCN' in cols:
        # Old format — convert SCN to Region, default ROI to SCN
        df = df.rename(columns={'SCN': 'Region'})
        df['Region'] = 'SCN' + df['Region'].astype(str)
        df['Hemisphere'] = ''
        df['ROI'] = 'SCN'
    else:
        # Neither column — add empty placeholders
        df['Region'] = ''
        df['Hemisphere'] = ''
        df['ROI'] = 'SCN'

    # Normalize numeric week identifiers (e.g. "Week2" → "WeekTwo") so that
    # ROI Intensities CSVs match the written-out names used by Objects and
    # Attributes CSVs.  replace_week_int is a no-op on already-normalized
    # names, so this is safe for all CSV formats.
    if 'Animal Name' in df.columns:
        df['Animal Name'] = df['Animal Name'].fillna('').astype(str).map(replace_week_int)

    return df


def _get_stain_name_and_df_legacy(file_path):
    """Read a CSV and return (stain_name, DataFrame)."""
    stain_name = os.path.splitext(os.path.basename(file_path))[0]
    df = pd.read_csv(file_path)
    df = _standardize_csv_columns_legacy(df)
    return stain_name, df


def _strip_excel_numeric_text_markers(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        series = out[col]
        if not (
            pd.api.types.is_object_dtype(series)
            or pd.api.types.is_string_dtype(series)
            or pd.api.types.is_categorical_dtype(series)
        ):
            continue
        out[col] = series.map(
            lambda value: re.sub(
                r"^'(?=[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$)",
                "",
                str(value).strip(),
            )
            if isinstance(value, str)
            else value
        )
    return out


def _compact_token(value) -> str:
    return re.sub(r"[\s_]+", "", str(value).strip())


def _region_id_values(values) -> pd.Series:
    out = pd.Series(values, copy=False).fillna("").astype(str).str.strip()
    out = out.str.replace(r"\.0+$", "", regex=True)
    numeric = pd.to_numeric(out, errors="coerce")
    finite_numeric = numeric.notna() & np.isfinite(numeric)
    whole_numeric = finite_numeric & np.isclose(numeric, np.round(numeric))
    out.loc[whole_numeric] = numeric.loc[whole_numeric].round().astype(int).astype(str)
    return out


def _roi_base_from_properties_name(stain_name: str, df: pd.DataFrame) -> str:
    match = re.match(
        r"^(?P<base>.+?)\s+ROI\s+Properties$",
        str(stain_name).strip(),
        flags=re.IGNORECASE,
    )
    if match is not None:
        return _compact_token(match.group("base")).upper()

    candidates = [
        str(col).strip()
        for col in df.columns
        if str(col).strip() not in {"Animal Name", "AnimalName", "Region"}
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", str(col).strip())
    ]
    if candidates:
        return _compact_token(candidates[0]).upper()
    return "SCN"


def _derive_hemisphere_from_region(values) -> pd.Series:
    compact = pd.Series(values, copy=False).fillna("").astype(str).map(_compact_token).str.upper()
    return compact.map(
        lambda value: "LH" if value.startswith("LH") else "RH" if value.startswith("RH") else ""
    )


def _standardize_roi_property_table(df: pd.DataFrame, stain_name: str) -> pd.DataFrame:
    out = df.copy()
    roi_base = _roi_base_from_properties_name(stain_name, out)

    if "Hemisphere" in out.columns:
        out["Hemisphere"] = out["Hemisphere"].fillna("").apply(normalize_hemisphere)
    elif "Region" in out.columns:
        out["Hemisphere"] = _derive_hemisphere_from_region(out["Region"])
    else:
        out["Hemisphere"] = ""

    id_col = next(
        (col for col in out.columns if str(col).strip().casefold() == roi_base.casefold()),
        None,
    )
    if id_col is not None:
        ids = _region_id_values(out[id_col])
        nonempty = ids.ne("")
        region_values = roi_base + ids
        if "Region" in out.columns:
            out["ROINameRaw"] = out["Region"]
        out.loc[nonempty, "Region"] = region_values.loc[nonempty]
        out.loc[nonempty, "ROI"] = region_values.loc[nonempty]
        out = out.drop(columns=[id_col])
    elif "ROI" in out.columns:
        out["ROI"] = out["ROI"].fillna("").astype(str).str.strip()
        out["Region"] = out["ROI"].where(out["ROI"] != "", out.get("Region", ""))
    elif "Region" in out.columns:
        out["ROI"] = out["Region"].fillna("").astype(str).map(extract_region_base)
    else:
        out["Region"] = ""
        out["ROI"] = roi_base

    return out


def _roi_values_are_region_ids(values) -> pd.Series:
    roi = pd.Series(values, copy=False).fillna("").astype(str).str.strip()
    return roi.str.fullmatch(r"[A-Za-z][A-Za-z_-]*\d+", na=False)


def _standardize_marker_region_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "Hemisphere" in out.columns:
        out["Hemisphere"] = out["Hemisphere"].fillna("").apply(normalize_hemisphere)
    else:
        out["Hemisphere"] = ""

    if "ROI" in out.columns:
        out["ROI"] = out["ROI"].fillna("").astype(str).str.strip()
        if "Region" in out.columns:
            region = out["Region"].fillna("").astype(str).str.strip()
            roi_has_ids = _roi_values_are_region_ids(out["ROI"])
            region_has_ids = region.str.fullmatch(r"[A-Za-z][A-Za-z_-]*\d+", na=False)
            replace_region = roi_has_ids & (~region_has_ids | (region == ""))
            if replace_region.any():
                out.loc[replace_region, "Region"] = out.loc[replace_region, "ROI"]
        else:
            out["Region"] = out["ROI"]
    elif "Region" in out.columns:
        out["ROI"] = out["Region"].fillna("").astype(str).map(extract_region_base)
    else:
        out["Region"] = ""
        out["ROI"] = "SCN"

    return out


def _standardize_csv_columns(df, *, table_role=None, stain_name=None):
    """Standardize legacy and current ImageJ CSV exports."""
    df = _strip_excel_numeric_text_markers(df)
    metadata_cols = [c for c in df.columns if str(c).strip() in IMPORT_METADATA_COLUMNS]
    if metadata_cols:
        df = df.drop(columns=metadata_cols)

    role_s = "" if table_role is None else str(table_role)
    is_roi_properties = role_s == "ROIs" and "ROI Properties" in str(stain_name)
    if is_roi_properties:
        df = _standardize_roi_property_table(df, str(stain_name))

    cols = set(df.columns)
    if "Region" in cols:
        if not is_roi_properties:
            df = _standardize_marker_region_columns(df)

        def _should_drop_precomputed(colname):
            col_s = str(colname)
            if col_s.endswith("_um"):
                return True
            if re.match(r"^.+_VolColoc\d+_.+$", col_s):
                return True
            if "_DistToClosest_" in col_s or "_ClosestTo_" in col_s or "_NumClosestTo_" in col_s:
                return True
            if "_VolNumColoc_" in col_s or "_VolContains_" in col_s:
                return True
            if "_NumColoc_" in col_s and "_CPCNumColoc_" not in col_s:
                return True
            if "_Contains_" in col_s and "_CPCContains_" not in col_s:
                return True
            if "_VolAny_" in col_s or "_CPCAny_" in col_s or "_Any_" in col_s:
                return True
            if "_VolCombo_" in col_s or "_VolComboAny_" in col_s:
                return True
            if "_CPCCombo_" in col_s or "_CPCComboAny_" in col_s:
                return True
            if "_Combo_" in col_s or "_ComboAny_" in col_s:
                return True
            if re.match(r"^.+_VolColocCount.+$", col_s):
                return True
            if re.match(r"^.+_CPCColocCount.+$", col_s):
                return True
            if re.match(r"^.+_ColocCount.+$", col_s):
                return True
            if re.match(r"^.+_NonColocCount.+$", col_s):
                return True
            return False

        drop_cols = [c for c in df.columns if _should_drop_precomputed(c)]
        if drop_cols:
            df = df.drop(columns=drop_cols)
        if "SCN" in cols:
            df = df.drop(columns=["SCN"])
    elif "SCN" in cols:
        df = df.rename(columns={"SCN": "Region"})
        df["Region"] = "SCN" + df["Region"].astype(str)
        df["Hemisphere"] = ""
        df["ROI"] = "SCN"
    else:
        df["Region"] = ""
        df["Hemisphere"] = ""
        df["ROI"] = "SCN"

    if "Animal Name" in df.columns:
        df["Animal Name"] = df["Animal Name"].fillna("").astype(str).map(replace_week_int)

    return df


def _get_stain_name_and_df(file_path, *, table_role=None):
    """Read a CSV and return (stain_name, DataFrame)."""
    stain_name = os.path.splitext(os.path.basename(file_path))[0]
    df = pd.read_csv(file_path)
    df = _standardize_csv_columns(df, table_role=table_role, stain_name=stain_name)
    return stain_name, df


class Experiment:
    """
    A single imaging experiment — imports data from an ImageJ pipeline
    output folder, processes markers, and creates summary statistics.
    """

    def __init__(self, name, filePath, threshold=None):
        self.name = name
        resolved_paths = resolve_experiment_paths(filePath)
        if resolved_paths is None:
            self.filePath = check_directory(filePath) or filePath
            self.source_root = _infer_experiment_root(self.filePath)
            self.data_layout = "unknown"
        else:
            self.filePath = resolved_paths["data_path"]
            self.source_root = resolved_paths["root_path"]
            self.data_layout = resolved_paths["layout"]
        self.data = {}
        self.markers = set()
        self.threshold = Config.THRESHOLD if threshold is None else threshold
        self._provenance_sources = []

    def _declare_provenance_source(self, path, role):
        path = os.path.abspath(os.fspath(path))
        entry = {
            "path": path,
            "role": str(role),
            "project_root": self.source_root,
        }
        if entry not in self._provenance_sources:
            self._provenance_sources.append(entry)

    # ── Import ─────────────────────────────────────────────────────────

    def importCSVs(self, progress=True):
        """Import all CSV/ZIP files from the experiment folder structure."""
        labels_path = os.path.join(self.filePath, "Condition Labels.csv")
        if os.path.exists(labels_path):
            self.condition_labels = pd.read_csv(labels_path)
            self._declare_provenance_source(labels_path, "condition_labels")

        threshold = self.threshold
        tasks = []
        for subfolder_name in sorted(os.listdir(self.filePath)):
            subfolder_path = os.path.join(self.filePath, subfolder_name)
            if not os.path.isdir(subfolder_path):
                continue
            if subfolder_name not in ATTRIBUTE_DICT:
                continue
            class_type = ATTRIBUTE_DICT[subfolder_name]
            for filename in sorted(os.listdir(subfolder_path)):
                file_path = os.path.join(subfolder_path, filename)
                if filename.endswith('.csv') or filename.endswith('.zip'):
                    tasks.append((subfolder_name, class_type, filename, file_path))

        def _import_task_rank(task):
            subfolder_name, class_type, filename, _ = task
            filename_s = str(filename)
            if subfolder_name == "ROIs" and filename_s.endswith(".csv") and "ROI Properties" in filename_s:
                return (0, filename_s)
            if class_type == Attribute:
                return (1, filename_s)
            if class_type == objectMarker:
                return (2, filename_s)
            if class_type == cellMarker:
                return (3, filename_s)
            if class_type == Antibody:
                return (4, filename_s)
            return (9, filename_s)

        tasks = sorted(tasks, key=_import_task_rank)

        tracker = ProgressTracker(
            f"{self.name} importCSVs",
            total=len(tasks),
            unit="file",
            enabled=progress and len(tasks) > 0,
        )
        csv_count = 0
        zip_count = 0
        category_counts = defaultdict(int)

        for subfolder_name, class_type, filename, file_path in tasks:
            tracker.start_item(filename, detail=subfolder_name)
            self._declare_provenance_source(
                file_path,
                "raw_csv" if filename.endswith(".csv") else "roi_zip",
            )

            if filename.endswith('.csv'):
                stain_name, stain_df = _get_stain_name_and_df(
                    file_path,
                    table_role=subfolder_name,
                )
                self.markers.add(stain_name)
                csv_count += 1
                category_counts[subfolder_name] += 1

                if class_type == Antibody:
                    key = stain_name + "_ROI"
                else:
                    key = stain_name

                if class_type == Attribute:
                    self.data[key] = Attribute(key, stain_df, self)
                else:
                    args = [key, stain_df, self, stainColors[stain_name]]
                    if class_type == objectMarker:
                        args.append(threshold)
                    self.data[key] = class_type(*args)

            elif filename.endswith('.zip'):
                zip_count += 1
                category_counts[subfolder_name] += 1
                cropped_rois = _read_roi_zip_with_bounds(file_path)
                full_rois = _read_full_roi_zip_with_bounds(file_path)
                if cropped_rois is None or full_rois is None:
                    roi_data = read_roi_zip(file_path)
                    if cropped_rois is None:
                        cropped_rois = _build_roi_records_from_map(roi_data, include_cropped=True)
                    if full_rois is None:
                        full_rois = _build_roi_records_from_map(roi_data, include_cropped=False)
                self.data['ROIs'] = Attribute(
                    "ROIs", pd.DataFrame.from_dict(cropped_rois, orient='index'), self
                )
                if full_rois is not None:
                    self.data['ROIs To Draw'] = Attribute(
                        "ROIs To Draw", pd.DataFrame.from_dict(full_rois, orient='index'), self
                    )
            tracker.finish_item(filename)

        summary_parts = []
        if csv_count > 0:
            summary_parts.append(f"{csv_count} tables")
        if len(self.markers) > 0:
            summary_parts.append(f"{len(self.markers)} markers")
        if zip_count > 0:
            summary_parts.append(f"{zip_count} ROI zips")
        if len(category_counts) > 0:
            summary_parts.append(", ".join([f"{k}: {v}" for k, v in sorted(category_counts.items())]))
        self._last_csv_import_summary = " | ".join(summary_parts) if len(summary_parts) > 0 else "No CSV/ZIP files found"
        tracker.close(self._last_csv_import_summary)
        return self.data

    # ── Processing pipeline ────────────────────────────────────────────

    def processData(self, import_images=True, progress=True):
        """Run the full processing pipeline."""
        tracker = ProgressTracker(
            f"{self.name} processData",
            total=7,
            unit="step",
            enabled=progress,
        )

        tracker.start_item("Import CSVs")
        self.importCSVs(progress=progress)
        tracker.finish_item("Import CSVs", detail=getattr(self, "_last_csv_import_summary", None))

        tracker.start_item("Closest Distances")
        self.addClosestDistances(progress=progress)
        tracker.finish_item("Closest Distances", detail=getattr(self, "_last_closest_summary", None))

        tracker.start_item("Assign SCNs")
        self.assign_scn_number()
        tracker.finish_item("Assign SCNs", detail=getattr(self, "_last_scn_summary", None))

        tracker.start_item("Ventricle Distances")
        if 'ROIs' in self.data:
            self.addVentricleDistances(progress=progress)
            vent_detail = getattr(self, "_last_ventricle_summary", None)
        else:
            vent_detail = "Skipped: no ROI ventricle data"
        tracker.finish_item("Ventricle Distances", detail=vent_detail)

        tracker.start_item("Create Summary")
        self.createSummary(progress=progress)
        tracker.finish_item("Create Summary", detail=getattr(self, "_last_summary_summary", None))

        tracker.start_item("Create Save Paths")
        self.createSavePaths()
        self._last_save_path_summary = "Output paths configured"
        tracker.finish_item("Create Save Paths", detail=self._last_save_path_summary)

        tracker.start_item("Import Images" if import_images else "Skip Images")
        if import_images:
            self.importImages(progress=progress)
            image_detail = getattr(self, "_last_image_import_summary", None)
        else:
            self.images = None
            self.imagesDict = {}
            image_detail = "Skipped image import"
        tracker.finish_item("Import Images" if import_images else "Skip Images", detail=image_detail)

        animals = int(self.summary.shape[0]) if isinstance(getattr(self, "summary", None), pd.DataFrame) else 0
        tables = len(getattr(self, "data", {}))
        self._last_process_summary = f"{tables} data tables | {animals} subjects"
        tracker.close(self._last_process_summary + f" | Total: {format_elapsed(time.perf_counter() - tracker.run_start)}")
        return self.data

    # ── Summary creation ───────────────────────────────────────────────

    @property
    def summary(self):
        """Backward-compat: return the SCN summary from summaries dict."""
        if not hasattr(self, 'summaries') or not self.summaries:
            return pd.DataFrame(columns=["AnimalName"])
        return self.summaries.get('SCN', next(iter(self.summaries.values())))

    @summary.setter
    def summary(self, value):
        """Backward-compat setter: store as SCN summary."""
        if not hasattr(self, 'summaries'):
            self.summaries = {}
        if isinstance(value, pd.DataFrame):
            self.summaries['SCN'] = value

    def createSummary(self, progress=True):
        stains = list(self.data.values())
        to_drop = ['Region', 'AnimalName', 'Condition', 'Label', 'ImageROI',
                    'ROINameRaw', 'Hemisphere', 'ROI']

        # Pre-compute combo indicators once (side effect on stain.df)
        for stain in stains:
            stain_df = stain.df.copy()
            existing = _all_family_precomputed_columns(stain_df, stain.name)
            if len(existing) > 0:
                stain_df = stain_df.drop(columns=existing, errors='ignore')
            if len(existing) > 0:
                stain.df = stain.df.drop(columns=existing, errors='ignore')
            for family_name in _all_family_names():
                any_indicator_df = _build_family_any_indicator_columns(stain_df, stain.name, family_name)
                if not any_indicator_df.empty:
                    for any_col in any_indicator_df.columns:
                        stain_df[any_col] = any_indicator_df[any_col].astype(np.int8)
                        stain.df[any_col] = any_indicator_df[any_col].astype(np.int8)

                combo_indicator_df, _, _, _ = _build_family_coloc_combo_summaries(
                    stain_df,
                    stain.name,
                    family_name,
                )
                if not combo_indicator_df.empty:
                    for combo_col in combo_indicator_df.columns:
                        stain_df[combo_col] = combo_indicator_df[combo_col].astype(np.int8)
                        stain.df[combo_col] = combo_indicator_df[combo_col].astype(np.int8)

                combo_any_indicator_df, _, _, _ = _build_family_any_combo_summaries(
                    stain_df,
                    stain.name,
                    family_name,
                )
                if not combo_any_indicator_df.empty:
                    for combo_col in combo_any_indicator_df.columns:
                        stain_df[combo_col] = combo_any_indicator_df[combo_col].astype(np.int8)
                        stain.df[combo_col] = combo_any_indicator_df[combo_col].astype(np.int8)

        # Discover ROI bases from marker/intensity data first. ROI property
        # tables are normalization inputs and should not create marker-empty
        # summaries by themselves.
        all_roi_bases = set()
        marker_roi_bases = set()
        for stain in stains:
            if 'ROI' in stain.df.columns:
                for v in stain.df['ROI'].dropna().astype(str).unique():
                    roi_base = extract_region_base(v)
                    all_roi_bases.add(roi_base)
                    if isinstance(stain, (objectMarker, cellMarker, Antibody)):
                        marker_roi_bases.add(roi_base)
        if marker_roi_bases:
            all_roi_bases = marker_roi_bases
        if not all_roi_bases:
            all_roi_bases = {'SCN'}

        tracker = ProgressTracker(
            f"{self.name} createSummary",
            total=len(all_roi_bases) * len(stains),
            unit="table",
            enabled=progress and len(stains) > 0,
        )

        self.summaries = {}
        for roi_base in sorted(all_roi_bases):
            summary_dfs = []
            behavior_animals = set()
            behavior_summary_cols = set()

            for stain in stains:
                tracker.start_item(f"{roi_base}/{getattr(stain, 'name', type(stain).__name__)}")
                stain_df = stain.df.copy()
                is_behavior = str(getattr(stain, "name", "")).casefold() in {"behaviour", "behavior"}

                # Filter to this ROI base
                if 'ROI' in stain_df.columns:
                    mask = stain_df['ROI'].fillna('').astype(str).apply(
                        lambda v, rb=roi_base: extract_region_base(v) == rb
                    )
                    stain_df = stain_df[mask]
                if stain_df.empty:
                    tracker.finish_item(f"{roi_base}/{getattr(stain, 'name', type(stain).__name__)}")
                    continue

                existing = _all_family_combo_columns(stain_df, stain.name)
                if len(existing) > 0:
                    stain_df = stain_df.drop(columns=existing, errors='ignore')
                legacy_alias_cols = _legacy_alias_columns_to_ignore_in_summary(stain_df, stain.name)
                if len(legacy_alias_cols) > 0:
                    stain_df = stain_df.drop(columns=legacy_alias_cols, errors='ignore')
                metric_cols = [c for c in stain_df.columns if c not in to_drop]
                stain_df = _replace_not_included_with_nan(stain_df, columns=metric_cols)
                animal_index = stain_df.groupby('AnimalName').size().index

                if is_behavior and "AnimalName" in stain_df.columns:
                    behavior_animals.update(stain_df["AnimalName"].dropna().astype(str).tolist())

                mean_candidate_cols = [
                    c for c in metric_cols
                    if 'Count' not in str(c)
                    and not _is_family_or_legacy_mean_excluded_column(c, stain.name)
                ]
                if len(mean_candidate_cols) > 0:
                    mean_source = stain_df[mean_candidate_cols].copy()
                    mean_numeric = mean_source.apply(pd.to_numeric, errors='coerce')
                else:
                    mean_source = pd.DataFrame(index=stain_df.index)
                    mean_numeric = mean_source

                mean_cols = [c for c in mean_numeric.columns if mean_numeric[c].notna().any()]
                other_cols = [c for c in mean_candidate_cols if c not in mean_cols]

                if len(mean_cols) > 0:
                    grouped_numeric = grouped_mean(pd.concat(
                        [stain_df[['AnimalName']], mean_numeric[mean_cols]],
                        axis=1
                    ), 'AnimalName', mean_cols)
                    mean_df = grouped_numeric.add_suffix('Mean')
                    mean_df = _rename_family_coloc_mean_summary_columns(mean_df, stain.name)
                else:
                    mean_df = pd.DataFrame(index=animal_index.copy())

                if len(other_cols) > 0:
                    other_df = stain_df.groupby('AnimalName')[other_cols].first()
                else:
                    other_df = pd.DataFrame(index=animal_index.copy())

                count_cols = [
                    c for c in get_columns(stain_df, regex_string='Count')
                    if not _is_family_or_legacy_coloc_count_column(c, stain.name)
                    and not re.match(rf"^{re.escape(str(stain.name))}_NonColocCount.+$", str(c))
                ]
                if len(count_cols) > 0:
                    count_numeric = stain_df[count_cols].apply(pd.to_numeric, errors='coerce')
                    count_numeric = count_numeric.where((count_numeric <= 1) | count_numeric.isna(), 1)
                    count_numeric['AnimalName'] = stain_df['AnimalName']
                    count_df = count_numeric.groupby('AnimalName')[count_cols].sum()
                    count_df = add_coloc_percentages(count_df)
                else:
                    count_df = pd.DataFrame(index=animal_index.copy())
                family_summary_blocks = []
                for family_name in _all_family_names():
                    family_summary_blocks.extend([
                        _build_family_coloc_count_summaries(stain_df, stain.name, family_name),
                        _build_family_contains_count_summaries(stain_df, stain.name, family_name),
                        _build_family_any_count_summaries(stain_df, stain.name, family_name),
                    ])

                    _, combo_count_df, combo_intden_df, combo_mean_intden_df = _build_family_coloc_combo_summaries(
                        stain_df,
                        stain.name,
                        family_name,
                    )
                    _, combo_any_count_df, combo_any_intden_df, combo_any_mean_intden_df = _build_family_any_combo_summaries(
                        stain_df,
                        stain.name,
                        family_name,
                    )
                    family_summary_blocks.extend([
                        combo_count_df,
                        combo_any_count_df,
                        combo_mean_intden_df,
                        combo_any_mean_intden_df,
                        combo_intden_df,
                        combo_any_intden_df,
                    ])

                sum_cols = get_columns(stain_df, regex_string='Volume|IntDen|Surface',
                                       exclude=['Mean', 'ROI', 'Ratio'])
                if len(sum_cols) > 0:
                    sum_numeric = stain_df[sum_cols].apply(pd.to_numeric, errors='coerce')
                    sum_numeric['AnimalName'] = stain_df['AnimalName']
                    sum_df = sum_numeric.groupby('AnimalName')[sum_cols].sum().add_suffix('Total')
                else:
                    sum_df = pd.DataFrame(index=animal_index.copy())

                for block in [mean_df, count_df, *family_summary_blocks, sum_df, other_df]:
                    block = _ensure_animalname_column(block)
                    summary_dfs.append(block)
                    if is_behavior:
                        behavior_summary_cols.update(
                            col for col in block.columns
                            if col != "AnimalName"
                        )
                tracker.finish_item(f"{roi_base}/{getattr(stain, 'name', type(stain).__name__)}")

            if not summary_dfs:
                continue

            roi_summary = reduce(
                lambda l, r: pd.merge(l, r, left_on='AnimalName', right_on='AnimalName', how='outer'),
                summary_dfs
            )
            if "AnimalName" in roi_summary.columns:
                roi_summary["Condition"] = _condition_from_animal_name(roi_summary["AnimalName"])
            else:
                roi_summary["Condition"] = _condition_from_animal_name(roi_summary.index)

            # numSections: count unique Regions per subject within this ROI base.
            # Supports both the legacy single "ROI Properties" table and the
            # current named files such as "SCN ROI Properties.csv".
            roi_prop_frames = []
            for key, value in self.data.items():
                if "ROI Properties" not in str(key):
                    continue
                roi_props = getattr(value, "df", None)
                if not isinstance(roi_props, pd.DataFrame) or roi_props.empty:
                    continue
                if 'ROI' in roi_props.columns:
                    roi_mask = roi_props['ROI'].fillna('').astype(str).apply(
                        lambda v, rb=roi_base: extract_region_base(v) == rb
                    )
                    roi_props = roi_props[roi_mask]
                roi_prop_frames.append(roi_props)
            try:
                if len(roi_prop_frames) == 0:
                    raise KeyError("ROI Properties")
                roi_props_filtered = pd.concat(roi_prop_frames, ignore_index=True)
                sections = (
                    roi_props_filtered
                    .groupby('AnimalName')['Region'].nunique()
                    .reset_index(name='numSections')
                )
                roi_summary = roi_summary.merge(sections, on='AnimalName', how='left')
            except KeyError:
                roi_summary['numSections'] = 1

            summed_cols = get_columns(roi_summary, regex_string="Count|IntDen|Volume|Surface",
                                       exclude=["Mean", "%"])
            roi_summary[summed_cols] = roi_summary[summed_cols].div(
                roi_summary['numSections'], axis=0
            )
            raw_count_cols = [c for c in summed_cols if str(c).endswith('_Count')]
            raw_count_df = (
                roi_summary[raw_count_cols].copy()
                if len(raw_count_cols) > 0 else pd.DataFrame(index=roi_summary.index)
            )
            area_mean = None
            if 'ROI_Area' in roi_summary.columns:
                area_mean = pd.to_numeric(roi_summary['ROI_Area'], errors='coerce')
            elif 'AreaMean' in roi_summary.columns:
                area_mean = pd.to_numeric(roi_summary['AreaMean'], errors='coerce')
            elif 'Area(um^2)Mean' in roi_summary.columns:
                area_mean = pd.to_numeric(roi_summary['Area(um^2)Mean'], errors='coerce')
            elif 'Area(pixel)Mean' in roi_summary.columns:
                area_mean = (
                    convert_pixels_to_microns(convert_pixels_to_microns(
                        pd.to_numeric(roi_summary['Area(pixel)Mean'], errors='coerce')
                    ))
                )
            if area_mean is not None:
                roi_summary['ROI_Area'] = area_mean

            section_volume_um3 = None
            if 'VolumeMean' in roi_summary.columns:
                section_volume_um3 = pd.to_numeric(roi_summary['VolumeMean'], errors='coerce')
            elif 'Volume(micron^3)Mean' in roi_summary.columns:
                section_volume_um3 = pd.to_numeric(
                    roi_summary['Volume(micron^3)Mean'], errors='coerce'
                )
            elif 'Volume(mm^3)Mean' in roi_summary.columns:
                section_volume_um3 = (
                    pd.to_numeric(roi_summary['Volume(mm^3)Mean'], errors='coerce')
                    * 1_000_000_000.0
                )
            elif area_mean is not None:
                section_volume_um3 = area_mean * Config.SECTION_THICKNESS_UM

            if section_volume_um3 is None:
                section_volume_um3 = pd.Series(np.nan, index=roi_summary.index, dtype=float)

            roi_summary['ROI_Volume'] = section_volume_um3
            roi_summary['Volume0p1mm3'] = section_volume_um3 / 100000000.0
            roi_summary['CountNormFactor'] = np.where(
                pd.to_numeric(roi_summary['Volume0p1mm3'], errors='coerce') > 0,
                1.0 / pd.to_numeric(roi_summary['Volume0p1mm3'], errors='coerce'),
                np.nan,
            )
            if area_mean is not None:
                roi_summary['ROI_Thickness'] = np.where(
                    pd.to_numeric(area_mean, errors='coerce') > 0,
                    pd.to_numeric(section_volume_um3, errors='coerce') / pd.to_numeric(area_mean, errors='coerce'),
                    np.nan,
                )
            else:
                roi_summary['ROI_Thickness'] = float(Config.SECTION_THICKNESS_UM)
            roi_summary[summed_cols] = roi_summary[summed_cols].div(
                roi_summary['Volume0p1mm3'], axis=0
            )
            for count_col in raw_count_cols:
                raw_col = f"{count_col}Raw"
                if raw_col in roi_summary.columns:
                    roi_summary = roi_summary.drop(columns=[raw_col])
                insert_at = roi_summary.columns.get_loc(count_col) + 1
                roi_summary.insert(insert_at, raw_col, raw_count_df[count_col])
            roi_summary = _add_marker_scores(roi_summary)

            # Mark behavior-only subjects as not included for IF columns
            if_animals = set()
            if_columns = set()
            for stain in self.data.values():
                if not isinstance(stain, (objectMarker, cellMarker, Antibody)):
                    continue
                sdf = stain.df
                if "AnimalName" in sdf.columns:
                    if_animals.update(sdf["AnimalName"].dropna().astype(str).tolist())
                marker_prefix = f"{stain.name.split('_ROI')[0]}_"
                for col in roi_summary.columns:
                    if str(col).startswith(marker_prefix):
                        if_columns.add(col)

            if len(if_columns) > 0:
                if "AnimalName" in roi_summary.columns:
                    animal_series = roi_summary["AnimalName"].astype(str)
                else:
                    animal_series = pd.Series(roi_summary.index.astype(str), index=roi_summary.index)
                no_if_mask = ~animal_series.isin(if_animals)
                if no_if_mask.any():
                    cols = list(if_columns)
                    block = _replace_not_included_with_nan(roi_summary.loc[no_if_mask, cols], columns=cols)
                    roi_summary.loc[no_if_mask, cols] = block.where(
                        ~block.isna(),
                        NOT_INCLUDED_SENTINEL,
                    )
            roi_summary = _fill_missing_behavior_with_sentinel(
                roi_summary,
                behavior_summary_cols,
                behavior_animals=behavior_animals,
            )
            roi_summary = _fill_intden_totals_with_zero(roi_summary)
            self.summaries[roi_base] = roi_summary

        total_animals = max((s.shape[0] for s in self.summaries.values()), default=0)
        total_cols = sum(s.shape[1] for s in self.summaries.values())
        self._last_summary_summary = (
            f"{len(self.summaries)} ROI(s) | {total_animals} subjects x {total_cols} total columns"
        )
        tracker.close(self._last_summary_summary)
        return self.summaries

    # ── Distance computations ──────────────────────────────────────────

    def addClosestDistances(self, progress=True):
        markers = [m for m in self.data.values()
                   if isinstance(m, (objectMarker, cellMarker))]
        pairs = [(m1, m2) for i, m1 in enumerate(markers) for j, m2 in enumerate(markers) if i != j]
        tracker = ProgressTracker(
            f"{self.name} closestDistances",
            total=len(pairs),
            unit="pair",
            enabled=progress and len(pairs) > 0,
        )
        for m1, m2 in pairs:
            label = f"{m1.name} -> {m2.name}"
            tracker.start_item(label)
            m1.find_closest_distances_between_markers(m2)
            tracker.finish_item(label)
        self._last_closest_summary = f"{len(markers)} markers | {len(pairs)} pairwise distance calculations"
        tracker.close(self._last_closest_summary)

    def addVentricleDistances(self, progress=True):
        rois = self.data['ROIs'].df
        markers = [m for m in self.data.values() if isinstance(m, (objectMarker, cellMarker))]
        tracker = ProgressTracker(
            f"{self.name} ventricleDistances",
            total=len(markers),
            unit="marker",
            enabled=progress and len(markers) > 0,
        )
        for marker in self.data.values():
            if isinstance(marker, (objectMarker, cellMarker)):
                tracker.start_item(marker.name)
                marker.find_distance_to_ventricle(rois)
                tracker.finish_item(marker.name)
        self._last_ventricle_summary = f"{len(markers)} markers updated with ventricle distances"
        tracker.close(self._last_ventricle_summary)

    # ── Condition assignment ───────────────────────────────────────────

    def set_condition_list(self, condition_list):
            self.condition_list = condition_list
            self.conditions = condition_list.conditions
            self.factor = condition_list.factor
            self.factorDict = condition_list.factorDict
            for f in self.factor:
                names = '|'.join([re.escape(c.name) for c in self.factorDict[f]])
                for roi_base, summary_df in self.summaries.items():
                    animal_conditions = pd.Series([
                        ''.join(filter(str.isalpha, n))
                        for n in summary_df.reset_index()['AnimalName'].tolist()
                    ], index=summary_df.index, dtype=object)
                    if 'Condition' not in summary_df.columns:
                        summary_df['Condition'] = animal_conditions
                    else:
                        missing_condition = (
                            summary_df['Condition'].isna()
                            | summary_df['Condition'].astype(str).str.strip().eq("")
                        )
                        summary_df.loc[missing_condition, 'Condition'] = animal_conditions.loc[missing_condition]
                    summary_df[f] = _extract_literal_factor(summary_df['Condition'], names)
                for key in self.data:
                    df = self.data[key].df
                    if 'Condition' in df.columns:
                        df[f] = _extract_literal_factor(df['Condition'], names)
            if isinstance(getattr(self, "images", None), pd.DataFrame) and not self.images.empty:
                self.images = _attach_image_metadata(self, self.images)
            return self.condition_list

    # ── Region assignment ────────────────────────────────────────────────

    def assign_region(self):
        """Assign region labels atomically, preserving drawing order and table metadata.

        Region may be a column or the named index, but not both. Tables without
        a Region column are reported as skipped. Repeated calls keep the same
        table shape; the legacy SCN aliases always refer to the current result.
        """
        if not any("ROI Properties" in key for key in self.data):
            self.master_region = pd.DataFrame(columns=["AnimalName", "Region", "ImageROI"])
            self._last_region_summary = "No ROI Properties tables found"
            self.master_scn = self.master_region
            self._last_scn_summary = self._last_region_summary
            return self.master_region

        working = copy.copy(self)
        working.data = {}
        attributes = {}
        for key, data in self.data.items():
            if not isinstance(getattr(data, "df", None), pd.DataFrame):
                raise TypeError(f"Region assignment requires a pandas DataFrame for {key}.")
            source = data.df
            if source.index.name == "Region" and "Region" in source.columns:
                raise ValueError(f"Region is present in both the index and columns for {key}.")
            prepared = source.reset_index() if source.index.name == "Region" else source.reset_index(drop=True)
            if "ROI Properties" in key and not {"AnimalName", "Region"}.issubset(prepared.columns):
                raise ValueError("ROI Properties tables require AnimalName and Region columns.")
            holder = copy.copy(data)
            holder.df = prepared.copy(deep=True)
            working.data[key] = holder
            attributes[key] = copy.deepcopy(source.attrs)

        result = working._assign_region_tables()
        for key, holder in working.data.items():
            # Skipped data stays exactly as supplied, including its index.
            if "Region" not in holder.df.columns:
                holder.df = self.data[key].df.copy(deep=True)
            elif "AnimalName" in holder.df.columns and "ImageROI" not in holder.df.columns:
                holder.df["ImageROI"] = pd.Series(dtype="object", index=holder.df.index)
            holder.df.attrs = attributes[key]
            holder.df.columns.name = self.data[key].df.columns.name
        # Publish only after every table and the complete master map succeeded.
        for key, holder in working.data.items():
            self.data[key].df = holder.df
        self.master_region = self.master_scn = result
        self._last_region_summary = self._last_scn_summary = working._last_region_summary
        return result

    def _assign_region_tables(self):
        """Assign Region identifiers and ImageROI labels to all data tables."""
        roi_dfs = [self.data[k].df.copy() for k in self.data if 'ROI Properties' in k]
        if len(roi_dfs) == 0:
            self.master_region = pd.DataFrame(columns=["AnimalName", "Region", "ImageROI"])
            self._last_region_summary = "No ROI Properties tables found"
            return self.master_region

        failures = [data.name for data in self.data.values() if "Region" not in data.df.columns]

        roi_name_map = pd.DataFrame()
        rois_obj = self.data.get("ROIs", None)
        if rois_obj is not None and hasattr(rois_obj, "df") and isinstance(rois_obj.df, pd.DataFrame):
            rois_df = rois_obj.df.copy()
            if {"AnimalName", "Region"}.issubset(rois_df.columns):
                roi_name_map = _finalize_roi_name_labels(rois_df)

        if not roi_name_map.empty:
            self.master_region = (
                roi_name_map[["AnimalName", "Region", "ImageROI"]]
                .drop_duplicates(subset=["AnimalName", "Region"], keep="first")
                .reset_index(drop=True)
            )
            for data in self.data.values():
                if isinstance(getattr(data, "df", None), pd.DataFrame):
                    data.df = _apply_roi_name_map(data.df.copy(), roi_name_map)
        else:
            master_source = (
                pd.concat(roi_dfs, ignore_index=True)[["AnimalName", "Region"]]
                .drop_duplicates()
                .reset_index(drop=True)
            )
            master_source = pd.concat(
                [master_source, _region_sort_frame(master_source["Region"], index=master_source.index)],
                axis=1,
            )
            self.master_region = (
                master_source
                .sort_values(
                    [
                        "AnimalName",
                        "__region_base__",
                        "__region_num_missing__",
                        "__region_num__",
                        "__region_text__",
                    ],
                    kind="stable",
                )
                .drop(
                    columns=[
                        "__region_base__",
                        "__region_num_missing__",
                        "__region_num__",
                        "__region_text__",
                    ],
                    errors="ignore",
                )
                .reset_index(drop=True)
            )
            # Construct ImageROI from Hemisphere + Region if available
            if "Hemisphere" in pd.concat(roi_dfs, ignore_index=True).columns:
                hemi_df = pd.concat(roi_dfs, ignore_index=True)[["AnimalName", "Region", "Hemisphere"]].drop_duplicates(
                    subset=["AnimalName", "Region"], keep="first"
                )
                self.master_region = self.master_region.merge(
                    hemi_df, on=["AnimalName", "Region"], how="left"
                )
                hemi = self.master_region["Hemisphere"].fillna("").astype(str)
                self.master_region["ImageROI"] = hemi + self.master_region["Region"]
                self.master_region = self.master_region.drop(columns=["Hemisphere"], errors="ignore")
            else:
                self.master_region["ImageROI"] = self.master_region["Region"]

        # Make drawing order available before assigning the final paired labels.
        if roi_name_map.empty:
            for data in self.data.values():
                if "AnimalName" in data.df.columns and "Region" in data.df.columns:
                    data.df = _apply_roi_name_map(data.df, self.master_region)

        source_order = _source_panel_order_rows(self)
        if not source_order.empty:
            region_order = source_order[["AnimalName", "Region", "__source_order__"]].drop_duplicates(
                subset=["AnimalName", "Region"],
                keep="first",
            )
            self.master_region = self.master_region.merge(
                region_order,
                on=["AnimalName", "Region"],
                how="left",
            )
            self.master_region["__source_missing__"] = self.master_region["__source_order__"].isna().astype(int)
            self.master_region = (
                self.master_region
                .sort_values(
                    ["AnimalName", "__source_missing__", "__source_order__", "ImageROI", "Region"],
                    kind="stable",
                )
                .drop(columns=["__source_order__", "__source_missing__"], errors="ignore")
                .reset_index(drop=True)
            )
        else:
            self.master_region = (
                self.master_region
                .sort_values(["AnimalName", "ImageROI", "Region"], kind="stable")
                .reset_index(drop=True)
            )

        aligned_roi_map = _align_image_roi_to_master_order(self.master_region)
        if not aligned_roi_map.empty:
            self.master_region = (
                self.master_region
                .drop(columns=["ImageROI"], errors="ignore")
                .merge(aligned_roi_map, on=["AnimalName", "Region"], how="left")
                .reset_index(drop=True)
            )
            for data in self.data.values():
                if isinstance(getattr(data, "df", None), pd.DataFrame):
                    data.df = _apply_roi_name_map(data.df.copy(), aligned_roi_map)

        n_animals = self.master_region['AnimalName'].nunique()
        n_regions = len(self.master_region)
        summary = f"{n_animals} subjects | {n_regions} regions"
        if len(failures) > 0:
            summary += f" | skipped: {_summarize_name_list(failures)}"
        self._last_region_summary = summary
        # Backward compat aliases
        self.master_scn = self.master_region
        self._last_scn_summary = self._last_region_summary
        return self.master_region

    # Backward compat alias
    assign_scn_number = assign_region

    # ── Path management ────────────────────────────────────────────────

    def createSavePaths(self):
        root = getattr(self, "source_root", None) or _infer_experiment_root(self.filePath)
        results = os.path.join(root, "Results")
        self.fig_path = os.path.join(results, "Python Figures")
        self.image_fig_path = os.path.join(self.fig_path, "Images")
        self.representative_path = os.path.join(results, "Representative Images")
        self.legend_path = os.path.join(results, "Legends")
        self.data_path = os.path.join(results, "Data and Stats")
        self.csv_path = os.path.join(results, "Separate CSVs")
        self.column_path = os.path.join(self.csv_path, "Columns")
        self.attribute_path = os.path.join(self.csv_path, "Attributes")

    # ── Image import ───────────────────────────────────────────────────

    def importImages(self, progress=True):
        image_folder = _resolve_image_folder(self)
        self.image_root = image_folder
        if image_folder is None:
            self.images = _empty_image_table()
            self.imagesDict = {}
            self._last_image_import_summary = "No Images folder found"
            return self.images

        marker_names = _image_marker_names(self)
        records = []
        image_tasks = []
        for animal_folder in sorted(Path(image_folder).iterdir()):
            if not animal_folder.is_dir():
                continue
            animal_name = animal_folder.name
            for image_path in sorted(animal_folder.rglob("*")):
                if (not image_path.is_file()) or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                    continue
                image_tasks.append((animal_name, image_path))

        tracker = ProgressTracker(
            f"{self.name} importImages",
            total=len(image_tasks),
            unit="image",
            enabled=progress and len(image_tasks) > 0,
        )
        for animal_name, image_path in image_tasks:
            tracker.start_item(image_path.name, detail=animal_name)
            marker_name, roi_name = _parse_image_name(image_path.stem, marker_names)
            records.append({
                "AnimalName": animal_name,
                "Marker": marker_name,
                "ROI": roi_name,
                "ImageName": image_path.stem,
                "ImagePath": str(image_path),
                "Extension": image_path.suffix.lower(),
            })
            tracker.finish_item(image_path.name)

        if len(records) == 0:
            self.images = _empty_image_table()
        else:
            self.images = _sort_image_table(
                _attach_image_metadata(
                    self,
                    pd.DataFrame.from_records(records)
                ),
                source=self,
            )
        self.imagesDict = _build_images_dict(self.images)
        markers = self.images["Marker"].dropna().astype(str).unique().tolist() if not self.images.empty else []
        animals = self.images["AnimalName"].dropna().astype(str).nunique() if not self.images.empty else 0
        self._last_image_import_summary = f"{len(self.images)} images | {animals} subjects | {len(markers)} markers"
        tracker.close(self._last_image_import_summary)
        return self.images

    def getImageTable(self, include_summary=True):
        return _get_image_table(self, include_summary=include_summary)

    def getDisplaySummary(self, roi_base=None):
        """Return a display-only summary copy with unit-labelled column names."""
        if roi_base is not None and roi_base in getattr(self, "summaries", {}):
            summary = self.summaries[roi_base]
        else:
            summary = getattr(self, "summary", None)
        if not isinstance(summary, pd.DataFrame):
            return summary
        return format_summary_for_display(summary)

    # ── CSV export ─────────────────────────────────────────────────────

    def save_csvs(self):
        self.save_column_csvs()
        self.save_attribute_csvs()

    def save_column_csvs(self):
        df = self.summary.copy()
        os.makedirs(self.csv_path, exist_ok=True)
        df.to_csv(os.path.join(self.csv_path, 'Summary.csv'), index=False)
        cols = [c for c in df.columns if c not in ['Condition', 'AnimalName']]
        if len(cols) > 0:
            os.makedirs(self.column_path, exist_ok=True)
        groups = {cond.name: df[df['Condition'] == cond.name] for cond in self.condition_list}
        for col in cols:
            cleaned = _grouped_column_table(groups, col)
            cleaned.to_csv(os.path.join(self.column_path, f'{col}.csv'), index=False)

    def save_attribute_csvs(self):
        if len(self.data) == 0:
            return
        os.makedirs(self.attribute_path, exist_ok=True)
        for attr_name, attr in self.data.items():
            attr_type = type(attr).__name__
            attr.df.to_csv(os.path.join(self.attribute_path, f'{attr_name}_{attr_type}.csv'))
            _log.confirm(f"{attr_name} data saved to CSV.")

    # ── Lookup helpers ─────────────────────────────────────────────────

    def getRegionDict(self, roi_base=None):
        """Return {roi_base: {condition: {animal: [region_values]}}}.

        If roi_base is given, return just {condition: {animal: [regions]}} for that ROI.
        """
        try:
            df = self.master_region
            result = {}
            # Group master_region by ROI base
            if 'ROI' in df.columns:
                roi_bases = df['ROI'].fillna('').astype(str).apply(extract_region_base).unique()
            else:
                roi_bases = ['SCN']

            for rb in roi_bases:
                if 'ROI' in df.columns:
                    rb_df = df[df['ROI'].fillna('').astype(str).apply(extract_region_base) == rb]
                else:
                    rb_df = df
                summary_df = self.summaries.get(rb, self.summary)
                result[rb] = {
                    cond: {
                        animal: rb_df[rb_df['AnimalName'] == animal]['Region'].unique().tolist()
                        for animal in summary_df[summary_df['Condition'] == cond]['AnimalName'].unique()
                    }
                    for cond in [c.name for c in self.condition_list]
                }
        except (KeyError, AttributeError):
            result = {'SCN': {
                cond: self.summary[self.summary['Condition'] == cond]['AnimalName'].unique().tolist()
                for cond in [c.name for c in self.condition_list]
            }}

        if roi_base is not None:
            return result.get(roi_base, {})
        return result

    def getSCNDict(self):
        """Backward compat alias — returns region dict for SCN ROIs."""
        return self.getRegionDict(roi_base='SCN')

    def info(self):
        print(f"Experiment: {self.name}")
        print(f"Path: {self.filePath}")
        print(f"Data keys: {list(self.data.keys())}")
        if hasattr(self, 'summary'):
            summary = self.summary
            conditions = summary['Condition'].unique() if 'Condition' in summary else []
            print(f"Conditions: {conditions}")

    # ── Serialization ──────────────────────────────────────────────────

    def __getstate__(self):
        state = self.__dict__.copy()
        image_df = state.get('images', None)
        if isinstance(image_df, pd.DataFrame) and 'ImageArray' in image_df.columns:
            state['images'] = image_df.drop(columns=['ImageArray']).copy()
        state.pop('imagesDict', None)
        state.pop('animal_dict', None)
        state.pop('var_name', None)
        state.pop('_ui_initial_catalogue', None)
        state.pop('_ui_source_version', None)
        from PyFLASH._state_paths import portable_state
        return portable_state(state)

    def __setstate__(self, state):
        self.__dict__.update(state)
        if isinstance(getattr(self, "images", None), pd.DataFrame) and 'ImageArray' in self.images.columns:
            self.images = self.images.drop(columns=['ImageArray']).copy()
        self.image_root = getattr(
            self,
            "image_root",
            _resolve_image_folder(self) if isinstance(getattr(self, "filePath", None), str) else None,
        )
        self.imagesDict = _build_images_dict(getattr(self, "images", None))
        for obj in self.data.values():
            if hasattr(obj, 'experiment'):
                obj.experiment = self

    def __repr__(self):
        return f"Experiment('{self.name}', markers={list(self.markers)})"

    def to_dataframe(self, region=None):
        """One row per subject and region, or the chosen region's original summary."""
        import pandas as pd
        if region is not None:
            return self.summaries[region].copy()
        if not getattr(self, "summaries", None):
            return self.summary.copy()
        return pd.concat([table.assign(region=name) for name, table in self.summaries.items()],
                         ignore_index=True, sort=False)

    def to_csv(self, path, region=None, *, index=False, **options):
        """Save the same table as to_dataframe without a synthetic row index."""
        self.to_dataframe(region).to_csv(path, index=index, **options)


class MiniExperiment(Experiment):
    """Lightweight experiment — flat CSV folder, no marker subfolders."""

    def __init__(self, name, filePath, *, animal_column=None, subject_column=None, factor_mappings=None):
        if subject_column is not None:
            if animal_column is not None and animal_column != subject_column:
                raise ValueError(
                    "Use either subject_column= or animal_column=, not both with different values."
                )
            animal_column = subject_column
        self.animal_column = animal_column
        self.subject_column = animal_column
        self.factor_mappings = factor_mappings or {}
        super().__init__(name, filePath)
        self.source_root = self.filePath
        self.data_layout = "mini"

    @staticmethod
    def _format_animal_name(value):
        """Keep text identities exact; canonicalize only exact numeric integers."""
        if pd.isna(value):
            return np.nan
        if isinstance(value, str):
            text = value.strip()
            if text == "":
                return np.nan
            return text
        if isinstance(value, (int, np.integer)):
            return str(int(value))
        if isinstance(value, (float, np.floating)) and np.isfinite(value) and float(value).is_integer():
            return str(int(round(float(value))))
        text = str(value).strip()
        return text if text != "" else np.nan

    def _resolve_animal_column(self, columns):
        candidates = []
        if self.animal_column is not None:
            candidates.append(self.animal_column)
        candidates.extend(["AnimalName", "Animal Name", "Animal ID", "ID", "Id", "id"])
        for candidate in candidates:
            if candidate in columns:
                return candidate
        return None

    def _prepare_flat_csv(self, df):
        out = df.dropna(how="all").copy()
        animal_column = self._resolve_animal_column(out.columns)
        if animal_column is None:
            raise ValueError(
                "MiniExperiment CSV files must contain a subject identifier column, "
                "or pass subject_column=... when constructing MiniExperiment."
            )
        if "AnimalName" not in out.columns:
            out = out.rename(columns={animal_column: "AnimalName"})
        elif animal_column != "AnimalName":
            out["AnimalName"] = out[animal_column]
        out["AnimalName"] = out["AnimalName"].map(self._format_animal_name)
        keep = out["AnimalName"].notna() & out["AnimalName"].astype(str).str.strip().ne("")
        return out.loc[keep].copy()

    def _map_factor_series(self, series, factor, allowed_names=None):
        mapping = self.factor_mappings.get(factor, {})
        if isinstance(mapping, Mapping):
            mapping_lookup = {
                str(k).strip().casefold(): v
                for k, v in mapping.items()
            }
        else:
            mapping_lookup = {}
        allowed_lookup = {
            str(name).strip().casefold(): str(name)
            for name in (allowed_names or [])
        }

        def _map_value(value):
            if pd.isna(value):
                return np.nan
            text = str(value).strip()
            if text == "":
                return np.nan
            key = text.casefold()
            if key in mapping_lookup:
                return mapping_lookup[key]
            if key in allowed_lookup:
                return allowed_lookup[key]
            return text

        return series.map(_map_value)

    @staticmethod
    def _condition_factor_key(cond, factors):
        if hasattr(cond, "conditionsList"):
            values = {c.factor: c.name for c in cond.conditionsList}
        else:
            values = {cond.factor: cond.name}
        return tuple(values.get(factor) for factor in factors)

    def _assign_conditions_from_factor_columns(self, df, condition_list):
        if not isinstance(df, pd.DataFrame):
            return df, False

        out = df.copy()
        factors = list(getattr(condition_list, "factor", []) or [])
        assigned_factor = False
        for factor in factors:
            if factor not in out.columns:
                continue
            allowed = [
                cond.name
                for cond in getattr(condition_list, "factorDict", {}).get(factor, [])
            ]
            out[factor] = (pd.Series(index=out.index, dtype=object) if out.empty else
                           self._map_factor_series(out[factor], factor, allowed_names=allowed))
            assigned_factor = True

        if not assigned_factor:
            return out, False

        if all(factor in out.columns for factor in factors):
            condition_lookup = {}
            for cond in getattr(condition_list, "condition_list", []):
                key = self._condition_factor_key(cond, factors)
                if all(value is not None for value in key):
                    condition_lookup[key] = cond.name

            def _condition_from_row(row):
                key = tuple(row.get(factor) for factor in factors)
                if any(pd.isna(value) or str(value).strip() == "" for value in key):
                    return np.nan
                return condition_lookup.get(key, "".join(str(value) for value in key))

            out["Condition"] = (pd.Series(index=out.index, dtype=object) if out.empty else
                                out.apply(_condition_from_row, axis=1))

        return out, True

    def importCSVs(self, progress=True):
        self.createSavePaths()
        labels_path = os.path.join(self.filePath, 'Condition Labels.csv')
        labels = None
        if os.path.exists(labels_path):
            labels = pd.read_csv(labels_path, dtype=str, keep_default_na=False)
            if len(labels.columns):
                first = labels.columns[0]
                labels[first] = labels[first].map(self._format_animal_name)
        files = [name for name in sorted(os.listdir(self.filePath))
                 if name.endswith('.csv') and name != 'Condition Labels.csv']
        tracker = ProgressTracker(f'{self.name} importCSVs', total=len(files), unit='file',
                                  enabled=progress and len(files) > 0)
        from types import SimpleNamespace
        staging_owner = SimpleNamespace() if labels is None else SimpleNamespace(condition_labels=labels)
        staged = {}
        try:
            for filename in files:
                tracker.start_item(filename)
                path = os.path.join(self.filePath, filename)
                headers = pd.read_csv(path, nrows=0).columns
                subject = self._resolve_animal_column(headers)
                text_columns = set(self.factor_mappings) & set(headers)
                text_columns.update(set(getattr(self, 'factor', ()) or ()) & set(headers))
                if subject is not None:
                    text_columns.add(subject)
                imported = pd.read_csv(path, converters={column: str for column in text_columns} or None)
                name = os.path.splitext(filename)[0]
                carrier = Attribute(name, self._prepare_flat_csv(imported), staging_owner)
                if carrier.df.empty:
                    carrier.df['Condition'] = carrier.df['Condition'].astype(object)
                carrier.experiment = self
                staged[name] = carrier
                tracker.finish_item(filename)
        except Exception:
            tracker.close('CSV import failed; previous tables retained')
            raise
        # Keep the mapping and provenance list identities, while removing stale
        # CSV ownership only after every new file and condition label is accepted.
        sources = [entry for entry in self._provenance_sources
                   if entry['role'] not in {'raw_csv', 'condition_labels'}]
        incoming = ([(labels_path, 'condition_labels')] if labels is not None else [])
        incoming.extend((os.path.join(self.filePath, name), 'raw_csv') for name in files)
        for path, role in incoming:
            entry = {'path': os.path.abspath(os.fspath(path)), 'role': role, 'project_root': self.source_root}
            if entry not in sources:
                sources.append(entry)
        self.data.clear()
        self.data.update(staged)
        if labels is None:
            self.__dict__.pop('condition_labels', None)
        else:
            self.condition_labels = labels
        self._provenance_sources[:] = sources
        self._last_csv_import_summary = f'{len(files)} tables'
        tracker.close(self._last_csv_import_summary)
        return self.data

    def createSummary(self, progress=True):
        summary_dfs = []
        protected = set(getattr(self, 'factor', ()) or ()) | set(self.factor_mappings)
        for data in self.data.values():
            from ._summary_math import _flat_summary_parts
            summary_dfs.extend(_flat_summary_parts(data.df, protected))

        def merge_parts(left, right):
            if 'AnimalName' not in left.columns and left.index.name == 'AnimalName':
                left = left.reset_index()
            if 'AnimalName' not in right.columns and right.index.name == 'AnimalName':
                right = right.reset_index()
            overlap = protected & set(left.columns) & set(right.columns)
            if not overlap:
                return pd.merge(left, right, on='AnimalName', how='outer')
            tokens = {factor: object() for factor in overlap}
            result = pd.merge(left, right.rename(columns=tokens), on='AnimalName', how='outer')
            for factor, token in tokens.items():
                first = self._map_factor_series(result[factor], factor)
                second = self._map_factor_series(result[token], factor)
                shared = first.notna() & second.notna()
                if first.loc[shared].astype(str).ne(second.loc[shared].astype(str)).any():
                    raise ValueError('A subject has conflicting condition factor values across tables.')
                result[factor] = result[factor].where(result[factor].notna(), result[token])
            return result.drop(columns=list(tokens.values()))

        if summary_dfs:
            summary = reduce(merge_parts, summary_dfs)
            if 'AnimalName' not in summary.columns and summary.index.name == 'AnimalName':
                summary = summary.reset_index()
            if 'AnimalName' in summary.columns:
                summary['Condition'] = _condition_from_animal_name(summary['AnimalName'])
            else:
                summary['Condition'] = _condition_from_animal_name(summary.index)
        else:
            summary = pd.DataFrame({'AnimalName': pd.Series(dtype=object), 'Condition': pd.Series(dtype=object)})
        summary = _add_marker_scores(summary)
        summary = _fill_intden_totals_with_zero(summary)
        self.summary = summary
        self.summaries = {'SCN': summary}
        self._last_summary_summary = f'{summary.shape[0]} subjects x {summary.shape[1]} columns'
        return summary

    def set_condition_list(self, condition_list):
        # Stage every derived table before changing the experiment. Conditions
        # belong to subjects and must reach tables that omit factor columns.
        summaries = dict(getattr(self, 'summaries', {}))
        if not summaries and isinstance(getattr(self, 'summary', None), pd.DataFrame):
            summaries = {'SCN': self.summary}
        staged_summaries, staged_data = {}, {}
        assigned = False
        for region, frame in summaries.items():
            mapped, changed = self._assign_conditions_from_factor_columns(frame, condition_list)
            staged_summaries[region] = mapped
            assigned = assigned or changed
        for name, carrier in self.data.items():
            mapped, changed = self._assign_conditions_from_factor_columns(carrier.df, condition_list)
            staged_data[name] = mapped
            assigned = assigned or changed
        if not assigned:
            return super().set_condition_list(condition_list)
        factors = list(getattr(condition_list, 'factor', ()) or ())
        columns = factors + ['Condition']
        source_frames = [frame.reset_index(level='AnimalName')
                         if 'AnimalName' not in frame.columns and 'AnimalName' in frame.index.names
                         else frame for frame in list(staged_summaries.values()) + list(staged_data.values())]
        sources = [frame[['AnimalName'] + columns] for frame in source_frames
                   if {'AnimalName', *columns}.issubset(frame.columns)]
        if sources:
            combined = pd.concat(sources, ignore_index=True)
            grouped = combined.groupby('AnimalName')[columns]
            if grouped.nunique(dropna=True).gt(1).any().any():
                raise ValueError('A subject has conflicting condition factor values across tables.')
            lookup = grouped.first()
            for frame in list(staged_summaries.values()) + list(staged_data.values()):
                for column in columns:
                    subjects = frame['AnimalName'] if 'AnimalName' in frame.columns else pd.Series(
                        frame.index.get_level_values('AnimalName'), index=frame.index)
                    inherited = (pd.Series(index=frame.index, dtype=object) if frame.empty else
                                 subjects.map(lookup[column]))
                    frame[column] = inherited if column not in frame else inherited.where(inherited.notna(), frame[column])
        images = getattr(self, 'images', None)
        staged_images = images
        if isinstance(images, pd.DataFrame) and not images.empty:
            from types import SimpleNamespace
            image_source = SimpleNamespace(summary=staged_summaries.get('SCN'), factor=factors)
            staged_images = _attach_image_metadata(image_source, images)
        self.condition_list = condition_list
        self.conditions = condition_list.conditions
        self.factor = condition_list.factor
        self.factorDict = condition_list.factorDict
        if staged_summaries:
            if not hasattr(self, 'summaries'):
                self.summaries = {}
            self.summaries.update(staged_summaries)
            if 'SCN' in self.summaries:
                self.summary = self.summaries['SCN']
        for name, frame in staged_data.items():
            self.data[name].df = frame
        if staged_images is not images:
            self.images = staged_images
        return self.condition_list

    def processData(self, import_images=True, progress=True):
        tracker = ProgressTracker(
            f"{self.name} processData",
            total=4,
            unit="step",
            enabled=progress,
        )
        tracker.start_item("Import CSVs")
        self.importCSVs(progress=progress)
        tracker.finish_item("Import CSVs", detail=getattr(self, "_last_csv_import_summary", None))
        tracker.start_item("Create Summary")
        self.createSummary(progress=progress)
        tracker.finish_item("Create Summary", detail=getattr(self, "_last_summary_summary", None))
        tracker.start_item("Create Save Paths")
        self.createSavePaths()
        tracker.finish_item("Create Save Paths", detail="Output paths configured")
        tracker.start_item("Import Images" if import_images else "Skip Images")
        if import_images:
            self.importImages(progress=progress)
            image_detail = getattr(self, "_last_image_import_summary", None)
        else:
            self.images = None
            self.imagesDict = {}
            image_detail = "Skipped image import"
        tracker.finish_item("Import Images" if import_images else "Skip Images", detail=image_detail)
        self._last_process_summary = f"{len(self.data)} data tables | {self.summary.shape[0]} subjects"
        tracker.close(self._last_process_summary)

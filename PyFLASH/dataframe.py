"""Adapters for using already-tabular data with PyFLASH functions."""

from __future__ import annotations

import os
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd

from PyFLASH.aliases import resolve_dataframe_aliases, resolve_group_style_aliases


@dataclass
class DataFrameTable:
    """Small marker-table wrapper exposing the ``.df`` attribute PyFLASH expects."""

    name: str
    df: pd.DataFrame

    def to_dataframe(self):
        """Return a copy of the named table."""
        return self.df.copy()

    def to_csv(self, path, *, index=False, **options):
        """Save the same table as to_dataframe without a synthetic row index."""
        self.to_dataframe().to_csv(path, index=index, **options)


def _as_condition_list(conditions):
    if conditions is None:
        raise ValueError("groups or conditions are required for from_dataframe().")
    if hasattr(conditions, "condition_list") and hasattr(conditions, "factorDict"):
        return conditions
    try:
        values = list(conditions)
    except TypeError as exc:
        raise TypeError(
            "groups must be a PyFLASH groupList/conditionList or an iterable of group objects."
        ) from exc
    if len(values) == 0:
        raise ValueError("groups must contain at least one group.")
    if any(not hasattr(value, "name") or not hasattr(value, "factor") for value in values):
        raise TypeError("groups must contain PyFLASH group objects, not names or other values.")
    from PyFLASH.conditions import groupList

    return groupList(values)


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    try:
        return list(value)
    except TypeError:
        return [value]


def _unique_preserve_order(values):
    seen = set()
    out = []
    for value in values:
        if pd.isna(value):
            continue
        text = str(value).strip()
        if text == "":
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            out.append(text)
    return out


def _value_from_spec(spec, name, index, default=None):
    if spec is None:
        return default
    if isinstance(spec, Mapping):
        return spec.get(name, spec.get(str(name), default))
    values = _as_list(spec)
    if index < len(values):
        return values[index]
    return default


def _comparison_token(pair, names):
    if isinstance(pair, str):
        text = pair.strip()
        if re.match(r"^\d+\s*-\s*\d+$", text):
            first, second = [int(part.strip()) for part in text.split("-", 1)]
            return f"{first}-{second}"
        parts = [p.strip() for p in re.split(r"\s*(?:,|:|->| vs | v )\s*", text) if p.strip()]
        if len(parts) == 2:
            pair = tuple(parts)
        else:
            raise ValueError(f"Could not parse comparison {pair!r}.")
    if not isinstance(pair, (tuple, list)) or len(pair) != 2:
        raise ValueError(f"Comparison {pair!r} must be '1-2' or a pair of names.")
    lookup = {str(name).strip().casefold(): i + 1 for i, name in enumerate(names)}
    resolved = []
    for item in pair:
        if isinstance(item, (int, np.integer)):
            idx = int(item)
        else:
            key = str(item).strip().casefold()
            if key not in lookup:
                raise ValueError(f"Comparison references unknown condition {item!r}.")
            idx = lookup[key]
        resolved.append(idx)
    return f"{resolved[0]}-{resolved[1]}"


def _resolve_auto_comparisons(names, comparisons=None, comparison_mode=None, control=None):
    names = [str(name) for name in names]
    if comparisons is not None:
        return [_comparison_token(pair, names) for pair in _as_list(comparisons)]
    mode = str(comparison_mode or "").strip().lower()
    if mode in {"", "none", "default"}:
        return None
    if mode in {"all", "all_pairs", "all-pairs", "pairwise"}:
        return [f"{i + 1}-{j + 1}" for i in range(len(names)) for j in range(i + 1, len(names))]
    if mode in {"sequential", "adjacent"}:
        return [f"{i + 1}-{i + 2}" for i in range(max(0, len(names) - 1))]
    if mode in {"control", "vs_control", "vs-control"}:
        if control is None:
            control = names[0] if names else None
        lookup = {name.strip().casefold(): i + 1 for i, name in enumerate(names)}
        key = str(control).strip().casefold()
        if key not in lookup:
            raise ValueError(f"control {control!r} is not one of {names}.")
        c_idx = lookup[key]
        return [f"{c_idx}-{i + 1}" for i in range(len(names)) if i + 1 != c_idx]
    raise ValueError(
        "comparison_mode must be one of None, 'all', 'control', or 'sequential'."
    )


def _build_single_factor_conditions(
    df,
    *,
    factor,
    values,
    labels=None,
    colors=None,
    styles=None,
    comparisons=None,
    comparison_mode=None,
    control=None,
):
    from PyFLASH.conditions import condition, conditionList
    from PyFLASH.conditions import _resolve_color

    names = _unique_preserve_order(values)
    if not names:
        names = ["All"]
    conditions = []
    for idx, name in enumerate(names):
        label = _value_from_spec(labels, name, idx, default=name)
        color = _resolve_color(_value_from_spec(colors, name, idx, default=None), idx)
        style = _value_from_spec(styles, name, idx, default="fill")
        conditions.append(condition(str(label), str(name), color, str(factor), style=style))
    return conditionList(
        conditions,
        comparisons=_resolve_auto_comparisons(
            names,
            comparisons=comparisons,
            comparison_mode=comparison_mode,
            control=control,
        ),
    )


def _auto_condition_list(
    df,
    *,
    condition_col="Condition",
    factor_cols=None,
    factor_mappings=None,
    condition_order=None,
    condition_labels=None,
    condition_colors=None,
    condition_styles=None,
    comparisons=None,
    comparison_mode=None,
    control=None,
):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("conditions can only be inferred from a pandas DataFrame.")

    factor_mappings = factor_mappings or {}
    factors = _as_list(factor_cols)
    if factors:
        missing = [factor for factor in factors if factor not in df.columns]
        if missing:
            raise ValueError(f"factor_cols not found in DataFrame: {missing}")
        from functools import reduce
        from PyFLASH.conditions import conditionList, zipConditionLists

        per_factor = []
        for factor in factors:
            mapped = _map_series_values(
                df[factor],
                factor_mappings.get(factor, {}),
                allowed_values=None,
            )
            order = None
            if isinstance(condition_order, Mapping):
                order = condition_order.get(factor)
            values = _as_list(order) if order is not None else mapped.tolist()
            per_factor.append(
                _build_single_factor_conditions(
                    df,
                    factor=factor,
                    values=values,
                    labels=condition_labels.get(factor) if isinstance(condition_labels, Mapping) else None,
                    colors=condition_colors.get(factor) if isinstance(condition_colors, Mapping) else None,
                    styles=condition_styles.get(factor) if isinstance(condition_styles, Mapping) else None,
                )
            )
        if len(per_factor) == 1:
            cl = per_factor[0]
        else:
            cl = reduce(
                lambda left, right: conditionList(list(zipConditionLists(left, right))),
                per_factor,
            )
        cl.comparisons = _resolve_auto_comparisons(
            [cond.name for cond in cl],
            comparisons=comparisons,
            comparison_mode=comparison_mode,
            control=control,
        )
        return cl

    if condition_col is not None and condition_col in df.columns:
        mapped = _map_series_values(
            df[condition_col],
            factor_mappings.get("Condition", factor_mappings.get(condition_col, {})),
            allowed_values=None,
        )
        values = _as_list(condition_order) if condition_order is not None else mapped.tolist()
        return _build_single_factor_conditions(
            df,
            factor=condition_col,
            values=values,
            labels=condition_labels,
            colors=condition_colors,
            styles=condition_styles,
            comparisons=comparisons,
            comparison_mode=comparison_mode,
            control=control,
        )

    return _build_single_factor_conditions(
        df,
        factor="Group",
        values=["All"],
        labels=condition_labels,
        colors=condition_colors,
        styles=condition_styles,
        comparisons=comparisons,
        comparison_mode=comparison_mode,
        control=control,
    )


def _format_animal_name(value):
    if pd.isna(value):
        return np.nan
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            return np.nan
        # Identifiers are exact. Approximate numeric equality can merge two
        # different subjects, and a float conversion can lose integer digits.
        if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
            from decimal import Decimal, InvalidOperation
            try:
                numeric = Decimal(text)
            except InvalidOperation:
                return text
            if (numeric.is_finite() and numeric.adjusted() <= 308
                    and np.isfinite(float(numeric))
                    and numeric == numeric.to_integral_value()):
                return str(int(numeric))
        return text
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)) and np.isfinite(value) and value == np.floor(value):
        return str(int(value))
    text = str(value).strip()
    return text if text != "" else np.nan


def _condition_components(cond) -> dict[str, str]:
    if hasattr(cond, "conditionsList"):
        return {str(c.factor): str(c.name) for c in cond.conditionsList}
    factor = getattr(cond, "factor", None)
    if factor is None:
        return {}
    if isinstance(factor, list):
        return {str(factor[0]): str(getattr(cond, "name", ""))} if factor else {}
    return {str(factor): str(getattr(cond, "name", ""))}


def _lookup_from_names(values) -> dict[str, str]:
    lookup = {}
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            lookup[text.casefold()] = text
    return lookup


def _condition_value_lookup(condition_list, requested_values=None) -> dict[str, str]:
    # Canonical identities own their records before optional display aliases.
    lookup = {
        str(cond.name).strip().casefold(): str(cond.name)
        for cond in condition_list if getattr(cond, "name", None) is not None
    }
    aliases = {}
    for cond in condition_list:
        value = getattr(cond, "label", None)
        if value is None:
            continue
        text = str(value).strip()
        key = text.casefold()
        if text and key not in lookup:
            aliases.setdefault(key, set()).add(str(cond.name))
    ambiguous = {key for key, owners in aliases.items() if len(owners) > 1}
    if requested_values is not None:
        requested = {str(value).strip().casefold() for value in requested_values if pd.notna(value)}
        if ambiguous & requested:
            raise ValueError(
                "A supplied condition label belongs to multiple groups. "
                "Use each group's unique canonical name."
            )
    lookup.update({key: next(iter(owners)) for key, owners in aliases.items() if len(owners) == 1})
    return lookup


def _map_series_values(series, mapping, allowed_values=None):
    if isinstance(mapping, Mapping):
        mapping_lookup = {
            str(k).strip().casefold(): str(v)
            for k, v in mapping.items()
            if str(k).strip()
        }
    else:
        mapping_lookup = {}
    allowed_lookup = _lookup_from_names(allowed_values or [])

    def _map(value):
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

    return series.map(_map)


def _normalise_animal_column(df, animal_col, *, preserve_subject_text=False):
    out = df.copy()
    if animal_col is not None and animal_col in out.columns:
        source = out[animal_col]
        out["AnimalName"] = source
    elif "AnimalName" in out.columns:
        source = out["AnimalName"]
    else:
        source = pd.Series(out.index, index=out.index)
        out["AnimalName"] = source
    def identifier(value):
        if preserve_subject_text and isinstance(value, str):
            return value.strip() or np.nan
        return _format_animal_name(value)

    out["AnimalName"] = source.map(identifier)
    keep = out["AnimalName"].notna() & out["AnimalName"].astype(str).str.strip().ne("")
    return out.loc[keep].copy()


def _normalise_frame(
    df,
    *,
    condition_list,
    condition_col="Condition",
    animal_col="AnimalName",
    factor_mappings=None,
    require_condition=True,
    infer_condition=True,
    preserve_subject_text=False,
):
    if not isinstance(df, pd.DataFrame):
        raise TypeError("from_dataframe inputs must be pandas DataFrames.")

    out = _normalise_animal_column(
        df.dropna(how="all"), animal_col, preserve_subject_text=preserve_subject_text
    )
    factors = [str(f) for f in (getattr(condition_list, "factor", []) or [])]
    factor_mappings = factor_mappings or {}

    for factor in factors:
        # The canonical condition pass below owns this mapping. Apply a
        # chained or cyclic client dictionary once to each supplied value.
        if factor == "Condition" and condition_col == "Condition":
            continue
        if factor not in out.columns:
            continue
        allowed = [
            getattr(cond, "name", None)
            for cond in getattr(condition_list, "factorDict", {}).get(factor, [])
        ]
        out[factor] = _map_series_values(
            out[factor],
            factor_mappings.get(factor, {}),
            allowed_values=allowed,
        )

    if condition_col is not None and condition_col in out.columns:
        out["Condition"] = _map_series_values(
            out[condition_col],
            factor_mappings.get("Condition", {}),
            allowed_values=_condition_value_lookup(condition_list).values(),
        )
        lookup = _condition_value_lookup(condition_list, requested_values=out["Condition"])
        out["Condition"] = out["Condition"].map(
            lambda v: lookup.get(str(v).strip().casefold(), v)
            if pd.notna(v) else np.nan
        )
    elif "Condition" in out.columns:
        lookup = _condition_value_lookup(condition_list, requested_values=out["Condition"])
        out["Condition"] = out["Condition"].map(
            lambda v: lookup.get(str(v).strip().casefold(), v)
            if pd.notna(v) else np.nan
        )

    if infer_condition and "Condition" not in out.columns and factors and all(f in out.columns for f in factors):
        condition_lookup = {}
        for cond in condition_list:
            components = _condition_components(cond)
            key = tuple(components.get(factor) for factor in factors)
            if all(value is not None and str(value).strip() for value in key):
                condition_lookup[key] = str(getattr(cond, "name", "".join(key)))

        def _condition_from_row(row):
            key = tuple(row.get(factor) for factor in factors)
            if any(pd.isna(value) or str(value).strip() == "" for value in key):
                return np.nan
            return condition_lookup.get(key, "".join(str(value) for value in key))

        out["Condition"] = out.apply(_condition_from_row, axis=1)

    if infer_condition and "Condition" not in out.columns:
        try:
            conds = list(condition_list)
        except TypeError:
            conds = []
        if len(conds) == 1 and str(getattr(conds[0], "name", "")) == "All":
            out["Condition"] = "All"

    return _require_condition_rows(out) if require_condition else out


def _require_condition_rows(out):
    if "Condition" not in out.columns:
        raise ValueError(
            "DataFrame input must include a Condition column, a condition_col, "
            "or all factor columns from the supplied conditions."
        )
    valid = out["Condition"].notna() & out["Condition"].astype(str).str.strip().ne("")
    return out.loc[valid].copy()


def _merge_summary_metadata(df, summary, factors):
    fields = list(dict.fromkeys(["Condition"] + [f for f in factors if f in summary.columns]))
    missing = [name for name in fields if name in summary.columns and name not in df.columns]
    if "AnimalName" not in df.columns or not missing:
        return df
    context = [name for name in fields if name in df.columns and name in summary.columns]
    # A missing supplied context value imposes no identity constraint. Handle
    # only observed patterns and keep the common complete-context join batched.
    if not context or df.empty:
        groups = [((), np.arange(len(df)))]
    else:
        patterns, membership = np.unique(df[context].notna().to_numpy(), axis=0, return_inverse=True)
        groups = [(pattern, np.flatnonzero(membership == position))
                  for position, pattern in enumerate(patterns)]
    row_position = object()
    pieces = []
    for pattern, positions in groups:
        part = df.iloc[positions].copy()
        part[row_position] = positions
        keys = ["AnimalName"] + [name for name, present in zip(context, pattern) if present]
        metadata = summary[keys + missing].drop_duplicates()
        # Unrequested master records cannot make a requested measurement
        # ambiguous. Native validation applies to the actual matched records.
        requested = part[keys].drop_duplicates()
        metadata = requested.merge(metadata, on=keys, how="inner").drop_duplicates()
        if metadata.duplicated(subset=keys).any():
            raise ValueError(
                "Cannot infer measurement metadata uniquely from the supplied "
                "subject and group context. Supply Condition or factor columns "
                "that identify the measurement."
            )
        pieces.append(part.merge(metadata, on=keys, how="left", validate="many_to_one"))
    joined = pd.concat(pieces, ignore_index=True)
    return joined.sort_values(row_position, kind="stable").drop(columns=[row_position]).reset_index(drop=True)


def _build_region_dict(summary, region_col=None):
    if not isinstance(summary, pd.DataFrame):
        return {}
    if "Condition" not in summary.columns or "AnimalName" not in summary.columns:
        return {}
    region_source = region_col if region_col in summary.columns else None
    region_dict = {}
    for condition_name, cdf in summary.groupby("Condition", dropna=True, observed=True):
        animals = {}
        for animal_name, adf in cdf.groupby("AnimalName", dropna=True, observed=True):
            if region_source is None:
                regions = ["summary"]
            else:
                regions = [
                    str(v)
                    for v in adf[region_source].dropna().unique().tolist()
                    if str(v).strip()
                ]
                if not regions:
                    regions = ["summary"]
            animals[str(animal_name)] = regions
        region_dict[str(condition_name)] = animals
    return region_dict


class DataFrameExperiment:
    """PyFLASH-compatible object backed by user-supplied DataFrames.

    Set preserve_subject_text=True to keep text IDs such as 01 and 1 distinct.
    The default keeps historical numeric identifier conversion for older tables.
    """

    data_layout = "dataframe"

    def __init__(
        self,
        summary,
        conditions=None,
        *,
        group_list=None,
        groups=None,
        name="DataFrame",
        condition_col="Condition",
        factor_cols=None,
        animal_col="AnimalName",
        group_col=None,
        group_cols=None,
        subject_col=None,
        preserve_subject_text=False,
        factor_mappings=None,
        condition_order=None,
        condition_labels=None,
        condition_colors=None,
        condition_styles=None,
        comparisons=None,
        comparison_mode=None,
        control=None,
        group_order=None,
        group_labels=None,
        group_colors=None,
        group_styles=None,
        group_comparisons=None,
        group_comparison_mode=None,
        group_control=None,
        fig_path=None,
        data_path=None,
        file_path=None,
        source_paths=None,
        source_uri=None,
        aliases=None,
        summaries=None,
        data=None,
        images=None,
        representative_images=None,
        roi_base="SCN",
        region_col=None,
    ):
        if not isinstance(summary, pd.DataFrame):
            raise TypeError("from_dataframe inputs must be pandas DataFrames.")
        conditions, condition_col, factor_cols, animal_col = resolve_dataframe_aliases(
            conditions=conditions,
            condition_col=condition_col,
            factor_cols=factor_cols,
            animal_col=animal_col,
            group_list=group_list,
            groups=groups,
            group_col=group_col,
            group_cols=group_cols,
            subject_col=subject_col,
        )
        (
            condition_order,
            condition_labels,
            condition_colors,
            condition_styles,
            comparisons,
            comparison_mode,
            control,
        ) = resolve_group_style_aliases(
            condition_order=condition_order,
            condition_labels=condition_labels,
            condition_colors=condition_colors,
            condition_styles=condition_styles,
            condition_comparisons=comparisons,
            condition_comparison_mode=comparison_mode,
            condition_control=control,
            group_order=group_order,
            group_labels=group_labels,
            group_colors=group_colors,
            group_styles=group_styles,
            group_comparisons=group_comparisons,
            group_comparison_mode=group_comparison_mode,
            group_control=group_control,
        )
        self.name = str(name)
        self.condition_list = (
            _as_condition_list(conditions)
            if conditions is not None
            else _auto_condition_list(
                summary,
                condition_col=condition_col,
                factor_cols=factor_cols,
                factor_mappings=factor_mappings,
                condition_order=condition_order,
                condition_labels=condition_labels,
                condition_colors=condition_colors,
                condition_styles=condition_styles,
                comparisons=comparisons,
                comparison_mode=comparison_mode,
                control=control,
            )
        )
        canonical_names = [str(cond.name).strip().casefold() for cond in self.condition_list]
        if len(set(canonical_names)) != len(canonical_names):
            raise ValueError(
                "Group names must be unique. Distinct groups cannot share a "
                "canonical identifier; use unambiguous factor names or supplied groups."
            )
        self.factorDict = getattr(self.condition_list, "factorDict", {})
        self.factor = list(getattr(self.condition_list, "factor", []) or [])
        self.aliases = aliases or {}
        self.filePath = os.fsdecode(file_path or os.getcwd())
        self.fig_path = os.fsdecode(
            fig_path
            if fig_path is not None
            else os.path.join(self.filePath, "Results", "Python Figures")
        )
        self.data_path = os.fsdecode(
            data_path
            if data_path is not None
            else os.path.join(self.filePath, "Results", "Data and Stats")
        )
        self.export_path = os.path.join(self.filePath, "Exports")
        self.image_fig_path = os.path.join(self.fig_path, "Images")
        self.representative_path = os.path.join(self.filePath, "Results", "Representative Images")
        self.legend_path = os.path.join(self.filePath, "Results", "Legends")
        if source_paths is None:
            source_values = []
        elif isinstance(source_paths, (str, bytes, os.PathLike)):
            source_values = [source_paths]
        else:
            source_values = list(source_paths)
        source_values = [os.fsdecode(path) for path in source_values]
        self._provenance_sources = [
            {
                "path": os.path.abspath(os.fspath(path)),
                "role": "source_csv" if str(path).lower().endswith(".csv") else "source",
                "project_root": self.filePath,
                "uri": source_uri,
            }
            for path in source_values
        ]
        consumed = summary.attrs.get("_pyflash_consumed_input")
        if isinstance(consumed, Mapping) and consumed.get("path") and consumed.get("sha256"):
            consumed_path = os.path.abspath(os.fsdecode(consumed["path"]))
            matching = [item for item in self._provenance_sources if
                os.path.normcase(item["path"]) == os.path.normcase(consumed_path)]
            if not matching:
                item = {"path": consumed_path, "role": "source_csv",
                        "project_root": self.filePath, "uri": source_uri}
                self._provenance_sources.append(item)
                matching = [item]
            for item in matching:
                item["sha256"] = consumed["sha256"]
                item["relative_path"] = os.path.basename(consumed_path)
            self._pyflash_resident_input_sha256 = consumed["sha256"]

        self.summary = _normalise_frame(
            summary,
            condition_list=self.condition_list,
            condition_col=None if factor_cols else condition_col,
            animal_col=animal_col,
            preserve_subject_text=preserve_subject_text,
            factor_mappings=factor_mappings,
            require_condition=True,
        )

        if summaries is None:
            self.summaries = {str(roi_base): self.summary}
        else:
            self.summaries = {
                str(key): _normalise_frame(
                    value,
                    condition_list=self.condition_list,
                    condition_col=None if factor_cols else condition_col,
                    animal_col=animal_col,
                    preserve_subject_text=preserve_subject_text,
                    factor_mappings=factor_mappings,
                    require_condition=True,
                )
                for key, value in summaries.items()
            }
            self.summaries.setdefault(str(roi_base), self.summary)

        self.region_dicts = {
            key: _build_region_dict(value, region_col=region_col)
            for key, value in self.summaries.items()
        }
        self.region_dict = self.region_dicts.get(str(roi_base), _build_region_dict(self.summary, region_col=region_col))

        self.data = {}
        for key, value in (data or {}).items():
            frame = value.df if hasattr(value, "df") else value
            if not isinstance(frame, pd.DataFrame):
                frame = pd.DataFrame(frame)
            frame = _normalise_frame(
                frame.dropna(how="all"),
                condition_list=self.condition_list,
                condition_col="Condition",
                animal_col=animal_col,
                preserve_subject_text=preserve_subject_text,
                factor_mappings=factor_mappings,
                require_condition=False,
                infer_condition=False,
            )
            # Borrowed summary metadata is already canonical. Normalize only
            # the supplied cells, then require a complete condition after join.
            measurement_attrs = deepcopy(frame.attrs)
            frame = _merge_summary_metadata(frame, self.summary, self.factor)
            frame.attrs = measurement_attrs
            frame = _require_condition_rows(frame)
            self.data[str(key)] = DataFrameTable(str(key), frame)

        self.markers = set(self.data)
        self.images = images.copy() if isinstance(images, pd.DataFrame) else images
        self.imagesDict = {}
        self.representative_images = (
            representative_images.copy()
            if isinstance(representative_images, pd.DataFrame)
            else representative_images
        )

    def createSavePaths(self):
        """Create the common output directories and return ``self``."""
        for path in (
            self.fig_path,
            self.data_path,
            self.export_path,
            self.image_fig_path,
            self.representative_path,
            self.legend_path,
        ):
            os.makedirs(path, exist_ok=True)
        return self

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop('_ui_initial_catalogue', None)
        state.pop('_ui_source_version', None)
        from PyFLASH._state_paths import portable_state
        return portable_state(state)

    def __setstate__(self, state):
        self.__dict__.update(state)

    def getRegionDict(self, roi_base=None):
        """Return the condition -> animal -> region mapping used by iteration."""
        if roi_base is not None and str(roi_base) in self.region_dicts:
            return self.region_dicts[str(roi_base)]
        return self.region_dict

    def set_condition_list(self, condition_list):
        self.condition_list = _as_condition_list(condition_list)
        self.factorDict = getattr(self.condition_list, "factorDict", {})
        self.factor = list(getattr(self.condition_list, "factor", []) or [])
        return self

    def processData(self, *_, **__):
        """Compatibility no-op; DataFrameExperiment is already processed."""
        return self

    def to_dataframe(self):
        """Return the input summary with one row per supplied observation."""
        return self.summary.copy()

    def to_csv(self, path, *, index=False, **options):
        """Save the summary without an extra index column."""
        self.to_dataframe().to_csv(path, index=index, **options)


def from_dataframe(summary, conditions=None, **kwargs):
    """Return a PyFLASH-compatible object backed by user-supplied DataFrames.

    Parameters are the same as :class:`DataFrameExperiment`. Pass a summary
    DataFrame plus either a ``groupList``/``conditionList`` or grouping columns
    such as ``group_col=...`` / ``group_cols=...``.
    """

    return DataFrameExperiment(summary, conditions, **kwargs)


def coerce_dataframe_input(
    obj,
    *,
    conditions=None,
    condition_col=None,
    factor_cols=None,
    animal_col=None,
    group_list=None,
    groups=None,
    group_col=None,
    group_cols=None,
    subject_col=None,
    factor_mappings=None,
    condition_order=None,
    condition_labels=None,
    condition_colors=None,
    condition_styles=None,
    condition_comparisons=None,
    condition_comparison_mode=None,
    condition_control=None,
    group_order=None,
    group_labels=None,
    group_colors=None,
    group_styles=None,
    group_comparisons=None,
    group_comparison_mode=None,
    group_control=None,
    fig_path=None,
    data_path=None,
    name=None,
    dataframe_kwargs=None,
):
    """Wrap raw DataFrame inputs; leave existing PyFLASH-like objects unchanged."""

    if not isinstance(obj, pd.DataFrame):
        return obj
    extra = dict(dataframe_kwargs or {})
    explicit = {
        "conditions": conditions,
        "group_list": group_list,
        "groups": groups,
        "name": name,
        "condition_col": condition_col,
        "factor_cols": factor_cols,
        "animal_col": animal_col,
        "group_col": group_col,
        "group_cols": group_cols,
        "subject_col": subject_col,
        "factor_mappings": factor_mappings,
        "condition_order": condition_order,
        "condition_labels": condition_labels,
        "condition_colors": condition_colors,
        "condition_styles": condition_styles,
        "comparisons": condition_comparisons,
        "comparison_mode": condition_comparison_mode,
        "control": condition_control,
        "group_order": group_order,
        "group_labels": group_labels,
        "group_colors": group_colors,
        "group_styles": group_styles,
        "group_comparisons": group_comparisons,
        "group_comparison_mode": group_comparison_mode,
        "group_control": group_control,
        "fig_path": fig_path,
        "data_path": data_path,
    }
    for key, value in explicit.items():
        if value is not None:
            extra[key] = value
    return from_dataframe(
        obj,
        **extra,
    )


def run_group_summary_pipeline(
    samples, *, measurement, group_col="Condition", subject_col="AnimalName",
    output_csv=None,
):
    """Average repeats per subject and group, then report n, mean and sample SD.

    Supply a pandas table with complete numeric measurements. Each subject
    contributes once per group. A new CSV is optional. No hypothesis test runs.
    """
    columns = [group_col, subject_col, measurement]
    if len(set(columns)) != 3 or group_col in {"n", "mean", "sd"}:
        raise ValueError("Use distinct columns and a group label other than n, mean or sd.")
    data = samples.loc[:, columns].copy()
    if data.empty or not data.columns.is_unique or data.isna().any().any():
        raise ValueError("Provide complete observations with unique column names.")
    import numpy as np
    import pandas as pd

    data[measurement] = pd.to_numeric(data[measurement], errors="raise")
    if not np.isfinite(data[measurement]).all():
        raise ValueError("Measurements must be finite.")
    subjects = data.groupby([group_col, subject_col], observed=True, sort=False)[measurement].mean()
    summary = subjects.groupby(level=0, observed=True, sort=False).agg(
        n="size", mean="mean", sd="std"
    ).reset_index()
    result = DataFrameTable(measurement, summary)
    if output_csv is not None:
        result.to_csv(output_csv, mode="x")
    return result

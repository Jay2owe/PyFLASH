"""Statistical engine for multi-association coefficient plots.

This module is internal. The public API is
``PyFLASH.plotting.plot_association_coefficients``.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd
from scipy import stats


VALUES = ("beta", "slope")
CI_METHODS = ("bootstrap", "ols")
COMPARISON_TESTS = ("bootstrap_wald", "ols_t")
COMPARISON_TAILS = ("two", "less", "greater")


def normalize_specs(associations):
    """Normalize association specifications through the shared request schema."""
    from PyFLASH._association_specs import normalize_association_specs
    return normalize_association_specs(associations, include_label=False)



def _model_schema(scope_df, group_col, spec, group_order, min_n, value):
    """Freeze aligned numeric arrays and encoding for fast bootstrap refits."""
    n_rows = len(scope_df)
    group_values = scope_df[group_col].astype(str).to_numpy(dtype=object)
    x_values = pd.to_numeric(scope_df[spec["x"]], errors="coerce").to_numpy(dtype=float)
    y_values = pd.to_numeric(scope_df[spec["y"]], errors="coerce").to_numpy(dtype=float)
    valid = np.isin(group_values, np.asarray(group_order, dtype=object))
    valid &= np.isfinite(x_values) & np.isfinite(y_values)

    covariate_parts = []
    covariate_names = []
    covariate_schema = []
    for column in spec["covariates"]:
        series = scope_df[column]
        numeric = pd.to_numeric(series, errors="coerce")
        present = series.notna().to_numpy()
        numeric_present = numeric.notna().to_numpy()
        if int(numeric_present.sum()) == int(present.sum()):
            values = numeric.to_numpy(dtype=float)
            valid &= np.isfinite(values)
            covariate_parts.append(values[:, None])
            covariate_names.append(str(column))
            covariate_schema.append({"column": column, "kind": "numeric", "levels": []})
        else:
            valid &= present
            levels = list(dict.fromkeys(series.loc[present].astype("object").tolist()))
            values = series.astype("object")
            covariate_schema.append(
                {"column": column, "kind": "categorical", "levels": levels}
            )
            for level in levels[1:]:
                covariate_parts.append(values.eq(level).to_numpy(dtype=float)[:, None])
                covariate_names.append(f"{column}[{level}]")

    covariate_values = (
        np.column_stack(covariate_parts)
        if covariate_parts
        else np.zeros((n_rows, 0), dtype=float)
    )
    counts = {
        group: int(np.sum(valid & (group_values == group))) for group in group_order
    }
    insufficient = {
        group: int(counts.get(group, 0))
        for group in group_order
        if int(counts.get(group, 0)) < int(min_n)
    }
    if insufficient:
        raise ValueError(
            f"association {spec['label']!r} needs at least {int(min_n)} complete "
            f"rows per group; found {insufficient}"
        )
    x = x_values[valid]
    y = y_values[valid]
    x_sd = float(np.std(x))
    y_sd = float(np.std(y))
    if x_sd <= 0 or y_sd <= 0:
        raise ValueError(f"association {spec['label']!r} has no x or y variation")
    return {
        "spec": spec,
        "covariate_schema": covariate_schema,
        "covariate_names": covariate_names,
        "covariate_values": covariate_values,
        "group_values": group_values,
        "x_values": x_values,
        "y_values": y_values,
        "valid": valid,
        "x_mean": float(np.mean(x)),
        "x_sd": x_sd,
        "y_mean": float(np.mean(y)),
        "y_sd": y_sd,
        "value": value,
    }


def _design(schema, positions, group_order, reference):
    positions = np.asarray(positions, dtype=int)
    positions = positions[schema["valid"][positions]]
    return _design_rows(schema, positions, group_order, reference)


def _design_rows(schema, positions, group_order, reference):
    """Design matrix for exactly these rows. Every column is built element-wise,
    so the rows for a subset equal that subset of the rows for everyone."""
    spec = schema["spec"]
    x = schema["x_values"][positions]
    y = schema["y_values"][positions]
    if schema["value"] == "beta":
        x = (x - schema["x_mean"]) / schema["x_sd"]
        y = (y - schema["y_mean"]) / schema["y_sd"]

    nonreference = [group for group in group_order if group != reference]
    group_values = schema["group_values"][positions]
    group_design = (
        np.column_stack(
            [(group_values == group).astype(float) for group in nonreference]
        )
        if nonreference
        else np.zeros((len(positions), 0), dtype=float)
    )
    interactions = group_design * x[:, None]
    covariates = schema["covariate_values"][positions]
    design = np.column_stack(
        [np.ones(len(positions), dtype=float), x, group_design, interactions, covariates]
    )
    terms = (
        ["Intercept", str(spec["x"])]
        + [f"group[{group}]" for group in nonreference]
        + [f"{spec['x']}:group[{group}]" for group in nonreference]
        + schema["covariate_names"]
    )
    counts = {
        group: int(np.sum(group_values == group)) for group in group_order
    }
    return design, y, terms, nonreference, counts


def _ols_fit(design, outcome):
    n, n_terms = design.shape
    rank = int(np.linalg.matrix_rank(design))
    if n <= n_terms or rank < n_terms:
        raise ValueError("association model design is rank deficient")
    xtx_inv = np.linalg.pinv(design.T @ design)
    coefficients = xtx_inv @ design.T @ outcome
    residuals = outcome - design @ coefficients
    df_resid = n - rank
    sigma2 = float(residuals @ residuals) / float(df_resid)
    return coefficients, sigma2 * xtx_inv, int(df_resid)


def _fit_schema(schema, positions, group_order, reference, min_n):
    design, outcome, terms, nonreference, counts = _design(
        schema, positions, group_order, reference
    )
    if any(int(counts.get(group, 0)) < int(min_n) for group in group_order):
        raise ValueError("association bootstrap sample has too few complete rows")
    coefficients, covariance, df_resid = _ols_fit(design, outcome)
    interaction_start = 2 + len(nonreference)
    interaction_indices = list(
        range(interaction_start, interaction_start + len(nonreference))
    )
    slope_contrasts = []
    for group in group_order:
        contrast = np.zeros(len(coefficients), dtype=float)
        contrast[1] = 1.0
        if group != reference:
            contrast[interaction_indices[nonreference.index(group)]] = 1.0
        slope_contrasts.append(contrast)
    slopes = np.asarray(
        [contrast @ coefficients for contrast in slope_contrasts], dtype=float
    )
    slope_variances = np.asarray(
        [contrast @ covariance @ contrast for contrast in slope_contrasts], dtype=float
    )
    interaction_values = np.asarray(coefficients[interaction_indices], dtype=float)
    return {
        "slopes": slopes,
        "slope_variances": slope_variances,
        "interactions": interaction_values,
        "terms": terms,
        "coefficients": coefficients,
        "covariance": covariance,
        "df_resid": df_resid,
        "n": int(len(outcome)),
        "counts": {group: int(counts.get(group, 0)) for group in group_order},
    }


def _bootstrap_models(schemas, group_order, reference, min_n):
    """Per model: design rows for every row, plus the fixed slope contrasts."""
    models = []
    for schema in schemas:
        everyone = np.arange(len(schema["valid"]), dtype=int)
        design, outcome, _terms, nonreference, _counts = _design_rows(
            schema, everyone, group_order, reference
        )
        interaction_start = 2 + len(nonreference)
        interaction_indices = list(
            range(interaction_start, interaction_start + len(nonreference))
        )
        slope_contrasts = []
        for group in group_order:
            contrast = np.zeros(design.shape[1], dtype=float)
            contrast[1] = 1.0
            if group != reference:
                contrast[interaction_indices[nonreference.index(group)]] = 1.0
            slope_contrasts.append(contrast)
        models.append({
            "valid": schema["valid"],
            "group_values": schema["group_values"],
            "design": design,
            "outcome": outcome,
            "group_order": group_order,
            "min_n": int(min_n),
            "interaction_indices": interaction_indices,
            "slope_contrasts": slope_contrasts,
        })
    return models


def _bootstrap_fit(model, positions):
    """The slopes and interactions `_fit_schema` would return for these rows,
    computed with the same expressions; nothing the bootstrap discards."""
    positions = np.asarray(positions, dtype=int)
    positions = positions[model["valid"][positions]]
    group_values = model["group_values"][positions]
    for group in model["group_order"]:
        if int(np.sum(group_values == group)) < model["min_n"]:
            raise ValueError("association bootstrap sample has too few complete rows")
    design = model["design"][positions]
    outcome = model["outcome"][positions]
    n, n_terms = design.shape
    rank = int(np.linalg.matrix_rank(design))
    if n <= n_terms or rank < n_terms:
        raise ValueError("association model design is rank deficient")
    xtx_inv = np.linalg.pinv(design.T @ design)
    coefficients = xtx_inv @ design.T @ outcome
    slopes = np.asarray(
        [contrast @ coefficients for contrast in model["slope_contrasts"]], dtype=float
    )
    interactions = np.asarray(coefficients[model["interaction_indices"]], dtype=float)
    return slopes, interactions


_STACK_CHUNK = 512


def _bootstrap_stacked(models, draws):
    """`_bootstrap_fit_all` for every resample, with the two decompositions per
    model (rank check and pseudo-inverse) made as stacked calls.

    NumPy's stacked linear algebra runs the same LAPACK routine on each matrix,
    and every other step is the per-resample expression, so each kept resample
    gets the values the one-at-a-time loop gives. Resamples are skipped by the
    same rules: too few rows in a group, rank deficiency, non-finite results.
    Resamples are taken in fixed-size chunks (bounded memory) and, within a
    chunk, grouped by how many rows each model keeps, so models with missing
    values in different rows still stack.
    """
    slope_rows, interaction_rows = [], []
    for start in range(0, len(draws), _STACK_CHUNK):
        chunk = draws[start:start + _STACK_CHUNK]
        count = len(chunk)
        keep = np.ones(count, dtype=bool)
        solved = []
        for model in models:
            kept_rows = [positions[model["valid"][positions]] for positions in chunk]
            for group in model["group_order"]:
                keep &= np.asarray(
                    [int(np.sum(model["group_values"][rows] == group)) >= model["min_n"]
                     for rows in kept_rows],
                    dtype=bool,
                )
            by_length = {}
            for index, rows in enumerate(kept_rows):
                by_length.setdefault(len(rows), []).append(index)
            per_index = [None] * count
            for length, indices in by_length.items():
                rows = np.stack([kept_rows[index] for index in indices])
                designs = model["design"][rows]
                outcomes = model["outcome"][rows]
                n_terms = designs.shape[2]
                if length <= n_terms:
                    keep[indices] = False
                    continue
                ranks = np.linalg.matrix_rank(designs)
                keep[indices] &= ranks >= n_terms
                xtx_inv = np.linalg.pinv(np.stack([design.T @ design for design in designs]))
                for position, index in enumerate(indices):
                    per_index[index] = (designs[position], outcomes[position], xtx_inv[position])
            solved.append((model, per_index))
        for index in np.flatnonzero(keep):
            fits = []
            for model, per_index in solved:
                design, outcome, xtx_inv = per_index[index]
                coefficients = xtx_inv @ design.T @ outcome
                fits.append((
                    np.asarray([contrast @ coefficients for contrast in model["slope_contrasts"]], dtype=float),
                    np.asarray(coefficients[model["interaction_indices"]], dtype=float),
                ))
            slopes = np.concatenate([fit[0] for fit in fits])
            interactions = np.concatenate([fit[1] for fit in fits])
            if np.isfinite(slopes).all() and np.isfinite(interactions).all():
                slope_rows.append(slopes)
                interaction_rows.append(interactions)
    return slope_rows, interaction_rows


def _bootstrap_fit_all(models, positions):
    fits = [_bootstrap_fit(model, positions) for model in models]
    slopes = np.concatenate([fit[0] for fit in fits])
    interactions = np.concatenate([fit[1] for fit in fits])
    return slopes, interactions


def _fit_all(schemas, positions, group_order, reference, min_n):
    fits = [
        _fit_schema(schema, positions, group_order, reference, min_n)
        for schema in schemas
    ]
    slopes = np.concatenate([fit["slopes"] for fit in fits])
    interactions = np.concatenate([fit["interactions"] for fit in fits])
    return fits, slopes, interactions


def _apply_shared_complete_cases(schemas, group_order, min_n):
    """Use one complete-case cohort for every model in the joint analysis."""
    shared_valid = np.logical_and.reduce([schema["valid"] for schema in schemas])
    for schema in schemas:
        schema["valid"] = shared_valid.copy()
        counts = {
            group: int(
                np.sum(shared_valid & (schema["group_values"] == group))
            )
            for group in group_order
        }
        insufficient = {
            group: count
            for group, count in counts.items()
            if count < int(min_n)
        }
        if insufficient:
            raise ValueError(
                "shared complete-case cohort needs at least "
                f"{int(min_n)} rows per group; found {insufficient}"
            )
        x = schema["x_values"][shared_valid]
        y = schema["y_values"][shared_valid]
        x_sd = float(np.std(x))
        y_sd = float(np.std(y))
        if x_sd <= 0 or y_sd <= 0:
            raise ValueError(
                f"association {schema['spec']['label']!r} has no x or y variation"
            )
        schema["x_mean"] = float(np.mean(x))
        schema["x_sd"] = x_sd
        schema["y_mean"] = float(np.mean(y))
        schema["y_sd"] = y_sd


def _bootstrap(
    scope_df,
    group_col,
    schemas,
    group_order,
    reference,
    min_n,
    bootstrap_resamples,
    random_state,
):
    rng = np.random.default_rng(random_state)
    shared_valid = schemas[0]["valid"]
    group_positions = {
        group: np.flatnonzero(
            shared_valid
            & scope_df[group_col].astype(str).eq(group).to_numpy()
        )
        for group in group_order
    }
    slope_rows = []
    interaction_rows = []
    # Every resampled row comes from the shared complete-case cohort, so each
    # model's design rows are built once and indexed per resample (the design is
    # built element-wise, so the indexed rows are the same values), and each
    # resample computes only the slopes and interactions the bootstrap keeps.
    fast_models = _bootstrap_models(schemas, group_order, reference, min_n)
    draws = [
        np.concatenate(
            [
                rng.choice(positions, size=len(positions), replace=True)
                for positions in group_positions.values()
            ]
        )
        for _ in range(int(bootstrap_resamples))
    ]
    try:
        slope_rows, interaction_rows = _bootstrap_stacked(fast_models, draws)
    except np.linalg.LinAlgError:
        # One matrix that LAPACK cannot decompose fails a stacked call as a
        # whole; refit one resample at a time so only that resample is skipped.
        for sampled_positions in draws:
            try:
                slopes, interactions = _bootstrap_fit_all(fast_models, sampled_positions)
            except (ValueError, np.linalg.LinAlgError):
                continue
            if np.isfinite(slopes).all() and np.isfinite(interactions).all():
                slope_rows.append(slopes)
                interaction_rows.append(interactions)

    slopes = np.asarray(slope_rows, dtype=float)
    interactions = np.asarray(interaction_rows, dtype=float)
    minimum_valid = max(50, int(float(bootstrap_resamples) * 0.8))
    if len(slopes) < minimum_valid:
        raise RuntimeError(
            f"only {len(slopes)} of {int(bootstrap_resamples)} bootstrap samples "
            "were valid"
        )
    return slopes, interactions


def _joint_test(observed_interactions, bootstrap_interactions):
    covariance = np.atleast_2d(
        np.asarray(np.cov(bootstrap_interactions, rowvar=False, ddof=1), dtype=float)
    )
    degrees_freedom = int(np.linalg.matrix_rank(covariance))
    statistic = float(
        observed_interactions @ np.linalg.pinv(covariance) @ observed_interactions
    )
    return {
        "test": "Joint group moderation of association coefficients",
        "statistic": statistic,
        "df": degrees_freedom,
        "p": float(stats.chi2.sf(statistic, degrees_freedom)),
        "covariance": covariance,
    }


def _tables(
    schemas,
    observed_fits,
    observed_slopes,
    observed_interactions,
    bootstrap_slopes,
    bootstrap_interactions,
    group_order,
    reference,
    ci_method,
    ci_alpha,
):
    alpha = float(ci_alpha)
    quantiles = [100 * alpha / 2, 100 * (1 - alpha / 2)]
    slope_ci = np.percentile(bootstrap_slopes, quantiles, axis=0)
    interaction_ci = np.percentile(bootstrap_interactions, quantiles, axis=0)
    interaction_covariance = np.atleast_2d(
        np.cov(bootstrap_interactions, rowvar=False, ddof=1)
    )
    coefficient_rows = []
    interaction_rows = []
    slope_index = 0
    interaction_index = 0
    nonreference = [group for group in group_order if group != reference]

    for association_index, (schema, fit) in enumerate(zip(schemas, observed_fits)):
        spec = schema["spec"]
        for group_index, group in enumerate(group_order):
            estimate = float(observed_slopes[slope_index])
            if ci_method == "bootstrap":
                ci_low = float(slope_ci[0, slope_index])
                ci_high = float(slope_ci[1, slope_index])
                standard_error = float(np.std(bootstrap_slopes[:, slope_index], ddof=1))
            else:
                variance = float(fit["slope_variances"][group_index])
                standard_error = float(np.sqrt(max(variance, 0.0)))
                critical = float(stats.t.ppf(1 - alpha / 2, fit["df_resid"]))
                ci_low = estimate - critical * standard_error
                ci_high = estimate + critical * standard_error
            coefficient_rows.append(
                {
                    "association_order": association_index,
                    "association": spec["label"],
                    "x": str(spec["x"]),
                    "y": str(spec["y"]),
                    "covariates": ", ".join(map(str, spec["covariates"])),
                    "group": str(group),
                    "n": int(fit["counts"][group]),
                    "estimate": estimate,
                    "standard_error": standard_error,
                    "ci_low": float(ci_low),
                    "ci_high": float(ci_high),
                    "value": schema["value"],
                    "ci_method": ci_method,
                }
            )
            slope_index += 1

        for group in nonreference:
            estimate = float(observed_interactions[interaction_index])
            standard_error = float(
                np.sqrt(max(interaction_covariance[interaction_index, interaction_index], 0.0))
            )
            z_value = estimate / standard_error if standard_error > 0 else np.nan
            interaction_rows.append(
                {
                    "association_order": association_index,
                    "association": spec["label"],
                    "x": str(spec["x"]),
                    "y": str(spec["y"]),
                    "covariates": ", ".join(map(str, spec["covariates"])),
                    "reference": str(reference),
                    "group": str(group),
                    "estimate": estimate,
                    "standard_error": standard_error,
                    "ci_low": float(interaction_ci[0, interaction_index]),
                    "ci_high": float(interaction_ci[1, interaction_index]),
                    "z": float(z_value),
                    "p": (
                        float(2 * stats.norm.sf(abs(z_value)))
                        if np.isfinite(z_value)
                        else np.nan
                    ),
                    "value": schema["value"],
                }
            )
            interaction_index += 1
    return pd.DataFrame(coefficient_rows), pd.DataFrame(interaction_rows)


def _comparison_table(scope_df, group_col, schemas, interactions, group_order,
                      reference, value, comparison_test, comparison_tail):
    """Keep pooled bootstrap contrasts distinct from separate two-group fits."""
    shared = scope_df.loc[schemas[0]["valid"]].copy()
    counts = shared[group_col].astype(str).value_counts()
    if comparison_test == "bootstrap_wald":
        comparisons = interactions.copy()
        comparisons["method"] = "bootstrap_wald"
        comparisons["tail"] = "two"
        comparisons["model_scope"] = "all_groups"
        comparisons["n"] = len(shared)
        comparisons["n_reference"] = int(counts[reference])
        comparisons["n_group"] = comparisons["group"].map(counts).astype(int)
        return comparisons

    from PyFLASH.stats import interaction_slope_difference
    rows = []
    for order, schema in enumerate(schemas):
        spec = schema["spec"]
        for group in group_order:
            if group == reference:
                continue
            pair = shared.loc[shared[group_col].astype(str).isin([reference, group])]
            result = interaction_slope_difference(
                pair[spec["x"]], pair[spec["y"]], pair[group_col].astype(str),
                reference=reference, covariates=pair[spec["covariates"]],
                tail=comparison_tail, standardize=value == "beta", rank=False,
            )
            if not np.isfinite(result["p"]):
                raise ValueError(
                    f"OLS slope comparison cannot be fitted for {spec['label']!r}: "
                    f"{group!r} vs {reference!r}"
                )
            rows.append({
                "association_order": order, "association": spec["label"],
                "x": spec["x"], "y": spec["y"],
                "covariates": ", ".join(spec["covariates"]),
                "reference": reference, "group": group,
                "estimate": result["estimate"], "standard_error": result["se"],
                "t": result["t"], "df": result["df"], "p": result["p"],
                "n": result["n"], "n_reference": int(counts[reference]),
                "n_group": int(counts[group]), "value": value,
                "method": "ols_t", "tail": comparison_tail,
                "model_scope": "two_groups",
            })
    return pd.DataFrame(rows)


def analyze(
    scope_df,
    *,
    group_col,
    specs,
    group_order,
    reference,
    value="beta",
    ci_method="bootstrap",
    ci_alpha=0.05,
    bootstrap_resamples=5000,
    random_state=0,
    min_n=4,
    comparison_test="bootstrap_wald",
    comparison_tail="two",
):
    """Fit all association models and return plot-ready tables and joint test."""
    value = str(value).lower()
    ci_method = str(ci_method).lower()
    comparison_test = str(comparison_test).lower()
    comparison_tail = str(comparison_tail).lower()
    if value not in VALUES:
        raise ValueError(f"value must be one of {VALUES}; got {value!r}")
    if ci_method not in CI_METHODS:
        raise ValueError(f"ci_method must be one of {CI_METHODS}; got {ci_method!r}")
    if comparison_test not in COMPARISON_TESTS:
        raise ValueError(f"comparison_test must be one of {COMPARISON_TESTS}")
    if comparison_tail not in COMPARISON_TAILS:
        raise ValueError(f"comparison_tail must be one of {COMPARISON_TAILS}")
    if comparison_test == "bootstrap_wald" and comparison_tail != "two":
        raise ValueError("bootstrap_wald comparisons are two-sided; choose ols_t for directional tests")
    if not (0 < float(ci_alpha) < 1):
        raise ValueError("ci_alpha must be between 0 and 1")
    if int(bootstrap_resamples) < 100:
        raise ValueError("bootstrap_resamples must be at least 100")
    if int(min_n) < 3:
        raise ValueError("min_n must be at least 3")

    schemas = [
        _model_schema(scope_df, group_col, spec, group_order, min_n, value)
        for spec in specs
    ]
    _apply_shared_complete_cases(schemas, group_order, min_n)
    observed_positions = np.arange(len(scope_df), dtype=int)
    observed_fits, observed_slopes, observed_interactions = _fit_all(
        schemas, observed_positions, group_order, reference, min_n
    )
    bootstrap_slopes, bootstrap_interactions = _bootstrap(
        scope_df,
        group_col,
        schemas,
        group_order,
        reference,
        min_n,
        bootstrap_resamples,
        random_state,
    )
    coefficients, interactions = _tables(
        schemas,
        observed_fits,
        observed_slopes,
        observed_interactions,
        bootstrap_slopes,
        bootstrap_interactions,
        group_order,
        reference,
        ci_method,
        ci_alpha,
    )
    coefficients["ci_alpha"] = float(ci_alpha)
    comparisons = _comparison_table(
        scope_df, group_col, schemas, interactions, group_order, reference,
        value, comparison_test, comparison_tail,
    )
    joint = _joint_test(observed_interactions, bootstrap_interactions)
    joint.update(
        {
            "reference": reference,
            "bootstrap_resamples": int(bootstrap_resamples),
            "bootstrap_valid": int(len(bootstrap_slopes)),
            "random_state": random_state,
        }
    )
    return {
        "schemas": schemas,
        "coefficients": coefficients,
        "interactions": interactions,
        "comparisons": comparisons,
        "joint_test": joint,
        "bootstrap": {
            "requested": int(bootstrap_resamples),
            "valid": int(len(bootstrap_slopes)),
            "random_state": random_state,
        },
    }

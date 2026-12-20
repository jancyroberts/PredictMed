"""Target quality audit, leakage verification, and baseline readiness checks."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from predictmed.forecasting.config import (
    FORECASTING_MODEL_FEATURES,
    FORBIDDEN_TARGET_AND_PII_COLUMNS,
    MODULE_11_LOCKED_TEST_SHA256,
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_module11_locked_checksums(project_root: Path) -> dict[str, dict[str, Any]]:
    """Verify untouched Module 11 locked test parquet hashes."""
    results: dict[str, dict[str, Any]] = {}
    for name, (rel_path, expected_sha) in MODULE_11_LOCKED_TEST_SHA256.items():
        full_path = project_root / rel_path
        if not full_path.exists():
            raise FileNotFoundError(f"Missing Module 11 locked file: {full_path}")
        actual = sha256_file(full_path)
        if actual != expected_sha:
            raise ValueError(
                f"Module 11 locked checksum mismatch for {rel_path}: "
                f"expected={expected_sha}, actual={actual}"
            )
        results[name] = {
            "path": str(rel_path).replace("\\", "/"),
            "expected_sha256": expected_sha,
            "actual_sha256": actual,
            "intact": True,
        }
    return results


def build_target_quality_report(
    audit_df: pd.DataFrame,
    horizon_days: int,
    tolerance_days: int,
) -> dict[str, Any]:
    """Summarize target availability, censoring, AKI/recovery patterns, and visit clustering."""
    status_counts = {
        str(k): int(v) for k, v in audit_df["target_status"].value_counts().items()
    }
    obs_df = audit_df[audit_df["target_status"] == "observed"]
    visits_per_pat = obs_df.groupby("patient_id").size()

    split_summary: dict[str, Any] = {}
    for sp in ("train", "validation", "test"):
        sp_all = audit_df[audit_df["split"] == sp]
        sp_obs = obs_df[obs_df["split"] == sp]
        split_summary[sp] = {
            "eligible_index_rows": int(len(sp_all)),
            "eligible_patients": int(sp_all["patient_id"].nunique()),
            "observed_usable_rows": int(len(sp_obs)),
            "observed_usable_patients": int(sp_obs["patient_id"].nunique()),
            "dialysis_censored_rows": int((sp_all["target_status"] == "censored_dialysis").sum()),
            "administrative_censored_rows": int(
                (sp_all["target_status"] == "censored_administrative").sum()
            ),
            "missing_followup_rows": int((sp_all["target_status"] == "missing_followup").sum()),
        }

    report: dict[str, Any] = {
        "horizon_days": int(horizon_days),
        "tolerance_days": int(tolerance_days),
        "total_eligible_index_rows": int(len(audit_df)),
        "total_eligible_index_patients": int(audit_df["patient_id"].nunique()),
        "target_status_counts": status_counts,
        "observed_usable_rows": int(len(obs_df)),
        "observed_usable_patients": int(obs_df["patient_id"].nunique()),
        "multi_measurement_windows_resolved": int((obs_df["target_window_obs_count"] > 1).sum()),
        "chronology_invalid_rows": int((~audit_df["is_chronology_valid"]).sum()),
        "duplicate_target_collision_rows": int(audit_df["has_duplicate_target_collision"].sum()),
        "dialysis_censored_rows": int(audit_df["censored_dialysis"].sum()),
        "administrative_censored_rows": int(audit_df["censored_administrative"].sum()),
        "missing_followup_rows": int(audit_df["lost_to_followup"].sum()),
        "index_in_aki_window_all_eligible": int(audit_df["index_in_aki_window"].sum()),
        "index_in_aki_window_observed": int(obs_df["index_in_aki_window"].sum()),
        "target_in_aki_window_observed": int(obs_df["target_in_aki_window"].sum()),
        "prior_aki_history_observed": int(obs_df["prior_aki_history"].sum()),
        "prior_dip_recovery_observed": int(obs_df["prior_dip_recovery_pattern"].sum()),
        "extreme_change_gt30_observed": int(obs_df["is_extreme_change_gt30"].sum()),
        "visits_per_patient_observed": {
            "min": int(visits_per_pat.min()) if len(visits_per_pat) else 0,
            "median": float(visits_per_pat.median()) if len(visits_per_pat) else 0.0,
            "mean": round(float(visits_per_pat.mean()), 3) if len(visits_per_pat) else 0.0,
            "max": int(visits_per_pat.max()) if len(visits_per_pat) else 0,
        },
        "target_delta_days_observed": {
            "min": round(float(obs_df["target_delta_days"].min()), 3) if len(obs_df) else None,
            "median_abs": (
                round(float(obs_df["target_delta_days"].abs().median()), 3)
                if len(obs_df)
                else None
            ),
            "max": round(float(obs_df["target_delta_days"].max()), 3) if len(obs_df) else None,
        },
        "baseline_stage_band_counts_observed": {
            str(k): int(v)
            for k, v in obs_df["latest_egfr_category"].fillna("UNKNOWN").value_counts().items()
        },
        "by_split": split_summary,
    }
    return report


def verify_leakage_and_integrity(
    *,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    horizon_days: int,
    project_root: Path,
    check_module11_locks: bool = True,
) -> dict[str, Any]:
    """Verify point-in-time causality, split disjointness, schema, and Module 11 integrity."""
    forbidden_overlap = sorted(set(FORECASTING_MODEL_FEATURES) & FORBIDDEN_TARGET_AND_PII_COLUMNS)
    if forbidden_overlap:
        raise ValueError(f"Forbidden leakage/PII columns in feature list: {forbidden_overlap}")

    combined = pd.concat([train_df, val_df, test_df], ignore_index=True)
    if combined["example_id"].duplicated().any():
        raise ValueError(f"Duplicate example_id found in {horizon_days}d datasets")

    tr_p = set(train_df["patient_id"].unique())
    va_p = set(val_df["patient_id"].unique())
    te_p = set(test_df["patient_id"].unique())
    if (tr_p & va_p) or (tr_p & te_p) or (va_p & te_p):
        raise ValueError(f"Patient leakage across splits in {horizon_days}d datasets")

    idx_rep = pd.to_datetime(combined["index_datetime"])
    idx_col = pd.to_datetime(combined["index_collection_datetime"])
    latest_rep = pd.to_datetime(combined["latest_source_report_datetime"])
    tgt_col = pd.to_datetime(combined["target_collection_datetime"])
    tgt_rep = pd.to_datetime(combined["target_report_datetime"])

    n_future_report_leak = int((latest_rep > idx_rep).sum())
    n_future_coll_leak = int((idx_col > idx_rep).sum())
    n_nonfuture_target_vs_col = int((tgt_col <= idx_col).sum())
    n_nonfuture_target_vs_rep = int((tgt_col <= idx_rep).sum())
    n_target_report_before_idx = int((tgt_rep <= idx_rep).sum())
    n_target_report_before_col = int((tgt_rep < tgt_col).sum())

    if any(
        x > 0
        for x in (
            n_future_report_leak,
            n_future_coll_leak,
            n_nonfuture_target_vs_col,
            n_nonfuture_target_vs_rep,
            n_target_report_before_idx,
            n_target_report_before_col,
        )
    ):
        raise ValueError(
            f"Temporal/point-in-time leakage detected in {horizon_days}d datasets: "
            f"rep_leak={n_future_report_leak}, col_leak={n_future_coll_leak}, "
            f"tgt<=idx_col={n_nonfuture_target_vs_col}, tgt<=idx_rep={n_nonfuture_target_vs_rep}"
        )

    dial_nonnull = combined[combined["dialysis_date"].notna()]
    n_post_dialysis_targets = 0
    if not dial_nonnull.empty:
        dial_dt = pd.to_datetime(dial_nonnull["dialysis_date"])
        tgt_dial_col = pd.to_datetime(dial_nonnull["target_collection_datetime"])
        idx_dial_rep = pd.to_datetime(dial_nonnull["index_datetime"])
        n_post_dialysis_targets = int(
            ((tgt_dial_col >= dial_dt) | (idx_dial_rep >= dial_dt)).sum()
        )
        if n_post_dialysis_targets > 0:
            raise ValueError(
                f"Post-dialysis target or index found in {horizon_days}d usable rows: {n_post_dialysis_targets}"
            )

    if combined["target_egfr"].isna().any() or not np.isfinite(combined["target_egfr"]).all():
        raise ValueError(f"Null or non-finite target_egfr in {horizon_days}d datasets")

    m11_hashes = (
        verify_module11_locked_checksums(project_root) if check_module11_locks else {}
    )

    return {
        "horizon_days": int(horizon_days),
        "rows_checked": int(len(combined)),
        "unique_patients_checked": int(combined["patient_id"].nunique()),
        "patient_overlap_train_val": 0,
        "patient_overlap_train_test": 0,
        "patient_overlap_val_test": 0,
        "feature_columns_count": len(FORECASTING_MODEL_FEATURES),
        "forbidden_columns_in_features": 0,
        "future_source_report_leaks": n_future_report_leak,
        "future_index_collection_leaks": n_future_coll_leak,
        "nonfuture_target_collection_leaks": n_nonfuture_target_vs_col,
        "target_before_index_report_leaks": n_nonfuture_target_vs_rep,
        "target_report_before_collection_errors": n_target_report_before_col,
        "post_dialysis_target_leaks": n_post_dialysis_targets,
        "module11_locked_test_checksums": m11_hashes,
        "all_checks_passed": True,
    }


def _weighted_metrics(y_true: np.ndarray, y_pred: np.ndarray, weights: np.ndarray) -> dict[str, float]:
    abs_err = np.abs(y_true - y_pred)
    sq_err = (y_true - y_pred) ** 2
    mae_visit = float(np.mean(abs_err))
    rmse_visit = float(math.sqrt(float(np.mean(sq_err))))
    w_sum = float(np.sum(weights))
    mae_pat = float(np.sum(weights * abs_err) / w_sum)
    rmse_pat = float(math.sqrt(float(np.sum(weights * sq_err) / w_sum)))
    return {
        "mae_visit_weighted": round(mae_visit, 4),
        "rmse_visit_weighted": round(rmse_visit, 4),
        "mae_patient_balanced": round(mae_pat, 4),
        "rmse_patient_balanced": round(rmse_pat, 4),
    }


def verify_baseline_readiness(
    *,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    horizon_days: int,
) -> dict[str, Any]:
    """Verify persistence, linear extrapolation, and regression covariates strictly on train & validation.

    Test partition is intentionally excluded from baseline error inspection to keep
    test strictly locked for final evaluation in subsequent modeling steps.
    """
    required_cols = set(FORECASTING_MODEL_FEATURES) | {
        "target_egfr",
        "target_delta_egfr",
        "sample_weight_patient_balanced",
    }
    for sp_name, sp_df in (("train", train_df), ("validation", val_df)):
        missing_cols = sorted(required_cols - set(sp_df.columns))
        if missing_cols:
            raise ValueError(f"{sp_name} missing required baseline columns: {missing_cols}")

    out: dict[str, Any] = {
        "horizon_days": int(horizon_days),
        "evaluated_partitions": ["train", "validation"],
        "test_partition_status": "LOCKED_UNINSPECTED",
        "persistence_baseline": {},
        "linear_extrapolation_baseline": {},
        "regularized_regression_covariate_readiness": {},
    }

    for sp_name, sp_df in (("train", train_df), ("validation", val_df)):
        y_true = sp_df["target_egfr"].to_numpy(dtype=float)
        w = sp_df["sample_weight_patient_balanced"].to_numpy(dtype=float)

        # 1. Last-observation persistence (using latest_egfr available at t0)
        if sp_df["latest_egfr"].isna().any():
            raise ValueError(f"latest_egfr has missing values in {sp_name}")
        y_persist = sp_df["latest_egfr"].to_numpy(dtype=float)
        out["persistence_baseline"][sp_name] = _weighted_metrics(y_true, y_persist, w)

        # 2. Historical linear trend extrapolation at nominal +horizon_days from t0
        for col in ("egfr_ols_intercept_at_t0", "egfr_slope_per_year_365d"):
            if sp_df[col].isna().any():
                raise ValueError(f"{col} has missing values in {sp_name}")
        y_lin = np.clip(
            sp_df["egfr_ols_intercept_at_t0"].to_numpy(dtype=float)
            + sp_df["egfr_slope_per_year_365d"].to_numpy(dtype=float) * (horizon_days / 365.25),
            1.0,
            150.0,
        )
        out["linear_extrapolation_baseline"][sp_name] = _weighted_metrics(y_true, y_lin, w)

    # 3. Regularized regression feature readiness across train + validation
    dev_df = pd.concat([train_df, val_df], ignore_index=True)
    missingness = {
        c: round(100.0 * float(dev_df[c].isna().mean()), 3)
        for c in FORECASTING_MODEL_FEATURES
        if dev_df[c].isna().any()
    }
    out["regularized_regression_covariate_readiness"] = {
        "feature_count": len(FORECASTING_MODEL_FEATURES),
        "zero_missingness_core_features": [
            c
            for c in ("latest_egfr", "egfr_slope_per_year_365d", "egfr_ols_intercept_at_t0", "age_years", "sex")
            if float(dev_df[c].isna().mean()) == 0.0
        ],
        "features_with_missingness_pct_in_train_val": missingness,
        "ready": True,
    }
    return out

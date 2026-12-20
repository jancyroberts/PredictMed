"""Configuration and schema contracts for Module 13.2 eGFR forecast targets."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from predictmed.ml.dataset_prep import MODEL_FEATURES as MODULE_11_MODEL_FEATURES


DATASET_VERSION = "v1.1"
DEFAULT_V1_1_ROOT = Path(
    "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
)
DEFAULT_FORECASTING_OUT_DIR = Path("data/processed/v1.1/forecasting_datasets")
DEFAULT_REPORTS_DIR = Path("docs/module13")

PRIMARY_HORIZON_DAYS = 180
SECONDARY_HORIZON_DAYS = 90
SUPPORTED_HORIZONS: tuple[int, ...] = (180, 90)
EXCLUDED_HORIZONS: dict[str, str] = {
    "30d": (
        "Kept experimental / excluded as general-cohort target: Module 13.1 audit showed "
        "81%-91% missing follow-up and 96.9%-98.4% G4-G5 severe selection bias."
    )
}

PRIMARY_TOLERANCE_DAYS = 14
SENSITIVITY_TOLERANCES_DAYS: tuple[int, ...] = (7, 14, 30)
LOOKBACK_DAYS = 365
MIN_HISTORICAL_OBS = 2
MIN_HISTORICAL_SPAN_DAYS = 60.0
EXTREME_CHANGE_THRESHOLD_EGFR = 30.0
AKI_PROXIMITY_DAYS = 14

MULTI_MEASUREMENT_STRATEGY = "nearest_to_target_date_earliest_tiebreak"
INDEX_ANCHOR_RULE = (
    "outpatient_pre_dialysis_egfr_report_datetime_min2obs_60d_span_within_365d"
)
TARGET_ANCHOR_RULE = (
    "outpatient_pre_dialysis_egfr_collection_datetime_nearest_in_tolerance_window"
)

MODULE_13_SPLIT_SEED = 20261217
SPLIT_RATIOS: dict[str, float] = {"train": 0.70, "validation": 0.15, "test": 0.15}

# Read-only reference checksums for Module 11 locked test sets (must never change)
MODULE_11_LOCKED_TEST_SHA256: dict[str, tuple[Path, str]] = {
    "horizon_90d": (
        Path("data/processed/v1.1/ml_datasets/horizon_90d/test.parquet"),
        "30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f",
    ),
    "horizon_180d": (
        Path("data/processed/v1.1/ml_datasets/horizon_180d/test.parquet"),
        "b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4",
    ),
}

# Strictly causal longitudinal trajectory features computed from report_datetime <= t0
ADDITIONAL_FORECASTING_FEATURES: tuple[str, ...] = (
    "egfr_time_weighted_mean_90d",
    "egfr_time_weighted_mean_180d",
    "egfr_time_weighted_mean_365d",
    "egfr_std_365d",
    "egfr_obs_span_days_365d",
    "egfr_ols_r2_365d",
    "egfr_ols_intercept_at_t0",
    "egfr_abs_change_from_earliest_365d",
    "egfr_rebound_from_min",
    "egfr_prior_drop_with_recovery_flag",
    "egfr_count_90d",
    "egfr_count_180d",
)

FORECASTING_MODEL_FEATURES: tuple[str, ...] = (
    tuple(MODULE_11_MODEL_FEATURES) + ADDITIONAL_FORECASTING_FEATURES
)

ID_AND_AUDIT_COLUMNS: tuple[str, ...] = (
    "example_id",
    "patient_id",
    "split",
    "index_result_id",
    "index_encounter_id",
    "index_collection_datetime",
    "index_datetime",
    "latest_source_report_datetime",
    "horizon_days",
    "tolerance_days",
    "target_anchor_datetime",
    "study_max_collection_datetime",
    "patient_visit_count_in_split",
    "sample_weight_patient_balanced",
)

TARGET_AND_QUALITY_COLUMNS: tuple[str, ...] = (
    "target_egfr",
    "target_delta_egfr",
    "target_status",
    "eligible_for_forecasting",
    "target_result_id",
    "target_collection_datetime",
    "target_report_datetime",
    "target_delta_days",
    "target_horizon_elapsed_days",
    "target_window_obs_count",
    "target_window_mean_egfr",
    "censored_dialysis",
    "dialysis_date",
    "censored_administrative",
    "lost_to_followup",
    "index_in_aki_window",
    "target_in_aki_window",
    "prior_aki_history",
    "prior_dip_recovery_pattern",
    "is_extreme_change_gt30",
    "is_chronology_valid",
    "has_duplicate_target_collision",
)

FORBIDDEN_TARGET_AND_PII_COLUMNS: frozenset[str] = frozenset(
    {
        "patient_name",
        "phone_number",
        "address",
        "insurance_member_id",
        "policy_id",
        "policy_number",
        "claim_id",
        "diagnosis_status",
        "medication_status",
        "target_egfr",
        "target_delta_egfr",
        "target_status",
        "eligible_for_forecasting",
        "target_result_id",
        "target_collection_datetime",
        "target_report_datetime",
        "target_delta_days",
        "target_horizon_elapsed_days",
        "target_window_obs_count",
        "target_window_mean_egfr",
        "censored_dialysis",
        "dialysis_date",
        "censored_administrative",
        "lost_to_followup",
        "target_in_aki_window",
        "is_extreme_change_gt30",
        "is_chronology_valid",
        "has_duplicate_target_collision",
        "split",
    }
)


class ForecastingTargetConfig(BaseModel):
    """Serializable configuration for Module 13.2 forecast target generation."""

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = DATASET_VERSION
    primary_horizon_days: int = PRIMARY_HORIZON_DAYS
    secondary_horizon_days: int = SECONDARY_HORIZON_DAYS
    supported_horizons: tuple[int, ...] = SUPPORTED_HORIZONS
    excluded_horizons: dict[str, str] = EXCLUDED_HORIZONS
    primary_tolerance_days: int = PRIMARY_TOLERANCE_DAYS
    sensitivity_tolerances_days: tuple[int, ...] = SENSITIVITY_TOLERANCES_DAYS
    lookback_days: int = LOOKBACK_DAYS
    min_historical_obs: int = MIN_HISTORICAL_OBS
    min_historical_span_days: float = MIN_HISTORICAL_SPAN_DAYS
    multi_measurement_strategy: str = MULTI_MEASUREMENT_STRATEGY
    index_anchor_rule: str = INDEX_ANCHOR_RULE
    target_anchor_rule: str = TARGET_ANCHOR_RULE
    extreme_change_threshold_egfr: float = EXTREME_CHANGE_THRESHOLD_EGFR
    aki_proximity_days: int = AKI_PROXIMITY_DAYS
    split_seed: int = MODULE_13_SPLIT_SEED
    split_ratios: dict[str, float] = SPLIT_RATIOS
    feature_count: int = len(FORECASTING_MODEL_FEATURES)
    feature_names: tuple[str, ...] = FORECASTING_MODEL_FEATURES

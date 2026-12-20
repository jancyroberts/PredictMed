"""Module 13.2 longitudinal eGFR forecast target generation package."""

from predictmed.forecasting.config import (
    EXCLUDED_HORIZONS,
    FORECASTING_MODEL_FEATURES,
    FORBIDDEN_TARGET_AND_PII_COLUMNS,
    MODULE_11_LOCKED_TEST_SHA256,
    MODULE_13_SPLIT_SEED,
    PRIMARY_HORIZON_DAYS,
    PRIMARY_TOLERANCE_DAYS,
    SECONDARY_HORIZON_DAYS,
    SENSITIVITY_TOLERANCES_DAYS,
    SUPPORTED_HORIZONS,
    ForecastingTargetConfig,
)
from predictmed.forecasting.quality import (
    build_target_quality_report,
    verify_baseline_readiness,
    verify_leakage_and_integrity,
)
from predictmed.forecasting.splitting import build_patient_forecasting_splits
from predictmed.forecasting.targets import (
    EgfrObservation,
    ForecastTargetRecord,
    evaluate_horizon_target_for_index,
    select_window_target,
)

__all__ = [
    "EXCLUDED_HORIZONS",
    "FORECASTING_MODEL_FEATURES",
    "FORBIDDEN_TARGET_AND_PII_COLUMNS",
    "MODULE_11_LOCKED_TEST_SHA256",
    "MODULE_13_SPLIT_SEED",
    "PRIMARY_HORIZON_DAYS",
    "PRIMARY_TOLERANCE_DAYS",
    "SECONDARY_HORIZON_DAYS",
    "SENSITIVITY_TOLERANCES_DAYS",
    "SUPPORTED_HORIZONS",
    "ForecastingTargetConfig",
    "EgfrObservation",
    "ForecastTargetRecord",
    "select_window_target",
    "evaluate_horizon_target_for_index",
    "build_patient_forecasting_splits",
    "build_target_quality_report",
    "verify_baseline_readiness",
    "verify_leakage_and_integrity",
]

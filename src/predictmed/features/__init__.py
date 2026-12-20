"""Laboratory trend engineering and point-in-time feature generation."""

from predictmed.features.generator import (
    FEATURE_SCHEMA_VERSION,
    PatientLabFeatureRow,
    extract_observations_from_timeline,
    generate_all_patient_features,
    generate_patient_features,
    select_patient_landmark_dates,
)
from predictmed.features.point_in_time import (
    MissingReportPolicy,
    PointInTimeFilterResult,
    PointInTimeObservation,
    filter_observations_point_in_time,
    to_naive_utc,
)
from predictmed.features.trends import (
    DAYS_PER_YEAR,
    MIN_OLS_COUNT,
    MIN_OLS_SPAN_DAYS,
    MIN_PAIRWISE_SPAN_DAYS,
    PRIMARY_LOOKBACK_DAYS,
    EgfrTransientFeatures,
    NumericTrendMetrics,
    compute_egfr_transient_features,
    compute_numeric_trends,
)
from predictmed.features.units import (
    CANONICAL_UNITS,
    QUALITATIVE_TEST_CODES,
    UnitConversionResult,
    normalize_unit_text,
    standardize_lab_event,
    standardize_measurement,
)
from predictmed.features.validation import (
    PLAUSIBILITY_BOUNDS,
    UPROT_DS_ORDINAL_MAP,
    PlausibilityCheckResult,
    aggregate_duplicate_timestamp_values,
    encode_uprot_ds_ordinal,
    validate_plausible_value,
)

__all__ = [
    "CANONICAL_UNITS",
    "DAYS_PER_YEAR",
    "EgfrTransientFeatures",
    "FEATURE_SCHEMA_VERSION",
    "MIN_OLS_COUNT",
    "MIN_OLS_SPAN_DAYS",
    "MIN_PAIRWISE_SPAN_DAYS",
    "MissingReportPolicy",
    "NumericTrendMetrics",
    "PLAUSIBILITY_BOUNDS",
    "PRIMARY_LOOKBACK_DAYS",
    "PatientLabFeatureRow",
    "PlausibilityCheckResult",
    "PointInTimeFilterResult",
    "PointInTimeObservation",
    "QUALITATIVE_TEST_CODES",
    "UPROT_DS_ORDINAL_MAP",
    "UnitConversionResult",
    "aggregate_duplicate_timestamp_values",
    "compute_egfr_transient_features",
    "compute_numeric_trends",
    "encode_uprot_ds_ordinal",
    "extract_observations_from_timeline",
    "filter_observations_point_in_time",
    "generate_all_patient_features",
    "generate_patient_features",
    "normalize_unit_text",
    "select_patient_landmark_dates",
    "standardize_lab_event",
    "standardize_measurement",
    "to_naive_utc",
    "validate_plausible_value",
]

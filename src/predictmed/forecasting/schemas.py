"""Versioned Pydantic input/output contracts for Module 13.6 eGFR forecasting."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES


FORECAST_SCHEMA_VERSION = "1.0.0"
FORECAST_MODEL_VERSION = "module13-egfr-v1.1.0"
DATASET_VERSION = "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
STATUS_SYNTHETIC_ONLY = "SYNTHETIC_DATA_VALIDATION_ONLY"
CLINICAL_VALIDATION_STATUS = "NOT_CLINICALLY_VALIDATED"
CLINICAL_APPROVAL_STATUS = "NOT_APPROVED_FOR_CLINICAL_USE"
FORECAST_DISCLAIMER = (
    "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — "
    "NOT_APPROVED_FOR_CLINICAL_USE. Predicted future eGFR and derived categories are "
    "research prototypes trained on synthetic Dataset v1.1; never treat a forecast as "
    "an observed laboratory result or use it for clinical care decisions."
)

BinaryIndicator = Literal[0, 1]
SexCategory = Literal["F", "M"]
CkdStageCategory = Literal["G1", "G2", "G3a", "G3b", "G4", "G5"]
UacrCategory = Literal["A1", "A2", "A3"]
CoverageMode = Literal["patient_weighted_marginal", "patient_max_simultaneous"]


class ForecastFeatureInput(BaseModel):
    """Exact 67-feature causal contract matching Module 13.2–13.5 models."""

    model_config = ConfigDict(extra="forbid", strict=False)

    # 31 numeric Module 11 features (core required vs secondary nullable preserved)
    age_years: float = Field(..., ge=0.0, le=120.0)
    latest_egfr: float = Field(..., ge=1.0, le=150.0)
    latest_creatinine: float | None = Field(default=None, gt=0.0, le=30.0)
    baseline_egfr: float = Field(..., ge=1.0, le=150.0)
    egfr_min_365d: float = Field(..., ge=1.0, le=150.0)
    egfr_max_365d: float = Field(..., ge=1.0, le=150.0)
    egfr_slope_per_year_365d: float = Field(..., ge=-200.0, le=200.0)
    egfr_ols_slope_per_year_90d_3obs: float | None = Field(default=None, ge=-200.0, le=200.0)
    egfr_pairwise_annualized_rate: float | None = Field(default=None, ge=-500.0, le=500.0)
    egfr_abs_change_last: float | None = Field(default=None, ge=-200.0, le=200.0)
    egfr_pct_change_last: float | None = Field(default=None, ge=-100.0, le=1000.0)
    egfr_count_365d: int = Field(..., ge=1, le=500)
    egfr_obs_per_year_365d: float = Field(..., ge=0.0, le=500.0)
    latest_uacr: float | None = Field(default=None, ge=0.0, le=20000.0)
    uacr_slope_per_year_365d: float | None = Field(default=None, ge=-20000.0, le=20000.0)
    uacr_pct_change_last: float | None = Field(default=None, ge=-100.0, le=50000.0)
    uacr_count_365d: int = Field(default=0, ge=0, le=500)
    latest_potassium: float | None = Field(default=None, ge=1.5, le=10.0)
    latest_sodium: float | None = Field(default=None, ge=90.0, le=200.0)
    latest_bicarbonate: float | None = Field(default=None, ge=3.0, le=55.0)
    latest_phosphorus: float | None = Field(default=None, gt=0.0, le=20.0)
    latest_calcium: float | None = Field(default=None, ge=2.0, le=20.0)
    latest_hemoglobin: float | None = Field(default=None, gt=0.0, le=25.0)
    latest_hba1c: float | None = Field(default=None, gt=2.0, le=25.0)
    latest_serum_albumin: float | None = Field(default=None, gt=0.5, le=8.0)
    latest_systolic_bp: float | None = Field(default=None, ge=50.0, le=280.0)
    latest_diastolic_bp: float | None = Field(default=None, ge=20.0, le=180.0)
    latest_bmi: float | None = Field(default=None, ge=10.0, le=90.0)
    aki_episodes_365d: int = Field(default=0, ge=0, le=50)
    days_since_previous_egfr: float | None = Field(default=None, ge=0.0, le=3650.0)
    days_since_latest_egfr: float = Field(..., ge=0.0, le=3650.0)

    # 20 binary Module 11 indicators
    has_diabetes: BinaryIndicator = 0
    has_hypertension: BinaryIndicator = 0
    has_heart_failure: BinaryIndicator = 0
    has_cvd: BinaryIndicator = 0
    aki_history: BinaryIndicator = 0
    on_rasi: BinaryIndicator = 0
    on_sglt2i: BinaryIndicator = 0
    on_insulin: BinaryIndicator = 0
    on_esa: BinaryIndicator = 0
    ever_rasi: BinaryIndicator = 0
    ever_sglt2i: BinaryIndicator = 0
    ever_insulin: BinaryIndicator = 0
    ever_esa: BinaryIndicator = 0
    missing_uacr_365d: BinaryIndicator = 1
    missing_potassium_365d: BinaryIndicator = 1
    missing_bicarbonate_365d: BinaryIndicator = 1
    missing_phosphorus_365d: BinaryIndicator = 1
    missing_hemoglobin_365d: BinaryIndicator = 1
    missing_hba1c_365d: BinaryIndicator = 1
    missing_albumin_365d: BinaryIndicator = 1

    # 4 categorical features
    sex: SexCategory
    confirmed_ckd_stage: CkdStageCategory | None = None
    latest_egfr_category: CkdStageCategory
    latest_uacr_category: UacrCategory | None = None

    # 12 strictly causal longitudinal trajectory covariates (Module 13.2)
    egfr_time_weighted_mean_90d: float | None = Field(default=None, ge=1.0, le=150.0)
    egfr_time_weighted_mean_180d: float | None = Field(default=None, ge=1.0, le=150.0)
    egfr_time_weighted_mean_365d: float = Field(..., ge=1.0, le=150.0)
    egfr_std_365d: float | None = Field(default=None, ge=0.0, le=100.0)
    egfr_obs_span_days_365d: float = Field(..., ge=0.0, le=365.0)
    egfr_ols_r2_365d: float | None = Field(default=None, ge=0.0, le=1.0)
    egfr_ols_intercept_at_t0: float = Field(..., ge=0.0, le=200.0)
    egfr_abs_change_from_earliest_365d: float | None = Field(default=None, ge=-150.0, le=150.0)
    egfr_rebound_from_min: float | None = Field(default=None, ge=0.0, le=150.0)
    egfr_prior_drop_with_recovery_flag: BinaryIndicator = 0
    egfr_count_90d: int = Field(default=0, ge=0, le=500)
    egfr_count_180d: int = Field(default=0, ge=0, le=500)

    def to_ordered_dict(self) -> dict[str, object]:
        data = self.model_dump()
        return {name: data[name] for name in FORECASTING_MODEL_FEATURES}


class ForecastRequest(BaseModel):
    """Validated inference request for 90-day or 180-day continuous eGFR forecasting."""

    model_config = ConfigDict(extra="forbid", strict=False)

    patient_ref: str = Field(..., min_length=2, max_length=128)
    index_date: datetime
    latest_source_report_datetime: datetime | None = None
    horizon_days: Literal[90, 180] = 180
    interval_level: Literal[80, 90, 95] = 90
    coverage_mode: CoverageMode = "patient_weighted_marginal"

    # Guardrail context flags (causal pre-index state only)
    dialysis_status: BinaryIndicator = 0
    dialysis_initiation_date: date | None = None
    is_outpatient_index: bool = True
    index_in_aki_window: bool = False
    extreme_change_flag: bool = False
    egfr_history_obs_count: int | None = Field(default=None, ge=0, le=500)
    egfr_history_span_days: float | None = Field(default=None, ge=0.0, le=3650.0)

    features: ForecastFeatureInput

    @field_validator("patient_ref")
    @classmethod
    def _validate_patient_ref(cls, value: str) -> str:
        clean = value.strip()
        if not clean or "@" in clean or " " in clean:
            raise ValueError(
                "patient_ref must be a non-empty pseudonymous token without spaces or emails"
            )
        return clean

    @model_validator(mode="after")
    def _check_source_timestamp_ordering(self) -> "ForecastRequest":
        if (
            self.latest_source_report_datetime is not None
            and self.latest_source_report_datetime > self.index_date
        ):
            raise ValueError(
                "FUTURE_FEATURE_TIMESTAMP_LEAKAGE: latest_source_report_datetime "
                f"({self.latest_source_report_datetime.isoformat()}) exceeds index_date "
                f"({self.index_date.isoformat()})."
            )
        return self


class PredictionIntervalMetadata(BaseModel):
    """Calibration metadata and intended statistical coverage interpretation."""

    model_config = ConfigDict(extra="forbid")

    strategy: str
    calibration_source: str
    calibration_stratum: str
    stratum_supported: bool
    stratum_calibration_examples: int | None = None
    stratum_calibration_patients: int | None = None
    coverage_interpretation: str
    half_width_unclipped: float | None = None
    bounds_constrained_to_physiological_range: bool = False
    bounds_constraint_note: str | None = None


class ForecastResponse(BaseModel):
    """Structured continuous eGFR forecast output distinguishing observed vs predicted values."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = FORECAST_SCHEMA_VERSION
    patient_ref: str
    model_version: str = FORECAST_MODEL_VERSION
    dataset_version: str = DATASET_VERSION
    forecast_generated_at: datetime
    index_date: datetime
    forecast_target_date: datetime
    horizon: Literal["90d", "180d"]
    horizon_days: Literal[90, 180]
    model_name: str

    # Observed laboratory reference vs forecast separation
    latest_observed_egfr: float
    confirmed_persistent_ckd_stage: CkdStageCategory | None = None
    predicted_future_egfr: float
    predicted_egfr_change: float
    predicted_ckd_g_category: CkdStageCategory
    predicted_ckd_g_category_note: str = (
        "Derived strictly from predicted future eGFR; NOT a confirmed persistent CKD diagnosis."
    )

    forecast_trend: Literal["worsening", "stable", "improving"]
    trend_stability_band_egfr: float
    trend_band_note: str

    lower_prediction_bound: float | None = None
    upper_prediction_bound: float | None = None
    prediction_interval_width: float | None = None
    prediction_interval_nominal_level: Literal[80, 90, 95]
    interval_calibration_metadata: PredictionIntervalMetadata

    data_quality_and_eligibility_status: str
    warning_codes: list[str]
    limitation_notes: list[str]

    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    clinical_approval_status: str = CLINICAL_APPROVAL_STATUS
    disclaimer: str = FORECAST_DISCLAIMER


class EgfrForecastApiRequest(BaseModel):
    """High-level FastAPI request payload using patient identifier (no manual 67 features)."""

    model_config = ConfigDict(
        extra="forbid",
        strict=False,
        json_schema_extra={
            "examples": [
                {
                    "patient_ref": "PM-FA780AEC015A",
                    "horizon": "180d",
                    "interval_level": 90,
                }
            ]
        },
    )

    patient_ref: str = Field(
        ...,
        min_length=2,
        max_length=128,
        description="Synthetic patient ID (e.g. 'PAT000010') or pseudonymous reference (e.g. 'PM-FA780AEC015A').",
    )
    horizon: Literal["90d", "180d"] = Field(
        default="180d",
        description="Forecast horizon: '180d' (primary) or '90d' (secondary).",
    )
    interval_level: Literal[80, 90, 95] = Field(
        default=90,
        description="Nominal conformal prediction interval level: 80, 90, or 95.",
    )
    coverage_mode: CoverageMode = Field(
        default="patient_weighted_marginal",
        description="Conformal calibration mode: 'patient_weighted_marginal' (single visit) or 'patient_max_simultaneous' (trajectory).",
    )
    index_datetime: datetime | None = Field(
        default=None,
        description="Optional historical outpatient index timestamp (defaults to patient's latest eligible pre-dialysis outpatient visit).",
    )

    @field_validator("patient_ref")
    @classmethod
    def _validate_api_patient_ref(cls, value: str) -> str:
        clean = value.strip()
        if not clean or "@" in clean or " " in clean:
            raise ValueError(
                "patient_ref must be a non-empty identifier without spaces or email addresses"
            )
        return clean


class ForecastHealthResponse(BaseModel):
    """Integrity and availability check for Module 13 forecasting models."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    models_ready: bool
    schema_version: str = FORECAST_SCHEMA_VERSION
    model_version: str
    horizons_available: list[int]
    calibrators_verified: bool
    artifact_integrity_verified: bool
    detail: str
    status_label: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    clinical_approval_status: str = CLINICAL_APPROVAL_STATUS


class ForecastModelDescriptor(BaseModel):
    """Packaged metadata for one horizon's eGFR forecast model and calibrator."""

    model_config = ConfigDict(extra="forbid")

    model_name: str
    model_version: str
    horizon_days: int
    horizon_role: Literal["PRIMARY", "SECONDARY"]
    model_family: str
    inference_mode: str
    clip_bounds: list[float]
    model_artifact_path: str
    model_artifact_sha256: str
    feature_manifest_sha256: str
    calibrator_artifact_sha256: str
    supported_interval_levels: list[int]
    calibration_strategy_primary: str
    feature_count: int
    dataset_version: str
    loaded_in_memory: bool
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    clinical_approval_status: str = CLINICAL_APPROVAL_STATUS


class ForecastModelsResponse(BaseModel):
    """Metadata catalog listing packaged 90d and 180d forecasting models."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = FORECAST_SCHEMA_VERSION
    model_version: str
    dataset_version: str
    feature_count: int
    feature_names: list[str]
    feature_list_sha256: str
    models: dict[str, ForecastModelDescriptor]
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    clinical_approval_status: str = CLINICAL_APPROVAL_STATUS
    disclaimer: str = FORECAST_DISCLAIMER


class HistoricalLabObservation(BaseModel):
    """Authentic historical measured laboratory point retrieved from existing dataset tables."""

    model_config = ConfigDict(extra="forbid")

    result_id: str
    lab_report_id: str
    encounter_id: str | None = None
    encounter_type: str | None = None
    collection_datetime: datetime | None = None
    report_datetime: datetime | None = None
    test_code: str
    test_name: str | None = None
    value: float | None = None
    result_text: str | None = None
    unit: str | None = None
    reference_range: str | None = None
    result_flag: str | None = None
    test_method: str | None = None


class HistoricalSourceMetadata(BaseModel):
    """Provenance and temporal cutoff metadata for historical eGFR/UACR retrieval."""

    model_config = ConfigDict(extra="forbid")

    dataset_version: str = DATASET_VERSION
    source_tables: list[str]
    encounter_scope: str
    anchor_cutoff_index_date: datetime | None = None
    excluded_future_after_index_count: int = Field(default=0, ge=0)


class HistoricalDataQualityInfo(BaseModel):
    """Observed laboratory completeness and quality summary."""

    model_config = ConfigDict(extra="forbid")

    total_egfr_points: int = Field(default=0, ge=0)
    outpatient_egfr_points: int = Field(default=0, ge=0)
    total_uacr_points: int = Field(default=0, ge=0)
    total_creatinine_points: int = Field(default=0, ge=0)
    total_additional_points: int = Field(default=0, ge=0)
    total_qualitative_points: int = Field(default=0, ge=0)
    missing_unit_count: int = Field(default=0, ge=0)
    missing_reference_range_count: int = Field(default=0, ge=0)
    undated_count: int = Field(default=0, ge=0)
    quality_notes: list[str] = Field(default_factory=list)


class ForecastPatientHistoryResponse(BaseModel):
    """Authentic pre-index historical renal & supporting labs for a non-test patient."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = FORECAST_SCHEMA_VERSION
    patient_ref: str
    index_date: datetime | None = None
    in_forecasting_cohort: bool
    history_available: bool
    observed_egfr: list[HistoricalLabObservation]
    observed_uacr: list[HistoricalLabObservation]
    observed_creatinine: list[HistoricalLabObservation] = Field(default_factory=list)
    observed_additional_labs: list[HistoricalLabObservation] = Field(default_factory=list)
    qualitative_observations: list[HistoricalLabObservation] = Field(default_factory=list)
    available_additional_test_codes: list[str] = Field(default_factory=list)
    source_metadata: HistoricalSourceMetadata
    data_quality: HistoricalDataQualityInfo
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    clinical_approval_status: str = CLINICAL_APPROVAL_STATUS
    disclaimer: str = FORECAST_DISCLAIMER


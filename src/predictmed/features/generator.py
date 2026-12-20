"""Point-in-time feature generator for PredictMed clinical & laboratory trends."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict

from predictmed.features.point_in_time import (
    MissingReportPolicy,
    PointInTimeObservation,
    filter_observations_point_in_time,
    to_naive_utc,
)
from predictmed.features.trends import (
    PRIMARY_LOOKBACK_DAYS,
    EgfrTransientFeatures,
    NumericTrendMetrics,
    compute_egfr_transient_features,
    compute_numeric_trends,
)
from predictmed.features.units import QUALITATIVE_TEST_CODES, standardize_measurement
from predictmed.features.validation import encode_uprot_ds_ordinal, validate_plausible_value
from predictmed.schemas.renal import RENAL_PANEL_TEST_CODES
from predictmed.timeline.schema import PatientTimeline


FEATURE_SCHEMA_VERSION = "1.0.0"

GLYCEMIC_TEST_CODES: tuple[str, ...] = ("HBA1C", "FBS", "PPBS", "EAG")

VITAL_FIELD_TO_CODE: dict[str, str] = {
    "systolic_bp": "SYSTOLIC_BP",
    "diastolic_bp": "DIASTOLIC_BP",
    "heart_rate": "HEART_RATE",
    "respiratory_rate": "RESPIRATORY_RATE",
    "temperature": "TEMPERATURE",
    "spo2": "SPO2",
    "height_cm": "HEIGHT_CM",
    "weight_kg": "WEIGHT_KG",
    "bmi": "BMI",
}

VITAL_UNITS: dict[str, str] = {
    "SYSTOLIC_BP": "mmHg",
    "DIASTOLIC_BP": "mmHg",
    "HEART_RATE": "bpm",
    "RESPIRATORY_RATE": "breaths/min",
    "TEMPERATURE": "C",
    "SPO2": "%",
    "HEIGHT_CM": "cm",
    "WEIGHT_KG": "kg",
    "BMI": "kg/m2",
}

FLATTENED_TREND_CODES: tuple[tuple[str, str], ...] = (
    ("EGFR", "egfr"),
    ("CREAT", "creat"),
    ("UACR", "uacr"),
    ("HBA1C", "hba1c"),
    ("SYSTOLIC_BP", "sbp"),
    ("DIASTOLIC_BP", "dbp"),
    ("BMI", "bmi"),
)

ALL_NUMERIC_LAB_CODES: tuple[str, ...] = tuple(
    sorted((RENAL_PANEL_TEST_CODES - QUALITATIVE_TEST_CODES) | set(GLYCEMIC_TEST_CODES))
)


def _parse_optional_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return to_naive_utc(value)
    if isinstance(value, date):
        return to_naive_utc(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        parsed = pd.to_datetime(stripped, errors="coerce")
        if pd.isna(parsed):
            return None
        return to_naive_utc(parsed.to_pydatetime())
    return None


def _parse_optional_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        parsed = pd.to_datetime(stripped, errors="coerce")
        if pd.isna(parsed):
            return None
        return parsed.date()
    return None


def extract_observations_from_timeline(
    timeline: PatientTimeline,
) -> list[PointInTimeObservation]:
    """Convert PatientTimeline clinical lab & vital events into standardized observations.

    Strictly excludes insurance events and PII.
    """
    observations: list[PointInTimeObservation] = []

    for ev in timeline.clinical_events:
        if ev.event_date is None:
            continue

        if ev.event_category == "Laboratory Result":
            data = ev.structured_data
            orig = ev.original_values
            code = str(data.get("test_code", "")).strip().upper()
            if code not in RENAL_PANEL_TEST_CODES and code not in GLYCEMIC_TEST_CODES:
                continue

            col_dt = _parse_optional_dt(
                orig.get("collection_datetime")
                or data.get("collection_datetime")
                or ev.event_date
            )
            if col_dt is None:
                continue

            rep_dt = _parse_optional_dt(
                orig.get("report_datetime") or data.get("report_datetime")
            )
            raw_unit = orig.get("unit") if "unit" in orig else data.get("unit")
            raw_val = data.get("result_value")
            if raw_val is not None:
                raw_val = float(raw_val)

            conv = standardize_measurement(code, raw_val, raw_unit)
            unit_err = conv.conversion_status in ("missing_unit", "unsupported_unit")
            is_implausible = False
            if conv.standardized_value is not None:
                plaus = validate_plausible_value(code, conv.standardized_value)
                is_implausible = not plaus.is_valid

            observations.append(
                PointInTimeObservation(
                    record_id=ev.source_record_id,
                    patient_id=timeline.patient_id,
                    test_code=code,
                    collection_datetime=col_dt,
                    report_datetime=rep_dt,
                    standardized_value=conv.standardized_value,
                    standardized_unit=conv.standardized_unit,
                    qualitative_text=data.get("result_text"),
                    unit_conversion_error=unit_err,
                    is_implausible=is_implausible,
                    source_table="lab_results",
                )
            )

        elif ev.event_category == "Vital":
            data = ev.structured_data
            orig = ev.original_values
            measured_dt = _parse_optional_dt(
                orig.get("measured_at") or data.get("measured_at") or ev.event_date
            )
            if measured_dt is None:
                continue

            for field_name, code in VITAL_FIELD_TO_CODE.items():
                val = data.get(field_name)
                if val is None:
                    continue
                conv = standardize_measurement(code, float(val), VITAL_UNITS[code])
                is_implausible = False
                if conv.standardized_value is not None:
                    is_implausible = not validate_plausible_value(
                        code, conv.standardized_value
                    ).is_valid
                observations.append(
                    PointInTimeObservation(
                        record_id=f"{ev.source_record_id}:{code.lower()}",
                        patient_id=timeline.patient_id,
                        test_code=code,
                        collection_datetime=measured_dt,
                        report_datetime=measured_dt,
                        standardized_value=conv.standardized_value,
                        standardized_unit=conv.standardized_unit,
                        unit_conversion_error=False,
                        is_implausible=is_implausible,
                        source_table="vitals",
                    )
                )

    return observations


def _flatten_trend_fields(prefix: str, m: NumericTrendMetrics) -> dict[str, Any]:
    return {
        f"{prefix}_latest": m.latest_value,
        f"{prefix}_prev": m.previous_value,
        f"{prefix}_abs_change_last": m.abs_change_last,
        f"{prefix}_pct_change_last": m.pct_change_last,
        f"{prefix}_abs_change_earliest": m.abs_change_from_earliest,
        f"{prefix}_pct_change_earliest": m.pct_change_from_earliest,
        f"{prefix}_pairwise_annualized_rate": m.pairwise_annualized_rate,
        f"{prefix}_ols_slope_per_year": m.ols_slope_per_year,
        f"{prefix}_ols_r2": m.ols_r2,
        f"{prefix}_mean_90d": m.mean_90d,
        f"{prefix}_mean_180d": m.mean_180d,
        f"{prefix}_mean_365d": m.mean_365d,
        f"{prefix}_tw_mean_90d": m.time_weighted_mean_90d,
        f"{prefix}_tw_mean_180d": m.time_weighted_mean_180d,
        f"{prefix}_tw_mean_365d": m.time_weighted_mean_365d,
        f"{prefix}_min_365d": m.min_value,
        f"{prefix}_max_365d": m.max_value,
        f"{prefix}_std_365d": m.std_value,
        f"{prefix}_obs_count": m.obs_count,
        f"{prefix}_days_since_latest": m.days_since_latest,
        f"{prefix}_days_between_last_two": m.days_between_last_two,
        f"{prefix}_is_missing": m.is_missing,
    }


def _extract_clinical_context_at_index(
    timeline: PatientTimeline,
    t0: datetime,
) -> dict[str, Any]:
    """Extract strictly <= t0 clinical context without PII or payer columns."""
    dob = _parse_optional_date(timeline.demographics.get("date_of_birth"))
    age_years: float | None = None
    if dob is not None:
        age_years = round((t0.date() - dob).days / 365.25, 2)

    confirmed_ckd = False
    ckd_stage: str | None = None
    diabetes = False
    hypertension = False

    dx_events = [
        ev
        for ev in timeline.clinical_events
        if ev.event_category == "Diagnosis"
        and ev.event_date is not None
        and to_naive_utc(ev.event_date) <= t0
    ]
    for ev in dx_events:
        sd = ev.structured_data
        status = str(sd.get("diagnosis_status") or "").strip()
        if status != "Confirmed":
            continue
        code = str(sd.get("diagnosis_code") or "").strip().upper()
        if code.startswith("N18"):
            confirmed_ckd = True
            if sd.get("ckd_stage"):
                ckd_stage = str(sd["ckd_stage"])
        if code.startswith(("E10", "E11", "E13")) or sd.get("diabetes_type") is not None:
            diabetes = True
        if code.startswith(("I10", "I11", "I12", "I13", "I15")):
            hypertension = True

    return {
        "age_at_index_years": age_years,
        "gender": timeline.demographics.get("gender"),
        "confirmed_ckd_at_index": confirmed_ckd,
        "ckd_stage_at_index": ckd_stage,
        "diabetes_at_index": diabetes,
        "hypertension_at_index": hypertension,
    }


class PatientLabFeatureRow(BaseModel):
    """Single point-in-time feature row matching lakehouse.predictmed.patient_lab_features."""

    model_config = ConfigDict(extra="allow")

    patient_id: str
    index_date: datetime
    lookback_days: int
    lookback_start: datetime

    # Clinical context (no PII, no insurance fields)
    age_at_index_years: float | None = None
    gender: str | None = None
    confirmed_ckd_at_index: bool = False
    ckd_stage_at_index: str | None = None
    diabetes_at_index: bool = False
    hypertension_at_index: bool = False

    # Qualitative UPROT_DS
    uprot_ds_latest_ordinal: float | None = None
    uprot_ds_max_ordinal: float | None = None
    uprot_ds_obs_count: int = 0
    uprot_ds_is_missing: bool = True

    # Transient eGFR descriptors
    egfr_historical_min: float | None = None
    egfr_historical_max: float | None = None
    egfr_rebound_from_min: float | None = None
    egfr_rebound_pct_from_min: float | None = None
    egfr_chronological_max_drop_pct: float | None = None
    egfr_prior_drop_with_recovery_flag: bool = False
    egfr_long_term_direction: str = "insufficient_history"

    # Full parameter trend maps (JSON)
    renal_panel_trends_json: str
    additional_clinical_trends_json: str

    # Data quality indicators
    unit_conversion_error_count: int = 0
    invalid_value_count: int = 0
    duplicate_observation_count: int = 0
    missing_report_timestamp_count: int = 0
    excluded_future_count: int = 0
    excluded_delayed_report_count: int = 0
    sufficient_egfr_history_flag: bool = False

    # Provenance
    source_observation_ids_json: str
    feature_schema_version: str = FEATURE_SCHEMA_VERSION
    computed_at: datetime
    ingestion_source: str = "phase6_feature_engine"


def generate_patient_features(
    timeline: PatientTimeline,
    index_date: datetime | date,
    *,
    observations: list[PointInTimeObservation] | None = None,
    lookback_days: int = PRIMARY_LOOKBACK_DAYS,
    missing_report_policy: MissingReportPolicy = "fallback_to_collection_with_flag",
    computed_at: datetime | None = None,
    ingestion_source: str = "phase6_feature_engine",
) -> PatientLabFeatureRow:
    """Generate a deterministic, leak-free feature row for one (patient_id, index_date)."""
    t0 = to_naive_utc(index_date)
    lookback_start = t0 - timedelta(days=lookback_days)
    all_obs = observations if observations is not None else extract_observations_from_timeline(timeline)

    filtered = filter_observations_point_in_time(
        all_obs,
        t0,
        lookback_days=lookback_days,
        missing_report_policy=missing_report_policy,
    )

    by_code: dict[str, list[PointInTimeObservation]] = defaultdict(list)
    for obs in filtered.eligible_observations:
        by_code[obs.test_code.upper()].append(obs)

    # Numeric trends across all renal, glycemic, and vital codes
    renal_trends: dict[str, dict[str, Any]] = {}
    for code in sorted(RENAL_PANEL_TEST_CODES - QUALITATIVE_TEST_CODES):
        metrics = compute_numeric_trends(by_code.get(code, []), t0, lookback_days=lookback_days)
        renal_trends[code] = metrics.model_dump()

    additional_trends: dict[str, dict[str, Any]] = {}
    for code in (*GLYCEMIC_TEST_CODES, *sorted(VITAL_FIELD_TO_CODE.values())):
        metrics = compute_numeric_trends(by_code.get(code, []), t0, lookback_days=lookback_days)
        additional_trends[code] = metrics.model_dump()

    all_trends_by_code = {**renal_trends, **additional_trends}

    # Qualitative UPROT_DS ordinal summary
    uprot_ds_obs = sorted(
        (
            (o.collection_datetime, encode_uprot_ds_ordinal(o.qualitative_text))
            for o in by_code.get("UPROT_DS", [])
            if encode_uprot_ds_ordinal(o.qualitative_text) is not None
        ),
        key=lambda x: x[0],
    )
    uprot_ds_latest = uprot_ds_obs[-1][1] if uprot_ds_obs else None
    uprot_ds_max = max(v for _, v in uprot_ds_obs) if uprot_ds_obs else None

    # Transient eGFR descriptors
    egfr_metrics = NumericTrendMetrics.model_validate(renal_trends["EGFR"])
    egfr_transient: EgfrTransientFeatures = compute_egfr_transient_features(
        by_code.get("EGFR", []),
        egfr_metrics,
        t0,
        lookback_days=lookback_days,
    )

    flat_fields: dict[str, Any] = {}
    for code, prefix in FLATTENED_TREND_CODES:
        flat_fields.update(
            _flatten_trend_fields(prefix, NumericTrendMetrics.model_validate(all_trends_by_code[code]))
        )

    context = _extract_clinical_context_at_index(timeline, t0)
    resolved_computed_at = (
        to_naive_utc(computed_at)
        if computed_at is not None
        else datetime.now(timezone.utc).replace(tzinfo=None)
    )

    return PatientLabFeatureRow(
        patient_id=timeline.patient_id,
        index_date=t0,
        lookback_days=lookback_days,
        lookback_start=lookback_start,
        **context,
        **flat_fields,
        uprot_ds_latest_ordinal=uprot_ds_latest,
        uprot_ds_max_ordinal=uprot_ds_max,
        uprot_ds_obs_count=len(uprot_ds_obs),
        uprot_ds_is_missing=len(uprot_ds_obs) == 0,
        **egfr_transient.model_dump(),
        renal_panel_trends_json=json.dumps(renal_trends, sort_keys=True),
        additional_clinical_trends_json=json.dumps(additional_trends, sort_keys=True),
        unit_conversion_error_count=filtered.unit_conversion_error_count,
        invalid_value_count=filtered.invalid_value_count,
        duplicate_observation_count=filtered.duplicate_observation_count,
        missing_report_timestamp_count=filtered.missing_report_timestamp_count,
        excluded_future_count=filtered.excluded_future_collection_count,
        excluded_delayed_report_count=filtered.excluded_delayed_report_count,
        sufficient_egfr_history_flag=egfr_metrics.has_sufficient_history,
        source_observation_ids_json=json.dumps(filtered.source_record_ids),
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        computed_at=resolved_computed_at,
        ingestion_source=ingestion_source,
    )


def select_patient_landmark_dates(
    timeline: PatientTimeline,
    *,
    anchor_test_code: str = "EGFR",
    use_report_availability_time: bool = True,
) -> list[datetime]:
    """Return sorted distinct index timestamps for a patient's anchor lab visits."""
    dates: set[datetime] = set()
    code_upper = anchor_test_code.strip().upper()
    for ev in timeline.clinical_events:
        if ev.event_category != "Laboratory Result" or ev.event_date is None:
            continue
        if str(ev.structured_data.get("test_code", "")).strip().upper() != code_upper:
            continue
        ts = (
            _parse_optional_dt(
                ev.original_values.get("report_datetime")
                or ev.structured_data.get("report_datetime")
            )
            if use_report_availability_time
            else None
        )
        if ts is None:
            ts = to_naive_utc(ev.event_date)
        dates.add(ts)
    return sorted(dates)


def generate_all_patient_features(
    timelines: dict[str, PatientTimeline],
    *,
    lookback_days: int = PRIMARY_LOOKBACK_DAYS,
    missing_report_policy: MissingReportPolicy = "fallback_to_collection_with_flag",
    computed_at: datetime | None = None,
    ingestion_source: str = "phase6_feature_engine",
) -> list[PatientLabFeatureRow]:
    """Generate deterministic feature rows across all landmark dates for every patient."""
    rows: list[PatientLabFeatureRow] = []
    for pid in sorted(timelines):
        tl = timelines[pid]
        obs = extract_observations_from_timeline(tl)
        for t0 in select_patient_landmark_dates(tl):
            rows.append(
                generate_patient_features(
                    tl,
                    t0,
                    observations=obs,
                    lookback_days=lookback_days,
                    missing_report_policy=missing_report_policy,
                    computed_at=computed_at,
                    ingestion_source=ingestion_source,
                )
            )
    return rows

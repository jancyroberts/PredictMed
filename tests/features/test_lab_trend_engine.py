"""Unit and point-in-time leakage tests for PredictMed feature engineering."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from predictmed.data.loader import DEFAULT_DATASET_DIR, load_predictmed_dataset
from predictmed.features import (
    PatientLabFeatureRow,
    PointInTimeObservation,
    compute_numeric_trends,
    encode_uprot_ds_ordinal,
    extract_observations_from_timeline,
    filter_observations_point_in_time,
    generate_all_patient_features,
    generate_patient_features,
    standardize_lab_event,
    standardize_measurement,
    validate_plausible_value,
)
from predictmed.lakehouse.exporter import export_patient_lab_features_to_jsonl
from predictmed.schemas.lab_event import LabEvent
from predictmed.timeline.builder import build_all_patient_timelines
from predictmed.timeline.kidney import extract_kidney_observations
from predictmed.timeline.schema import TimelineEvent


@pytest.fixture(scope="module")
def all_timelines():
    dataset = load_predictmed_dataset(DEFAULT_DATASET_DIR)
    return build_all_patient_timelines(dataset)


def _obs(
    record_id: str,
    test_code: str,
    value: float | None,
    col_dt: datetime,
    rep_dt: datetime | None = None,
    *,
    patient_id: str = "SYNTH-001",
    unit: str | None = "mL/min/1.73 m2",
    unit_err: bool = False,
    implausible: bool = False,
) -> PointInTimeObservation:
    return PointInTimeObservation(
        record_id=record_id,
        patient_id=patient_id,
        test_code=test_code,
        collection_datetime=col_dt,
        report_datetime=rep_dt,
        standardized_value=value,
        standardized_unit=unit,
        unit_conversion_error=unit_err,
        is_implausible=implausible,
    )


def test_1_and_2_absolute_and_percentage_changes():
    t0 = datetime(2026, 7, 10, 12, 0)
    obs = [
        _obs("R1", "EGFR", 40.0, datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 15, 0)),
        _obs("R2", "EGFR", 36.0, datetime(2026, 4, 10, 9, 0), datetime(2026, 4, 10, 15, 0)),
        _obs("R3", "EGFR", 30.0, datetime(2026, 7, 10, 9, 0), datetime(2026, 7, 10, 11, 0)),
    ]
    m = compute_numeric_trends(obs, t0, lookback_days=365)

    assert m.latest_value == pytest.approx(30.0)
    assert m.previous_value == pytest.approx(36.0)
    assert m.abs_change_last == pytest.approx(-6.0)
    assert m.pct_change_last == pytest.approx(-6.0 / 36.0 * 100.0)
    assert m.abs_change_from_earliest == pytest.approx(-10.0)
    assert m.pct_change_from_earliest == pytest.approx(-25.0)
    assert m.min_value == pytest.approx(30.0)
    assert m.max_value == pytest.approx(40.0)
    assert m.obs_count == 3

    # Zero denominator guard: pct_change must be None (never inf)
    zero_base = [
        _obs("Z1", "UACR", 0.0, datetime(2026, 1, 10, 9, 0), datetime(2026, 1, 10, 15, 0), unit="mg/g"),
        _obs("Z2", "UACR", 12.0, datetime(2026, 5, 10, 9, 0), datetime(2026, 5, 10, 15, 0), unit="mg/g"),
    ]
    mz = compute_numeric_trends(zero_base, t0, lookback_days=365)
    assert mz.abs_change_last == pytest.approx(12.0)
    assert mz.pct_change_last is None
    assert mz.pct_change_from_earliest is None


def test_3_and_4_pairwise_annualized_rate_and_ols_slope(all_timelines):
    # Exact linear decline of -10 units over 365.25 days -> OLS slope == -10.0 / year
    t_start = datetime(2025, 7, 10, 9, 0)
    t_mid = t_start + timedelta(days=182, hours=15)  # ~0.5 yr
    t_end = datetime(2026, 7, 10, 15, 0)  # 365.25 days after t_start
    linear_obs = [
        _obs("L1", "EGFR", 60.0, t_start, t_start),
        _obs("L2", "EGFR", 55.0, t_mid, t_mid),
        _obs("L3", "EGFR", 50.0, t_end, t_end),
    ]
    m_lin = compute_numeric_trends(linear_obs, t_end, lookback_days=366)
    assert m_lin.ols_slope_per_year == pytest.approx(-10.0, abs=1e-4)
    assert m_lin.ols_r2 == pytest.approx(1.0, abs=1e-6)
    assert m_lin.has_sufficient_history is True
    assert m_lin.pairwise_annualized_rate == pytest.approx(-5.0 / ((t_end - t_mid).total_seconds() / 86400.0 / 365.25))

    # Insufficient OLS span (< 90d) or < 3 observations -> ols_slope_per_year must be None
    short_span = [
        _obs("S1", "EGFR", 50.0, datetime(2026, 5, 1, 9, 0), datetime(2026, 5, 1, 12, 0)),
        _obs("S2", "EGFR", 48.0, datetime(2026, 6, 15, 9, 0), datetime(2026, 6, 15, 12, 0)),
        _obs("S3", "EGFR", 46.0, datetime(2026, 7, 15, 9, 0), datetime(2026, 7, 15, 12, 0)),  # 75 days
    ]
    m_short = compute_numeric_trends(short_span, datetime(2026, 7, 15, 12, 0))
    assert m_short.ols_slope_per_year is None
    assert m_short.has_sufficient_history is False
    assert m_short.pairwise_annualized_rate is not None  # 30 days between S2 and S3

    # Real patient HP00044 has a 4-day interval (2026-03-15 -> 2026-03-19): pairwise rate guarded (<30d -> None)
    hp44_row = generate_patient_features(
        all_timelines["HP00044"],
        datetime(2026, 3, 19, 18, 0),
    )
    assert hp44_row.egfr_days_between_last_two == pytest.approx(4.0, abs=0.2)
    assert hp44_row.egfr_pairwise_annualized_rate is None
    assert hp44_row.egfr_ols_slope_per_year is not None  # span 2025-07-03..2026-03-19 is 259d >= 90d


def test_5_irregular_observation_intervals_time_weighted_average():
    # Two clustered readings at day 0 and day 2 (~90.0), and one reading at day 100 (60.0)
    t0 = datetime(2026, 4, 10, 12, 0)
    obs = [
        _obs("I1", "EGFR", 90.0, datetime(2026, 1, 1, 12, 0), datetime(2026, 1, 1, 15, 0)),
        _obs("I2", "EGFR", 90.0, datetime(2026, 1, 3, 12, 0), datetime(2026, 1, 3, 15, 0)),
        _obs("I3", "EGFR", 60.0, datetime(2026, 4, 10, 12, 0), datetime(2026, 4, 10, 12, 0)),
    ]
    m = compute_numeric_trends(obs, t0, lookback_days=365)
    # Arithmetic mean is (90+90+60)/3 = 80.0; trapezoidal TW mean properly weights the 97-day ramp:
    # (90*2 + 75*97) / 99 = 75.303...
    assert m.mean_365d == pytest.approx(80.0)
    assert m.time_weighted_mean_365d == pytest.approx((90.0 * 2 + 75.0 * 97) / 99.0, abs=1e-4)
    assert m.days_since_latest == pytest.approx(0.0)


def test_6_missing_values_qualitative_and_literal_na(all_timelines):
    # HP00048 has no diagnoses, no prescriptions, and no HBA1C (non-diabetic)
    hp48 = all_timelines["HP00048"]
    row = generate_patient_features(hp48, datetime(2026, 11, 29, 23, 59))
    assert row.confirmed_ckd_at_index is False
    assert row.ckd_stage_at_index is None
    assert row.hba1c_is_missing is True
    assert row.hba1c_obs_count == 0
    assert row.hba1c_latest is None

    # Literal 'NA' Sodium must be present as numeric trends in renal_panel_trends_json
    renal = json.loads(row.renal_panel_trends_json)
    assert renal["NA"]["is_missing"] is False
    assert renal["NA"]["obs_count"] >= 1
    assert renal["NA"]["latest_value"] is not None

    # HP00037 qualitative UPROT_DS preserved as ordinal without numeric slope
    # (3 observations inside 365d window [2025-09-20..2026-09-20]; 2025-08-01 is outside lookback)
    hp37_row = generate_patient_features(all_timelines["HP00037"], datetime(2026, 9, 20, 23, 59))
    assert hp37_row.uprot_ds_is_missing is False
    assert hp37_row.uprot_ds_obs_count == 3
    assert hp37_row.uprot_ds_latest_ordinal == pytest.approx(0.5)  # Trace on 2026-06-12
    assert hp37_row.uprot_ds_max_ordinal == pytest.approx(1.0)  # 1+ on 2026-02-12
    assert encode_uprot_ds_ordinal("3+") == pytest.approx(3.0)


def test_7_and_8_unit_standardization_and_unsupported_units():
    # Equivalent formatting variations for eGFR
    for raw_unit in ("mL/min/1.73 m2", "mL/min/1.73 m²", "mL/min/1.73m2"):
        res = standardize_measurement("EGFR", 58.2, raw_unit)
        assert res.standardized_value == pytest.approx(58.2)
        assert res.standardized_unit == "mL/min/1.73 m2"
        assert res.original_unit == raw_unit
        assert res.conversion_status == "exact"

    # Compatible conversions preserve original values and units
    creat = standardize_measurement("CREAT", 88.42, "umol/L")
    assert creat.original_value == pytest.approx(88.42)
    assert creat.original_unit == "umol/L"
    assert creat.standardized_value == pytest.approx(1.0, abs=1e-4)
    assert creat.standardized_unit == "mg/dL"
    assert creat.conversion_status == "converted"

    uacr = standardize_measurement("UACR", 10.0, "mg/mmol")
    assert uacr.standardized_value == pytest.approx(88.4)
    assert uacr.standardized_unit == "mg/g"

    alb = standardize_measurement("ALB", 38.0, "g/L")
    assert alb.standardized_value == pytest.approx(3.8)
    assert alb.standardized_unit == "g/dL"

    # Streaming LabEvent shares identical unit rules
    kafka_ev = LabEvent(
        event_id="k1",
        patient_id="SYNTH-1",
        test_code="EGFR",
        test_name="eGFR",
        value=55.0,
        unit="mL/min/1.73m2",
        observed_at=datetime(2026, 6, 1, 10, 0),
        source="kafka_test",
    )
    assert standardize_lab_event(kafka_ev).standardized_unit == "mL/min/1.73 m2"

    # Unsupported / ambiguous / missing units must fail safely without guessing
    bad_uprot = standardize_measurement("UPROT", 300.0, "mg/24h")
    assert bad_uprot.standardized_value is None
    assert bad_uprot.conversion_status == "unsupported_unit"
    assert bad_uprot.error_message is not None

    missing_u = standardize_measurement("CREAT", 1.2, None)
    assert missing_u.standardized_value is None
    assert missing_u.conversion_status == "missing_unit"

    # Plausibility bounds catch impossible values
    assert validate_plausible_value("EGFR", -5.0).is_valid is False
    assert validate_plausible_value("NA", 140.0).is_valid is True


def test_9_duplicate_observations_handled_deterministically():
    t0 = datetime(2026, 6, 1, 18, 0)
    col_dt = datetime(2026, 5, 1, 9, 0)
    obs = [
        # Exact same record_id duplicate
        _obs("DUP-1", "CREAT", 1.2, col_dt, datetime(2026, 5, 1, 14, 0), unit="mg/dL"),
        _obs("DUP-1", "CREAT", 1.2, col_dt, datetime(2026, 5, 1, 14, 0), unit="mg/dL"),
        # Distinct record_id at same collection_datetime -> latest report_datetime wins (1.4)
        _obs("DUP-2", "CREAT", 1.4, col_dt, datetime(2026, 5, 1, 16, 0), unit="mg/dL"),
    ]
    res = filter_observations_point_in_time(obs, t0, lookback_days=365)
    assert res.duplicate_observation_count == 1
    assert len(res.eligible_observations) == 1
    assert res.eligible_observations[0].standardized_value == pytest.approx(1.4)


def test_10_transient_egfr_drop_and_recovery(all_timelines):
    # HP00013 dropped from 65.0 -> 38.9 (2026-03-21) then recovered to 63.8 (2026-10-19)
    hp13_row = generate_patient_features(
        all_timelines["HP00013"],
        datetime(2026, 10, 19, 23, 59),
    )
    assert hp13_row.egfr_historical_min == pytest.approx(38.9)
    assert hp13_row.egfr_rebound_from_min == pytest.approx(63.8 - 38.9)
    assert hp13_row.egfr_chronological_max_drop_pct <= -40.0
    assert hp13_row.egfr_prior_drop_with_recovery_flag is True

    # HP00029 declined monotonically 35.2 -> 26.4 without rebound
    hp29_row = generate_patient_features(
        all_timelines["HP00029"],
        datetime(2026, 9, 22, 23, 59),
    )
    assert hp29_row.egfr_rebound_from_min == pytest.approx(0.0)
    assert hp29_row.egfr_prior_drop_with_recovery_flag is False
    assert hp29_row.egfr_long_term_direction == "declining"


def test_11_and_12_delayed_reports_and_future_data_leakage_prevention(all_timelines):
    # Explicit LabEvent timestamp semantics never silently equate observed_at with report_datetime
    legacy_kafka = LabEvent(
        event_id="k-legacy",
        patient_id="SYNTH-1",
        test_code="EGFR",
        test_name="eGFR",
        value=45.0,
        unit="mL/min/1.73m2",
        observed_at=datetime(2026, 5, 1, 9, 0),
        source="legacy_stream",
    )
    col_dt, rep_dt, rep_missing = legacy_kafka.resolve_point_in_time_timestamps()
    assert col_dt == datetime(2026, 5, 1, 9, 0)
    assert rep_dt is None
    assert rep_missing is True

    # Delayed report: collected at 09:00 <= t0 (12:00), but reported at 15:00 > t0 -> MUST BE EXCLUDED
    t0 = datetime(2026, 6, 1, 12, 0)
    base_obs = [
        _obs("B1", "EGFR", 60.0, datetime(2026, 1, 1, 9, 0), datetime(2026, 1, 1, 14, 0)),
        _obs("B2", "EGFR", 58.0, datetime(2026, 3, 1, 9, 0), datetime(2026, 3, 1, 14, 0)),
        _obs("B3", "EGFR", 56.0, datetime(2026, 6, 1, 9, 0), datetime(2026, 6, 1, 11, 30)),
    ]
    delayed_and_future = [
        *base_obs,
        _obs("DELAYED", "EGFR", 20.0, datetime(2026, 6, 1, 10, 0), datetime(2026, 6, 1, 15, 0)),
        _obs("FUTURE", "EGFR", 15.0, datetime(2026, 6, 2, 9, 0), datetime(2026, 6, 2, 12, 0)),
    ]
    tl = all_timelines["HP00020"].model_copy(deep=True)
    fixed_ts = datetime(2026, 12, 14, 12, 0, 0)
    row_clean = generate_patient_features(tl, t0, observations=base_obs, computed_at=fixed_ts)
    row_leaked = generate_patient_features(tl, t0, observations=delayed_and_future, computed_at=fixed_ts)

    assert row_leaked.excluded_delayed_report_count == 1
    assert row_leaked.excluded_future_count == 1
    assert row_leaked.egfr_latest == pytest.approx(row_clean.egfr_latest)
    assert row_leaked.egfr_ols_slope_per_year == pytest.approx(row_clean.egfr_ols_slope_per_year)
    assert row_leaked.renal_panel_trends_json == row_clean.renal_panel_trends_json

    # Future diagnosis (ckd_stage worsening after t0) must NOT leak into clinical context at t0
    # HP00020 had G3a on 2025-07-19 and G3b on 2026-11-28. At t0=2026-04-16, stage must be G3a!
    hp20_apr = generate_patient_features(all_timelines["HP00020"], datetime(2026, 4, 16, 23, 59))
    assert hp20_apr.ckd_stage_at_index == "G3a"
    # Confirm zero PII / zero insurance keys on feature row
    dumped = hp20_apr.model_dump()
    for forbidden in ("patient_name", "phone_number", "address", "insurance_member_id", "policy_number"):
        assert forbidden not in dumped


def test_13_and_14_multiple_index_dates_and_reproducibility(all_timelines, tmp_path):
    hp29 = all_timelines["HP00029"]
    fixed_ts = datetime(2026, 12, 14, 12, 0, 0)

    t1 = datetime(2025, 12, 21, 23, 59)
    t2 = datetime(2026, 9, 22, 23, 59)
    r1 = generate_patient_features(hp29, t1, computed_at=fixed_ts)
    r2 = generate_patient_features(hp29, t2, computed_at=fixed_ts)

    assert r1.egfr_latest == pytest.approx(31.4)
    assert r1.egfr_obs_count == 3
    assert r2.egfr_latest == pytest.approx(26.4)
    assert r2.ckd_stage_at_index == "G4"

    # Mutating timeline with future events after t1 must leave r1 bit-for-bit identical
    hp29_mut = hp29.model_copy(deep=True)
    hp29_mut.clinical_events.append(
        TimelineEvent(
            event_id="labres:FUTURE-INJECT",
            patient_id="HP00029",
            event_type="clinical",
            event_category="Laboratory Result",
            event_date=datetime(2026, 12, 1, 9, 0),
            source_table="lab_results",
            source_record_id="FUTURE-INJECT",
            encounter_id=None,
            title="eGFR future inject",
            structured_data={
                "test_code": "EGFR",
                "test_name": "eGFR",
                "result_value": 10.0,
                "unit": "mL/min/1.73 m2",
                "collection_datetime": "2026-12-01 09:00:00",
                "report_datetime": "2026-12-01 14:00:00",
            },
            original_values={"unit": "mL/min/1.73 m2"},
        )
    )
    r1_mut = generate_patient_features(hp29_mut, t1, computed_at=fixed_ts)
    assert r1_mut.excluded_future_count == r1.excluded_future_count + 1
    d1 = r1.model_dump()
    d1_mut = r1_mut.model_dump()
    d1.pop("excluded_future_count")
    d1_mut.pop("excluded_future_count")
    assert d1_mut == d1

    # Reproducible JSONL export across all 20 patients (134 EGFR landmark timestamps)
    out1 = tmp_path / "f1.jsonl"
    out2 = tmp_path / "f2.jsonl"
    c1 = export_patient_lab_features_to_jsonl(out1, computed_at=fixed_ts)
    c2 = export_patient_lab_features_to_jsonl(out2, computed_at=fixed_ts)
    assert c1 == c2 == 134
    assert out1.read_text(encoding="utf-8") == out2.read_text(encoding="utf-8")

    # Verify kidney_observations report_datetime propagation in Phase 3 helper
    k_report = extract_kidney_observations(hp29)
    assert all(obs.report_datetime is not None for obs in k_report.observations)

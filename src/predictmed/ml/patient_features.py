"""Point-in-time 55-feature assembly from Iceberg/repository patient records.

Reuses existing PredictMed feature standardization, point-in-time leakage
filtering, numeric trend calculations, and v1.1 baseline/slope definitions
without fabricating missing clinical values.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import re
from statistics import median
from typing import Any

from predictmed.features.generator import (
    GLYCEMIC_TEST_CODES,
    VITAL_FIELD_TO_CODE,
    VITAL_UNITS,
)
from predictmed.features.point_in_time import (
    PointInTimeObservation,
    filter_observations_point_in_time,
    to_naive_utc,
)
from predictmed.features.trends import compute_numeric_trends
from predictmed.features.units import standardize_measurement
from predictmed.timeline.kidney import RENAL_PANEL_TEST_CODES
from predictmed.features.v1_1_pipeline import (
    CKD_STAGE_ICD10,
    CVD_CODES,
    DIABETES_CODES,
    ESA_DRUGS,
    HEART_FAILURE_CODES,
    HYPERTENSION_CODES,
    INSULIN_DRUGS,
    RASI_DRUGS,
    SGLT2_DRUGS,
    _acat_label,
    _age_years,
    _gcat_label,
    _parse_duration_days,
    _v1_1_linear_slope_365,
)
from predictmed.features.validation import validate_plausible_value
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.prediction_schema import (
    FeatureInput,
    PatientMlFeatureSummary,
    PatientMlFeaturesResponse,
)

PRIMARY_LOOKBACK_DAYS = 365
_AKI_DATE_WINDOW_RE = re.compile(r"episode_window=(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})")


def pseudonymize_patient_id(patient_id: str) -> str:
    """Derive a deterministic, PII-free pseudonymous patient reference."""
    digest = hashlib.sha256(f"predictmed-ml:{patient_id}".encode("utf-8")).hexdigest()[:12].upper()
    return f"PM-{digest}"


def _decode_json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            loaded = json.loads(raw)
            return loaded if isinstance(loaded, dict) else {}
        except Exception:
            return {}
    return {}


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return to_naive_utc(value)
    if isinstance(value, date):
        return to_naive_utc(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return to_naive_utc(datetime.fromisoformat(text.replace("Z", "+00:00")))
    except ValueError:
        try:
            return to_naive_utc(date.fromisoformat(text[:10]))
        except ValueError:
            return None


def _parse_date(value: Any) -> date | None:
    dt = _parse_dt(value)
    return dt.date() if dt is not None else None


def _extract_observations_from_rows(
    patient_id: str,
    clinical_events: list[dict[str, Any]],
    kidney_observations: list[dict[str, Any]],
) -> list[PointInTimeObservation]:
    """Assemble standardized observations preserving collection and report timestamps."""
    observations: list[PointInTimeObservation] = []
    seen_lab_record_ids: set[str] = set()

    # Prefer dedicated kidney_observations first so normalized unit/flag metadata & report_datetime are captured
    for row in kidney_observations:
        code = str(row.get("test_code") or "").strip().upper()
        if not code:
            continue
        col_dt = _parse_dt(row.get("observed_at"))
        if col_dt is None:
            continue
        rep_dt = _parse_dt(row.get("report_datetime"))
        raw_val = row.get("result_value")
        val_float = float(raw_val) if raw_val is not None else None
        raw_unit = row.get("unit")
        conv = standardize_measurement(code, val_float, raw_unit)
        unit_err = conv.conversion_status in ("missing_unit", "unsupported_unit")
        is_implaus = False
        if conv.standardized_value is not None:
            is_implaus = not validate_plausible_value(code, conv.standardized_value).is_valid

        rec_id = str(row.get("result_id") or row.get("event_id") or f"ko-{len(observations)}")
        seen_lab_record_ids.add(rec_id)
        observations.append(
            PointInTimeObservation(
                record_id=rec_id,
                patient_id=patient_id,
                test_code=code,
                collection_datetime=col_dt,
                report_datetime=rep_dt,
                standardized_value=conv.standardized_value,
                standardized_unit=conv.standardized_unit,
                qualitative_text=row.get("result_text"),
                unit_conversion_error=unit_err,
                is_implausible=is_implaus,
                source_table="lab_results",
            )
        )

    for ev in clinical_events:
        cat = str(ev.get("event_category") or "")
        data = _decode_json_dict(ev.get("structured_data") or ev.get("structured_data_json"))
        orig = _decode_json_dict(ev.get("original_values") or ev.get("original_values_json"))
        src_rec_id = str(ev.get("source_record_id") or ev.get("event_id") or f"ev-{len(observations)}")

        if cat == "Laboratory Result":
            if src_rec_id in seen_lab_record_ids:
                continue
            code = str(data.get("test_code") or "").strip().upper()
            if code not in RENAL_PANEL_TEST_CODES and code not in GLYCEMIC_TEST_CODES and code != "HB":
                continue
            col_dt = _parse_dt(
                orig.get("collection_datetime")
                or data.get("collection_datetime")
                or ev.get("event_date")
            )
            if col_dt is None:
                continue
            rep_dt = _parse_dt(orig.get("report_datetime") or data.get("report_datetime"))
            raw_unit = orig.get("unit") if "unit" in orig else data.get("unit")
            raw_val = data.get("result_value")
            val_float = float(raw_val) if raw_val is not None else None
            conv = standardize_measurement(code, val_float, raw_unit)
            unit_err = conv.conversion_status in ("missing_unit", "unsupported_unit")
            is_implaus = False
            if conv.standardized_value is not None:
                is_implaus = not validate_plausible_value(code, conv.standardized_value).is_valid
            seen_lab_record_ids.add(src_rec_id)
            observations.append(
                PointInTimeObservation(
                    record_id=src_rec_id,
                    patient_id=patient_id,
                    test_code=code,
                    collection_datetime=col_dt,
                    report_datetime=rep_dt,
                    standardized_value=conv.standardized_value,
                    standardized_unit=conv.standardized_unit,
                    qualitative_text=data.get("result_text"),
                    unit_conversion_error=unit_err,
                    is_implausible=is_implaus,
                    source_table="lab_results",
                )
            )
        elif cat == "Vital":
            measured_dt = _parse_dt(
                orig.get("measured_at") or data.get("measured_at") or ev.get("event_date")
            )
            if measured_dt is None:
                continue
            for field_name, code in VITAL_FIELD_TO_CODE.items():
                val = data.get(field_name)
                if val is None:
                    continue
                conv = standardize_measurement(code, float(val), VITAL_UNITS[code])
                is_implaus = False
                if conv.standardized_value is not None:
                    is_implaus = not validate_plausible_value(code, conv.standardized_value).is_valid
                observations.append(
                    PointInTimeObservation(
                        record_id=f"{src_rec_id}:{code.lower()}",
                        patient_id=patient_id,
                        test_code=code,
                        collection_datetime=measured_dt,
                        report_datetime=measured_dt,
                        standardized_value=conv.standardized_value,
                        standardized_unit=conv.standardized_unit,
                        unit_conversion_error=False,
                        is_implausible=is_implaus,
                        source_table="vitals",
                    )
                )

    return observations


def _determine_index_datetime(
    patient_row: dict[str, Any],
    observations: list[PointInTimeObservation],
    clinical_events: list[dict[str, Any]],
    explicit_index: datetime | None,
) -> datetime:
    if explicit_index is not None:
        return to_naive_utc(explicit_index)

    candidates: list[datetime] = []
    last_ev = _parse_dt(patient_row.get("last_event_date"))
    if last_ev is not None:
        candidates.append(last_ev)
    for obs in observations:
        if obs.report_datetime is not None:
            candidates.append(obs.report_datetime)
        candidates.append(obs.collection_datetime)
    for ev in clinical_events:
        if ev.get("event_date") is not None:
            dt = _parse_dt(ev.get("event_date"))
            if dt is not None:
                candidates.append(dt)

    if candidates:
        return max(candidates)
    return datetime.now(timezone.utc).replace(tzinfo=None)


def build_patient_ml_features(
    patient_row: dict[str, Any],
    clinical_events: list[dict[str, Any]],
    kidney_observations: list[dict[str, Any]],
    *,
    index_datetime: datetime | None = None,
    lookback_days: int = PRIMARY_LOOKBACK_DAYS,
) -> PatientMlFeaturesResponse:
    """Build a strictly point-in-time 55-feature payload for one patient, or explain ineligibility."""
    patient_id = str(patient_row["patient_id"])
    patient_ref = pseudonymize_patient_id(patient_id)
    all_obs = _extract_observations_from_rows(patient_id, clinical_events, kidney_observations)
    t0 = _determine_index_datetime(patient_row, all_obs, clinical_events, index_datetime)
    t0_d = t0.date()
    lo_d = t0_d.fromordinal(t0_d.toordinal() - lookback_days)

    filtered = filter_observations_point_in_time(
        all_obs,
        index_date=t0,
        lookback_days=lookback_days,
        missing_report_policy="fallback_to_collection_with_flag",
    )

    by_code: dict[str, list[PointInTimeObservation]] = {}
    for obs in filtered.eligible_observations:
        by_code.setdefault(obs.test_code.upper(), []).append(obs)

    # All historical eGFR up to t0 (for baseline_egfr within 180d of newest eGFR & paired creatinine)
    egfr_all = [o for o in all_obs if o.test_code.upper() == "EGFR" and not o.unit_conversion_error and not o.is_implausible]
    egfr_all_eligible = [
        o
        for o in egfr_all
        if o.collection_datetime <= t0
        and (o.report_datetime is None or o.report_datetime <= t0)
        and o.standardized_value is not None
    ]
    egfr_all_eligible.sort(key=lambda o: o.collection_datetime)

    egfr_window_obs = sorted(
        [o for o in by_code.get("EGFR", []) if o.standardized_value is not None],
        key=lambda o: o.collection_datetime,
    )
    egfr_metrics = compute_numeric_trends(egfr_window_obs, t0, lookback_days=lookback_days)
    latest_egfr_obs = egfr_all_eligible[-1] if egfr_all_eligible else None
    prev_egfr_obs = egfr_all_eligible[-2] if len(egfr_all_eligible) > 1 else None

    baseline_egfr: float | None = None
    if latest_egfr_obs is not None:
        last_d = latest_egfr_obs.collection_datetime.date()
        rec_3 = [
            float(o.standardized_value)
            for o in egfr_all_eligible
            if (last_d - o.collection_datetime.date()).days <= 180
            and o.standardized_value is not None
        ][-3:]
        if rec_3:
            baseline_egfr = round(float(median(rec_3)), 1)

    v1_1_slope = _v1_1_linear_slope_365(
        [
            (o.collection_datetime.date(), float(o.standardized_value))
            for o in egfr_window_obs
            if o.standardized_value is not None
        ],
        lo_d,
    )

    # Paired serum creatinine on same collection timestamp as latest eligible eGFR, falling back to latest within lookback
    creat_metrics = compute_numeric_trends(by_code.get("CREAT", []), t0, lookback_days=lookback_days)
    latest_creat_val = creat_metrics.latest_value
    if latest_egfr_obs is not None:
        paired = [
            float(o.standardized_value)
            for o in by_code.get("CREAT", [])
            if o.collection_datetime == latest_egfr_obs.collection_datetime
            and o.standardized_value is not None
        ]
        if paired:
            latest_creat_val = paired[-1]

    trends_map = {
        code: compute_numeric_trends(by_code.get(code, []), t0, lookback_days=lookback_days)
        for code in (
            "UACR",
            "K",
            "NA",
            "HCO3",
            "PHOS",
            "CA",
            "HB",
            "HBA1C",
            "ALB",
            "SYSTOLIC_BP",
            "DIASTOLIC_BP",
            "BMI",
        )
    }

    # Diagnoses strictly <= t0
    confirmed_ckd_stage: str | None = None
    confirmed_ckd_at_index = False
    saw_suspected_ckd = False
    saw_ruled_out_ckd = False
    has_diabetes = False
    has_hypertension = False
    has_heart_failure = False
    has_cvd = False
    aki_history = False
    aki_episodes_365d = 0

    diag_rows = [
        ev
        for ev in clinical_events
        if str(ev.get("event_category") or "") == "Diagnosis"
    ]
    # Sort diagnoses chronologically
    diag_rows.sort(key=lambda e: (_parse_dt(e.get("event_date")) or datetime.min))

    for ev in diag_rows:
        dx_dt = _parse_dt(ev.get("event_date"))
        if dx_dt is None or dx_dt > t0:
            continue
        data = _decode_json_dict(ev.get("structured_data") or ev.get("structured_data_json"))
        code = str(data.get("diagnosis_code") or "").strip()
        status = str(data.get("diagnosis_status") or "").strip()
        stage = data.get("ckd_stage")
        notes = str(data.get("notes") or "")

        is_ckd_code = code.startswith("N18")
        if status == "Confirmed":
            if is_ckd_code:
                confirmed_ckd_at_index = True
                if isinstance(stage, str) and stage in {"G1", "G2", "G3a", "G3b", "G4", "G5"}:
                    confirmed_ckd_stage = stage
                elif code in CKD_STAGE_ICD10:
                    confirmed_ckd_stage = CKD_STAGE_ICD10[code]
            if code in DIABETES_CODES:
                has_diabetes = True
            if code in HYPERTENSION_CODES:
                has_hypertension = True
            if code in HEART_FAILURE_CODES:
                has_heart_failure = True
            if code in CVD_CODES:
                has_cvd = True
            if code.startswith("N17"):
                aki_history = True
                m = _AKI_DATE_WINDOW_RE.search(notes)
                if m:
                    ep_end = date.fromisoformat(m.group(2))
                    if ep_end >= lo_d:
                        aki_episodes_365d += 1
                elif dx_dt.date() >= lo_d:
                    aki_episodes_365d += 1
        elif is_ckd_code:
            if status == "Suspected":
                saw_suspected_ckd = True
            elif status == "Ruled Out":
                saw_ruled_out_ckd = True

    if confirmed_ckd_at_index:
        ckd_diagnosis_status = "Confirmed"
    elif saw_suspected_ckd:
        ckd_diagnosis_status = "Suspected"
    elif saw_ruled_out_ckd:
        ckd_diagnosis_status = "Ruled Out"
    else:
        ckd_diagnosis_status = "None"

    # Prescriptions strictly <= t0
    active_drugs: set[str] = set()
    ever_drugs: set[str] = set()
    for ev in clinical_events:
        if str(ev.get("event_category") or "") != "Prescription":
            continue
        rx_dt = _parse_dt(ev.get("event_date"))
        if rx_dt is None or rx_dt > t0:
            continue
        data = _decode_json_dict(ev.get("structured_data") or ev.get("structured_data_json"))
        med_name = str(data.get("medication_name") or "").strip()
        if not med_name:
            continue
        ever_drugs.add(med_name)
        med_status = str(data.get("medication_status") or "").strip().lower()
        dur_days = _parse_duration_days(str(data.get("duration") or ""))
        rx_end_d = rx_dt.date().fromordinal(rx_dt.date().toordinal() + dur_days)
        if med_status == "active" or (rx_dt.date() <= t0_d <= rx_end_d and med_status != "discontinued"):
            active_drugs.add(med_name)

    dob = _parse_date(patient_row.get("date_of_birth"))
    raw_gender = str(patient_row.get("gender") or "").strip().upper()
    sex = raw_gender[0] if raw_gender[:1] in ("M", "F") else None
    age_years = float(_age_years(dob, t0_d)) if dob is not None else None

    latest_egfr_val = (
        float(latest_egfr_obs.standardized_value)
        if latest_egfr_obs is not None and latest_egfr_obs.standardized_value is not None
        else None
    )
    latest_uacr_val = trends_map["UACR"].latest_value
    days_since_prev_egfr = (
        float((latest_egfr_obs.collection_datetime.date() - prev_egfr_obs.collection_datetime.date()).days)
        if latest_egfr_obs is not None and prev_egfr_obs is not None
        else None
    )

    # Check clinical & structural eligibility strictly without fabricating missing core inputs
    ineligibility_reasons: list[str] = []
    if not confirmed_ckd_at_index or confirmed_ckd_stage is None:
        if ckd_diagnosis_status == "Suspected":
            ineligibility_reasons.append(
                "Patient has only a Suspected CKD diagnosis and no Confirmed CKD stage at index time."
            )
        elif ckd_diagnosis_status == "Ruled Out":
            ineligibility_reasons.append(
                "CKD diagnosis was Ruled Out for this patient; deterioration prediction is restricted to Confirmed CKD patients."
            )
        else:
            ineligibility_reasons.append(
                "No Confirmed CKD diagnosis or stage is present in longitudinal patient records."
            )

    if len(egfr_window_obs) < 2 or days_since_prev_egfr is None:
        ineligibility_reasons.append(
            f"Insufficient longitudinal eGFR history ({len(egfr_window_obs)} eligible eGFR observations in 365d; requires at least 2)."
        )
    if latest_egfr_val is None or latest_creat_val is None or baseline_egfr is None:
        ineligibility_reasons.append(
            "Missing baseline renal function laboratory measurements (eGFR or serum creatinine)."
        )
    if (
        trends_map["SYSTOLIC_BP"].latest_value is None
        or trends_map["DIASTOLIC_BP"].latest_value is None
        or trends_map["BMI"].latest_value is None
    ):
        ineligibility_reasons.append(
            "Missing required clinical vitals within 365-day lookback (systolic BP, diastolic BP, or BMI)."
        )
    elif trends_map["DIASTOLIC_BP"].latest_value >= trends_map["SYSTOLIC_BP"].latest_value:
        ineligibility_reasons.append(
            "Latest recorded diastolic BP is greater than or equal to systolic BP; requires vital review."
        )
    if age_years is None or sex is None:
        ineligibility_reasons.append("Missing required patient demographic fields (date of birth or sex).")

    missing_optional_labs = [
        code
        for code in ("UACR", "K", "HCO3", "PHOS", "HB", "HBA1C", "ALB")
        if trends_map[code].is_missing
    ]

    summary = PatientMlFeatureSummary(
        egfr_count_365d=len(egfr_window_obs),
        uacr_count_365d=trends_map["UACR"].obs_count,
        vitals_present=(
            trends_map["SYSTOLIC_BP"].latest_value is not None
            and trends_map["DIASTOLIC_BP"].latest_value is not None
            and trends_map["BMI"].latest_value is not None
        ),
        missing_optional_labs=missing_optional_labs,
        excluded_future_count=filtered.excluded_future_collection_count,
        excluded_delayed_report_count=filtered.excluded_delayed_report_count,
    )

    latest_egfr_category = _gcat_label(latest_egfr_val)

    if ineligibility_reasons:
        return PatientMlFeaturesResponse(
            patient_id=patient_id,
            patient_ref=patient_ref,
            index_datetime=t0,
            lookback_days=lookback_days,
            eligible=False,
            ineligibility_reasons=ineligibility_reasons,
            confirmed_ckd_stage=confirmed_ckd_stage,
            ckd_diagnosis_status=ckd_diagnosis_status,
            latest_egfr=latest_egfr_val,
            latest_egfr_category=latest_egfr_category,  # type: ignore[arg-type]
            data_summary=summary,
            features=None,
        )

    feature_payload: dict[str, Any] = {
        "age_years": age_years,
        "latest_egfr": latest_egfr_val,
        "latest_creatinine": latest_creat_val,
        "baseline_egfr": baseline_egfr,
        "egfr_min_365d": min(float(o.standardized_value) for o in egfr_window_obs if o.standardized_value is not None),
        "egfr_max_365d": max(float(o.standardized_value) for o in egfr_window_obs if o.standardized_value is not None),
        "egfr_slope_per_year_365d": v1_1_slope,
        "egfr_ols_slope_per_year_90d_3obs": egfr_metrics.ols_slope_per_year,
        "egfr_pairwise_annualized_rate": egfr_metrics.pairwise_annualized_rate,
        "egfr_abs_change_last": egfr_metrics.abs_change_last,
        "egfr_pct_change_last": egfr_metrics.pct_change_last,
        "egfr_count_365d": len(egfr_window_obs),
        "egfr_obs_per_year_365d": round(len(egfr_window_obs) * 365.25 / lookback_days, 4),
        "latest_uacr": latest_uacr_val,
        "uacr_slope_per_year_365d": trends_map["UACR"].ols_slope_per_year,
        "uacr_pct_change_last": trends_map["UACR"].pct_change_last,
        "uacr_count_365d": trends_map["UACR"].obs_count,
        "latest_potassium": trends_map["K"].latest_value,
        "latest_sodium": trends_map["NA"].latest_value,
        "latest_bicarbonate": trends_map["HCO3"].latest_value,
        "latest_phosphorus": trends_map["PHOS"].latest_value,
        "latest_calcium": trends_map["CA"].latest_value,
        "latest_hemoglobin": trends_map["HB"].latest_value,
        "latest_hba1c": trends_map["HBA1C"].latest_value,
        "latest_serum_albumin": trends_map["ALB"].latest_value,
        "latest_systolic_bp": trends_map["SYSTOLIC_BP"].latest_value,
        "latest_diastolic_bp": trends_map["DIASTOLIC_BP"].latest_value,
        "latest_bmi": trends_map["BMI"].latest_value,
        "aki_episodes_365d": aki_episodes_365d,
        "days_since_previous_egfr": days_since_prev_egfr,
        "days_since_latest_egfr": float(egfr_metrics.days_since_latest or 0.0),
        "has_diabetes": int(has_diabetes),
        "has_hypertension": int(has_hypertension),
        "has_heart_failure": int(has_heart_failure),
        "has_cvd": int(has_cvd),
        "aki_history": int(aki_history),
        "on_rasi": int(bool(active_drugs & RASI_DRUGS)),
        "on_sglt2i": int(bool(active_drugs & SGLT2_DRUGS)),
        "on_insulin": int(bool(active_drugs & INSULIN_DRUGS)),
        "on_esa": int(bool(active_drugs & ESA_DRUGS)),
        "ever_rasi": int(bool(ever_drugs & RASI_DRUGS)),
        "ever_sglt2i": int(bool(ever_drugs & SGLT2_DRUGS)),
        "ever_insulin": int(bool(ever_drugs & INSULIN_DRUGS)),
        "ever_esa": int(bool(ever_drugs & ESA_DRUGS)),
        "missing_uacr_365d": int(trends_map["UACR"].is_missing),
        "missing_potassium_365d": int(trends_map["K"].is_missing),
        "missing_bicarbonate_365d": int(trends_map["HCO3"].is_missing),
        "missing_phosphorus_365d": int(trends_map["PHOS"].is_missing),
        "missing_hemoglobin_365d": int(trends_map["HB"].is_missing),
        "missing_hba1c_365d": int(trends_map["HBA1C"].is_missing),
        "missing_albumin_365d": int(trends_map["ALB"].is_missing),
        "sex": sex,
        "confirmed_ckd_stage": confirmed_ckd_stage,
        "latest_egfr_category": _gcat_label(latest_egfr_val),
        "latest_uacr_category": _acat_label(latest_uacr_val),
    }

    ordered_payload = {col: feature_payload[col] for col in MODEL_FEATURES}
    validated_features = FeatureInput(**ordered_payload)

    return PatientMlFeaturesResponse(
        patient_id=patient_id,
        patient_ref=patient_ref,
        index_datetime=t0,
        lookback_days=lookback_days,
        eligible=True,
        ineligibility_reasons=[],
        confirmed_ckd_stage=confirmed_ckd_stage,
        ckd_diagnosis_status=ckd_diagnosis_status,
        latest_egfr=latest_egfr_val,
        latest_egfr_category=latest_egfr_category,  # type: ignore[arg-type]
        data_summary=summary,
        features=validated_features,
    )

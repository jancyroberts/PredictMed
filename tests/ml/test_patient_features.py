"""Unit tests for point-in-time 55-feature construction & eligibility enforcement."""

from __future__ import annotations

from datetime import date, datetime
import json
from typing import Any

from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.patient_features import build_patient_ml_features


def _patient_row(patient_id: str = "HP_SYN_ELIG", gender: str = "M") -> dict[str, Any]:
    return {
        "patient_id": patient_id,
        "patient_name": "Should Never Appear In Prediction",
        "date_of_birth": date(1962, 5, 10),
        "gender": gender,
        "phone_number": "0000123456",
        "last_event_date": datetime(2026, 11, 20, 12, 0, 0),
    }


def _eligible_clinical_and_kidney() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    clinical = [
        {
            "event_id": "dx-1",
            "source_record_id": "D1",
            "patient_id": "HP_SYN_ELIG",
            "event_category": "Diagnosis",
            "event_date": datetime(2026, 6, 1, 0, 0, 0),
            "structured_data_json": json.dumps(
                {
                    "diagnosis_code": "N18.32",
                    "diagnosis_status": "Confirmed",
                    "ckd_stage": "G3b",
                }
            ),
        },
        {
            "event_id": "dx-2",
            "source_record_id": "D2",
            "patient_id": "HP_SYN_ELIG",
            "event_category": "Diagnosis",
            "event_date": datetime(2026, 6, 1, 0, 0, 0),
            "structured_data_json": json.dumps(
                {"diagnosis_code": "E11.9", "diagnosis_status": "Confirmed"}
            ),
        },
        {
            "event_id": "rx-1",
            "source_record_id": "R1",
            "patient_id": "HP_SYN_ELIG",
            "event_category": "Prescription",
            "event_date": datetime(2026, 10, 1, 0, 0, 0),
            "structured_data_json": json.dumps(
                {
                    "medication_name": "Losartan",
                    "medication_status": "Active",
                    "duration": "90 days",
                }
            ),
        },
        {
            "event_id": "vit-1",
            "source_record_id": "V1",
            "patient_id": "HP_SYN_ELIG",
            "event_category": "Vital",
            "event_date": datetime(2026, 11, 15, 9, 0, 0),
            "structured_data_json": json.dumps(
                {"systolic_bp": 144.0, "diastolic_bp": 86.0, "bmi": 28.5}
            ),
        },
    ]
    kidney = [
        {
            "result_id": "KO1",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 6, 1, 8, 0, 0),
            "report_datetime": datetime(2026, 6, 1, 14, 0, 0),
            "test_code": "EGFR",
            "result_value": 44.0,
            "unit": "mL/min/1.73 m2",
        },
        {
            "result_id": "KO2",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 9, 1, 8, 0, 0),
            "report_datetime": datetime(2026, 9, 1, 14, 0, 0),
            "test_code": "EGFR",
            "result_value": 39.0,
            "unit": "mL/min/1.73 m2",
        },
        {
            "result_id": "KO3",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 11, 15, 8, 0, 0),
            "report_datetime": datetime(2026, 11, 15, 14, 0, 0),
            "test_code": "EGFR",
            "result_value": 35.0,
            "unit": "mL/min/1.73 m2",
        },
        {
            "result_id": "KO4",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 11, 15, 8, 0, 0),
            "report_datetime": datetime(2026, 11, 15, 14, 0, 0),
            "test_code": "CREAT",
            "result_value": 1.95,
            "unit": "mg/dL",
        },
        {
            "result_id": "KO5",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 11, 15, 8, 0, 0),
            "report_datetime": datetime(2026, 11, 15, 14, 0, 0),
            "test_code": "UACR",
            "result_value": 340.0,
            "unit": "mg/g",
        },
    ]
    return clinical, kidney


def test_eligible_patient_constructs_exact_55_features_and_runs_inference() -> None:
    clinical, kidney = _eligible_clinical_and_kidney()
    resp = build_patient_ml_features(_patient_row(), clinical, kidney)
    assert resp.eligible is True
    assert resp.ineligibility_reasons == []
    assert resp.confirmed_ckd_stage == "G3b"
    assert resp.ckd_diagnosis_status == "Confirmed"
    assert resp.features is not None
    assert "HP_SYN_ELIG" not in resp.patient_ref
    assert "Should Never Appear" not in resp.patient_ref

    ordered = resp.features.to_ordered_dict()
    assert list(ordered.keys()) == list(MODEL_FEATURES)
    assert ordered["latest_egfr"] == 35.0
    assert ordered["latest_creatinine"] == 1.95
    assert ordered["has_diabetes"] == 1
    assert ordered["on_rasi"] == 1
    assert ordered["missing_hemoglobin_365d"] == 1
    assert ordered["latest_hemoglobin"] is None

    # End-to-end frozen model prediction works with assembled features
    from predictmed.ml.prediction_schema import PredictionRequest

    pred = CkdDeteriorationInferenceService().predict(
        PredictionRequest(patient_ref=resp.patient_ref, features=resp.features)
    )
    assert 0.0 <= pred.horizon_90d_probability <= 1.0
    assert 0.0 <= pred.horizon_180d_probability <= 1.0


def test_point_in_time_excludes_delayed_reports_and_future_collections() -> None:
    clinical, kidney = _eligible_clinical_and_kidney()
    # Add observation collected before index_datetime but reported AFTER index_datetime
    kidney.append(
        {
            "result_id": "KO_DELAYED",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 11, 18, 8, 0, 0),
            "report_datetime": datetime(2026, 11, 25, 10, 0, 0),
            "test_code": "EGFR",
            "result_value": 12.0,
            "unit": "mL/min/1.73 m2",
        }
    )
    # Add future observation collected after index_datetime
    kidney.append(
        {
            "result_id": "KO_FUTURE",
            "patient_id": "HP_SYN_ELIG",
            "observed_at": datetime(2026, 12, 1, 8, 0, 0),
            "report_datetime": datetime(2026, 12, 1, 14, 0, 0),
            "test_code": "EGFR",
            "result_value": 10.0,
            "unit": "mL/min/1.73 m2",
        }
    )

    resp = build_patient_ml_features(
        _patient_row(),
        clinical,
        kidney,
        index_datetime=datetime(2026, 11, 20, 12, 0, 0),
    )
    assert resp.eligible is True
    assert resp.features is not None
    assert resp.features.latest_egfr == 35.0
    assert resp.data_summary.excluded_delayed_report_count == 1
    assert resp.data_summary.excluded_future_count == 1


def test_ineligible_suspected_ruled_out_and_missing_data_are_explained() -> None:
    clinical, kidney = _eligible_clinical_and_kidney()
    # 1. Suspected CKD only
    clinical[0]["structured_data_json"] = json.dumps(
        {"diagnosis_code": "N18.31", "diagnosis_status": "Suspected", "ckd_stage": "G3a"}
    )
    resp_susp = build_patient_ml_features(_patient_row(), clinical, kidney)
    assert resp_susp.eligible is False
    assert resp_susp.features is None
    assert resp_susp.ckd_diagnosis_status == "Suspected"
    assert any("Suspected CKD" in r for r in resp_susp.ineligibility_reasons)

    # 2. Ruled Out CKD
    clinical[0]["structured_data_json"] = json.dumps(
        {"diagnosis_code": "N18.31", "diagnosis_status": "Ruled Out", "ckd_stage": None}
    )
    resp_ro = build_patient_ml_features(_patient_row(), clinical, kidney)
    assert resp_ro.eligible is False
    assert resp_ro.ckd_diagnosis_status == "Ruled Out"
    assert any("Ruled Out" in r for r in resp_ro.ineligibility_reasons)

    # 3. Missing vitals + <2 eGFR observations + no diagnoses
    resp_empty = build_patient_ml_features(
        _patient_row("HP_EMPTY"),
        clinical_events=[],
        kidney_observations=[kidney[0]],
    )
    assert resp_empty.eligible is False
    assert resp_empty.features is None
    assert len(resp_empty.ineligibility_reasons) >= 3

"""API integration unit tests for Module 11 ML inference endpoints & isolation."""

from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pandas as pd

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import ModelRegistry
from predictmed.ml.prediction_schema import (
    CLINICAL_VALIDATION_STATUS,
    DEPLOYMENT_STATUS,
    STATUS_SYNTHETIC_ONLY,
    MlHealthResponse,
    MlModelsResponse,
    PatientMlFeaturesResponse,
    PredictionResponse,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
VAL_PARQUET = REPO_ROOT / "data" / "processed" / "v1.1" / "ml_datasets" / "horizon_90d" / "validation.parquet"


def _sample_features() -> dict[str, object]:
    row = pd.read_parquet(VAL_PARQUET).iloc[0]
    out: dict[str, object] = {}
    for col in MODEL_FEATURES:
        val = row[col]
        if pd.isna(val):
            out[col] = None
        elif hasattr(val, "item"):
            out[col] = val.item()
        else:
            out[col] = val
    return out


def test_ml_health_and_models_endpoints(client: TestClient) -> None:
    health_resp = client.get("/api/v1/ml/health")
    assert health_resp.status_code == 200
    parsed_health = MlHealthResponse.model_validate(health_resp.json())
    assert parsed_health.status == "ok"
    assert parsed_health.models_ready is True
    assert parsed_health.horizons_available == [90, 180]
    assert parsed_health.artifact_integrity_verified is True
    assert parsed_health.clinical_validation_status == CLINICAL_VALIDATION_STATUS
    assert parsed_health.deployment_status == DEPLOYMENT_STATUS

    models_resp = client.get("/api/v1/ml/models")
    assert models_resp.status_code == 200
    parsed_models = MlModelsResponse.model_validate(models_resp.json())
    assert parsed_models.feature_count == 55
    assert list(parsed_models.models.keys()) == ["90d", "180d"]
    assert parsed_models.status == STATUS_SYNTHETIC_ONLY


def test_ml_predict_dual_horizon_and_no_pii(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/ml/predict",
        json={
            "patient_ref": "PSEUDO_REF_1001",
            "operating_mode": "screening",
            "features": _sample_features(),
        },
    )
    assert resp.status_code == 200
    parsed = PredictionResponse.model_validate(resp.json())
    assert parsed.patient_ref == "PSEUDO_REF_1001"
    assert 0.0 <= parsed.horizon_90d_probability <= 1.0
    assert 0.0 <= parsed.horizon_180d_probability <= 1.0
    assert parsed.status == STATUS_SYNTHETIC_ONLY
    assert parsed.clinical_validation_status == CLINICAL_VALIDATION_STATUS
    assert parsed.deployment_status == DEPLOYMENT_STATUS
    assert "patient_name" not in resp.json()
    assert "phone_number" not in resp.json()


def test_ml_predict_validation_errors_return_422(client: TestClient) -> None:
    bad_features = _sample_features()
    bad_features["unknown_feature"] = 42.0
    resp_extra = client.post(
        "/api/v1/ml/predict",
        json={"patient_ref": "PSEUDO_REF_1001", "features": bad_features},
    )
    assert resp_extra.status_code == 422

    resp_email = client.post(
        "/api/v1/ml/predict",
        json={"patient_ref": "alice@example.com", "features": _sample_features()},
    )
    assert resp_email.status_code == 422


def test_missing_ml_artifacts_return_503_without_crashing_core_routes(
    tmp_path: Path,
    fake_repo,
) -> None:
    settings = ApiSettings(
        s3_access_key="dummy-key",  # type: ignore[arg-type]
        s3_secret_key="dummy-secret",  # type: ignore[arg-type]
    )
    broken_ml = CkdDeteriorationInferenceService(
        registry=ModelRegistry(
            models_dir=tmp_path / "missing_models",
            manifest_path=tmp_path / "missing_manifest.json",
        )
    )
    app = create_app(settings=settings, repository=fake_repo, ml_service=broken_ml)

    with TestClient(app) as tc:
        # Existing core routes remain completely unaffected
        core_health = tc.get("/health")
        assert core_health.status_code == 200
        patients_resp = tc.get("/patients")
        assert patients_resp.status_code == 200

        # ML endpoints degrade cleanly with 503
        ml_health = tc.get("/api/v1/ml/health")
        assert ml_health.status_code == 503
        assert ml_health.json()["models_ready"] is False

        ml_models = tc.get("/api/v1/ml/models")
        assert ml_models.status_code == 503
        assert ml_models.json()["error"]["code"] == "ML_MODEL_UNAVAILABLE"

        ml_pred = tc.post(
            "/api/v1/ml/predict",
            json={"patient_ref": "PSEUDO_REF_1001", "features": _sample_features()},
        )
        assert ml_pred.status_code == 503
        assert ml_pred.json()["error"]["code"] == "ML_MODEL_UNAVAILABLE"


def test_cors_allows_post_for_vite_origin_and_blocks_untrusted(client: TestClient) -> None:
    preflight_ok = client.options(
        "/api/v1/ml/predict",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert preflight_ok.status_code == 200
    assert preflight_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "POST" in (preflight_ok.headers.get("access-control-allow-methods") or "")

    preflight_bad = client.options(
        "/api/v1/ml/predict",
        headers={
            "Origin": "https://evil.example.org",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in preflight_bad.headers


def test_patient_features_endpoint_eligible_ineligible_and_404(
    client: TestClient,
) -> None:
    # HP00048 in FakeLakehouseRepository lacks diagnoses/prescriptions/vitals -> ineligible cleanly
    inelig = client.get("/api/v1/ml/patients/HP00048/features")
    assert inelig.status_code == 200
    parsed_inelig = PatientMlFeaturesResponse.model_validate(inelig.json())
    assert parsed_inelig.eligible is False
    assert parsed_inelig.features is None
    assert len(parsed_inelig.ineligibility_reasons) >= 1

    # Unknown patient -> 404 PATIENT_NOT_FOUND
    missing = client.get("/api/v1/ml/patients/HP99999/features")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PATIENT_NOT_FOUND"

    # Dedicated repository fixture with an eligible confirmed CKD patient
    class _EligibleFakeRepo:
        namespace = "predictmed"

        def check_health(self):
            return True, ["patient_timeline", "clinical_events", "kidney_observations"]

        def list_patients(self):
            return [self.get_patient("HP00999")]

        def get_patient(self, patient_id: str):
            if patient_id != "HP00999":
                return None
            return {
                "patient_id": "HP00999",
                "patient_name": "Eligible Synthetic",
                "date_of_birth": date(1965, 2, 1),
                "gender": "F",
                "phone_number": "0000111222",
                "last_event_date": datetime(2026, 11, 10, 12, 0, 0),
            }

        def get_clinical_events(self, patient_id: str):
            if patient_id != "HP00999":
                return []
            return [
                {
                    "event_id": "EV-D1",
                    "source_record_id": "D-999",
                    "patient_id": "HP00999",
                    "event_category": "Diagnosis",
                    "event_date": datetime(2026, 5, 1, 0, 0, 0),
                    "structured_data_json": json.dumps(
                        {"diagnosis_code": "N18.4", "diagnosis_status": "Confirmed", "ckd_stage": "G4"}
                    ),
                },
                {
                    "event_id": "EV-V1",
                    "source_record_id": "V-999",
                    "patient_id": "HP00999",
                    "event_category": "Vital",
                    "event_date": datetime(2026, 11, 10, 10, 0, 0),
                    "structured_data_json": json.dumps(
                        {"systolic_bp": 148.0, "diastolic_bp": 88.0, "bmi": 27.4}
                    ),
                },
            ]

        def get_kidney_observations(self, patient_id: str):
            if patient_id != "HP00999":
                return []
            return [
                {
                    "result_id": "K-1",
                    "patient_id": "HP00999",
                    "observed_at": datetime(2026, 5, 1, 8, 0, 0),
                    "report_datetime": datetime(2026, 5, 1, 14, 0, 0),
                    "test_code": "EGFR",
                    "result_value": 28.0,
                    "unit": "mL/min/1.73 m2",
                },
                {
                    "result_id": "K-2",
                    "patient_id": "HP00999",
                    "observed_at": datetime(2026, 11, 10, 8, 0, 0),
                    "report_datetime": datetime(2026, 11, 10, 14, 0, 0),
                    "test_code": "EGFR",
                    "result_value": 24.0,
                    "unit": "mL/min/1.73 m2",
                },
                {
                    "result_id": "K-3",
                    "patient_id": "HP00999",
                    "observed_at": datetime(2026, 11, 10, 8, 0, 0),
                    "report_datetime": datetime(2026, 11, 10, 14, 0, 0),
                    "test_code": "CREAT",
                    "result_value": 2.4,
                    "unit": "mg/dL",
                },
            ]

        def get_insurance_events(self, patient_id: str):
            return []

    settings = ApiSettings(
        s3_access_key="dummy-key",  # type: ignore[arg-type]
        s3_secret_key="dummy-secret",  # type: ignore[arg-type]
    )
    elig_app = create_app(settings=settings, repository=_EligibleFakeRepo())
    with TestClient(elig_app) as elig_client:
        elig = elig_client.get("/api/v1/ml/patients/HP00999/features")
        assert elig.status_code == 200
        parsed_elig = PatientMlFeaturesResponse.model_validate(elig.json())
        assert parsed_elig.eligible is True
        assert parsed_elig.confirmed_ckd_stage == "G4"
        assert parsed_elig.features is not None

        pred = elig_client.post(
            "/api/v1/ml/predict",
            json={
                "patient_ref": parsed_elig.patient_ref,
                "operating_mode": "screening",
                "features": elig.json()["features"],
            },
        )
        assert pred.status_code == 200
        parsed_pred = PredictionResponse.model_validate(pred.json())
        assert 0.0 <= parsed_pred.horizon_90d_probability <= 1.0
        assert 0.0 <= parsed_pred.horizon_180d_probability <= 1.0


def test_v11_patients_and_features_endpoints_isolated(client: TestClient) -> None:
    list_resp = client.get("/api/v1/ml/v1_1/patients", params={"limit": 10})
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["dataset_version"] == "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
    assert len(body["patients"]) == 10
    assert all(p["split"] in ("train", "validation") for p in body["patients"])

    # Phase 3 HP* development patients are rejected cleanly from Dataset v1.1 endpoint
    dev_reject = client.get("/api/v1/ml/v1_1/patients/HP00029/features")
    assert dev_reject.status_code == 404
    assert dev_reject.json()["error"]["code"] == "PATIENT_NOT_FOUND"

    # Unknown v1.1 patient returns 404
    unknown_v11 = client.get("/api/v1/ml/v1_1/patients/PAT999999/features")
    assert unknown_v11.status_code == 404

    # PAT000010 exposes distinct persistent Confirmed CKD Stage (G3a) and Latest eGFR Category (G3b at 34.4)
    f10 = client.get("/api/v1/ml/v1_1/patients/PAT000010/features")
    assert f10.status_code == 200
    parsed10 = PatientMlFeaturesResponse.model_validate(f10.json())
    assert parsed10.eligible is True
    assert parsed10.confirmed_ckd_stage == "G3a"
    assert parsed10.latest_egfr == 34.4
    assert parsed10.latest_egfr_category == "G3b"

    # Valid non-test v1.1 eligible patient -> 200 + roundtrip predict
    f14 = client.get("/api/v1/ml/v1_1/patients/PAT000014/features")
    assert f14.status_code == 200
    parsed14 = PatientMlFeaturesResponse.model_validate(f14.json())
    assert parsed14.eligible is True
    assert parsed14.patient_id == "PAT000014"
    assert parsed14.split == "validation"
    assert parsed14.features is not None

    pred = client.post(
        "/api/v1/ml/predict",
        json={
            "patient_ref": parsed14.patient_ref,
            "operating_mode": "screening",
            "features": f14.json()["features"],
        },
    )
    assert pred.status_code == 200

    # Ineligible v1.1 patient PAT000017 returns clear reasons & features=None
    f17 = client.get("/api/v1/ml/v1_1/patients/PAT000017/features")
    assert f17.status_code == 200
    parsed17 = PatientMlFeaturesResponse.model_validate(f17.json())
    assert parsed17.eligible is False
    assert parsed17.features is None
    assert len(parsed17.ineligibility_reasons) >= 1

    # Stage, eligibility, and offset pagination work cleanly on /v1_1/patients
    page2 = client.get(
        "/api/v1/ml/v1_1/patients",
        params={"limit": 5, "offset": 5, "eligibility": "eligible"},
    )
    assert page2.status_code == 200
    p2_body = page2.json()
    assert p2_body["returned"] == 5
    assert p2_body["offset"] == 5
    assert all(p["eligible_both"] is True for p in p2_body["patients"])
    assert all("latest_uacr" in p for p in p2_body["patients"])


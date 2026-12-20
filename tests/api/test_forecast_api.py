"""API integration tests for Module 13 longitudinal eGFR forecasting routes."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.forecasting.cohort_store import (
    ForecastCohortLookupError,
    ForecastingCohortStore,
)
from predictmed.forecasting.config import DEFAULT_FORECASTING_OUT_DIR, SUPPORTED_HORIZONS
from predictmed.forecasting.final_evaluation import EXPECTED_TEST_SHA256
from predictmed.forecasting.inference import EgfrForecastingService
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.forecasting.registry import (
    DEFAULT_FORECAST_MANIFEST_PATH,
    ForecastModelRegistry,
)
from predictmed.forecasting.schemas import (
    CLINICAL_APPROVAL_STATUS,
    CLINICAL_VALIDATION_STATUS,
    STATUS_SYNTHETIC_ONLY,
    ForecastHealthResponse,
    ForecastModelsResponse,
    ForecastResponse,
)
from tests.api.conftest import FakeLakehouseRepository


def _make_client(
    *,
    manifest_path: Path = DEFAULT_FORECAST_MANIFEST_PATH,
    cohort_store: ForecastingCohortStore | None = None,
) -> TestClient:
    app = create_app(
        settings=ApiSettings(),
        repository=FakeLakehouseRepository(),
        forecast_service=EgfrForecastingService(
            ForecastModelRegistry(manifest_path=manifest_path)
        ),
        forecast_cohort_store=cohort_store or ForecastingCohortStore(),
    )
    return TestClient(app)


def test_forecast_health_and_models_endpoints(client: TestClient) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 forecast manifest not found.")

    health_resp = client.get("/api/v1/forecast/health")
    assert health_resp.status_code == 200
    health = ForecastHealthResponse.model_validate(health_resp.json())
    assert health.status == "ok"
    assert health.models_ready is True
    assert health.horizons_available == [90, 180]
    assert health.calibrators_verified is True
    assert health.artifact_integrity_verified is True
    assert health.status_label == STATUS_SYNTHETIC_ONLY
    assert health.clinical_approval_status == CLINICAL_APPROVAL_STATUS

    models_resp = client.get("/api/v1/forecast/models")
    assert models_resp.status_code == 200
    models = ForecastModelsResponse.model_validate(models_resp.json())
    assert models.feature_count == 67
    assert set(models.models.keys()) == {"90d", "180d"}
    assert models.models["180d"].horizon_role == "PRIMARY"
    assert models.models["90d"].horizon_role == "SECONDARY"
    assert models.status == STATUS_SYNTHETIC_ONLY


def test_post_forecast_egfr_real_patient_horizons_intervals_and_privacy(client: TestClient) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 forecast manifest not found.")

    # Query same non-test patient by patient_id AND by pseudonymous patient_ref -> identical output
    resp_id = client.post(
        "/api/v1/forecast/egfr",
        json={"patient_ref": "PAT000005", "horizon": "180d", "interval_level": 90},
    )
    assert resp_id.status_code == 200
    body_id = resp_id.json()
    parsed_180 = ForecastResponse.model_validate(body_id)

    assert parsed_180.patient_ref == "PM-FA780AEC015A"
    assert parsed_180.horizon == "180d"
    assert parsed_180.latest_observed_egfr == pytest.approx(28.6, abs=1e-4)
    assert parsed_180.confirmed_persistent_ckd_stage == "G4"
    assert parsed_180.predicted_future_egfr > 1.0
    assert parsed_180.lower_prediction_bound is not None
    assert parsed_180.upper_prediction_bound is not None
    assert (
        parsed_180.lower_prediction_bound
        <= parsed_180.predicted_future_egfr
        <= parsed_180.upper_prediction_bound
    )
    assert parsed_180.status == STATUS_SYNTHETIC_ONLY
    assert parsed_180.clinical_validation_status == CLINICAL_VALIDATION_STATUS
    assert parsed_180.clinical_approval_status == CLINICAL_APPROVAL_STATUS
    assert "patient_name" not in body_id
    assert "phone_number" not in body_id
    assert "target_egfr" not in body_id

    resp_ref = client.post(
        "/api/v1/forecast/egfr",
        json={"patient_ref": "PM-FA780AEC015A", "horizon": "180d", "interval_level": 90},
    )
    assert resp_ref.status_code == 200
    assert resp_ref.json()["predicted_future_egfr"] == parsed_180.predicted_future_egfr

    # Verify 90d secondary horizon & 80/90/95 interval nesting
    bounds: dict[int, tuple[float, float]] = {}
    for lvl in (80, 90, 95):
        r90 = client.post(
            "/api/v1/forecast/egfr",
            json={"patient_ref": "PAT000005", "horizon": "90d", "interval_level": lvl},
        )
        assert r90.status_code == 200
        p90 = ForecastResponse.model_validate(r90.json())
        assert p90.horizon == "90d"
        assert p90.lower_prediction_bound is not None and p90.upper_prediction_bound is not None
        bounds[lvl] = (p90.lower_prediction_bound, p90.upper_prediction_bound)

    assert bounds[95][0] <= bounds[90][0] <= bounds[80][0]
    assert bounds[80][1] <= bounds[90][1] <= bounds[95][1]


def test_forecast_warnings_early_ckd_90d_and_unsupported_stratum(tmp_path: Path, client: TestClient) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 forecast manifest not found.")

    # PAT000001 has latest_egfr=86.4 -> triggers 90d early-CKD wide-interval warning
    r_early = client.post(
        "/api/v1/forecast/egfr",
        json={"patient_ref": "PAT000001", "horizon": "90d", "interval_level": 90},
    )
    assert r_early.status_code == 200
    parsed = ForecastResponse.model_validate(r_early.json())
    assert "EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL" in parsed.warning_codes
    assert parsed.confirmed_persistent_ckd_stage is None
    assert parsed.predicted_ckd_g_category in ("G1", "G2")

    # Unsupported calibration stratum preserves warning & omits bounds instead of inventing them
    cal_copy = json.loads(
        Path("models/module13/step5_final_evaluation/horizon_180d/conformal_calibrator.json").read_text(
            encoding="utf-8"
        )
    )
    cal_copy["primary_strategy"]["half_widths_by_band"].pop("G4-G5 (<30)")
    cal_file = tmp_path / "cal_no_g45.json"
    cal_file.write_text(json.dumps(cal_copy), encoding="utf-8")

    man = json.loads(DEFAULT_FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    man["models"]["180d"]["calibrator_artifact_path"] = str(cal_file)
    man["models"]["180d"]["calibrator_artifact_sha256"] = sha256_file(cal_file)
    man_file = tmp_path / "man_no_g45.json"
    man_file.write_text(json.dumps(man), encoding="utf-8")

    custom_client = _make_client(manifest_path=man_file)
    r_unsup = custom_client.post(
        "/api/v1/forecast/egfr",
        json={"patient_ref": "PAT000005", "horizon": "180d", "interval_level": 90},
    )
    assert r_unsup.status_code == 200
    p_unsup = ForecastResponse.model_validate(r_unsup.json())
    assert "UNSUPPORTED_CALIBRATION_STRATUM" in p_unsup.warning_codes
    assert p_unsup.lower_prediction_bound is None
    assert p_unsup.upper_prediction_bound is None


def test_forecast_error_handling_404_422_503_500_sanitized(tmp_path: Path, client: TestClient) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 forecast manifest not found.")

    # 1. Unknown patient -> 404
    r404 = client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT999999"})
    assert r404.status_code == 404
    assert r404.json()["error"]["code"] == "PATIENT_NOT_FOUND"

    # 2. Sealed test partition patient -> 422 without leaking test data
    r_test = client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT000003"})
    assert r_test.status_code == 422
    assert r_test.json()["error"]["code"] == "PATIENT_OUTSIDE_FORECASTING_COHORT"

    # 3. Insufficient history patient -> 422
    r_hist = client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT000032"})
    assert r_hist.status_code == 422
    assert r_hist.json()["error"]["code"] == "INSUFFICIENT_HISTORICAL_OBSERVATIONS"

    # 4. Invalid horizon & unsupported interval level -> 422
    r_bad_h = client.post(
        "/api/v1/forecast/egfr", json={"patient_ref": "PAT000005", "horizon": "30d"}
    )
    assert r_bad_h.status_code == 422

    r_bad_i = client.post(
        "/api/v1/forecast/egfr", json={"patient_ref": "PAT000005", "interval_level": 99}
    )
    assert r_bad_i.status_code == 422

    # 5. Dialysis block & sanitized 500 error via isolated fake cohort store
    class _DialysisStore(ForecastingCohortStore):
        def build_forecast_request(self, **kwargs):
            raise ForecastCohortLookupError(
                status_code=422,
                code="ACTIVE_OR_POST_DIALYSIS_PATIENT",
                message="Forecasting is prohibited on maintenance dialysis.",
                patient_ref="PM-DIAL001",
            )

    dial_client = _make_client(cohort_store=_DialysisStore())
    r_dial = dial_client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT000005"})
    assert r_dial.status_code == 422
    assert r_dial.json()["error"]["code"] == "ACTIVE_OR_POST_DIALYSIS_PATIENT"

    class _CrashStore(ForecastingCohortStore):
        def build_forecast_request(self, **kwargs):
            raise RuntimeError("/secret/internal/path/traceback_leak")

    crash_client = _make_client(cohort_store=_CrashStore())
    r_500 = crash_client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT000005"})
    assert r_500.status_code == 500
    assert r_500.json()["error"]["code"] == "INTERNAL_FORECAST_ERROR"
    assert "/secret/internal" not in r_500.text

    # 6. Registry integrity failure -> 503 across health, models, and egfr predict without leaking paths
    missing_client = _make_client(manifest_path=tmp_path / "missing_manifest.json")
    r_h503 = missing_client.get("/api/v1/forecast/health")
    assert r_h503.status_code == 503
    assert r_h503.json()["models_ready"] is False
    assert r_h503.json()["artifact_integrity_verified"] is False
    assert missing_client.get("/api/v1/forecast/models").status_code == 503
    r_p503 = missing_client.post("/api/v1/forecast/egfr", json={"patient_ref": "PAT000005"})
    assert r_p503.status_code == 503
    assert r_p503.json()["error"]["code"] == "FORECAST_MODEL_UNAVAILABLE"
    assert str(tmp_path) not in r_p503.text


def test_module11_ml_and_module12_routes_remain_intact_and_openapi_registered(client: TestClient) -> None:
    # Verify OpenAPI documents both Module 11 ML and Module 13 Forecast paths cleanly
    spec = client.get("/openapi.json").json()
    paths = set(spec["paths"].keys())
    for expected in (
        "/api/v1/forecast/health",
        "/api/v1/forecast/models",
        "/api/v1/forecast/egfr",
        "/api/v1/forecast/patients/{patient_ref}/history",
        "/api/v1/ml/health",
        "/api/v1/ml/models",
        "/api/v1/ml/predict",
        "/api/v1/ml/v1_1/patients",
        "/patients",
        "/health",
    ):
        assert expected in paths

    # Module 11 endpoints still healthy & working independently
    assert client.get("/api/v1/ml/health").status_code == 200
    assert client.get("/api/v1/ml/models").status_code == 200
    assert client.get("/api/v1/ml/v1_1/patients?limit=5").status_code == 200
    assert client.get("/patients").status_code == 200

    # All sealed checksums remain intact
    m11_locks = verify_module11_locked_checksums(Path("."))
    assert all(v["intact"] for v in m11_locks.values())
    for h in SUPPORTED_HORIZONS:
        assert (
            sha256_file(Path(DEFAULT_FORECASTING_OUT_DIR) / f"horizon_{h}d" / "test.parquet")
            == EXPECTED_TEST_SHA256[h]
        )


def test_forecast_patient_history_endpoint_causal_and_blocks_test_split(client: TestClient) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 forecast manifest not found.")

    # Non-test forecasting patient PAT000010 returns authentic historical eGFR up to index_date
    hist_resp = client.get("/api/v1/forecast/patients/PAT000010/history")
    assert hist_resp.status_code == 200
    body = hist_resp.json()
    assert body["history_available"] is True
    assert body["in_forecasting_cohort"] is True
    assert body["patient_ref"].startswith("PM-")
    assert len(body["observed_egfr"]) >= 2
    assert "observed_creatinine" in body
    assert "observed_additional_labs" in body
    assert "qualitative_observations" in body
    assert "available_additional_test_codes" in body
    anchor_dt = body["index_date"]
    for obs in (
        body["observed_egfr"]
        + body["observed_creatinine"]
        + body["observed_additional_labs"]
    ):
        eff = obs["report_datetime"] or obs["collection_datetime"]
        assert eff is not None
        if anchor_dt:
            assert eff <= anchor_dt

    # Also supports pseudonymous PM-... lookup
    pseudo_resp = client.get(f"/api/v1/forecast/patients/{body['patient_ref']}/history")
    assert pseudo_resp.status_code == 200
    assert pseudo_resp.json()["patient_ref"] == body["patient_ref"]

    # Unknown patient returns 404
    missing_resp = client.get("/api/v1/forecast/patients/PAT999999/history")
    assert missing_resp.status_code == 404

    # Sealed test partition patient is strictly blocked with 422
    splits = pd.read_parquet(Path(DEFAULT_FORECASTING_OUT_DIR) / "patient_split_assignments.parquet")
    test_pid = str(splits.loc[splits["split"] == "test", "patient_id"].iloc[0])
    test_block = client.get(f"/api/v1/forecast/patients/{test_pid}/history")
    assert test_block.status_code == 422
    assert test_block.json()["error"]["code"] == "PATIENT_OUTSIDE_FORECASTING_COHORT"


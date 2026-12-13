"""Unit tests for /health, /patients, /patients/{patient_id}, and 503 failure handling."""

from __future__ import annotations

from fastapi.testclient import TestClient

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.api.schemas import (
    HealthResponse,
    PatientDetailResponse,
    PatientListResponse,
)


def test_health_ok(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    parsed = HealthResponse.model_validate(resp.json())
    assert parsed.status == "ok"
    assert parsed.catalog_reachable is True
    assert parsed.namespace == "predictmed"
    assert parsed.tables_available == [
        "clinical_events",
        "insurance_events",
        "kidney_observations",
        "patient_timeline",
    ]


def test_health_degraded_returns_503_without_leaking_secrets(
    failing_client: TestClient,
) -> None:
    resp = failing_client.get("/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["catalog_reachable"] is False
    assert "SUPER_SECRET" not in resp.text

    patients_resp = failing_client.get("/patients")
    assert patients_resp.status_code == 503
    assert patients_resp.json()["error"]["code"] == "LAKEHOUSE_UNAVAILABLE"
    assert "SUPER_SECRET" not in patients_resp.text


def test_list_patients_preserves_leading_zeros_and_filters(client: TestClient) -> None:
    resp = client.get("/patients")
    assert resp.status_code == 200
    parsed = PatientListResponse.model_validate(resp.json())
    assert parsed.total == 2
    assert [p.patient_id for p in parsed.patients] == ["HP00037", "HP00048"]
    assert parsed.patients[0].phone_number == "0000698120"
    assert parsed.patients[1].phone_number == "0000650947"

    uninsured = client.get("/patients", params={"has_insurance": "false"}).json()
    assert [p["patient_id"] for p in uninsured["patients"]] == ["HP00048"]

    searched = client.get("/patients", params={"search": "balaji"}).json()
    assert [p["patient_id"] for p in searched["patients"]] == ["HP00037"]

    paged = client.get("/patients", params={"limit": 1, "offset": 1}).json()
    assert paged["pagination"] == {"total": 2, "limit": 1, "offset": 1, "returned": 1}
    assert [p["patient_id"] for p in paged["patients"]] == ["HP00048"]


def test_patient_detail_and_unknown_patient_404(client: TestClient) -> None:
    resp = client.get("/patients/HP00037")
    assert resp.status_code == 200
    parsed = PatientDetailResponse.model_validate(resp.json())
    assert parsed.patient_id == "HP00037"
    assert parsed.phone_number == "0000698120"
    assert parsed.source_traceability == {"encounters": ["ENC001"], "lab_reports": ["LABR001"]}

    missing = client.get("/patients/HP99999")
    assert missing.status_code == 404
    err = missing.json()
    assert err["error"]["code"] == "PATIENT_NOT_FOUND"
    assert err["error"]["patient_id"] == "HP99999"


def test_missing_s3_credentials_yields_sanitized_503() -> None:
    settings = ApiSettings(
        _env_file=None,  # type: ignore[call-arg]
        iceberg_rest_uri="http://127.0.0.1:59999",
        s3_endpoint="http://127.0.0.1:59998",
        s3_access_key=None,
        s3_secret_key=None,
    )
    app = create_app(settings=settings)
    with TestClient(app) as unconfigured_client:
        health = unconfigured_client.get("/health")
        assert health.status_code == 503
        assert health.json()["catalog_reachable"] is False

        patients = unconfigured_client.get("/patients")
        assert patients.status_code == 503
        body = patients.json()
        assert body["error"]["code"] == "LAKEHOUSE_UNAVAILABLE"
        assert "59999" not in patients.text
        assert "59998" not in patients.text


def test_cors_allows_vite_origin_and_blocks_untrusted_origin(client: TestClient) -> None:
    allowed = client.options(
        "/patients",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.options(
        "/patients",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None

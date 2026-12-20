"""Live read-only API integration tests against Apache Iceberg REST Catalog and MinIO."""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from predictmed.api.app import create_app

pytestmark = pytest.mark.integration


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


@pytest.fixture(scope="module")
def live_client() -> TestClient:
    if not (_port_open("127.0.0.1", 8181) and _port_open("127.0.0.1", 9000)):
        pytest.skip("Iceberg REST Catalog (8181) or MinIO (9000) is not running")
    app = create_app()
    with TestClient(app) as client:
        yield client


def test_live_health_and_all_20_patients(live_client: TestClient) -> None:
    health = live_client.get("/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "ok"
    assert h_json["catalog_reachable"] is True
    assert {
        "patient_timeline",
        "clinical_events",
        "insurance_events",
        "kidney_observations",
        "patient_lab_features",
    }.issubset(set(h_json["tables_available"]))

    patients = live_client.get("/patients")
    assert patients.status_code == 200
    p_json = patients.json()
    assert p_json["total"] == 20
    assert len(p_json["patients"]) == 20
    assert all(p["phone_number"].startswith("0") and len(p["phone_number"]) == 10 for p in p_json["patients"])
    assert sum(1 for p in p_json["patients"] if p["insurance_member_id"] is None) == 5


def test_live_hp00037_clinical_kidney_and_insurance(live_client: TestClient) -> None:
    detail = live_client.get("/patients/HP00037")
    assert detail.status_code == 200
    assert detail.json()["patient_name"] == "Kumar Balaji"

    timeline = live_client.get("/patients/HP00037/timeline/clinical", params={"limit": 500})
    assert timeline.status_code == 200
    t_json = timeline.json()
    assert t_json["pagination"]["total"] == 178
    assert all(ev["event_type"] == "clinical" for ev in t_json["events"])
    dated = [ev["event_date"] for ev in t_json["events"] if ev["event_date"] is not None]
    assert dated == sorted(dated)

    na_obs = live_client.get("/patients/HP00037/kidney-observations", params={"test_code": "NA"})
    assert na_obs.status_code == 200
    na_items = na_obs.json()["observations"]
    assert len(na_items) == 5
    assert all(obs["test_code"] == "NA" and obs["unit"] == "mmol/L" for obs in na_items)

    uprot = live_client.get("/patients/HP00037/kidney-observations", params={"test_code": "UPROT_DS"})
    assert uprot.status_code == 200
    uprot_items = uprot.json()["observations"]
    assert len(uprot_items) == 4
    assert all(
        obs["result_value"] is None
        and obs["unit"] is None
        and obs["result_text"] is not None
        and obs["reference_range"] is None
        and obs["result_flag"] is None
        for obs in uprot_items
    )

    egfr = live_client.get("/patients/HP00037/kidney-observations", params={"test_code": "EGFR"})
    assert egfr.status_code == 200
    assert all(obs["unit"] == "mL/min/1.73 m2" for obs in egfr.json()["observations"])

    ins = live_client.get("/patients/HP00037/insurance")
    assert ins.status_code == 200
    ins_json = ins.json()
    assert ins_json["has_insurance"] is True
    assert ins_json["pagination"]["total"] == 5
    assert all(ev["encounter_id"] is None for ev in ins_json["events"])


def test_live_hp00048_missing_diagnoses_prescriptions_and_unlinked_insurance(
    live_client: TestClient,
) -> None:
    timeline = live_client.get("/patients/HP00048/timeline/clinical", params={"limit": 500})
    assert timeline.status_code == 200
    t_json = timeline.json()
    assert t_json["pagination"]["total"] == 131
    categories = {ev["event_category"] for ev in t_json["events"]}
    assert "Diagnosis" not in categories
    assert "Prescription" not in categories
    standalone_reports = [
        ev
        for ev in t_json["events"]
        if ev["event_category"] == "Laboratory Report" and ev["encounter_id"] is None
    ]
    assert len(standalone_reports) == 2

    ins = live_client.get("/patients/HP00048/insurance")
    assert ins.status_code == 200
    assert ins.json()["has_insurance"] is False
    assert ins.json()["events"] == []

    missing = live_client.get("/patients/HP99999")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PATIENT_NOT_FOUND"

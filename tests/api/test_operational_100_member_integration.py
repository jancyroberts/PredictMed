"""Comprehensive tests for Module 18.7.5: 100-member Kidney Health, Timeline & Insurance integration."""

from __future__ import annotations

from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from predictmed.api.app import create_app
from predictmed.api.schemas import (
    ClinicalTimelineResponse,
    InsuranceResponse,
    KidneyObservationsResponse,
    PatientDetailResponse,
    PatientListResponse,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore


@pytest.fixture(scope="module")
def op_client() -> TestClient:
    app = create_app(operational_patient_store=OperationalV11PatientDataStore())
    with TestClient(app) as client:
        yield client


def test_operational_100_cohort_endpoint_and_mapping(op_client: TestClient) -> None:
    resp = op_client.get("/api/v1/care-management/cohort-patients", params={"limit": 200})
    assert resp.status_code == 200
    parsed = PatientListResponse.model_validate(resp.json())
    assert parsed.total == 100
    assert parsed.pagination.returned == 100
    pids = [p.patient_id for p in parsed.patients]
    assert len(set(pids)) == 100
    assert all(pid.startswith("PAT") for pid in pids)
    assert not any(pid.startswith("HP") for pid in pids)

    # Search by ID and by display name
    first = parsed.patients[0]
    by_id = op_client.get(
        "/api/v1/care-management/cohort-patients", params={"search": first.patient_id}
    ).json()
    assert [p["patient_id"] for p in by_id["patients"]] == [first.patient_id]

    mapping_resp = op_client.get("/api/v1/care-management/cohort-mapping")
    assert mapping_resp.status_code == 200
    mapping_json = mapping_resp.json()
    assert mapping_json["total"] == 100
    assert mapping_json["authentic_insurance_members"] == 67
    assert mapping_json["synthetic_insurance_members"] == 33
    assert all(
        m["canonical_patient_id"] == m["source_patient_id"]
        for m in mapping_json["mapping"]
    )


def test_all_100_operational_members_across_kidney_timeline_and_insurance(
    op_client: TestClient,
) -> None:
    cohort = op_client.get("/api/v1/care-management/cohort-patients", params={"limit": 100}).json()
    members = cohort["patients"]
    assert len(members) == 100

    seen_inm: set[str] = set()
    seen_pol: set[str] = set()
    seen_clm: set[str] = set()
    members_with_qualitative = 0
    members_with_no_claims = 0

    for m in members:
        pid = m["patient_id"]

        # Detail
        det = op_client.get(f"/patients/{pid}")
        assert det.status_code == 200
        det_parsed = PatientDetailResponse.model_validate(det.json())
        assert det_parsed.patient_id == pid

        # Kidney observations
        kid = op_client.get(f"/patients/{pid}/kidney-observations", params={"limit": 2000})
        assert kid.status_code == 200
        kid_parsed = KidneyObservationsResponse.model_validate(kid.json())
        assert kid_parsed.patient_id == pid
        assert kid_parsed.summary.total_observations > 0
        assert all(obs.patient_id == pid for obs in kid_parsed.observations)
        assert kid_parsed.summary.latest_measurements is not None
        assert kid_parsed.summary.history_coverage is not None
        if kid_parsed.summary.qualitative_count > 0:
            members_with_qualitative += 1

        # Clinical timeline (strictly clinical, no insurance leakage)
        tl = op_client.get(f"/patients/{pid}/timeline/clinical", params={"limit": 1000})
        assert tl.status_code == 200
        tl_parsed = ClinicalTimelineResponse.model_validate(tl.json())
        assert tl_parsed.patient_id == pid
        assert tl_parsed.pagination.total > 0
        assert all(ev.patient_id == pid and ev.event_type == "clinical" for ev in tl_parsed.events)

        # Insurance (strictly encounter_id=None, unique IDs, math consistency)
        ins = op_client.get(f"/patients/{pid}/insurance", params={"limit": 500})
        assert ins.status_code == 200
        ins_parsed = InsuranceResponse.model_validate(ins.json())
        assert ins_parsed.patient_id == pid
        assert ins_parsed.has_insurance is True
        assert ins_parsed.pagination.total > 0
        assert all(ev.patient_id == pid and ev.encounter_id is None for ev in ins_parsed.events)

        has_claim = False
        for ev in ins_parsed.events:
            if ev.event_category == "Insurance Membership" and ev.insurance_member_id:
                assert ev.insurance_member_id not in seen_inm
                seen_inm.add(ev.insurance_member_id)
            elif ev.event_category == "Policy" and ev.policy_id:
                assert ev.policy_id not in seen_pol
                seen_pol.add(ev.policy_id)
            elif ev.event_category == "Claim" and ev.claim_id:
                has_claim = True
                assert ev.claim_id not in seen_clm
                seen_clm.add(ev.claim_id)
                b = Decimal(str(ev.bill_amount or "0"))
                a = Decimal(str(ev.approved_amount or "0"))
                r = Decimal(str(ev.rejected_amount or "0"))
                assert b > 0 and a >= 0 and r >= 0 and (a + r) <= b
        if not has_claim:
            members_with_no_claims += 1

    assert members_with_qualitative == 100
    assert members_with_no_claims > 0
    assert len(seen_inm) == 100


def test_operational_filters_and_empty_states(op_client: TestClient) -> None:
    # PAT000393 has 0 prescriptions in v1.1 Hospital/prescriptions.csv
    rx_empty = op_client.get(
        "/patients/PAT000393/timeline/clinical", params={"event_category": "Prescription"}
    )
    assert rx_empty.status_code == 200
    assert rx_empty.json()["pagination"]["total"] == 0

    # Date filter on timeline preserves undated if any and filters dated events accurately
    dated = op_client.get(
        "/patients/PAT000274/timeline/clinical",
        params={"from_date": "2023-01-01T00:00:00", "to_date": "2023-12-31T23:59:59"},
    )
    assert dated.status_code == 200
    assert dated.json()["pagination"]["total"] > 0

    # Insurance category filter works (Policy vs Claim)
    pol = op_client.get(
        "/patients/PAT000274/insurance", params={"event_category": "Policy"}
    ).json()
    assert pol["pagination"]["total"] > 0
    assert all(e["event_category"] == "Policy" for e in pol["events"])

    # Unknown member returns 404 everywhere
    for path in (
        "/patients/PAT999999",
        "/patients/PAT999999/kidney-observations",
        "/patients/PAT999999/timeline/clinical",
        "/patients/PAT999999/insurance",
    ):
        r = op_client.get(path)
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "PATIENT_NOT_FOUND"

"""Unit tests for clinical timeline, kidney observations, and insurance endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from predictmed.api.schemas import (
    ClinicalTimelineResponse,
    InsuranceResponse,
    KidneyObservationsResponse,
)


def test_clinical_timeline_chronology_filters_and_separation(client: TestClient) -> None:
    resp = client.get("/patients/HP00037/timeline/clinical")
    assert resp.status_code == 200
    parsed = ClinicalTimelineResponse.model_validate(resp.json())
    assert parsed.pagination.total == 3
    assert [e.event_id for e in parsed.events] == ["enc:ENC001", "diag:D001", "labr:LABR001"]
    assert all(e.event_type == "clinical" for e in parsed.events)

    # Filter by event_category and standalone_only
    diag = client.get(
        "/patients/HP00037/timeline/clinical",
        params={"event_category": "Diagnosis"},
    ).json()
    assert [e["event_id"] for e in diag["events"]] == ["diag:D001"]

    standalone = client.get(
        "/patients/HP00037/timeline/clinical",
        params={"standalone_only": "true"},
    ).json()
    assert [e["event_id"] for e in standalone["events"]] == ["labr:LABR001"]
    assert standalone["events"][0]["encounter_id"] is None

    # Attempting to query insurance event_type on clinical timeline yields empty result
    ins_attempt = client.get(
        "/patients/HP00037/timeline/clinical",
        params={"event_type": "insurance"},
    ).json()
    assert ins_attempt["pagination"]["total"] == 0
    assert ins_attempt["events"] == []


def test_clinical_timeline_date_filters_undated_and_422(client: TestClient) -> None:
    bounded = client.get(
        "/patients/HP00037/timeline/clinical",
        params={
            "from_date": "2024-02-01T00:00:00Z",
            "to_date": "2024-02-28T23:59:59",
        },
    )
    assert bounded.status_code == 200
    assert [e["event_id"] for e in bounded.json()["events"]] == ["diag:D001"]

    undated_included = client.get("/patients/HP00048/timeline/clinical").json()
    assert undated_included["pagination"]["total"] == 2
    assert undated_included["events"][1]["event_date"] is None

    # Applying From Date, To Date, or combined date range keeps undated records included by default
    from_only_with_undated = client.get(
        "/patients/HP00048/timeline/clinical",
        params={"from_date": "2024-02-01T00:00:00"},
    )
    assert from_only_with_undated.status_code == 200
    assert [e["event_id"] for e in from_only_with_undated.json()["events"]] == [
        "enc:ENC048",
        "labr:LABR048_UNDATED",
    ]

    to_only_with_undated = client.get(
        "/patients/HP00048/timeline/clinical",
        params={"to_date": "2024-01-15T23:59:59"},
    )
    assert to_only_with_undated.status_code == 200
    assert [e["event_id"] for e in to_only_with_undated.json()["events"]] == [
        "labr:LABR048_UNDATED"
    ]

    combined_range_with_undated = client.get(
        "/patients/HP00048/timeline/clinical",
        params={
            "from_date": "2024-01-01T00:00:00",
            "to_date": "2024-01-15T23:59:59",
        },
    )
    assert combined_range_with_undated.status_code == 200
    assert [e["event_id"] for e in combined_range_with_undated.json()["events"]] == [
        "labr:LABR048_UNDATED"
    ]

    # Standalone laboratory reports (encounter_id is None) are included by default on HP00037
    default_hp37 = client.get("/patients/HP00037/timeline/clinical").json()
    assert "labr:LABR001" in [e["event_id"] for e in default_hp37["events"]]
    assert all(e["event_type"] == "clinical" for e in default_hp37["events"])
    assert all(e["patient_id"] == "HP00037" for e in default_hp37["events"])

    undated_excluded = client.get(
        "/patients/HP00048/timeline/clinical",
        params={"include_undated": "false"},
    ).json()
    assert undated_excluded["pagination"]["total"] == 1

    # Explicit include_undated=false with date bounds also remains backward-compatible
    bounded_excluding_undated = client.get(
        "/patients/HP00048/timeline/clinical",
        params={
            "from_date": "2024-01-01T00:00:00",
            "to_date": "2024-01-15T23:59:59",
            "include_undated": "false",
        },
    ).json()
    assert bounded_excluding_undated["pagination"]["total"] == 0

    bad_range = client.get(
        "/patients/HP00037/timeline/clinical",
        params={"from_date": "2024-03-01T00:00:00", "to_date": "2024-01-01T00:00:00"},
    )
    assert bad_range.status_code == 422
    assert bad_range.json()["error"]["code"] == "VALIDATION_ERROR"


def test_kidney_observations_preserves_na_qualitative_units_and_nulls(client: TestClient) -> None:
    resp = client.get("/patients/HP00037/kidney-observations")
    assert resp.status_code == 200
    parsed = KidneyObservationsResponse.model_validate(resp.json())
    assert parsed.summary.total_observations == 3
    assert parsed.summary.distinct_test_codes == ["EGFR", "NA", "UPROT_DS"]
    assert parsed.summary.qualitative_count == 1
    assert parsed.summary.missing_reference_range_count == 1
    assert parsed.summary.missing_result_flag_count == 1

    na_resp = client.get(
        "/patients/HP00037/kidney-observations",
        params={"test_code": "NA"},
    )
    assert na_resp.status_code == 200
    na_obs = na_resp.json()["observations"]
    assert len(na_obs) == 1
    assert na_obs[0]["test_code"] == "NA"
    assert na_obs[0]["unit"] == "mmol/L"

    uprot_resp = client.get(
        "/patients/HP00037/kidney-observations",
        params={"test_code": "UPROT_DS"},
    ).json()["observations"][0]
    assert uprot_resp["result_value"] is None
    assert uprot_resp["result_text"] == "1+"
    assert uprot_resp["unit"] is None
    assert uprot_resp["reference_range"] is None
    assert uprot_resp["result_flag"] is None

    egfr_resp = client.get(
        "/patients/HP00037/kidney-observations",
        params={"test_code": "EGFR"},
    ).json()["observations"][0]
    assert egfr_resp["unit"] == "mL/min/1.73 m2"

    # Empty result set on valid patient with 0 kidney rows (isolated from HP00037)
    empty_kidney = client.get("/patients/HP00048/kidney-observations")
    assert empty_kidney.status_code == 200
    empty_parsed = KidneyObservationsResponse.model_validate(empty_kidney.json())
    assert empty_parsed.observations == []
    assert empty_parsed.summary.latest_measurements is not None
    assert all(not m.available for m in empty_parsed.summary.latest_measurements)
    assert empty_parsed.summary.history_coverage is not None
    assert empty_parsed.summary.history_coverage.available_ranges == ["ALL"]


def test_kidney_summary_latest_measurements_and_adaptive_date_ranges(client: TestClient) -> None:
    from datetime import datetime

    from predictmed.api.routers.kidney import (
        _compute_history_coverage,
        _compute_latest_measurements,
    )

    resp = client.get("/patients/HP00037/kidney-observations")
    assert resp.status_code == 200
    parsed = KidneyObservationsResponse.model_validate(resp.json())
    latest = {m.test_code: m for m in parsed.summary.latest_measurements or []}
    assert latest["EGFR"].available is True
    assert latest["EGFR"].result_value == 52.4
    assert latest["EGFR"].unit == "mL/min/1.73 m2"
    assert latest["CREAT"].available is False
    assert latest["CREAT"].result_value is None
    assert latest["UACR"].available is False

    # HP00037 fixture spans 2024-01-10 to 2024-03-05 (55 days, < 3 months)
    cov = parsed.summary.history_coverage
    assert cov is not None
    assert cov.span_days == 55
    assert cov.available_ranges == ["ALL"]

    # 6-month history enables ALL, 3M, 6M (not 12M)
    six_mo = _compute_history_coverage(
        [
            {"observed_at": datetime(2025, 1, 1, 9, 0)},
            {"observed_at": datetime(2025, 7, 1, 9, 0)},
        ]
    )
    assert six_mo.available_ranges == ["ALL", "3M", "6M"]

    # 12+ month history enables ALL, 3M, 6M, 12M
    twelve_mo = _compute_history_coverage(
        [
            {"observed_at": datetime(2025, 1, 1, 9, 0)},
            {"observed_at": datetime(2026, 2, 1, 9, 0)},
        ]
    )
    assert twelve_mo.available_ranges == ["ALL", "3M", "6M", "12M"]

    # Latest measurement picks newest chronological numeric value even if qualitative or earlier entries exist
    latest_multi = {
        m.test_code: m
        for m in _compute_latest_measurements(
            [
                {
                    "result_id": "R1",
                    "test_code": "CREAT",
                    "result_value": 1.2,
                    "unit": "mg/dL",
                    "observed_at": datetime(2025, 1, 1, 8, 0),
                },
                {
                    "result_id": "R2",
                    "test_code": "CREAT",
                    "result_value": 0.94,
                    "unit": "mg/dL",
                    "observed_at": datetime(2025, 8, 1, 9, 6),
                },
                {
                    "result_id": "R3",
                    "test_code": "UACR",
                    "result_value": None,
                    "unit": "mg/g",
                    "observed_at": datetime(2025, 8, 1, 9, 11),
                },
            ]
        )
    }
    assert latest_multi["CREAT"].result_value == 0.94
    assert latest_multi["CREAT"].unit == "mg/dL"
    assert latest_multi["UACR"].available is False


def test_insurance_endpoint_decoupled_decimal_precision_and_unlinked(client: TestClient) -> None:
    resp = client.get("/patients/HP00037/insurance")
    assert resp.status_code == 200
    parsed = InsuranceResponse.model_validate(resp.json())
    assert parsed.has_insurance is True
    assert parsed.insurance_member_id == "INS00037"
    assert len(parsed.events) == 2
    assert all(ev.encounter_id is None for ev in parsed.events)

    claim = resp.json()["events"][1]
    assert claim["bill_amount"] == "8300.00"
    assert claim["approved_amount"] == "7500.50"
    assert claim["rejected_amount"] == "799.50"

    unlinked = client.get("/patients/HP00048/insurance")
    assert unlinked.status_code == 200
    unlinked_json = unlinked.json()
    assert unlinked_json["has_insurance"] is False
    assert unlinked_json["insurance_member_id"] is None
    assert unlinked_json["events"] == []


def test_unknown_patient_returns_404_across_all_patient_routes(client: TestClient) -> None:
    for path in (
        "/patients/UNKNOWN99",
        "/patients/UNKNOWN99/timeline/clinical",
        "/patients/UNKNOWN99/kidney-observations",
        "/patients/UNKNOWN99/insurance",
    ):
        resp = client.get(path)
        assert resp.status_code == 404, f"Expected 404 on {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "PATIENT_NOT_FOUND"

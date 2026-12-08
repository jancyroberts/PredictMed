"""Tests for unified timeline schema, builder, and kidney helper (Phase 3)."""

from __future__ import annotations

import csv
import shutil
from datetime import datetime

import pytest
from pydantic import ValidationError

from predictmed.data.loader import DEFAULT_DATASET_DIR, load_predictmed_dataset
from predictmed.timeline.builder import (
    _temporal_sort_key,
    build_all_patient_timelines,
    build_patient_timeline,
)
from predictmed.timeline.kidney import (
    extract_all_kidney_observations,
    extract_kidney_observations,
)
from predictmed.timeline.schema import (
    CLINICAL_CATEGORIES,
    INSURANCE_CATEGORIES,
    TimelineEvent,
)


@pytest.fixture(scope="module")
def real_dataset():
    return load_predictmed_dataset(DEFAULT_DATASET_DIR)


@pytest.fixture(scope="module")
def all_timelines(real_dataset):
    return build_all_patient_timelines(real_dataset)


def test_all_20_selected_patients_represented(real_dataset, all_timelines):
    assert len(all_timelines) == 20
    expected_ids = set(real_dataset.patients["patient_id"].tolist())
    assert set(all_timelines.keys()) == expected_ids


def test_timeline_events_are_chronologically_ordered(all_timelines):
    for pid, timeline in all_timelines.items():
        clinical_keys = [_temporal_sort_key(ev) for ev in timeline.clinical_events]
        assert clinical_keys == sorted(clinical_keys), f"Clinical order broken for {pid}"
        assert all(ev.event_date is not None for ev in timeline.clinical_events)

        insurance_keys = [_temporal_sort_key(ev) for ev in timeline.insurance_events]
        assert insurance_keys == sorted(insurance_keys), f"Insurance order broken for {pid}"
        assert all(ev.event_date is not None for ev in timeline.insurance_events)


def test_standalone_lab_reports_retained(all_timelines):
    expected_standalone = {
        "HP00007": {"LABR00083", "LABR00084"},
        "HP00048": {"LABR00645", "LABR00646"},
        "HP00054": {"LABR00720", "LABR00721"},
    }
    for pid, expected_rep_ids in expected_standalone.items():
        timeline = all_timelines[pid]
        standalone_reports = {
            ev.source_record_id
            for ev in timeline.clinical_events
            if ev.event_category == "Laboratory Report" and ev.encounter_id is None
        }
        assert expected_rep_ids.issubset(standalone_reports)

        child_results = [
            ev
            for ev in timeline.clinical_events
            if ev.event_category == "Laboratory Result"
            and ev.structured_data["lab_report_id"] in expected_rep_ids
        ]
        assert len(child_results) > 0
        assert all(ev.encounter_id is None for ev in child_results)


def test_qualitative_urine_protein_results_preserved(all_timelines):
    qualitative_events = [
        ev
        for timeline in all_timelines.values()
        for ev in timeline.clinical_events
        if ev.event_category == "Laboratory Result"
        and ev.structured_data.get("test_code") == "UPROT_DS"
    ]
    assert len(qualitative_events) == 61
    for ev in qualitative_events:
        assert ev.structured_data["result_value"] is None
        assert ev.structured_data["unit"] is None
        assert ev.structured_data["result_text"] in {"1+", "2+", "3+", "Trace", "Negative"}
        assert ev.original_values["result_value"] is None
        assert ev.original_values["unit"] is None


def test_null_values_remain_null_not_zero_or_normal(all_timelines):
    # Unlinked patient HP00018 must retain null insurance fields
    hp18 = all_timelines["HP00018"]
    assert hp18.demographics["insurance_member_id"] is None
    assert hp18.demographics["insurance_provider"] is None
    assert hp18.demographics["policy_number"] is None
    assert hp18.insurance_events == []

    # Patients HP00040 and HP00048 have 0 diagnoses and 0 prescriptions
    for pid in ("HP00040", "HP00048"):
        tl = all_timelines[pid]
        assert not any(ev.event_category == "Diagnosis" for ev in tl.clinical_events)
        assert not any(ev.event_category == "Prescription" for ev in tl.clinical_events)

    # Missing vitals (respiratory_rate, etc.) and missing lab reference_range must stay None
    all_vitals = [
        ev
        for tl in all_timelines.values()
        for ev in tl.clinical_events
        if ev.event_category == "Vital"
    ]
    assert any(ev.structured_data["respiratory_rate"] is None for ev in all_vitals)

    ualb_events = [
        ev
        for tl in all_timelines.values()
        for ev in tl.clinical_events
        if ev.event_category == "Laboratory Result"
        and ev.structured_data.get("test_code") == "UALB"
    ]
    assert len(ualb_events) == 110
    assert all(ev.structured_data["reference_range"] is None for ev in ualb_events)
    assert all(ev.structured_data["result_flag"] is None for ev in ualb_events)


def test_insurance_events_not_misclassified_as_clinical(all_timelines):
    for tl in all_timelines.values():
        for ev in tl.clinical_events:
            assert ev.event_type == "clinical"
            assert ev.event_category in CLINICAL_CATEGORIES
        for ev in tl.insurance_events:
            assert ev.event_type == "insurance"
            assert ev.event_category in INSURANCE_CATEGORIES
            assert ev.encounter_id is None

    # Schema must reject mismatched event_type/category and unknown categories
    with pytest.raises(ValidationError):
        TimelineEvent(
            event_id="bad-1",
            patient_id="HP00007",
            event_type="clinical",
            event_category="Claim",
            source_table="insurance_claims",
            source_record_id="CLM00001",
            title="Misclassified claim",
        )

    with pytest.raises(ValidationError):
        TimelineEvent(
            event_id="bad-2",
            patient_id="HP00007",
            event_type="clinical",
            event_category="UnknownCategory",
            source_table="encounters",
            source_record_id="ENC00001",
            title="Unknown category",
        )


def test_suspected_and_ruled_out_diagnoses_distinguishable(all_timelines):
    hp37_dx = [
        ev
        for ev in all_timelines["HP00037"].clinical_events
        if ev.event_category == "Diagnosis"
    ]
    statuses = [ev.structured_data["diagnosis_status"] for ev in hp37_dx]
    assert "Confirmed" in statuses
    assert "Suspected" in statuses
    assert "Ruled Out" in statuses

    n18_statuses = [
        ev.structured_data["diagnosis_status"]
        for ev in hp37_dx
        if ev.structured_data["diagnosis_code"] == "N18.9"
    ]
    assert n18_statuses == ["Suspected", "Ruled Out"]

    # Non-monotonic CKD stage coding must be preserved verbatim (HP00013: G2 -> G3a -> G2)
    hp13_stages = [
        ev.structured_data["ckd_stage"]
        for ev in all_timelines["HP00013"].clinical_events
        if ev.event_category == "Diagnosis" and ev.structured_data["ckd_stage"] is not None
    ]
    assert hp13_stages == ["G2", "G3a", "G2"]


def test_missing_dates_retained_separately(tmp_path):
    shutil.copytree(DEFAULT_DATASET_DIR, tmp_path / "data")
    # Blank out one diagnosis_date for HP00007 in the temporary copy only
    dx_csv = tmp_path / "data" / "diagnoses.csv"
    with dx_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)
    target_dx_id = None
    for row in rows:
        if row["patient_id"] == "HP00007":
            target_dx_id = row["diagnosis_id"]
            row["diagnosis_date"] = ""
            break
    assert target_dx_id is not None
    with dx_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    dataset = load_predictmed_dataset(tmp_path / "data")
    tl = build_patient_timeline("HP00007", dataset)

    assert len(tl.undated_events) == 1
    assert tl.undated_events[0].source_record_id == target_dx_id
    assert tl.undated_events[0].event_date is None
    assert all(ev.event_date is not None for ev in tl.clinical_events)
    assert target_dx_id in tl.source_traceability["diagnoses"]


def test_source_record_ids_are_traceable(real_dataset, all_timelines):
    total_events = 0
    for pid, tl in all_timelines.items():
        all_evs = [*tl.clinical_events, *tl.insurance_events, *tl.undated_events]
        total_events += len(all_evs)
        assert tl.source_traceability["patients"] == [pid]
        for ev in all_evs:
            assert ev.source_record_id in tl.source_traceability[ev.source_table]

    # Exact dataset row reconciliation across all 20 patients:
    # encounters(156) + diagnoses(64) + vitals(156) + lab_reports(284) + lab_results(2294)
    # + prescriptions(412) + insurance_members(15) + insurance_policies(49) + insurance_claims(16) = 3446
    assert total_events == (
        len(real_dataset.encounters)
        + len(real_dataset.diagnoses)
        + len(real_dataset.vitals)
        + len(real_dataset.lab_reports)
        + len(real_dataset.lab_results)
        + len(real_dataset.prescriptions)
        + len(real_dataset.insurance_members)
        + len(real_dataset.insurance_policies)
        + len(real_dataset.insurance_claims)
    )


def test_kidney_observations_and_incompatible_unit_flagging(all_timelines):
    reports = extract_all_kidney_observations(all_timelines)
    assert len(reports) == 20

    # Preserves eGFR verbatim unit 'mL/min/1.73 m2' and literal 'NA' Sodium code
    hp07 = reports["HP00007"]
    assert hp07.units_by_test["EGFR"] == ["mL/min/1.73 m2"]
    assert hp07.units_by_test["NA"] == ["mmol/L"]
    assert len(hp07.observations_by_test["EGFR"]) == 7

    # Incompatible units for same test_code must be flagged, not silently combined
    synthetic_tl = all_timelines["HP00007"].model_copy(deep=True)
    extra_ev = TimelineEvent(
        event_id="labres:TEST-UNIT-CONFLICT",
        patient_id="HP00007",
        event_type="clinical",
        event_category="Laboratory Result",
        event_date=datetime(2026, 11, 5, 9, 0, 0),
        source_table="lab_results",
        source_record_id="TEST-UNIT-CONFLICT",
        encounter_id=None,
        title="Serum Creatinine (CREAT): 120.0 umol/L",
        description="Unit mismatch test",
        structured_data={
            "result_id": "TEST-UNIT-CONFLICT",
            "lab_report_id": "LABR00001",
            "test_code": "CREAT",
            "test_name": "Serum Creatinine",
            "result_value": 120.0,
            "result_text": None,
            "unit": "umol/L",
            "reference_range": None,
            "result_flag": None,
            "test_method": None,
            "collection_datetime": "2026-11-05 09:00:00",
        },
        original_values={"unit": "umol/L"},
    )
    synthetic_tl.clinical_events.append(extra_ev)
    report = extract_kidney_observations(synthetic_tl)
    assert report.units_by_test["CREAT"] == ["mg/dL", "umol/L"]
    assert any("Incompatible or mixed units" in w and "CREAT" in w for w in report.unit_warnings)

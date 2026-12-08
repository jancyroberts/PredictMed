"""Longitudinal patient timeline transformation engine for PredictMed."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd

from predictmed.data.loader import DatasetBundle
from predictmed.timeline.schema import PatientTimeline, TimelineEvent


logger = logging.getLogger(__name__)


def _clean_value(val: Any) -> str | None:
    if val is None or pd.isna(val):
        return None
    return str(val)


def _clean_float(val: Any) -> float | None:
    cleaned = _clean_value(val)
    if cleaned is None:
        return None
    return float(cleaned)


def _row_original_values(row: pd.Series) -> dict[str, Any]:
    return {col: _clean_value(row[col]) for col in row.index}


def _temporal_sort_key(event: TimelineEvent) -> tuple[datetime, str, str]:
    ev_date = event.event_date
    assert ev_date is not None
    if isinstance(ev_date, datetime):
        dt = ev_date
    else:
        dt = datetime(ev_date.year, ev_date.month, ev_date.day)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return (dt, event.event_category, event.source_record_id)


def _undated_sort_key(event: TimelineEvent) -> tuple[str, str]:
    return (event.event_category, event.source_record_id)


def _build_encounter_events(
    dataset: DatasetBundle,
    patient_id: str,
) -> list[TimelineEvent]:
    df = dataset.encounters
    dates = dataset.parsed_dates["encounters"]
    events: list[TimelineEvent] = []

    mask = df["patient_id"] == patient_id
    for idx in df.index[mask]:
        row = df.loc[idx]
        orig = _row_original_values(row)
        enc_id = orig["encounter_id"]
        enc_type = orig["encounter_type"] or "Encounter"
        dept = orig["department"] or "Unknown department"
        visit_reason = orig["visit_reason"] or ""

        events.append(
            TimelineEvent(
                event_id=f"enc:{enc_id}",
                patient_id=patient_id,
                event_type="clinical",
                event_category="Encounter",
                event_date=dates["encounter_date"][idx],
                source_table="encounters",
                source_record_id=enc_id,
                encounter_id=enc_id,
                title=f"{enc_type} encounter ({dept})",
                description=visit_reason,
                structured_data={
                    "encounter_type": orig["encounter_type"],
                    "department": orig["department"],
                    "doctor_id": orig["doctor_id"],
                    "visit_reason": orig["visit_reason"],
                    "clinical_notes": orig["clinical_notes"],
                    "encounter_date": orig["encounter_date"],
                    "discharge_date": orig["discharge_date"],
                    "date_precision": "datetime",
                },
                original_values=orig,
            )
        )
    return events


def _build_diagnosis_events(
    dataset: DatasetBundle,
    patient_id: str,
) -> list[TimelineEvent]:
    df = dataset.diagnoses
    dates = dataset.parsed_dates["diagnoses"]
    events: list[TimelineEvent] = []

    mask = df["patient_id"] == patient_id
    for idx in df.index[mask]:
        row = df.loc[idx]
        orig = _row_original_values(row)
        dx_id = orig["diagnosis_id"]
        dx_status = orig["diagnosis_status"] or "Unspecified"
        dx_code = orig["diagnosis_code"] or ""
        dx_name = orig["diagnosis_name"] or "Diagnosis"

        events.append(
            TimelineEvent(
                event_id=f"dx:{dx_id}",
                patient_id=patient_id,
                event_type="clinical",
                event_category="Diagnosis",
                event_date=dates["diagnosis_date"][idx],
                source_table="diagnoses",
                source_record_id=dx_id,
                encounter_id=orig["encounter_id"],
                title=f"[{dx_status}] {dx_code} - {dx_name}".strip(),
                description=orig["notes"] or "",
                structured_data={
                    "diagnosis_code": orig["diagnosis_code"],
                    "diagnosis_name": orig["diagnosis_name"],
                    "diagnosis_status": orig["diagnosis_status"],
                    "diagnosis_date": orig["diagnosis_date"],
                    "ckd_stage": orig["ckd_stage"],
                    "diabetes_type": orig["diabetes_type"],
                    "source_type": orig["source_type"],
                    "notes": orig["notes"],
                    "date_precision": "date",
                },
                original_values=orig,
            )
        )
    return events


def _build_vital_events(
    dataset: DatasetBundle,
    patient_id: str,
) -> list[TimelineEvent]:
    df = dataset.vitals
    dates = dataset.parsed_dates["vitals"]
    events: list[TimelineEvent] = []

    mask = df["patient_id"] == patient_id
    for idx in df.index[mask]:
        row = df.loc[idx]
        orig = _row_original_values(row)
        vit_id = orig["vital_id"]

        sbp = _clean_float(row["systolic_bp"])
        dbp = _clean_float(row["diastolic_bp"])
        hr = _clean_float(row["heart_rate"])
        bp_text = (
            f"BP {orig['systolic_bp']}/{orig['diastolic_bp']} mmHg"
            if sbp is not None and dbp is not None
            else "Vitals recorded"
        )

        events.append(
            TimelineEvent(
                event_id=f"vit:{vit_id}",
                patient_id=patient_id,
                event_type="clinical",
                event_category="Vital",
                event_date=dates["measured_at"][idx],
                source_table="vitals",
                source_record_id=vit_id,
                encounter_id=orig["encounter_id"],
                title=f"Vitals ({bp_text})",
                description=f"Heart rate: {orig['heart_rate']} bpm" if hr is not None else "",
                structured_data={
                    "measured_at": orig["measured_at"],
                    "systolic_bp": sbp,
                    "diastolic_bp": dbp,
                    "heart_rate": hr,
                    "respiratory_rate": _clean_float(row["respiratory_rate"]),
                    "temperature": _clean_float(row["temperature"]),
                    "spo2": _clean_float(row["spo2"]),
                    "height_cm": _clean_float(row["height_cm"]),
                    "weight_kg": _clean_float(row["weight_kg"]),
                    "bmi": _clean_float(row["bmi"]),
                    "date_precision": "datetime",
                },
                original_values=orig,
            )
        )
    return events


def _build_lab_report_and_result_events(
    dataset: DatasetBundle,
    patient_id: str,
) -> tuple[list[TimelineEvent], list[str]]:
    reports_df = dataset.lab_reports
    report_dates = dataset.parsed_dates["lab_reports"]
    results_df = dataset.lab_results

    events: list[TimelineEvent] = []
    report_meta: dict[str, dict[str, Any]] = {}
    standalone_report_ids: list[str] = []

    rep_mask = reports_df["patient_id"] == patient_id
    for idx in reports_df.index[rep_mask]:
        row = reports_df.loc[idx]
        orig = _row_original_values(row)
        rep_id = orig["lab_report_id"]
        enc_id = orig["encounter_id"]
        collection_dt = report_dates["collection_datetime"][idx]

        if enc_id is None:
            standalone_report_ids.append(rep_id)

        report_meta[rep_id] = {
            "encounter_id": enc_id,
            "collection_dt": collection_dt,
            "collection_raw": orig["collection_datetime"],
            "received_raw": orig["received_datetime"],
            "report_raw": orig["report_datetime"],
            "specimen_type": orig["specimen_type"],
            "report_status": orig["report_status"],
        }

        specimen = orig["specimen_type"] or "Specimen"
        status = orig["report_status"] or "Unknown"
        events.append(
            TimelineEvent(
                event_id=f"labrep:{rep_id}",
                patient_id=patient_id,
                event_type="clinical",
                event_category="Laboratory Report",
                event_date=collection_dt,
                source_table="lab_reports",
                source_record_id=rep_id,
                encounter_id=enc_id,
                title=f"Lab Report ({specimen}, {status})",
                description=f"Order {orig['lab_order_id']} / Sample {orig['sample_id']}",
                structured_data={
                    "lab_report_id": rep_id,
                    "lab_order_id": orig["lab_order_id"],
                    "sample_id": orig["sample_id"],
                    "laboratory_name": orig["laboratory_name"],
                    "referring_doctor": orig["referring_doctor"],
                    "specimen_type": orig["specimen_type"],
                    "collection_datetime": orig["collection_datetime"],
                    "received_datetime": orig["received_datetime"],
                    "report_datetime": orig["report_datetime"],
                    "report_status": orig["report_status"],
                    "standalone_report": enc_id is None,
                    "date_precision": "datetime",
                },
                original_values=orig,
            )
        )

    if report_meta:
        res_mask = results_df["lab_report_id"].isin(report_meta.keys())
        for idx in results_df.index[res_mask]:
            row = results_df.loc[idx]
            orig = _row_original_values(row)
            res_id = orig["result_id"]
            rep_id = orig["lab_report_id"]
            parent = report_meta[rep_id]

            num_val = _clean_float(row["result_value"])
            text_val = orig["result_text"]
            unit = orig["unit"]
            test_code = orig["test_code"]
            test_name = orig["test_name"] or "Lab Test"

            if num_val is not None:
                val_summary = f"{orig['result_value']} {unit}".strip() if unit else str(orig["result_value"])
            elif text_val is not None:
                val_summary = text_val
            else:
                val_summary = "Missing result"

            events.append(
                TimelineEvent(
                    event_id=f"labres:{res_id}",
                    patient_id=patient_id,
                    event_type="clinical",
                    event_category="Laboratory Result",
                    event_date=parent["collection_dt"],
                    source_table="lab_results",
                    source_record_id=res_id,
                    encounter_id=parent["encounter_id"],
                    title=f"{test_name} ({test_code}): {val_summary}",
                    description=f"Report {rep_id}; flag={orig['result_flag']}",
                    structured_data={
                        "result_id": res_id,
                        "lab_report_id": rep_id,
                        "test_code": test_code,
                        "test_name": test_name,
                        "result_value": num_val,
                        "result_text": text_val,
                        "unit": unit,
                        "reference_range": orig["reference_range"],
                        "result_flag": orig["result_flag"],
                        "test_method": orig["test_method"],
                        "specimen_type": parent["specimen_type"],
                        "collection_datetime": parent["collection_raw"],
                        "received_datetime": parent["received_raw"],
                        "report_datetime": parent["report_raw"],
                        "date_precision": "datetime",
                    },
                    original_values={
                        **orig,
                        "collection_datetime": parent["collection_raw"],
                    },
                )
            )

    return events, standalone_report_ids


def _build_prescription_events(
    dataset: DatasetBundle,
    patient_id: str,
) -> list[TimelineEvent]:
    df = dataset.prescriptions
    dates = dataset.parsed_dates["prescriptions"]
    events: list[TimelineEvent] = []

    mask = df["patient_id"] == patient_id
    for idx in df.index[mask]:
        row = df.loc[idx]
        orig = _row_original_values(row)
        rx_id = orig["prescription_id"]
        med_name = orig["medication_name"] or "Medication"
        dosage = orig["dosage"] or ""
        status = orig["medication_status"] or ""

        events.append(
            TimelineEvent(
                event_id=f"rx:{rx_id}",
                patient_id=patient_id,
                event_type="clinical",
                event_category="Prescription",
                event_date=dates["prescription_date"][idx],
                source_table="prescriptions",
                source_record_id=rx_id,
                encounter_id=orig["encounter_id"],
                title=f"{med_name} {dosage}".strip(),
                description=f"{orig['frequency']} ({orig['route']}, {orig['duration']}) - {status}",
                structured_data={
                    "prescription_date": orig["prescription_date"],
                    "doctor_id": orig["doctor_id"],
                    "medication_name": orig["medication_name"],
                    "dosage": orig["dosage"],
                    "frequency": orig["frequency"],
                    "route": orig["route"],
                    "duration": orig["duration"],
                    "medication_status": orig["medication_status"],
                    "date_precision": "date",
                },
                original_values=orig,
            )
        )
    return events


def _build_insurance_events(
    dataset: DatasetBundle,
    patient_id: str,
    insurance_member_id: str | None,
) -> list[TimelineEvent]:
    if insurance_member_id is None:
        return []

    events: list[TimelineEvent] = []

    mem_df = dataset.insurance_members
    mem_dates = dataset.parsed_dates["insurance_members"]
    for idx in mem_df.index[mem_df["insurance_member_id"] == insurance_member_id]:
        row = mem_df.loc[idx]
        orig = _row_original_values(row)
        mem_id = orig["insurance_member_id"]
        events.append(
            TimelineEvent(
                event_id=f"insmem:{mem_id}",
                patient_id=patient_id,
                event_type="insurance",
                event_category="Insurance Membership",
                event_date=mem_dates["enrollment_date"][idx],
                source_table="insurance_members",
                source_record_id=mem_id,
                encounter_id=None,
                title=f"Insurance Membership Enrolled ({mem_id})",
                description=f"Pre-existing disclosure: {orig['pre_existing_disease_disclosure']}",
                structured_data={
                    "insurance_member_id": mem_id,
                    "enrollment_date": orig["enrollment_date"],
                    "pre_existing_disease_disclosure": orig["pre_existing_disease_disclosure"],
                    "date_precision": "date",
                },
                original_values=orig,
            )
        )

    pol_df = dataset.insurance_policies
    pol_dates = dataset.parsed_dates["insurance_policies"]
    for idx in pol_df.index[pol_df["insurance_member_id"] == insurance_member_id]:
        row = pol_df.loc[idx]
        orig = _row_original_values(row)
        pol_id = orig["policy_id"]
        events.append(
            TimelineEvent(
                event_id=f"pol:{pol_id}",
                patient_id=patient_id,
                event_type="insurance",
                event_category="Policy",
                event_date=pol_dates["policy_start_date"][idx],
                source_table="insurance_policies",
                source_record_id=pol_id,
                encounter_id=None,
                title=f"{orig['policy_type']} Policy ({pol_id}, {orig['policy_status']})",
                description=f"Coverage {orig['policy_start_date']} to {orig['policy_end_date']}",
                structured_data={
                    "policy_id": pol_id,
                    "insurance_member_id": orig["insurance_member_id"],
                    "policy_type": orig["policy_type"],
                    "policy_start_date": orig["policy_start_date"],
                    "policy_end_date": orig["policy_end_date"],
                    "sum_insured": _clean_float(row["sum_insured"]),
                    "premium_amount": _clean_float(row["premium_amount"]),
                    "policy_status": orig["policy_status"],
                    "currency": "INR",
                    "date_precision": "date",
                },
                original_values=orig,
            )
        )

    clm_df = dataset.insurance_claims
    clm_dates = dataset.parsed_dates["insurance_claims"]
    for idx in clm_df.index[clm_df["insurance_member_id"] == insurance_member_id]:
        row = clm_df.loc[idx]
        orig = _row_original_values(row)
        clm_id = orig["claim_id"]
        events.append(
            TimelineEvent(
                event_id=f"clm:{clm_id}",
                patient_id=patient_id,
                event_type="insurance",
                event_category="Claim",
                event_date=clm_dates["claim_submission_date"][idx],
                source_table="insurance_claims",
                source_record_id=clm_id,
                encounter_id=None,
                title=f"{orig['claim_type']} Claim {clm_id} ({orig['claim_status']})",
                description=f"{orig['diagnosis_code']} - {orig['treatment_description']}",
                structured_data={
                    "claim_id": clm_id,
                    "insurance_member_id": orig["insurance_member_id"],
                    "policy_id": orig["policy_id"],
                    "claim_submission_date": orig["claim_submission_date"],
                    "hospital_name": orig["hospital_name"],
                    "hospital_id": orig["hospital_id"],
                    "admission_date": orig["admission_date"],
                    "discharge_date": orig["discharge_date"],
                    "claim_type": orig["claim_type"],
                    "diagnosis_code": orig["diagnosis_code"],
                    "diagnosis_description": orig["diagnosis_description"],
                    "procedure_code": orig["procedure_code"],
                    "treatment_description": orig["treatment_description"],
                    "bill_amount": _clean_float(row["bill_amount"]),
                    "approved_amount": _clean_float(row["approved_amount"]),
                    "rejected_amount": _clean_float(row["rejected_amount"]),
                    "claim_status": orig["claim_status"],
                    "settlement_date": orig["settlement_date"],
                    "supporting_document_reference": orig["supporting_document_reference"],
                    "currency": "INR",
                    "date_precision": "date",
                },
                original_values=orig,
            )
        )

    return events


def build_patient_timeline(
    patient_id: str,
    dataset: DatasetBundle,
) -> PatientTimeline:
    """Build a unified, chronologically ordered timeline for one patient."""
    patients_df = dataset.patients
    matches = patients_df.index[patients_df["patient_id"] == patient_id]
    if len(matches) == 0:
        raise KeyError(f"Patient ID {patient_id!r} not found in patients table")

    patient_row = patients_df.loc[matches[0]]
    demographics = _row_original_values(patient_row)
    insurance_member_id = demographics["insurance_member_id"]

    lab_events, standalone_report_ids = _build_lab_report_and_result_events(
        dataset, patient_id
    )
    all_clinical = (
        _build_encounter_events(dataset, patient_id)
        + _build_diagnosis_events(dataset, patient_id)
        + _build_vital_events(dataset, patient_id)
        + lab_events
        + _build_prescription_events(dataset, patient_id)
    )
    all_insurance = _build_insurance_events(
        dataset, patient_id, insurance_member_id
    )

    clinical_dated = sorted(
        (ev for ev in all_clinical if ev.event_date is not None),
        key=_temporal_sort_key,
    )
    insurance_dated = sorted(
        (ev for ev in all_insurance if ev.event_date is not None),
        key=_temporal_sort_key,
    )
    undated = sorted(
        (ev for ev in (*all_clinical, *all_insurance) if ev.event_date is None),
        key=_undated_sort_key,
    )

    warnings: list[str] = []
    if insurance_member_id is None:
        warnings.append("Patient has no linked insurance_member_id.")
    if not any(ev.event_category == "Diagnosis" for ev in all_clinical):
        warnings.append("No diagnosis records present for this patient.")
    if not any(ev.event_category == "Prescription" for ev in all_clinical):
        warnings.append("No prescription records present for this patient.")
    if standalone_report_ids:
        warnings.append(
            f"Retained {len(standalone_report_ids)} standalone lab report(s) with null encounter_id: "
            f"{standalone_report_ids}"
        )
    if undated:
        warnings.append(
            f"Retained {len(undated)} undated event(s) in separate undated_events list."
        )

    qualitative_count = sum(
        1
        for ev in all_clinical
        if ev.event_category == "Laboratory Result"
        and ev.structured_data.get("result_value") is None
        and ev.structured_data.get("result_text") is not None
    )
    if qualitative_count:
        warnings.append(
            f"Preserved {qualitative_count} qualitative laboratory result(s) without numeric values."
        )

    all_events_for_trace = [*clinical_dated, *insurance_dated, *undated]
    traceability: dict[str, list[str]] = defaultdict(list)
    traceability["patients"].append(patient_id)
    for ev in all_events_for_trace:
        traceability[ev.source_table].append(ev.source_record_id)

    relevant_ids = {patient_id}
    for ids in traceability.values():
        relevant_ids.update(ids)
    for issue in dataset.date_issues:
        if issue.record_id in relevant_ids or (
            issue.table_name == "patients" and issue.record_id == patient_id
        ):
            warnings.append(
                f"Date validation issue in {issue.table_name}.{issue.column_name} "
                f"(record={issue.record_id}): {issue.reason}"
            )

    logger.debug(
        "Built timeline patient_id=%s clinical=%d insurance=%d undated=%d",
        patient_id,
        len(clinical_dated),
        len(insurance_dated),
        len(undated),
    )

    return PatientTimeline(
        patient_id=patient_id,
        demographics=demographics,
        clinical_events=clinical_dated,
        insurance_events=insurance_dated,
        undated_events=undated,
        data_quality_warnings=warnings,
        source_traceability=dict(traceability),
    )


def build_all_patient_timelines(dataset: DatasetBundle) -> dict[str, PatientTimeline]:
    """Build longitudinal timelines for every patient present in dataset.patients."""
    timelines: dict[str, PatientTimeline] = {}
    for patient_id in dataset.patients["patient_id"].tolist():
        if pd.isna(patient_id):
            continue
        pid = str(patient_id)
        timelines[pid] = build_patient_timeline(pid, dataset)
    return timelines

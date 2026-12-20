"""Export verified Phase 3 patient timelines and kidney observations to JSONL."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from predictmed.data.loader import DEFAULT_DATASET_DIR, TABLE_SPECS, DatasetBundle, load_predictmed_dataset
from predictmed.features.generator import generate_all_patient_features
from predictmed.features.units import normalize_unit_text
from predictmed.timeline.builder import _temporal_sort_key, build_all_patient_timelines
from predictmed.timeline.kidney import extract_all_kidney_observations
from predictmed.timeline.schema import PatientTimeline, TimelineEvent


def _build_row_number_lookup(dataset: DatasetBundle) -> dict[tuple[str, str], int]:
    """Map (table_name, primary_key_value) -> 1-based CSV data row number."""
    lookup: dict[tuple[str, str], int] = {}
    for table_name, spec in TABLE_SPECS.items():
        df = dataset.tables[table_name]
        pk_col = spec.primary_key
        for idx, pk_val in enumerate(df[pk_col].tolist()):
            if not pd.isna(pk_val):
                lookup[(table_name, str(pk_val))] = idx + 1
    return lookup


def _format_event_date_iso(ev_date: datetime | date | None) -> str | None:
    if ev_date is None:
        return None
    if isinstance(ev_date, datetime):
        return ev_date.strftime("%Y-%m-%d %H:%M:%S")
    return f"{ev_date.isoformat()} 00:00:00"


def _extract_raw_date_string(ev: TimelineEvent) -> str | None:
    orig = ev.original_values
    if ev.source_table == "encounters":
        return orig.get("encounter_date")
    if ev.source_table == "diagnoses":
        return orig.get("diagnosis_date")
    if ev.source_table == "vitals":
        return orig.get("measured_at")
    if ev.source_table in ("lab_reports", "lab_results"):
        return orig.get("collection_datetime")
    if ev.source_table == "prescriptions":
        return orig.get("prescription_date")
    if ev.source_table == "insurance_members":
        return orig.get("enrollment_date")
    if ev.source_table == "insurance_policies":
        return orig.get("policy_start_date")
    if ev.source_table == "insurance_claims":
        return orig.get("claim_submission_date")
    return None


def _serialize_decimal_str(val: Any) -> str | None:
    if val is None:
        return None
    return f"{float(val):.2f}"


def _normalize_unit(unit: str | None) -> str | None:
    return normalize_unit_text(unit)


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for rec in records:
            handle.write(json.dumps(rec, ensure_ascii=False) + "\n")


def export_phase3_to_jsonl(
    output_dir: str | Path,
    *,
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
    ingestion_source: str = "phase3_batch",
) -> dict[str, int]:
    """Build all Phase 3 timelines and write deterministic JSONL files for Spark."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    dataset = load_predictmed_dataset(dataset_dir)
    timelines: dict[str, PatientTimeline] = build_all_patient_timelines(dataset)
    kidney_reports = extract_all_kidney_observations(timelines)
    row_numbers = _build_row_number_lookup(dataset)

    patient_rows: list[dict[str, Any]] = []
    clinical_rows: list[dict[str, Any]] = []
    insurance_rows: list[dict[str, Any]] = []
    kidney_rows: list[dict[str, Any]] = []

    for pid, tl in timelines.items():
        demo = tl.demographics
        dated_all = sorted(
            (*tl.clinical_events, *tl.insurance_events),
            key=_temporal_sort_key,
        )
        first_dt = _format_event_date_iso(dated_all[0].event_date) if dated_all else None
        last_dt = _format_event_date_iso(dated_all[-1].event_date) if dated_all else None

        patient_rows.append(
            {
                "patient_id": pid,
                "insurance_member_id": demo.get("insurance_member_id"),
                "patient_name": demo.get("patient_name"),
                "date_of_birth": demo.get("date_of_birth"),
                "gender": demo.get("gender"),
                "phone_number": demo.get("phone_number"),
                "address": demo.get("address"),
                "blood_group": demo.get("blood_group"),
                "registration_date": demo.get("registration_date"),
                "insurance_provider": demo.get("insurance_provider"),
                "policy_number": demo.get("policy_number"),
                "clinical_event_count": len(tl.clinical_events),
                "insurance_event_count": len(tl.insurance_events),
                "undated_event_count": len(tl.undated_events),
                "first_event_date": first_dt,
                "last_event_date": last_dt,
                "data_quality_warnings": tl.data_quality_warnings,
                "source_traceability_json": json.dumps(tl.source_traceability, sort_keys=True),
                "source_file": TABLE_SPECS["patients"].filename,
                "source_row_number": row_numbers.get(("patients", pid)),
            }
        )

        for ev in (*tl.clinical_events, *[u for u in tl.undated_events if u.event_type == "clinical"]):
            source_file = TABLE_SPECS[ev.source_table].filename
            row_num = row_numbers.get((ev.source_table, ev.source_record_id))
            clinical_rows.append(
                {
                    "event_id": ev.event_id,
                    "patient_id": ev.patient_id,
                    "event_type": ev.event_type,
                    "event_category": ev.event_category,
                    "event_date": _format_event_date_iso(ev.event_date),
                    "event_date_raw": _extract_raw_date_string(ev),
                    "date_precision": str(ev.structured_data.get("date_precision", "datetime")),
                    "source_table": ev.source_table,
                    "source_record_id": ev.source_record_id,
                    "source_file": source_file,
                    "source_row_number": row_num,
                    "encounter_id": ev.encounter_id,
                    "title": ev.title,
                    "description": ev.description,
                    "structured_data_json": json.dumps(ev.structured_data, sort_keys=True, ensure_ascii=False),
                    "original_values_json": json.dumps(ev.original_values, sort_keys=True, ensure_ascii=False),
                    "ingestion_source": ingestion_source,
                }
            )

        for ev in (*tl.insurance_events, *[u for u in tl.undated_events if u.event_type == "insurance"]):
            source_file = TABLE_SPECS[ev.source_table].filename
            row_num = row_numbers.get((ev.source_table, ev.source_record_id))
            sdata = ev.structured_data
            insurance_rows.append(
                {
                    "event_id": ev.event_id,
                    "patient_id": ev.patient_id,
                    "event_type": ev.event_type,
                    "event_category": ev.event_category,
                    "event_date": _format_event_date_iso(ev.event_date),
                    "event_date_raw": _extract_raw_date_string(ev),
                    "date_precision": str(sdata.get("date_precision", "date")),
                    "source_table": ev.source_table,
                    "source_record_id": ev.source_record_id,
                    "source_file": source_file,
                    "source_row_number": row_num,
                    "encounter_id": None,
                    "insurance_member_id": sdata.get("insurance_member_id"),
                    "policy_id": sdata.get("policy_id"),
                    "claim_id": sdata.get("claim_id"),
                    "claim_status": sdata.get("claim_status"),
                    "currency": sdata.get("currency"),
                    "bill_amount": _serialize_decimal_str(sdata.get("bill_amount")),
                    "approved_amount": _serialize_decimal_str(sdata.get("approved_amount")),
                    "rejected_amount": _serialize_decimal_str(sdata.get("rejected_amount")),
                    "title": ev.title,
                    "description": ev.description,
                    "structured_data_json": json.dumps(sdata, sort_keys=True, ensure_ascii=False),
                    "original_values_json": json.dumps(ev.original_values, sort_keys=True, ensure_ascii=False),
                    "ingestion_source": ingestion_source,
                }
            )

        k_report = kidney_reports[pid]
        for obs in k_report.observations:
            kidney_rows.append(
                {
                    "result_id": obs.result_id,
                    "event_id": f"labres:{obs.result_id}",
                    "patient_id": pid,
                    "lab_report_id": obs.lab_report_id,
                    "encounter_id": obs.encounter_id,
                    "observed_at": _format_event_date_iso(obs.observed_at),
                    "observed_at_raw": obs.observed_at_raw,
                    "report_datetime": _format_event_date_iso(obs.report_datetime),
                    "test_code": obs.test_code,
                    "test_name": obs.test_name,
                    "result_value": obs.result_value,
                    "result_text": obs.result_text,
                    "unit": obs.unit,
                    "unit_normalized": _normalize_unit(obs.unit),
                    "reference_range": obs.reference_range,
                    "result_flag": obs.result_flag,
                    "test_method": obs.test_method,
                    "source_table": "lab_results",
                    "source_file": TABLE_SPECS["lab_results"].filename,
                    "source_row_number": row_numbers.get(("lab_results", obs.result_id)),
                    "ingestion_source": ingestion_source,
                }
            )

    _write_jsonl(out_path / "patient_timeline.jsonl", patient_rows)
    _write_jsonl(out_path / "clinical_events.jsonl", clinical_rows)
    _write_jsonl(out_path / "insurance_events.jsonl", insurance_rows)
    _write_jsonl(out_path / "kidney_observations.jsonl", kidney_rows)

    return {
        "patient_timeline": len(patient_rows),
        "clinical_events": len(clinical_rows),
        "insurance_events": len(insurance_rows),
        "kidney_observations": len(kidney_rows),
    }


def export_patient_lab_features_to_jsonl(
    output_path: str | Path,
    *,
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
    lookback_days: int = 365,
    computed_at: datetime | None = None,
    ingestion_source: str = "phase6_feature_engine",
) -> int:
    """Export deterministic point-in-time feature rows to a JSONL file for Spark."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    dataset = load_predictmed_dataset(dataset_dir)
    timelines = build_all_patient_timelines(dataset)
    rows = generate_all_patient_features(
        timelines,
        lookback_days=lookback_days,
        computed_at=computed_at,
        ingestion_source=ingestion_source,
    )

    serialized: list[dict[str, Any]] = []
    for row in rows:
        dumped = row.model_dump()
        for dt_key in ("index_date", "lookback_start", "computed_at"):
            dumped[dt_key] = _format_event_date_iso(dumped[dt_key])
        serialized.append(dumped)

    _write_jsonl(target, serialized)
    return len(serialized)

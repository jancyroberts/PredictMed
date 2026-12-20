"""Kidney-related laboratory observation extraction for PredictMed timelines."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from predictmed.schemas.renal import (
    CORE_KIDNEY_TEST_CODES,
    RENAL_PANEL_TEST_CODES,
    normalize_unit_text,
)
from predictmed.timeline.schema import PatientTimeline


class KidneyObservation(BaseModel):
    """Single kidney-related laboratory observation preserving raw units and dates."""

    model_config = ConfigDict(extra="forbid")

    result_id: str
    lab_report_id: str
    encounter_id: str | None = None
    observed_at: datetime | date | None = None
    observed_at_raw: str | None = None
    report_datetime: datetime | date | None = None
    report_datetime_raw: str | None = None
    test_code: str
    test_name: str
    result_value: float | None = None
    result_text: str | None = None
    unit: str | None = None
    reference_range: str | None = None
    result_flag: str | None = None
    test_method: str | None = None


class KidneyObservationReport(BaseModel):
    """Extracted kidney-related observations for one patient (no CKD classification)."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str
    observations: list[KidneyObservation] = Field(default_factory=list)
    observations_by_test: dict[str, list[KidneyObservation]] = Field(default_factory=dict)
    units_by_test: dict[str, list[str | None]] = Field(default_factory=dict)
    missing_core_tests: list[str] = Field(default_factory=list)
    unit_warnings: list[str] = Field(default_factory=list)


def _normalize_unit_for_comparison(unit: str | None) -> str | None:
    return normalize_unit_text(unit)


def _parse_report_datetime(raw_value: Any) -> datetime | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        return raw_value
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if not stripped:
            return None
        try:
            return datetime.fromisoformat(stripped.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def extract_kidney_observations(
    timeline: PatientTimeline,
    *,
    include_renal_panel: bool = True,
) -> KidneyObservationReport:
    """Extract kidney-related lab observations without inferring CKD or labels."""
    allowed_codes = (
        RENAL_PANEL_TEST_CODES
        if include_renal_panel
        else frozenset(CORE_KIDNEY_TEST_CODES)
    )

    candidate_events = [
        ev
        for ev in (*timeline.clinical_events, *timeline.undated_events)
        if ev.event_category == "Laboratory Result"
        and ev.structured_data.get("test_code") in allowed_codes
    ]

    observations: list[KidneyObservation] = []
    by_test: dict[str, list[KidneyObservation]] = defaultdict(list)
    raw_units_by_test: dict[str, list[str | None]] = defaultdict(list)

    for ev in candidate_events:
        data: dict[str, Any] = ev.structured_data
        orig: dict[str, Any] = ev.original_values
        test_code = str(data["test_code"])
        unit = orig.get("unit") if "unit" in orig else data.get("unit")

        raw_report_dt = orig.get("report_datetime") or data.get("report_datetime")
        obs = KidneyObservation(
            result_id=ev.source_record_id,
            lab_report_id=str(data["lab_report_id"]),
            encounter_id=ev.encounter_id,
            observed_at=ev.event_date,
            observed_at_raw=orig.get("collection_datetime") or data.get("collection_datetime"),
            report_datetime=_parse_report_datetime(raw_report_dt),
            report_datetime_raw=str(raw_report_dt) if raw_report_dt is not None else None,
            test_code=test_code,
            test_name=str(data["test_name"]),
            result_value=data.get("result_value"),
            result_text=data.get("result_text"),
            unit=unit,
            reference_range=orig.get("reference_range") if "reference_range" in orig else data.get("reference_range"),
            result_flag=orig.get("result_flag") if "result_flag" in orig else data.get("result_flag"),
            test_method=data.get("test_method"),
        )
        observations.append(obs)
        by_test[test_code].append(obs)
        if unit not in raw_units_by_test[test_code]:
            raw_units_by_test[test_code].append(unit)

    unit_warnings: list[str] = []
    for test_code, units in sorted(raw_units_by_test.items()):
        non_null_units = [u for u in units if u is not None]
        if len(units) > 1:
            normalized_non_null = {_normalize_unit_for_comparison(u) for u in non_null_units}
            if len(normalized_non_null) > 1 or (None in units and non_null_units):
                unit_warnings.append(
                    f"Incompatible or mixed units detected for test_code={test_code!r}: {units}; "
                    "observations were preserved without conversion."
                )
            else:
                unit_warnings.append(
                    f"Formatting variance in units for test_code={test_code!r}: {units}; "
                    "original strings preserved."
                )

    missing_core = [code for code in CORE_KIDNEY_TEST_CODES if code not in by_test]

    return KidneyObservationReport(
        patient_id=timeline.patient_id,
        observations=observations,
        observations_by_test=dict(by_test),
        units_by_test=dict(raw_units_by_test),
        missing_core_tests=missing_core,
        unit_warnings=unit_warnings,
    )


def extract_all_kidney_observations(
    timelines: dict[str, PatientTimeline],
    *,
    include_renal_panel: bool = True,
) -> dict[str, KidneyObservationReport]:
    """Extract kidney-related lab observations for every patient timeline."""
    return {
        pid: extract_kidney_observations(timeline, include_renal_panel=include_renal_panel)
        for pid, timeline in timelines.items()
    }

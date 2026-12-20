"""Kidney observations endpoint backed by lakehouse.predictmed.kidney_observations."""

from __future__ import annotations

import calendar
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query

from predictmed.api.dependencies import (
    get_operational_store,
    get_repository,
    matches_date_window,
    paginate_items,
    resolve_patient_source,
    validate_date_range,
)
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import (
    ErrorResponse,
    KidneyHistoryCoverage,
    KidneyObservationItem,
    KidneyObservationsResponse,
    KidneyObservationsSummary,
    LatestBiomarkerMeasurement,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore

router = APIRouter(prefix="/patients", tags=["Kidney Observations"])

_CORE_BIOMARKERS: tuple[tuple[str, str], ...] = (
    ("EGFR", "eGFR"),
    ("CREAT", "Serum Creatinine"),
    ("UACR", "UACR"),
)


def _coerce_naive_datetime(value: Any) -> datetime | None:
    """Parse or normalize observation timestamps to naive datetimes for consistent range math."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return None


def _subtract_calendar_months(dt: datetime, months: int) -> datetime:
    """Subtract calendar months from dt while clamping day-of-month safely."""
    total_months = dt.year * 12 + (dt.month - 1) - months
    year, zero_month = divmod(total_months, 12)
    month = zero_month + 1
    max_day = calendar.monthrange(year, month)[1]
    return dt.replace(year=year, month=month, day=min(dt.day, max_day))


def _compute_latest_measurements(
    rows: list[dict[str, Any]],
) -> list[LatestBiomarkerMeasurement]:
    """Extract the most recent non-null numeric observation for eGFR, Creatinine, and UACR."""
    latest: list[LatestBiomarkerMeasurement] = []
    for code, label in _CORE_BIOMARKERS:
        candidates = [
            row
            for row in rows
            if row.get("test_code") == code and row.get("result_value") is not None
        ]
        if not candidates:
            latest.append(
                LatestBiomarkerMeasurement(
                    test_code=code,
                    label=label,
                    available=False,
                )
            )
            continue

        def _sort_key(row: dict[str, Any]) -> tuple[bool, datetime, str]:
            dt = _coerce_naive_datetime(row.get("observed_at"))
            return (
                dt is not None,
                dt if dt is not None else datetime.min,
                str(row.get("result_id", "")),
            )

        newest = max(candidates, key=_sort_key)
        latest.append(
            LatestBiomarkerMeasurement(
                test_code=code,
                label=label,
                available=True,
                result_value=float(newest["result_value"]),
                unit=newest.get("unit"),
                observed_at=newest.get("observed_at"),
                observed_at_raw=newest.get("observed_at_raw"),
            )
        )
    return latest


def _compute_history_coverage(rows: list[dict[str, Any]]) -> KidneyHistoryCoverage:
    """Compute observed timestamp span and adaptive 3M/6M/12M availability from actual dates."""
    dated = sorted(
        (
            dt
            for row in rows
            if (dt := _coerce_naive_datetime(row.get("observed_at"))) is not None
        )
    )
    if not dated:
        return KidneyHistoryCoverage(
            dated_observation_count=0,
            span_days=0,
            span_months=0,
            available_ranges=["ALL"],
        )

    earliest = dated[0]
    latest = dated[-1]
    span_days = max(0, (latest - earliest).days)
    span_months = int(span_days // 30.4375) if span_days >= 30 else 0
    available_ranges: list[Any] = ["ALL"]
    if len(dated) >= 2:
        for months, label in ((3, "3M"), (6, "6M"), (12, "12M")):
            if earliest <= _subtract_calendar_months(latest, months):
                available_ranges.append(label)

    return KidneyHistoryCoverage(
        earliest_observed_at=earliest,
        latest_observed_at=latest,
        dated_observation_count=len(dated),
        span_days=span_days,
        span_months=span_months,
        available_ranges=available_ranges,
    )


@router.get(
    "/{patient_id}/kidney-observations",
    response_model=KidneyObservationsResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Retrieve kidney laboratory observations for a patient",
)
def get_kidney_observations(
    patient_id: str,
    test_code: str | None = Query(default=None),
    lab_report_id: str | None = Query(default=None),
    encounter_id: str | None = Query(default=None),
    result_flag: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    repo: PatientLakehouseRepository = Depends(get_repository),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> KidneyObservationsResponse:
    """Return patient kidney lab observations preserving literal 'NA', qualitative results, units, and nulls."""
    patient_row, source = resolve_patient_source(repo, op_store, patient_id)
    verified_pid = str(patient_row["patient_id"])
    norm_from, norm_to = validate_date_range(from_date, to_date)

    rows = source.get_kidney_observations(verified_pid)

    filtered = [
        row
        for row in rows
        if (test_code is None or row.get("test_code") == test_code)
        and (lab_report_id is None or row.get("lab_report_id") == lab_report_id)
        and (encounter_id is None or row.get("encounter_id") == encounter_id)
        and (result_flag is None or row.get("result_flag") == result_flag)
        and matches_date_window(
            row.get("observed_at"),
            norm_from,
            norm_to,
            include_undated=True,
        )
    ]

    summary = KidneyObservationsSummary(
        total_observations=len(filtered),
        distinct_test_codes=sorted({str(row["test_code"]) for row in filtered}),
        qualitative_count=sum(
            1
            for row in filtered
            if row.get("result_value") is None and row.get("result_text") is not None
        ),
        missing_reference_range_count=sum(
            1 for row in filtered if row.get("reference_range") is None
        ),
        missing_result_flag_count=sum(
            1 for row in filtered if row.get("result_flag") is None
        ),
        latest_measurements=_compute_latest_measurements(filtered),
        history_coverage=_compute_history_coverage(filtered),
    )

    items = [KidneyObservationItem.model_validate(row) for row in filtered]
    page, pagination = paginate_items(items, limit=limit, offset=offset)
    return KidneyObservationsResponse(
        patient_id=verified_pid,
        summary=summary,
        pagination=pagination,
        observations=page,
    )

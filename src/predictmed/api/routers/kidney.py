"""Kidney observations endpoint backed by lakehouse.predictmed.kidney_observations."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query

from predictmed.api.dependencies import (
    get_repository,
    matches_date_window,
    paginate_items,
    require_existing_patient,
    validate_date_range,
)
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import (
    ErrorResponse,
    KidneyObservationItem,
    KidneyObservationsResponse,
    KidneyObservationsSummary,
)

router = APIRouter(prefix="/patients", tags=["Kidney Observations"])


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
) -> KidneyObservationsResponse:
    """Return patient kidney lab observations preserving literal 'NA', qualitative UPROT_DS, units, and nulls."""
    patient_row = require_existing_patient(repo, patient_id)
    verified_pid = str(patient_row["patient_id"])
    norm_from, norm_to = validate_date_range(from_date, to_date)

    rows = repo.get_kidney_observations(verified_pid)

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
    )

    items = [KidneyObservationItem.model_validate(row) for row in filtered]
    page, pagination = paginate_items(items, limit=limit, offset=offset)
    return KidneyObservationsResponse(
        patient_id=verified_pid,
        summary=summary,
        pagination=pagination,
        observations=page,
    )

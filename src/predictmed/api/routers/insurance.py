"""Insurance history endpoint separated cleanly from clinical records."""

from __future__ import annotations

from datetime import datetime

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
    InsuranceEventItem,
    InsuranceResponse,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore

router = APIRouter(prefix="/patients", tags=["Insurance"])


@router.get(
    "/{patient_id}/insurance",
    response_model=InsuranceResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Retrieve insurance linkage and chronological insurance events for a patient",
)
def get_patient_insurance(
    patient_id: str,
    event_type: str | None = Query(default=None),
    event_category: str | None = Query(default=None),
    source_table: str | None = Query(default=None),
    claim_status: str | None = Query(default=None),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    repo: PatientLakehouseRepository = Depends(get_repository),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> InsuranceResponse:
    """Return insurance records decoupled from clinical encounters (empty list if unlinked)."""
    patient_row, source = resolve_patient_source(repo, op_store, patient_id)
    verified_pid = str(patient_row["patient_id"])
    norm_from, norm_to = validate_date_range(from_date, to_date)

    rows = source.get_insurance_events(verified_pid)

    filtered = [
        row
        for row in rows
        if (event_type is None or row.get("event_type") == event_type)
        and (
            event_category is None
            or str(row.get("event_category", "")).lower() == event_category.strip().lower()
        )
        and (source_table is None or row.get("source_table") == source_table)
        and (claim_status is None or row.get("claim_status") == claim_status)
        and matches_date_window(
            row.get("event_date"),
            norm_from,
            norm_to,
            include_undated=True,
        )
    ]

    items = [InsuranceEventItem.model_validate(row) for row in filtered]
    page, pagination = paginate_items(items, limit=limit, offset=offset)

    has_insurance = bool(patient_row.get("insurance_member_id") is not None or rows)
    return InsuranceResponse(
        patient_id=verified_pid,
        has_insurance=has_insurance,
        insurance_member_id=patient_row.get("insurance_member_id"),  # type: ignore[arg-type]
        insurance_provider=patient_row.get("insurance_provider"),  # type: ignore[arg-type]
        policy_number=patient_row.get("policy_number"),  # type: ignore[arg-type]
        pagination=pagination,
        events=page,
    )

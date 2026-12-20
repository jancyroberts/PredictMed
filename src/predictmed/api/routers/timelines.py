"""Clinical timeline endpoint querying clinical_events strictly."""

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
    ClinicalEventItem,
    ClinicalTimelineResponse,
    ErrorResponse,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore

router = APIRouter(prefix="/patients", tags=["Clinical Timeline"])


@router.get(
    "/{patient_id}/timeline/clinical",
    response_model=ClinicalTimelineResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Retrieve a patient's chronological clinical timeline",
)
def get_clinical_timeline(
    patient_id: str,
    event_type: str | None = Query(default=None),
    event_category: str | None = Query(default=None),
    source_table: str | None = Query(default=None),
    encounter_id: str | None = Query(default=None),
    standalone_only: bool = Query(default=False),
    from_date: datetime | None = Query(default=None),
    to_date: datetime | None = Query(default=None),
    include_undated: bool = Query(default=True),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    repo: PatientLakehouseRepository = Depends(get_repository),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> ClinicalTimelineResponse:
    """Return strictly clinical events (no insurance data) ordered chronologically."""
    patient_row, source = resolve_patient_source(repo, op_store, patient_id)
    verified_pid = str(patient_row["patient_id"])
    norm_from, norm_to = validate_date_range(from_date, to_date)

    rows = source.get_clinical_events(verified_pid)

    filtered = [
        row
        for row in rows
        if (event_type is None or row.get("event_type") == event_type)
        and (
            event_category is None
            or str(row.get("event_category", "")).lower() == event_category.strip().lower()
        )
        and (source_table is None or row.get("source_table") == source_table)
        and (encounter_id is None or row.get("encounter_id") == encounter_id)
        and (not standalone_only or row.get("encounter_id") is None)
        and matches_date_window(
            row.get("event_date"),
            norm_from,
            norm_to,
            include_undated=include_undated,
        )
    ]

    items = [ClinicalEventItem.model_validate(row) for row in filtered]
    page, pagination = paginate_items(items, limit=limit, offset=offset)
    return ClinicalTimelineResponse(
        patient_id=verified_pid,
        pagination=pagination,
        events=page,
    )

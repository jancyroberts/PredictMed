"""Patient directory and detail endpoints backed by patient_timeline."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from predictmed.api.dependencies import (
    get_operational_store,
    get_repository,
    paginate_items,
    resolve_patient_source,
)
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import (
    ErrorResponse,
    PatientDetailResponse,
    PatientListResponse,
    PatientSummary,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.get(
    "",
    response_model=PatientListResponse,
    responses={503: {"model": ErrorResponse}},
    summary="List all patients in the Iceberg lakehouse",
)
def list_patients(
    has_insurance: bool | None = Query(default=None),
    gender: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    repo: PatientLakehouseRepository = Depends(get_repository),
) -> PatientListResponse:
    """List patients ordered by patient_id with optional filtering and pagination."""
    rows = repo.list_patients()

    if has_insurance is not None:
        rows = [
            row
            for row in rows
            if (row.get("insurance_member_id") is not None) is has_insurance
        ]
    if gender is not None:
        gender_norm = gender.strip().lower()
        rows = [row for row in rows if str(row.get("gender", "")).lower() == gender_norm]
    if search is not None and search.strip():
        needle = search.strip().lower()
        rows = [
            row
            for row in rows
            if needle in str(row.get("patient_id", "")).lower()
            or needle in str(row.get("patient_name", "")).lower()
        ]

    summaries = [
        PatientSummary(
            patient_id=row["patient_id"],
            patient_name=row["patient_name"],
            date_of_birth=row["date_of_birth"],
            gender=row["gender"],
            phone_number=row["phone_number"],
            blood_group=row.get("blood_group"),
            registration_date=row["registration_date"],
            insurance_member_id=row.get("insurance_member_id"),
            insurance_provider=row.get("insurance_provider"),
            policy_number=row.get("policy_number"),
            clinical_event_count=row["clinical_event_count"],
            insurance_event_count=row["insurance_event_count"],
            undated_event_count=row["undated_event_count"],
            first_event_date=row.get("first_event_date"),
            last_event_date=row.get("last_event_date"),
            data_quality_warnings_count=len(row.get("data_quality_warnings") or []),
        )
        for row in rows
    ]
    page, pagination = paginate_items(summaries, limit=limit, offset=offset)
    return PatientListResponse(total=pagination.total, pagination=pagination, patients=page)


@router.get(
    "/{patient_id}",
    response_model=PatientDetailResponse,
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    summary="Retrieve full demographics and timeline summary for one patient",
)
def get_patient_detail(
    patient_id: str,
    repo: PatientLakehouseRepository = Depends(get_repository),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> PatientDetailResponse:
    """Return patient demographics, counts, data-quality warnings, and traceability."""
    row, _ = resolve_patient_source(repo, op_store, patient_id)
    return PatientDetailResponse.model_validate(row)

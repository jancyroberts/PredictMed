"""FastAPI dependency providers and shared query-filtering helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TypeVar

from fastapi import Request

from predictmed.api.errors import InvalidQueryParameterError, PatientNotFoundError
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import PaginationMeta
from predictmed.care_management.operational_data import OperationalV11PatientDataStore

T = TypeVar("T")


def get_repository(request: Request) -> PatientLakehouseRepository:
    """Retrieve the configured read-only lakehouse repository from app state."""
    return request.app.state.repository


def get_operational_store(request: Request) -> OperationalV11PatientDataStore | None:
    """Retrieve the 100-member Dataset v1.1 operational store from app state."""
    return getattr(request.app.state, "operational_patient_store", None)


def require_existing_patient(
    repo: PatientLakehouseRepository,
    patient_id: str,
) -> dict[str, object]:
    """Verify patient existence in patient_timeline or raise PatientNotFoundError (404)."""
    normalized_id = patient_id.strip()
    if not normalized_id:
        raise PatientNotFoundError(patient_id)
    patient_row = repo.get_patient(normalized_id)
    if patient_row is None:
        raise PatientNotFoundError(normalized_id)
    return patient_row


def resolve_patient_source(
    repo: PatientLakehouseRepository,
    op_store: OperationalV11PatientDataStore | None,
    patient_id: str,
) -> tuple[dict[str, object], PatientLakehouseRepository | OperationalV11PatientDataStore]:
    """Resolve canonical operational cohort members (PAT...) or legacy HP patients safely."""
    normalized_id = patient_id.strip()
    if not normalized_id:
        raise PatientNotFoundError(patient_id)
    if op_store is not None and op_store.is_operational_patient(normalized_id):
        op_row = op_store.get_patient(normalized_id)
        if op_row is not None:
            return op_row, op_store
    patient_row = repo.get_patient(normalized_id)
    if patient_row is None:
        raise PatientNotFoundError(normalized_id)
    return patient_row, repo


def normalize_naive_utc(value: datetime | str | None) -> datetime | None:
    """Convert datetime or ISO-8601 string timestamps to naive UTC for comparisons."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        value = datetime.fromisoformat(stripped.replace(" ", "T").replace("Z", "+00:00"))
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def validate_date_range(
    from_date: datetime | None,
    to_date: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Normalize optional date bounds and reject inverted ranges with HTTP 422."""
    norm_from = normalize_naive_utc(from_date)
    norm_to = normalize_naive_utc(to_date)
    if norm_from is not None and norm_to is not None and norm_from > norm_to:
        raise InvalidQueryParameterError("from_date must be less than or equal to to_date.")
    return norm_from, norm_to


def matches_date_window(
    event_dt: datetime | None,
    from_dt: datetime | None,
    to_dt: datetime | None,
    *,
    include_undated: bool = True,
) -> bool:
    """Check whether a row timestamp falls within optional date bounds."""
    if event_dt is None:
        return include_undated

    norm_event = normalize_naive_utc(event_dt)
    assert norm_event is not None
    if from_dt is not None and norm_event < from_dt:
        return False
    if to_dt is not None and norm_event > to_dt:
        return False
    return True


def paginate_items(
    items: list[T],
    *,
    limit: int,
    offset: int,
) -> tuple[list[T], PaginationMeta]:
    """Slice a sorted collection and return exact pagination metadata."""
    page = items[offset : offset + limit]
    meta = PaginationMeta(
        total=len(items),
        limit=limit,
        offset=offset,
        returned=len(page),
    )
    return page, meta

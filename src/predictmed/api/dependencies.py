"""FastAPI dependency providers and shared query-filtering helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TypeVar

from fastapi import Request

from predictmed.api.errors import InvalidQueryParameterError, PatientNotFoundError
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import PaginationMeta

T = TypeVar("T")


def get_repository(request: Request) -> PatientLakehouseRepository:
    """Retrieve the configured read-only lakehouse repository from app state."""
    return request.app.state.repository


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


def normalize_naive_utc(value: datetime | None) -> datetime | None:
    """Convert timezone-aware datetimes to naive UTC for timestamp_ntz comparisons."""
    if value is None:
        return None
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
        if from_dt is not None or to_dt is not None:
            return False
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

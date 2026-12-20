"""Durable atomic JSON storage for Module 18.5 assignments, reviews, and follow-up calendar."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import threading
from typing import Any
from uuid import uuid4

from predictmed.care_management.schemas import (
    AssignmentHistoryEntry,
    CARE_MANAGEMENT_SCHEMA_VERSION,
    FollowUpCreateRequest,
    FollowUpRecord,
    FollowUpUpdateRequest,
    MemberAssignmentRecord,
    MemberReviewRecord,
    ReviewAuditEntry,
    ReviewStatusLiteral,
)

CARE_MANAGEMENT_PERSISTENCE_LIMITATION = (
    "Versioned atomic JSON files under storage_dir persist care-manager assignments, append-only "
    "review audit logs, and timezone-aware follow-up schedules across single-host restarts without "
    "PostgreSQL; multi-writer distributed locking across hosts is not supported."
)

_FORBIDDEN_PII_KEYS: frozenset[str] = frozenset(
    {
        "patient_name",
        "phone_number",
        "address",
        "date_of_birth",
        "insurance_member_id",
        "ssn",
    }
)


class CareManagementStoreError(Exception):
    """Domain storage error mapped cleanly to sanitized HTTP codes."""

    def __init__(self, *, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _assert_no_sensitive_pii(payload: Any, *, path: str = "root") -> None:
    if isinstance(payload, dict):
        for k, v in payload.items():
            if str(k).strip().lower() in _FORBIDDEN_PII_KEYS:
                raise CareManagementStoreError(
                    status_code=500,
                    code="SENSITIVE_PII_STORAGE_BLOCKED",
                    message=f"Refusing to persist sensitive field '{k}' at {path}.",
                )
            _assert_no_sensitive_pii(v, path=f"{path}.{k}")
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            _assert_no_sensitive_pii(item, path=f"{path}[{idx}]")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    _assert_no_sensitive_pii(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def validate_timezone_aware(dt: datetime) -> datetime:
    """Reject naive datetimes so calendar events always preserve explicit timezone provenance."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise CareManagementStoreError(
            status_code=422,
            code="TIMEZONE_REQUIRED",
            message=(
                "scheduled_at must include an explicit timezone offset or 'Z' "
                "(for example '2026-12-22T10:30:00+05:30' or '2026-12-22T05:00:00Z')."
            ),
        )
    return dt


def format_timezone_label(dt: datetime, timezone_name: str | None) -> str:
    if timezone_name and timezone_name.strip():
        return timezone_name.strip()
    tz_str = dt.tzname()
    if tz_str:
        return tz_str
    return str(dt.tzinfo)


class CareManagementJsonStore:
    """Thread-safe atomic JSON store for assignments, review lifecycles, and follow-up schedules."""

    def __init__(self, storage_dir: Path | str) -> None:
        self._storage_dir = Path(storage_dir)
        self._lock = threading.Lock()
        self._assignments_path = self._storage_dir / "assignments.json"
        self._reviews_path = self._storage_dir / "reviews.json"
        self._follow_ups_path = self._storage_dir / "follow_ups.json"

    @property
    def persistence_limitation(self) -> str:
        return CARE_MANAGEMENT_PERSISTENCE_LIMITATION

    def _read_bucket(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {"schema_version": CARE_MANAGEMENT_SCHEMA_VERSION, "records": {}}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CareManagementStoreError(
                status_code=503,
                code="CARE_MANAGEMENT_STORAGE_CORRUPTED",
                message=f"Unable to read persistent store file ({path.name}).",
            ) from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("records"), dict):
            raise CareManagementStoreError(
                status_code=503,
                code="CARE_MANAGEMENT_STORAGE_CORRUPTED",
                message=f"Malformed persistent store schema in {path.name}.",
            )
        return raw

    # --- Assignments ---

    def get_assignment(self, member_ref: str) -> MemberAssignmentRecord | None:
        with self._lock:
            bucket = self._read_bucket(self._assignments_path)
            raw = bucket["records"].get(member_ref)
            return MemberAssignmentRecord.model_validate(raw) if raw is not None else None

    def list_assignments(
        self,
        *,
        care_manager: str | None = None,
        status: str | None = None,
    ) -> list[MemberAssignmentRecord]:
        with self._lock:
            bucket = self._read_bucket(self._assignments_path)
            items = [
                MemberAssignmentRecord.model_validate(raw)
                for raw in bucket["records"].values()
            ]
        if care_manager and care_manager.strip():
            needle = care_manager.strip().lower()
            items = [
                a for a in items if (a.assigned_care_manager or "").lower() == needle
            ]
        if status and status.strip() and status.strip().upper() != "ALL":
            norm_s = status.strip().upper()
            items = [a for a in items if a.assignment_status == norm_s]
        items.sort(key=lambda a: a.updated_at_utc, reverse=True)
        return items

    def assign_member(
        self,
        *,
        member_ref: str,
        care_manager_id: str,
        assigned_by: str,
        reason: str | None = None,
    ) -> MemberAssignmentRecord:
        clean_cm = care_manager_id.strip()
        clean_actor = assigned_by.strip()
        now = datetime.now(UTC)

        with self._lock:
            bucket = self._read_bucket(self._assignments_path)
            existing_raw = bucket["records"].get(member_ref)
            if existing_raw is not None:
                existing = MemberAssignmentRecord.model_validate(existing_raw)
                # Duplicate-operation protection when same care manager already assigned
                if (
                    existing.assignment_status == "ASSIGNED"
                    and existing.assigned_care_manager == clean_cm
                    and not reason
                ):
                    return existing
                entry = AssignmentHistoryEntry(
                    event_id=f"asg-{uuid4().hex[:12]}",
                    previous_care_manager=existing.assigned_care_manager,
                    new_care_manager=clean_cm,
                    previous_status=existing.assignment_status,
                    new_status="ASSIGNED",
                    changed_by=clean_actor,
                    changed_at_utc=now,
                    reason=reason,
                )
                updated = MemberAssignmentRecord(
                    member_ref=member_ref,
                    assigned_care_manager=clean_cm,
                    assignment_status="ASSIGNED",
                    assigned_by=clean_actor,
                    assigned_at_utc=existing.assigned_at_utc,
                    updated_at_utc=now,
                    notes=reason or existing.notes,
                    reassignment_history=[*existing.reassignment_history, entry],
                )
            else:
                entry = AssignmentHistoryEntry(
                    event_id=f"asg-{uuid4().hex[:12]}",
                    previous_care_manager=None,
                    new_care_manager=clean_cm,
                    previous_status=None,
                    new_status="ASSIGNED",
                    changed_by=clean_actor,
                    changed_at_utc=now,
                    reason=reason,
                )
                updated = MemberAssignmentRecord(
                    member_ref=member_ref,
                    assigned_care_manager=clean_cm,
                    assignment_status="ASSIGNED",
                    assigned_by=clean_actor,
                    assigned_at_utc=now,
                    updated_at_utc=now,
                    notes=reason,
                    reassignment_history=[entry],
                )

            bucket["records"][member_ref] = updated.model_dump(mode="json")
            _atomic_write_json(self._assignments_path, bucket)
            return updated

    # --- Reviews (Append-Only Audit Trail) ---

    def _default_review_record(self, member_ref: str) -> MemberReviewRecord:
        return MemberReviewRecord(
            member_ref=member_ref,
            review_status="PENDING_REVIEW",
            updated_at_utc=datetime.now(UTC),
            history=[],
        )

    def get_review(self, member_ref: str) -> MemberReviewRecord:
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            raw = bucket["records"].get(member_ref)
            if raw is None:
                return self._default_review_record(member_ref)
            return MemberReviewRecord.model_validate(raw)

    def get_all_review_statuses(self) -> dict[str, ReviewStatusLiteral]:
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            out: dict[str, ReviewStatusLiteral] = {}
            for mref, raw in bucket["records"].items():
                out[mref] = MemberReviewRecord.model_validate(raw).review_status
            return out

    def start_review(
        self,
        *,
        member_ref: str,
        actor: str,
        review_notes: str | None = None,
        follow_up_recommendation: str | None = None,
        reason: str | None = None,
    ) -> MemberReviewRecord:
        now = datetime.now(UTC)
        clean_actor = actor.strip()
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            raw = bucket["records"].get(member_ref)
            current = (
                MemberReviewRecord.model_validate(raw)
                if raw is not None
                else self._default_review_record(member_ref)
            )
            if current.review_status == "IN_REVIEW":
                return current
            if current.review_status == "COMPLETED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message="Review is COMPLETED; use explicit reopen before starting again.",
                )

            entry = ReviewAuditEntry(
                event_id=f"rev-{uuid4().hex[:12]}",
                action="START_REVIEW",
                actor=clean_actor,
                timestamp_utc=now,
                previous_status=current.review_status,
                new_status="IN_REVIEW",
                review_notes=review_notes if review_notes is not None else current.review_notes,
                follow_up_recommendation=(
                    follow_up_recommendation
                    if follow_up_recommendation is not None
                    else current.follow_up_recommendation
                ),
                reason=reason,
            )
            updated = current.model_copy(
                update={
                    "review_status": "IN_REVIEW",
                    "review_notes": entry.review_notes,
                    "follow_up_recommendation": entry.follow_up_recommendation,
                    "started_by": current.started_by or clean_actor,
                    "started_at_utc": current.started_at_utc or now,
                    "updated_at_utc": now,
                    "last_actor": clean_actor,
                    "history": [*current.history, entry],
                }
            )
            bucket["records"][member_ref] = updated.model_dump(mode="json")
            _atomic_write_json(self._reviews_path, bucket)
            return updated

    def save_review_notes(
        self,
        *,
        member_ref: str,
        actor: str,
        review_notes: str,
        follow_up_recommendation: str | None = None,
    ) -> MemberReviewRecord:
        now = datetime.now(UTC)
        clean_actor = actor.strip()
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            raw = bucket["records"].get(member_ref)
            current = (
                MemberReviewRecord.model_validate(raw)
                if raw is not None
                else self._default_review_record(member_ref)
            )
            if current.review_status == "COMPLETED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message="Cannot modify notes on a COMPLETED review without reopening it first.",
                )

            entry = ReviewAuditEntry(
                event_id=f"rev-{uuid4().hex[:12]}",
                action="UPDATE_NOTES",
                actor=clean_actor,
                timestamp_utc=now,
                previous_status=current.review_status,
                new_status=current.review_status,
                review_notes=review_notes,
                follow_up_recommendation=(
                    follow_up_recommendation
                    if follow_up_recommendation is not None
                    else current.follow_up_recommendation
                ),
            )
            updated = current.model_copy(
                update={
                    "review_notes": review_notes,
                    "follow_up_recommendation": entry.follow_up_recommendation,
                    "updated_at_utc": now,
                    "last_actor": clean_actor,
                    "history": [*current.history, entry],
                }
            )
            bucket["records"][member_ref] = updated.model_dump(mode="json")
            _atomic_write_json(self._reviews_path, bucket)
            return updated

    def complete_review(
        self,
        *,
        member_ref: str,
        actor: str,
        review_notes: str | None = None,
        follow_up_recommendation: str | None = None,
        reason: str | None = None,
    ) -> MemberReviewRecord:
        now = datetime.now(UTC)
        clean_actor = actor.strip()
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            raw = bucket["records"].get(member_ref)
            current = (
                MemberReviewRecord.model_validate(raw)
                if raw is not None
                else self._default_review_record(member_ref)
            )
            if current.review_status == "COMPLETED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message="Review is already COMPLETED.",
                )
            if current.review_status != "IN_REVIEW":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message=(
                        f"Cannot complete review directly from '{current.review_status}'; "
                        "start review (IN_REVIEW) first."
                    ),
                )

            entry = ReviewAuditEntry(
                event_id=f"rev-{uuid4().hex[:12]}",
                action="COMPLETE_REVIEW",
                actor=clean_actor,
                timestamp_utc=now,
                previous_status="IN_REVIEW",
                new_status="COMPLETED",
                review_notes=review_notes if review_notes is not None else current.review_notes,
                follow_up_recommendation=(
                    follow_up_recommendation
                    if follow_up_recommendation is not None
                    else current.follow_up_recommendation
                ),
                reason=reason,
            )
            updated = current.model_copy(
                update={
                    "review_status": "COMPLETED",
                    "review_notes": entry.review_notes,
                    "follow_up_recommendation": entry.follow_up_recommendation,
                    "completed_by": clean_actor,
                    "completed_at_utc": now,
                    "updated_at_utc": now,
                    "last_actor": clean_actor,
                    "history": [*current.history, entry],
                }
            )
            bucket["records"][member_ref] = updated.model_dump(mode="json")
            _atomic_write_json(self._reviews_path, bucket)
            return updated

    def reopen_review(
        self,
        *,
        member_ref: str,
        actor: str,
        review_notes: str | None = None,
        follow_up_recommendation: str | None = None,
        reason: str | None = None,
    ) -> MemberReviewRecord:
        now = datetime.now(UTC)
        clean_actor = actor.strip()
        with self._lock:
            bucket = self._read_bucket(self._reviews_path)
            raw = bucket["records"].get(member_ref)
            if raw is None:
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message="Review cannot be reopened because no review record exists yet.",
                )
            current = MemberReviewRecord.model_validate(raw)
            if current.review_status != "COMPLETED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_REVIEW_TRANSITION",
                    message=f"Only COMPLETED reviews can be reopened (current: {current.review_status}).",
                )

            entry = ReviewAuditEntry(
                event_id=f"rev-{uuid4().hex[:12]}",
                action="REOPEN_REVIEW",
                actor=clean_actor,
                timestamp_utc=now,
                previous_status="COMPLETED",
                new_status="IN_REVIEW",
                review_notes=review_notes if review_notes is not None else current.review_notes,
                follow_up_recommendation=(
                    follow_up_recommendation
                    if follow_up_recommendation is not None
                    else current.follow_up_recommendation
                ),
                reason=reason or "Explicitly reopened by care manager.",
            )
            updated = current.model_copy(
                update={
                    "review_status": "IN_REVIEW",
                    "review_notes": entry.review_notes,
                    "follow_up_recommendation": entry.follow_up_recommendation,
                    "reopened_count": current.reopened_count + 1,
                    "updated_at_utc": now,
                    "last_actor": clean_actor,
                    "history": [*current.history, entry],
                }
            )
            bucket["records"][member_ref] = updated.model_dump(mode="json")
            _atomic_write_json(self._reviews_path, bucket)
            return updated

    # --- Follow-Up Calendar ---

    def create_follow_up(
        self,
        *,
        member_ref: str,
        payload: FollowUpCreateRequest,
    ) -> FollowUpRecord:
        sched = validate_timezone_aware(payload.scheduled_at)
        sched_utc = sched.astimezone(UTC)
        tz_label = format_timezone_label(sched, payload.timezone_name)
        now = datetime.now(UTC)

        record = FollowUpRecord(
            follow_up_id=f"fu-{uuid4().hex[:12]}",
            member_ref=member_ref,
            assigned_care_manager=payload.assigned_care_manager.strip(),
            scheduled_at=sched,
            scheduled_at_utc=sched_utc,
            scheduled_timezone=tz_label,
            follow_up_type=payload.follow_up_type,
            description=payload.description.strip(),
            status="SCHEDULED",
            created_at_utc=now,
            updated_at_utc=now,
            created_by=payload.created_by.strip(),
            updated_by=payload.created_by.strip(),
        )

        with self._lock:
            bucket = self._read_bucket(self._follow_ups_path)
            bucket["records"][record.follow_up_id] = record.model_dump(mode="json")
            _atomic_write_json(self._follow_ups_path, bucket)
        return record

    def update_follow_up(
        self,
        *,
        follow_up_id: str,
        payload: FollowUpUpdateRequest,
    ) -> FollowUpRecord:
        now = datetime.now(UTC)
        with self._lock:
            bucket = self._read_bucket(self._follow_ups_path)
            raw = bucket["records"].get(follow_up_id)
            if raw is None:
                raise CareManagementStoreError(
                    status_code=404,
                    code="FOLLOW_UP_NOT_FOUND",
                    message=f"Follow-up '{follow_up_id}' was not found.",
                )
            current = FollowUpRecord.model_validate(raw)
            if current.status != "SCHEDULED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_FOLLOW_UP_STATE",
                    message=f"Only SCHEDULED follow-ups can be updated (current: {current.status}).",
                )

            updates: dict[str, Any] = {
                "updated_at_utc": now,
                "updated_by": payload.updated_by.strip(),
            }
            if payload.assigned_care_manager is not None:
                updates["assigned_care_manager"] = payload.assigned_care_manager.strip()
            if payload.follow_up_type is not None:
                updates["follow_up_type"] = payload.follow_up_type
            if payload.description is not None:
                updates["description"] = payload.description.strip()
            if payload.scheduled_at is not None:
                sched = validate_timezone_aware(payload.scheduled_at)
                updates["scheduled_at"] = sched
                updates["scheduled_at_utc"] = sched.astimezone(UTC)
                updates["scheduled_timezone"] = format_timezone_label(
                    sched, payload.timezone_name
                )
            elif payload.timezone_name is not None:
                updates["scheduled_timezone"] = payload.timezone_name.strip()

            updated = current.model_copy(update=updates)
            bucket["records"][follow_up_id] = updated.model_dump(mode="json")
            _atomic_write_json(self._follow_ups_path, bucket)
            return updated

    def complete_follow_up(
        self,
        *,
        follow_up_id: str,
        actor: str,
        notes: str | None = None,
    ) -> FollowUpRecord:
        now = datetime.now(UTC)
        with self._lock:
            bucket = self._read_bucket(self._follow_ups_path)
            raw = bucket["records"].get(follow_up_id)
            if raw is None:
                raise CareManagementStoreError(
                    status_code=404,
                    code="FOLLOW_UP_NOT_FOUND",
                    message=f"Follow-up '{follow_up_id}' was not found.",
                )
            current = FollowUpRecord.model_validate(raw)
            if current.status != "SCHEDULED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_FOLLOW_UP_STATE",
                    message=f"Cannot complete follow-up from status '{current.status}'.",
                )
            updated = current.model_copy(
                update={
                    "status": "COMPLETED",
                    "updated_at_utc": now,
                    "updated_by": actor.strip(),
                    "completion_notes": notes,
                }
            )
            bucket["records"][follow_up_id] = updated.model_dump(mode="json")
            _atomic_write_json(self._follow_ups_path, bucket)
            return updated

    def cancel_follow_up(
        self,
        *,
        follow_up_id: str,
        actor: str,
        reason: str | None = None,
    ) -> FollowUpRecord:
        now = datetime.now(UTC)
        with self._lock:
            bucket = self._read_bucket(self._follow_ups_path)
            raw = bucket["records"].get(follow_up_id)
            if raw is None:
                raise CareManagementStoreError(
                    status_code=404,
                    code="FOLLOW_UP_NOT_FOUND",
                    message=f"Follow-up '{follow_up_id}' was not found.",
                )
            current = FollowUpRecord.model_validate(raw)
            if current.status == "COMPLETED":
                raise CareManagementStoreError(
                    status_code=409,
                    code="INVALID_FOLLOW_UP_STATE",
                    message="Completed follow-ups cannot be cancelled.",
                )
            if current.status == "CANCELLED":
                return current
            updated = current.model_copy(
                update={
                    "status": "CANCELLED",
                    "updated_at_utc": now,
                    "updated_by": actor.strip(),
                    "cancellation_reason": reason,
                }
            )
            bucket["records"][follow_up_id] = updated.model_dump(mode="json")
            _atomic_write_json(self._follow_ups_path, bucket)
            return updated

    def list_follow_ups(
        self,
        *,
        member_ref: str | None = None,
        care_manager: str | None = None,
        status: str | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        upcoming_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[FollowUpRecord], int]:
        if start_at is not None:
            start_utc = validate_timezone_aware(start_at).astimezone(UTC)
        else:
            start_utc = None
        if end_at is not None:
            end_utc = validate_timezone_aware(end_at).astimezone(UTC)
        else:
            end_utc = None

        now_utc = datetime.now(UTC)
        with self._lock:
            bucket = self._read_bucket(self._follow_ups_path)
            items = [
                FollowUpRecord.model_validate(raw)
                for raw in bucket["records"].values()
            ]

        if member_ref:
            items = [f for f in items if f.member_ref == member_ref]
        if care_manager and care_manager.strip():
            cm_needle = care_manager.strip().lower()
            items = [f for f in items if f.assigned_care_manager.lower() == cm_needle]
        if status and status.strip() and status.strip().upper() != "ALL":
            norm_st = status.strip().upper()
            items = [f for f in items if f.status == norm_st]
        if upcoming_only:
            items = [f for f in items if f.status == "SCHEDULED" and f.scheduled_at_utc >= now_utc]
        if start_utc is not None:
            items = [f for f in items if f.scheduled_at_utc >= start_utc]
        if end_utc is not None:
            items = [f for f in items if f.scheduled_at_utc <= end_utc]

        items.sort(key=lambda f: (f.scheduled_at_utc, f.follow_up_id))
        total = len(items)
        return items[offset : offset + limit], total

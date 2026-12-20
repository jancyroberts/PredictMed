"""FastAPI routes for Module 18.4 & 18.5 Care Management, Persistence, Calendar & Explainability."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, TypeVar

from fastapi import APIRouter, Depends, Query, Request

from predictmed.api.dependencies import get_operational_store, paginate_items
from predictmed.api.errors import CareManagementDomainError, ModelArtifactUnavailableError
from predictmed.api.schemas import ErrorResponse, PatientListResponse, PatientSummary
from predictmed.care_management.operational_data import OperationalV11PatientDataStore
from predictmed.care_management.schemas import (
    AssignmentListResponse,
    CareManagementMemberDetailResponse,
    CareManagementMemberListResponse,
    CareManagementSummaryResponse,
    FollowUpCreateRequest,
    FollowUpListResponse,
    FollowUpResponse,
    FollowUpStatusActionRequest,
    FollowUpUpdateRequest,
    MemberAssignmentRequest,
    MemberAssignmentResponse,
    MemberExplainabilityResponse,
    MemberReviewHistoryResponse,
    MemberReviewResponse,
    OperationalCohortResponse,
    ReviewActionRequest,
    ReviewNotesRequest,
    RiskCategoryLiteral,
)
from predictmed.care_management.service import (
    CareManagementLookupError,
    CareManagementService,
)
from predictmed.care_management.store import CareManagementStoreError
from predictmed.ml.model_registry import ModelRegistryError

router = APIRouter(prefix="/api/v1/care-management", tags=["Care Management"])

_T = TypeVar("_T")


def get_care_management_service(request: Request) -> CareManagementService:
    """Inject cached care-management service from app.state."""
    return request.app.state.care_management_service


def _run_service_call(fn: Callable[[], _T], *, fallback_message: str) -> _T:
    try:
        return fn()
    except ModelRegistryError as exc:
        raise ModelArtifactUnavailableError() from exc
    except CareManagementLookupError as exc:
        raise CareManagementDomainError(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            patient_id=exc.patient_id,
        ) from exc
    except CareManagementStoreError as exc:
        raise CareManagementDomainError(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            patient_id=None,
        ) from exc
    except Exception as exc:
        raise CareManagementDomainError(
            status_code=500,
            code="INTERNAL_CARE_MANAGEMENT_ERROR",
            message=fallback_message,
            patient_id=None,
        ) from exc


@router.get(
    "/cohort",
    response_model=OperationalCohortResponse,
    responses={503: {"model": ErrorResponse}},
    summary="Inspect deterministic 100-member operational care-management cohort boundary",
)
def get_care_management_cohort(
    service: CareManagementService = Depends(get_care_management_service),
) -> OperationalCohortResponse:
    return _run_service_call(
        service.get_operational_cohort,
        fallback_message="Internal care-management cohort retrieval error.",
    )


@router.get(
    "/cohort-patients",
    response_model=PatientListResponse,
    responses={503: {"model": ErrorResponse}},
    summary="Shared canonical 100-member patient selection list for Kidney Health, Timeline, and Insurance",
)
def get_operational_cohort_patients(
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> PatientListResponse:
    if op_store is None:
        raise CareManagementDomainError(
            status_code=503,
            code="OPERATIONAL_COHORT_UNAVAILABLE",
            message="Operational 100-member store is not configured.",
            patient_id=None,
        )

    def _fetch() -> PatientListResponse:
        rows = op_store.list_operational_patients()
        if search is not None and search.strip():
            needle = search.strip().lower()
            rows = [
                row
                for row in rows
                if needle in str(row.get("patient_id", "")).lower()
                or needle in str(row.get("patient_name", "")).lower()
            ]
        items = [PatientSummary.model_validate(row) for row in rows]
        page, pagination = paginate_items(items, limit=limit, offset=offset)
        return PatientListResponse(total=pagination.total, pagination=pagination, patients=page)

    return _run_service_call(
        _fetch,
        fallback_message="Unable to load canonical 100-member patient list.",
    )


@router.get(
    "/cohort-mapping",
    responses={503: {"model": ErrorResponse}},
    summary="Inspect validated canonical-to-source 100-member mapping metadata",
)
def get_operational_cohort_mapping(
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> dict[str, object]:
    if op_store is None:
        raise CareManagementDomainError(
            status_code=503,
            code="OPERATIONAL_COHORT_UNAVAILABLE",
            message="Operational 100-member store is not configured.",
            patient_id=None,
        )
    return _run_service_call(
        op_store.get_cohort_metadata,
        fallback_message="Unable to load 100-member mapping metadata.",
    )


@router.get(
    "/summary",
    response_model=CareManagementSummaryResponse,
    responses={503: {"model": ErrorResponse}},
    summary="Aggregate CKD risk breakdown and live persistent review counts for 100-member cohort",
)
def get_care_management_summary(
    risk_category: RiskCategoryLiteral | None = Query(default=None),
    review_status: str | None = Query(default=None),
    service: CareManagementService = Depends(get_care_management_service),
) -> CareManagementSummaryResponse:
    return _run_service_call(
        lambda: service.get_summary(risk_category=risk_category, review_status=review_status),
        fallback_message="Internal care-management aggregation error.",
    )


@router.get(
    "/members",
    response_model=CareManagementMemberListResponse,
    responses={503: {"model": ErrorResponse}},
    summary="List prioritized 100-member operational queue",
)
def get_care_management_members(
    risk_category: RiskCategoryLiteral | None = Query(default=None),
    ckd_stage: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    assigned_care_manager: str | None = Query(default=None),
    search: str | None = Query(default=None),
    include_unavailable: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    service: CareManagementService = Depends(get_care_management_service),
) -> CareManagementMemberListResponse:
    return _run_service_call(
        lambda: service.list_members(
            risk_category=risk_category,
            ckd_stage=ckd_stage,
            review_status=review_status,
            assigned_care_manager=assigned_care_manager,
            search=search,
            include_unavailable=include_unavailable,
            limit=limit,
            offset=offset,
        ),
        fallback_message="Internal care-management queue error.",
    )


@router.get(
    "/members/{member_ref}",
    response_model=CareManagementMemberDetailResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Retrieve member risk assessment, separated observed evidence, and care-manager prompt",
)
def get_care_management_member_detail(
    member_ref: str,
    service: CareManagementService = Depends(get_care_management_service),
) -> CareManagementMemberDetailResponse:
    return _run_service_call(
        lambda: service.get_member_detail(member_ref),
        fallback_message="Internal care-management member retrieval error.",
    )


@router.get(
    "/members/{member_ref}/explainability",
    response_model=MemberExplainabilityResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Retrieve exact TreeSHAP explainability and plain-language summary for a cohort member",
)
def get_member_explainability(
    member_ref: str,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberExplainabilityResponse:
    return _run_service_call(
        lambda: service.get_member_explainability(member_ref),
        fallback_message="Internal member explainability error.",
    )


@router.get(
    "/assignments",
    response_model=AssignmentListResponse,
    responses={503: {"model": ErrorResponse}},
    summary="List persistent care-manager assignments within the 100-member cohort",
)
def list_member_assignments(
    care_manager: str | None = Query(default=None),
    status: str | None = Query(default=None),
    service: CareManagementService = Depends(get_care_management_service),
) -> AssignmentListResponse:
    return _run_service_call(
        lambda: service.list_assignments(care_manager=care_manager, status=status),
        fallback_message="Internal assignment listing error.",
    )


@router.get(
    "/members/{member_ref}/assignment",
    response_model=MemberAssignmentResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Retrieve persistent care-manager assignment for one operational cohort member",
)
def get_member_assignment(
    member_ref: str,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberAssignmentResponse:
    return _run_service_call(
        lambda: service.get_assignment(member_ref),
        fallback_message="Internal assignment retrieval error.",
    )


@router.post(
    "/members/{member_ref}/assignment",
    response_model=MemberAssignmentResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Assign or reassign a care manager to an operational cohort member",
)
def assign_member(
    member_ref: str,
    payload: MemberAssignmentRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberAssignmentResponse:
    return _run_service_call(
        lambda: service.assign_member(member_ref, payload),
        fallback_message="Internal member assignment error.",
    )


@router.get(
    "/members/{member_ref}/review",
    response_model=MemberReviewResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Retrieve current persistent care-manager review state and notes",
)
def get_member_review(
    member_ref: str,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewResponse:
    return _run_service_call(
        lambda: service.get_review(member_ref),
        fallback_message="Internal review retrieval error.",
    )


@router.get(
    "/members/{member_ref}/review/history",
    response_model=MemberReviewHistoryResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Retrieve append-only audit history of review transitions and notes",
)
def get_member_review_history(
    member_ref: str,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewHistoryResponse:
    return _run_service_call(
        lambda: service.get_review_history(member_ref),
        fallback_message="Internal review history error.",
    )


@router.post(
    "/members/{member_ref}/review/start",
    response_model=MemberReviewResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Transition member review from PENDING_REVIEW to IN_REVIEW",
)
def start_member_review(
    member_ref: str,
    payload: ReviewActionRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewResponse:
    return _run_service_call(
        lambda: service.start_review(member_ref, payload),
        fallback_message="Internal review start error.",
    )


@router.post(
    "/members/{member_ref}/review/notes",
    response_model=MemberReviewResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Save persistent care-manager review notes and recommendations",
)
def save_member_review_notes(
    member_ref: str,
    payload: ReviewNotesRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewResponse:
    return _run_service_call(
        lambda: service.save_review_notes(member_ref, payload),
        fallback_message="Internal review notes error.",
    )


@router.post(
    "/members/{member_ref}/review/complete",
    response_model=MemberReviewResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Complete an active IN_REVIEW care-manager review",
)
def complete_member_review(
    member_ref: str,
    payload: ReviewActionRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewResponse:
    return _run_service_call(
        lambda: service.complete_review(member_ref, payload),
        fallback_message="Internal review completion error.",
    )


@router.post(
    "/members/{member_ref}/review/reopen",
    response_model=MemberReviewResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Explicitly reopen a COMPLETED review back to IN_REVIEW",
)
def reopen_member_review(
    member_ref: str,
    payload: ReviewActionRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> MemberReviewResponse:
    return _run_service_call(
        lambda: service.reopen_review(member_ref, payload),
        fallback_message="Internal review reopen error.",
    )


@router.get(
    "/follow-ups",
    response_model=FollowUpListResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="List and filter persistent follow-up calendar entries",
)
def list_follow_ups(
    member_ref: str | None = Query(default=None),
    care_manager: str | None = Query(default=None),
    status: str | None = Query(default=None),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    upcoming_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    service: CareManagementService = Depends(get_care_management_service),
) -> FollowUpListResponse:
    return _run_service_call(
        lambda: service.list_follow_ups(
            member_ref=member_ref,
            care_manager=care_manager,
            status=status,
            start_at=start_at,
            end_at=end_at,
            upcoming_only=upcoming_only,
            limit=limit,
            offset=offset,
        ),
        fallback_message="Internal follow-up listing error.",
    )


@router.post(
    "/follow-ups",
    response_model=FollowUpResponse,
    responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Schedule a timezone-explicit care-manager follow-up for a cohort member",
)
def create_follow_up(
    payload: FollowUpCreateRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> FollowUpResponse:
    return _run_service_call(
        lambda: service.create_follow_up(payload),
        fallback_message="Internal follow-up creation error.",
    )


@router.patch(
    "/follow-ups/{follow_up_id}",
    response_model=FollowUpResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Update or reschedule a SCHEDULED follow-up calendar entry",
)
def update_follow_up(
    follow_up_id: str,
    payload: FollowUpUpdateRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> FollowUpResponse:
    return _run_service_call(
        lambda: service.update_follow_up(follow_up_id, payload),
        fallback_message="Internal follow-up update error.",
    )


@router.post(
    "/follow-ups/{follow_up_id}/complete",
    response_model=FollowUpResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Mark a SCHEDULED follow-up entry as COMPLETED",
)
def complete_follow_up(
    follow_up_id: str,
    payload: FollowUpStatusActionRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> FollowUpResponse:
    return _run_service_call(
        lambda: service.complete_follow_up(follow_up_id, payload),
        fallback_message="Internal follow-up completion error.",
    )


@router.post(
    "/follow-ups/{follow_up_id}/cancel",
    response_model=FollowUpResponse,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Cancel a SCHEDULED follow-up entry",
)
def cancel_follow_up(
    follow_up_id: str,
    payload: FollowUpStatusActionRequest,
    service: CareManagementService = Depends(get_care_management_service),
) -> FollowUpResponse:
    return _run_service_call(
        lambda: service.cancel_follow_up(follow_up_id, payload),
        fallback_message="Internal follow-up cancellation error.",
    )

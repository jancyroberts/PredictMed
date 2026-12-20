"""FastAPI routes for Module 17.1 Candidate ML Experiment Evaluation (synthetic-only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from predictmed.agents.experiments import (
    ApprovalGateError,
    CandidateExperimentResult,
    CandidateExperimentRunRequest,
    CandidateExperimentService,
    DuplicateExperimentIdError,
    ExperimentListResponse,
    ExperimentNotFoundError,
    WorkflowReferenceNotFoundError,
)
from predictmed.agents.orchestration import WorkflowStoreError
from predictmed.api.errors import (
    ExperimentAuthorizationApiError,
    ExperimentConflictApiError,
    ExperimentNotFoundApiError,
    WorkflowStorageUnavailableApiError,
)
from predictmed.api.schemas import ErrorResponse

router = APIRouter(prefix="/api/v1/agents/experiments", tags=["Candidate Experiments"])

_DEFAULT_EXPERIMENT_SERVICE = CandidateExperimentService()


def get_experiment_service(request: Request) -> CandidateExperimentService:
    """Inject configured CandidateExperimentService from app.state."""
    return getattr(request.app.state, "experiment_service", _DEFAULT_EXPERIMENT_SERVICE)


@router.post(
    "/run",
    response_model=CandidateExperimentResult,
    responses={
        403: {
            "model": ErrorResponse,
            "description": "Candidate lacks explicit human approval, was rejected, or failed leakage checks",
        },
        404: {"model": ErrorResponse, "description": "Referenced workflow or candidate not found"},
        409: {"model": ErrorResponse, "description": "Duplicate experiment_id or hash/module/horizon mismatch"},
        503: {"model": ErrorResponse, "description": "Persistent storage error"},
    },
    summary="Execute approval-gated baseline vs candidate feature-subset experiment",
    description=(
        "Verifies explicit human approval (APPROVED_FOR_EXPERIMENT), feature-subset SHA-256 hash, "
        "module/horizon compatibility, leakage audit pass, and train/validation isolation before "
        "running matched baseline and candidate-subset evaluations. Never modifies frozen serving "
        "models or accesses locked test splits. "
        "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE."
    ),
)
def post_run_candidate_experiment(
    payload: CandidateExperimentRunRequest,
    service: CandidateExperimentService = Depends(get_experiment_service),
) -> CandidateExperimentResult:
    """Run an explicitly human-approved candidate ML evaluation against baseline."""
    try:
        return service.run_experiment(payload)
    except WorkflowReferenceNotFoundError as exc:
        raise ExperimentNotFoundApiError(str(exc)) from exc
    except ApprovalGateError as exc:
        raise ExperimentAuthorizationApiError(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
        ) from exc
    except DuplicateExperimentIdError as exc:
        raise ExperimentConflictApiError(str(exc)) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.get(
    "",
    response_model=ExperimentListResponse,
    responses={503: {"model": ErrorResponse}},
    summary="List persisted or in-memory candidate experiment evaluation results",
)
def list_candidate_experiments(
    workflow_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    service: CandidateExperimentService = Depends(get_experiment_service),
) -> ExperimentListResponse:
    """List candidate experiment comparison results newest-first."""
    try:
        return service.list_experiments(workflow_id=workflow_id, limit=limit, offset=offset)
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.get(
    "/{experiment_id}",
    response_model=CandidateExperimentResult,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown experiment_id"},
        503: {"model": ErrorResponse},
    },
    summary="Inspect a candidate experiment comparison result by ID",
)
def get_candidate_experiment(
    experiment_id: str,
    service: CandidateExperimentService = Depends(get_experiment_service),
) -> CandidateExperimentResult:
    """Retrieve one candidate experiment evaluation result by ``experiment_id``."""
    try:
        return service.get_experiment(experiment_id)
    except ExperimentNotFoundError as exc:
        raise ExperimentNotFoundApiError(str(exc)) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc

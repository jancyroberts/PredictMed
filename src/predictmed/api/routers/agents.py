"""FastAPI routes for Module 16.1/16.2 Agent Workflow Orchestration (synthetic-only)."""

from __future__ import annotations

from datetime import UTC, datetime
import os
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from predictmed.agents.feature_selection.schemas import (
    DEFAULT_STRATEGIES,
    FeatureSelectionStrategy,
)
from predictmed.agents.orchestration import (
    DuplicateWorkflowIdError,
    InvalidWorkflowTransitionError,
    MODULE_ALLOWED_MODEL_FAMILIES,
    MODULE_DEFAULT_MODEL_FAMILY,
    ORCHESTRATION_GOVERNANCE_DISCLAIMER,
    WorkflowCoordinator,
    WorkflowEventsResponse,
    WorkflowHealthResponse,
    WorkflowIdempotencyConflictError,
    WorkflowListResponse,
    WorkflowNotFoundError,
    WorkflowResumeError,
    WorkflowResumeRequest,
    WorkflowRunRequest,
    WorkflowStatusResponse,
    WorkflowState,
    WorkflowStoreError,
)
from predictmed.api.config import get_settings
from predictmed.api.errors import (
    CareManagementDomainError,
    WorkflowConflictApiError,
    WorkflowIdempotencyConflictApiError,
    WorkflowNotFoundApiError,
    WorkflowResumeRejectedApiError,
    WorkflowStorageUnavailableApiError,
)
from predictmed.api.schemas import ErrorResponse
from predictmed.mlops.tracking import _is_http_endpoint_reachable

router = APIRouter(prefix="/api/v1/agents", tags=["Agent Orchestration"])

_DEFAULT_COORDINATOR = WorkflowCoordinator()


def get_workflow_coordinator(request: Request) -> WorkflowCoordinator:
    """Inject workflow coordinator stored on app.state cleanly."""
    return getattr(request.app.state, "workflow_coordinator", _DEFAULT_COORDINATOR)


@router.get(
    "/workflow/health",
    response_model=WorkflowHealthResponse,
    responses={503: {"model": WorkflowHealthResponse}},
    summary="Check Module 16.1/16.2 agent orchestration & durable storage health",
)
def get_agent_workflow_health(
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowHealthResponse | JSONResponse:
    """Report orchestrator readiness, MLflow connectivity, and accurate storage health."""
    payload = coordinator.check_health()
    if not payload.storage_healthy:
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    return payload


@router.get(
    "/workflows",
    response_model=WorkflowListResponse,
    responses={503: {"model": ErrorResponse, "description": "Persistent storage failure"}},
    summary="List persisted or in-memory orchestrated feature-selection workflows",
)
def list_agent_workflows(
    state: WorkflowState | None = Query(default=None, description="Optional workflow state filter"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowListResponse:
    """Return paginated workflow snapshots ordered newest-first."""
    try:
        return coordinator.list_workflows(state=state, limit=limit, offset=offset)
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.post(
    "/workflow/run",
    response_model=WorkflowStatusResponse,
    responses={
        409: {
            "model": ErrorResponse,
            "description": "Duplicate workflow_id or idempotency key parameter conflict",
        },
        422: {
            "model": ErrorResponse,
            "description": "Schema or forbidden test-split validation error",
        },
        503: {
            "model": ErrorResponse,
            "description": "Configured persistent storage failure (no silent fallback)",
        },
    },
    summary="Execute an orchestrated single-module, single-horizon feature-selection workflow",
    description=(
        "Validates manifests, feature contracts, and split isolation before invoking Module 15.1 "
        "FeatureSelectionAgent strictly on permitted train/validation data. Supports idempotency_key "
        "deduplication and durable JSON persistence across restarts without PostgreSQL. "
        "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE."
    ),
)
def post_agent_workflow_run(
    payload: WorkflowRunRequest,
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowStatusResponse:
    """Run an orchestrated feature-selection workflow and return its recorded status."""
    try:
        return coordinator.run_workflow(payload)
    except DuplicateWorkflowIdError as exc:
        raise WorkflowConflictApiError(str(exc)) from exc
    except WorkflowIdempotencyConflictError as exc:
        raise WorkflowIdempotencyConflictApiError(str(exc)) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.get(
    "/workflow/{workflow_id}",
    response_model=WorkflowStatusResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown workflow_id"},
        503: {"model": ErrorResponse, "description": "Persistent storage failure"},
    },
    summary="Inspect orchestrated workflow status, recovery metadata, ranking, and HIL review state",
)
def get_agent_workflow_status(
    workflow_id: str,
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowStatusResponse:
    """Retrieve the workflow state snapshot for ``workflow_id`` from configured storage."""
    try:
        return coordinator.get_workflow(workflow_id)
    except WorkflowNotFoundError as exc:
        raise WorkflowNotFoundApiError(workflow_id) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.get(
    "/workflow/{workflow_id}/events",
    response_model=WorkflowEventsResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown workflow_id"},
        503: {"model": ErrorResponse, "description": "Persistent storage failure"},
    },
    summary="List chronological immutable orchestration events for a workflow",
)
def get_agent_workflow_events(
    workflow_id: str,
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowEventsResponse:
    """Retrieve ordered state transitions and audit events for ``workflow_id``."""
    try:
        return coordinator.get_workflow_events(workflow_id)
    except WorkflowNotFoundError as exc:
        raise WorkflowNotFoundApiError(workflow_id) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


class WorkflowHumanReviewActionRequest(BaseModel):
    """Explicit human decision submitted for a HUMAN_REVIEW_PENDING workflow."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewer_id: str = Field(..., min_length=2, max_length=120)
    decision: Literal[
        "acknowledged_pending",
        "approved_for_experiment",
        "rejected",
    ]
    notes: str = Field(
        default="Human review decision recorded via Agent Activity workspace",
        min_length=3,
        max_length=1000,
    )


class AgentStrategiesResponse(BaseModel):
    """Available deterministic feature-selection strategies and module compatibility."""

    model_config = ConfigDict(extra="forbid")

    strategies: list[str]
    default_strategies: list[str]
    supported_modules: dict[str, dict[str, object]]
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER


class MlflowExperimentOverviewItem(BaseModel):
    """Summary of one MLflow experiment returned by read-only tracking inspection."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    name: str
    lifecycle_stage: str
    run_count: int = 0


class MlflowRegisteredModelItem(BaseModel):
    """Summary of one MLflow registered model and its versions."""

    model_config = ConfigDict(extra="forbid")

    name: str
    latest_versions: list[dict[str, str | None]] = Field(default_factory=list)


class MlflowRunOverviewItem(BaseModel):
    """Structured snapshot of a single recorded MLflow run without fabricated fields."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    experiment_id: str
    experiment_name: str
    run_name: str | None = None
    status: str
    start_time_utc: str | None = None
    parent_run_id: str | None = None
    workflow_id: str | None = None
    candidate_id: str | None = None
    predictmed_module: str | None = None
    horizon_days: int | None = None
    selection_method: str | None = None
    feature_count: int | None = None
    original_feature_count: int | None = None
    feature_subset_sha256: str | None = None
    leakage_audit_passed: str | None = None
    approval_status: str | None = None
    reviewer_decision: str | None = None
    auto_promotion: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)


class MlflowOverviewResponse(BaseModel):
    """Fail-open overview of MLflow tracking server runs, experiments, and models."""

    model_config = ConfigDict(extra="forbid")

    mlflow_available: bool
    tracking_uri: str | None = None
    degraded_reason: str | None = None
    experiments: list[MlflowExperimentOverviewItem] = Field(default_factory=list)
    registered_models: list[MlflowRegisteredModelItem] = Field(default_factory=list)
    feature_selection_runs: list[MlflowRunOverviewItem] = Field(default_factory=list)
    recent_runs: list[MlflowRunOverviewItem] = Field(default_factory=list)
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER


def _to_iso_utc(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC).isoformat()


def _safe_int(val: object) -> int | None:
    if val is None:
        return None
    try:
        return int(str(val))
    except ValueError:
        return None


@router.get(
    "/strategies",
    response_model=AgentStrategiesResponse,
    summary="List available autonomous feature-selection strategies and module constraints",
)
def get_agent_strategies() -> AgentStrategiesResponse:
    """Return actual implemented Module 15/16 strategies and allowed model families."""
    return AgentStrategiesResponse(
        strategies=[s.value for s in FeatureSelectionStrategy],
        default_strategies=[s.value for s in DEFAULT_STRATEGIES],
        supported_modules={
            mod: {
                "horizons": [90, 180],
                "default_model_family": MODULE_DEFAULT_MODEL_FAMILY[mod],
                "allowed_model_families": sorted(MODULE_ALLOWED_MODEL_FAMILIES[mod]),
            }
            for mod in ("module11", "module13")
        },
    )


@router.get(
    "/mlflow/overview",
    response_model=MlflowOverviewResponse,
    summary="Inspect live MLflow experiments, feature-selection runs, and registered models (fail-open)",
)
def get_mlflow_overview(request: Request) -> MlflowOverviewResponse:
    """Query the MLflow tracking server safely; returns honest empty lists when unreachable."""
    settings = getattr(request.app.state, "settings", None) or get_settings()
    tracking_uri = (
        os.environ.get("MLFLOW_TRACKING_URI")
        or getattr(settings, "mlflow_tracking_uri", "http://127.0.0.1:5000")
    )
    if not tracking_uri or not _is_http_endpoint_reachable(tracking_uri, timeout_seconds=1.5):
        return MlflowOverviewResponse(
            mlflow_available=False,
            tracking_uri=tracking_uri,
            degraded_reason=f"MLflow tracking server unreachable at {tracking_uri}",
        )
    try:
        from mlflow.tracking import MlflowClient

        client = MlflowClient(tracking_uri=tracking_uri)
        experiments_raw = client.search_experiments(max_results=50)
        exp_names = {exp.experiment_id: exp.name for exp in experiments_raw}
        exp_ids = [exp.experiment_id for exp in experiments_raw]

        runs_raw = client.search_runs(exp_ids, max_results=100) if exp_ids else []
        run_counts: dict[str, int] = {}
        recent_items: list[MlflowRunOverviewItem] = []
        fs_items: list[MlflowRunOverviewItem] = []

        for r in runs_raw:
            exp_id = r.info.experiment_id
            run_counts[exp_id] = run_counts.get(exp_id, 0) + 1
            tags = r.data.tags or {}
            params = r.data.params or {}
            feat_count = _safe_int(params.get("feature_count") or tags.get("feature_contract_count"))
            excl_count = _safe_int(params.get("excluded_feature_count"))
            orig_count = (
                feat_count + excl_count
                if feat_count is not None and excl_count is not None
                else None
            )
            item = MlflowRunOverviewItem(
                run_id=r.info.run_id,
                experiment_id=exp_id,
                experiment_name=exp_names.get(exp_id, exp_id),
                run_name=tags.get("mlflow.runName") or r.info.run_name,
                status=r.info.status,
                start_time_utc=_to_iso_utc(getattr(r.info, "start_time", None)),
                parent_run_id=tags.get("mlflow.parentRunId"),
                workflow_id=tags.get("workflow_id") or params.get("workflow_id"),
                candidate_id=tags.get("candidate_id") or params.get("candidate_id"),
                predictmed_module=tags.get("predictmed_module"),
                horizon_days=_safe_int(tags.get("horizon_days")),
                selection_method=tags.get("selection_method") or params.get("selection_method"),
                feature_count=feat_count,
                original_feature_count=orig_count,
                feature_subset_sha256=(
                    tags.get("feature_subset_sha256") or params.get("feature_subset_sha256")
                ),
                leakage_audit_passed=(
                    tags.get("leakage_audit_passed") or params.get("leakage_audit_passed")
                ),
                approval_status=tags.get("approval_status") or params.get("approval_status"),
                reviewer_decision=tags.get("reviewer_decision") or params.get("reviewer_decision"),
                auto_promotion=tags.get("auto_promotion"),
                metrics={str(k): float(v) for k, v in (r.data.metrics or {}).items()},
            )
            recent_items.append(item)
            if exp_names.get(exp_id) == "PredictMed_Autonomous_Feature_Selection":
                fs_items.append(item)

        reg_models_raw = client.search_registered_models(max_results=50)
        reg_models = [
            MlflowRegisteredModelItem(
                name=m.name,
                latest_versions=[
                    {
                        "version": str(getattr(v, "version", "")),
                        "current_stage": getattr(v, "current_stage", None),
                        "status": getattr(v, "status", None),
                        "run_id": getattr(v, "run_id", None),
                    }
                    for v in (getattr(m, "latest_versions", None) or [])
                ],
            )
            for m in reg_models_raw
        ]

        return MlflowOverviewResponse(
            mlflow_available=True,
            tracking_uri=tracking_uri,
            experiments=[
                MlflowExperimentOverviewItem(
                    experiment_id=exp.experiment_id,
                    name=exp.name,
                    lifecycle_stage=exp.lifecycle_stage,
                    run_count=run_counts.get(exp.experiment_id, 0),
                )
                for exp in experiments_raw
            ],
            registered_models=reg_models,
            feature_selection_runs=fs_items,
            recent_runs=recent_items[:40],
        )
    except Exception as exc:  # pragma: no cover - defensive runtime fallback
        return MlflowOverviewResponse(
            mlflow_available=False,
            tracking_uri=tracking_uri,
            degraded_reason=f"MLflow query failed safely: {exc}",
        )


@router.post(
    "/workflow/{workflow_id}/review",
    response_model=WorkflowStatusResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown workflow_id"},
        409: {"model": ErrorResponse, "description": "Workflow not in HUMAN_REVIEW_PENDING state"},
        422: {"model": ErrorResponse, "description": "Validation error"},
        503: {"model": ErrorResponse, "description": "Persistent storage failure"},
    },
    summary="Record explicit human review decision for a feature-selection workflow",
)
def post_agent_workflow_review(
    workflow_id: str,
    payload: WorkflowHumanReviewActionRequest,
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowStatusResponse:
    """Complete HIL review explicitly without automatic model promotion."""
    try:
        return coordinator.complete_human_review(
            workflow_id,
            reviewer_id=payload.reviewer_id,
            decision=payload.decision,
            notes=payload.notes,
        )
    except WorkflowNotFoundError as exc:
        raise WorkflowNotFoundApiError(workflow_id) from exc
    except InvalidWorkflowTransitionError as exc:
        raise WorkflowConflictApiError(str(exc)) from exc
    except ValueError as exc:
        raise CareManagementDomainError(status_code=422, code="VALIDATION_ERROR", message=str(exc)) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc


@router.post(
    "/workflow/{workflow_id}/resume",
    response_model=WorkflowStatusResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown workflow_id"},
        409: {"model": ErrorResponse, "description": "Workflow not eligible for safe resume"},
        503: {"model": ErrorResponse, "description": "Persistent storage failure"},
    },
    summary="Safely resume an eligible interrupted workflow with mandatory input re-validation",
)
def post_agent_workflow_resume(
    workflow_id: str,
    payload: WorkflowResumeRequest | None = None,
    coordinator: WorkflowCoordinator = Depends(get_workflow_coordinator),
) -> WorkflowStatusResponse:
    """Resume an interrupted workflow only if resume eligibility and data validation pass."""
    reason = payload.reason if payload is not None else "Controlled resume requested via API"
    try:
        return coordinator.resume_workflow(workflow_id, reason=reason)
    except WorkflowNotFoundError as exc:
        raise WorkflowNotFoundApiError(workflow_id) from exc
    except WorkflowResumeError as exc:
        raise WorkflowResumeRejectedApiError(str(exc)) from exc
    except WorkflowStoreError as exc:
        raise WorkflowStorageUnavailableApiError(str(exc)) from exc

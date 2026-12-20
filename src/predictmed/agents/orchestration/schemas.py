"""Pydantic request, validation, review, persistence, and response schemas (Module 16.1/16.2)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from predictmed.agents.feature_selection.schemas import (
    DEFAULT_STRATEGIES,
    FeatureSelectionStrategy,
)
from predictmed.agents.orchestration.workflow_events import WorkflowEvent
from predictmed.agents.orchestration.workflow_state import TERMINAL_WORKFLOW_STATES, WorkflowState
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateStatus,
    TargetModule,
    TaskType,
)

ORCHESTRATION_SCHEMA_VERSION = "1.1.0"

ORCHESTRATION_GOVERNANCE_DISCLAIMER = (
    "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — "
    "NOT_APPROVED_FOR_CLINICAL_USE. Orchestrated feature-selection workflows operate "
    "strictly on permitted training/validation splits; completed workflows do not "
    "approve or promote candidates."
)

MODULE_ALLOWED_MODEL_FAMILIES: dict[TargetModule, frozenset[str]] = {
    "module11": frozenset({"logistic_regression", "random_forest", "xgboost"}),
    "module13": frozenset({"ridge", "random_forest", "hist_gradient_boosting"}),
}

MODULE_DEFAULT_MODEL_FAMILY: dict[TargetModule, str] = {
    "module11": "xgboost",
    "module13": "hist_gradient_boosting",
}

ModelFamilyLiteral = Literal[
    "logistic_regression",
    "random_forest",
    "xgboost",
    "ridge",
    "hist_gradient_boosting",
]


class WorkflowExecutionStatus(str, Enum):
    """Runtime execution lifecycle status orthogonal to stage state."""

    ACTIVE = "ACTIVE"
    AWAITING_HUMAN_REVIEW = "AWAITING_HUMAN_REVIEW"
    INTERRUPTED = "INTERRUPTED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class WorkflowRunRequest(BaseModel):
    """Explicit single-module, single-horizon request for orchestrated feature selection."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str | None = Field(default=None, min_length=3, max_length=120)
    idempotency_key: str | None = Field(default=None, min_length=3, max_length=128)
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    model_family: ModelFamilyLiteral | None = None
    strategies: tuple[FeatureSelectionStrategy, ...] = DEFAULT_STRATEGIES
    expected_feature_contract_sha256: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
    )
    dataset_manifest_path: str | None = None
    split_manifest_path: str | None = None
    train_path: str | None = None
    validation_path: str | None = None
    selection_split: str = Field(default="train_cv+validation")
    dataset_version: str = Field(
        default="PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1",
        min_length=3,
    )
    n_splits: int = Field(default=5, ge=2, le=10)
    random_seed: int = Field(default=42)
    max_missing_rate_pct: float = Field(default=40.0, gt=0.0, le=100.0)
    min_target_abs_corr: float = Field(default=0.02, ge=0.0, lt=1.0)
    redundancy_corr_threshold: float = Field(default=0.90, gt=0.0, le=1.0)
    importance_min_cum_weight: float = Field(default=0.95, gt=0.1, le=1.0)
    importance_top_k: int | None = Field(default=None, ge=3, le=67)
    track_mlflow: bool | None = None
    mlflow_tracking_uri: str | None = None
    mlflow_experiment_name: str = AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME

    @field_validator("selection_split")
    @classmethod
    def _reject_locked_test_selection_split(cls, value: str) -> str:
        norm = value.strip().lower()
        if any(tok in norm for tok in ("test", "locked_test", "holdout_test")):
            raise ValueError(
                f"selection_split={value!r} is forbidden: locked test partitions cannot be accessed."
            )
        return value

    @model_validator(mode="after")
    def _validate_module_and_model_separation(self) -> "WorkflowRunRequest":
        chosen_family = self.model_family or MODULE_DEFAULT_MODEL_FAMILY[self.target_module]
        allowed = MODULE_ALLOWED_MODEL_FAMILIES[self.target_module]
        if chosen_family not in allowed:
            raise ValueError(
                f"model_family={chosen_family!r} is incompatible with target_module={self.target_module!r}. "
                f"Allowed families: {sorted(allowed)}"
            )
        if not self.strategies:
            raise ValueError("strategies must include at least one FeatureSelectionStrategy.")
        return self

    def resolved_model_family(self) -> ModelFamilyLiteral:
        """Return the explicit or module-default model family."""
        return self.model_family or MODULE_DEFAULT_MODEL_FAMILY[self.target_module]  # type: ignore[return-value]

    def resolved_task_type(self) -> TaskType:
        """Return ``classification`` for Module 11 and ``regression`` for Module 13."""
        return "classification" if self.target_module == "module11" else "regression"


class WorkflowResumeRequest(BaseModel):
    """Optional caller metadata when requesting controlled recovery of an interrupted workflow."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: str = Field(
        default="Controlled resume requested after interruption detection",
        min_length=3,
        max_length=500,
    )


class DataValidationResult(BaseModel):
    """Pre-execution safety, manifest, contract, and split-isolation audit report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    dataset_manifest_path: str | None = None
    dataset_manifest_sha256: str | None = None
    split_manifest_path: str | None = None
    split_manifest_sha256: str | None = None
    train_path: str | None = None
    train_sha256: str | None = None
    validation_path: str | None = None
    validation_sha256: str | None = None
    expected_feature_contract_sha256: str
    observed_feature_contract_sha256: str | None = None
    patient_overlap_count: int = Field(default=0, ge=0)
    future_features_detected: list[str] = Field(default_factory=list)
    locked_test_rejected: bool = False
    train_rows: int = Field(default=0, ge=0)
    train_patients: int = Field(default=0, ge=0)
    validation_rows: int = Field(default=0, ge=0)
    validation_patients: int = Field(default=0, ge=0)
    patient_grouped_cv_verified: bool = False
    checks_passed: list[str] = Field(default_factory=list)
    failure_reason: str | None = None


class HumanReviewRecord(BaseModel):
    """Structured human-in-the-loop governance gate record attached after recommendation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    review_id: str = Field(default_factory=lambda: f"rev-{uuid4().hex[:12]}")
    workflow_id: str
    review_status: Literal[
        "HUMAN_REVIEW_PENDING",
        "REVIEW_ACKNOWLEDGED_PENDING_APPROVAL",
        "APPROVED_FOR_EXPERIMENT",
        "REJECTED",
    ] = "HUMAN_REVIEW_PENDING"
    recommended_candidate_id: str | None = None
    recommended_feature_count: int | None = None
    recommended_subset_sha256: str | None = None
    candidate_approval_status: CandidateStatus = CandidateStatus.VALIDATION_PENDING
    requires_explicit_human_approval: Literal[True] = True
    auto_promoted_to_serving: Literal[False] = False
    reviewer_id: str | None = None
    reviewer_notes: str | None = None
    created_at_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    reviewed_at_utc: datetime | None = None


class RankedCandidateSnapshot(BaseModel):
    """Compact JSON-safe view of a ranked candidate returned in workflow API responses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rank: int = Field(..., ge=1)
    candidate_id: str
    candidate_version: str
    strategy: str
    feature_count: int = Field(..., ge=1)
    feature_subset_sha256: str
    composite_score: float
    validation_primary_metric_name: str
    validation_primary_metric_value: float | None = None
    cv_primary_metric_name: str
    cv_primary_metric_value: float | None = None
    leakage_audit_passed: bool
    approval_status: CandidateStatus
    auto_promoted_to_serving: Literal[False] = False
    ranking_reason: str


class StateTransitionEntry(BaseModel):
    """Recorded transition entry in a workflow's execution timeline."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    execution_id: str | None = None
    from_state: WorkflowState | None
    to_state: WorkflowState
    timestamp_utc: datetime
    reason: str


class WorkflowStatusResponse(BaseModel):
    """Structured workflow snapshot returned by coordinator and FastAPI endpoints."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    execution_id: str | None = None
    execution_attempt: int = Field(default=1, ge=1)
    execution_status: WorkflowExecutionStatus = WorkflowExecutionStatus.ACTIVE
    idempotency_key: str | None = None
    deduplicated_from_idempotency_key: bool = False
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    task_type: TaskType
    model_family: str
    current_state: WorkflowState
    is_terminal: bool
    interrupted: bool = False
    interrupted_from_state: WorkflowState | None = None
    resume_eligible: bool = False
    resume_ineligible_reason: str | None = None
    created_at_utc: datetime
    updated_at_utc: datetime
    completed_at_utc: datetime | None = None
    state_history: list[StateTransitionEntry] = Field(default_factory=list)
    data_validation: DataValidationResult | None = None
    feature_contract_sha256: str
    dataset_manifest_sha256: str | None = None
    split_manifest_sha256: str | None = None
    recommended_candidate_id: str | None = None
    recommended_candidate_score: float | None = None
    candidate_count: int = Field(default=0, ge=0)
    ranked_candidates: list[RankedCandidateSnapshot] = Field(default_factory=list)
    recommendation_explanation: str | None = None
    human_review: HumanReviewRecord | None = None
    mlflow_experiment_name: str = AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    mlflow_orchestration_run_id: str | None = None
    mlflow_agent_workflow_run_id: str | None = None
    mlflow_candidate_run_ids: dict[str, str | None] = Field(default_factory=dict)
    mlflow_degraded_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    validation_limitations: list[str] = Field(default_factory=list)
    storage_backend: str = "in_memory"
    persistence_mode: str = "in_memory_process_local"
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER

    @model_validator(mode="after")
    def _ensure_terminal_flag_consistent(self) -> "WorkflowStatusResponse":
        self.is_terminal = self.current_state in TERMINAL_WORKFLOW_STATES
        return self


class WorkflowListResponse(BaseModel):
    """Paginated listing of persisted or in-memory orchestration workflows."""

    model_config = ConfigDict(extra="forbid")

    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1)
    offset: int = Field(..., ge=0)
    returned: int = Field(..., ge=0)
    workflows: list[WorkflowStatusResponse]
    storage_backend: str
    persistence_mode: str
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER


class WorkflowEventsResponse(BaseModel):
    """Ordered audit event stream for a single orchestrated workflow."""

    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    execution_id: str | None = None
    current_state: WorkflowState
    event_count: int = Field(..., ge=0)
    events: list[WorkflowEvent]
    storage_backend: str = "in_memory"
    persistence_mode: str = "in_memory_process_local"
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER


class WorkflowHealthResponse(BaseModel):
    """Health & readiness summary for the Module 16.1/16.2 orchestration layer."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    orchestrator_ready: bool
    supported_modules: list[TargetModule]
    supported_horizons: list[int]
    mlflow_experiment_name: str
    mlflow_available: bool
    mlflow_degraded_reason: str | None = None
    storage_backend: str
    storage_healthy: bool
    storage_location: str | None = None
    storage_error: str | None = None
    persistence_mode: str
    persistence_limitation: str
    active_workflows: int = Field(..., ge=0)
    interrupted_workflows: int = Field(default=0, ge=0)
    recovered_workflows_count: int = Field(default=0, ge=0)
    total_workflows: int = Field(..., ge=0)
    governance_disclaimer: str = ORCHESTRATION_GOVERNANCE_DISCLAIMER

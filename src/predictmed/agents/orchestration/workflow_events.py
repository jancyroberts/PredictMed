"""Structured immutable event records for orchestrated agent workflows."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from predictmed.agents.orchestration.workflow_state import WorkflowState


class WorkflowEventType(str, Enum):
    """Event categories emitted during orchestrated workflow execution."""

    WORKFLOW_CREATED = "WORKFLOW_CREATED"
    STAGE_TRANSITION = "STAGE_TRANSITION"
    VALIDATION_PASSED = "VALIDATION_PASSED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    AGENT_EXECUTION_STARTED = "AGENT_EXECUTION_STARTED"
    AGENT_EXECUTION_COMPLETED = "AGENT_EXECUTION_COMPLETED"
    CANDIDATE_EVALUATION_RECORDED = "CANDIDATE_EVALUATION_RECORDED"
    CANDIDATE_RANKING_RECORDED = "CANDIDATE_RANKING_RECORDED"
    RECOMMENDATION_RECORDED = "RECOMMENDATION_RECORDED"
    HUMAN_REVIEW_PENDING_SET = "HUMAN_REVIEW_PENDING_SET"
    HUMAN_REVIEW_DECISION_RECORDED = "HUMAN_REVIEW_DECISION_RECORDED"
    MLFLOW_LOGGED = "MLFLOW_LOGGED"
    WARNING_EMITTED = "WARNING_EMITTED"
    WORKFLOW_COMPLETED = "WORKFLOW_COMPLETED"
    WORKFLOW_FAILED = "WORKFLOW_FAILED"
    WORKFLOW_CANCELLED = "WORKFLOW_CANCELLED"
    WORKFLOW_INTERRUPTION_DETECTED = "WORKFLOW_INTERRUPTION_DETECTED"
    WORKFLOW_RESUMED = "WORKFLOW_RESUMED"
    WORKFLOW_RESUME_REJECTED = "WORKFLOW_RESUME_REJECTED"
    IDEMPOTENT_REPLAY = "IDEMPOTENT_REPLAY"


class WorkflowEvent(BaseModel):
    """Single immutable audit event emitted by workflow orchestration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(default_factory=lambda: f"evt-{uuid4().hex[:12]}")
    workflow_id: str = Field(..., min_length=3, max_length=120)
    execution_id: str | None = Field(default=None, min_length=3, max_length=120)
    timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    event_type: WorkflowEventType
    stage: WorkflowState
    from_state: WorkflowState | None = None
    to_state: WorkflowState | None = None
    message: str = Field(..., min_length=1)
    details: dict[str, Any] = Field(default_factory=dict)


def create_workflow_event(
    *,
    workflow_id: str,
    event_type: WorkflowEventType,
    stage: WorkflowState,
    message: str,
    execution_id: str | None = None,
    from_state: WorkflowState | None = None,
    to_state: WorkflowState | None = None,
    details: dict[str, Any] | None = None,
) -> WorkflowEvent:
    """Construct a timestamped immutable ``WorkflowEvent`` instance."""
    return WorkflowEvent(
        workflow_id=workflow_id,
        execution_id=execution_id,
        event_type=event_type,
        stage=stage,
        from_state=from_state,
        to_state=to_state,
        message=message,
        details=dict(details or {}),
    )

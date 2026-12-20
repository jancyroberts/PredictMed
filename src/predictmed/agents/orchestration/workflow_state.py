"""Typed workflow state machine for Module 16.1 agent workflow orchestration."""

from __future__ import annotations

from enum import Enum


class WorkflowState(str, Enum):
    """Canonical lifecycle states for an orchestrated feature-selection workflow."""

    WORKFLOW_CREATED = "WORKFLOW_CREATED"
    DATA_VALIDATION = "DATA_VALIDATION"
    FEATURE_SELECTION = "FEATURE_SELECTION"
    CANDIDATE_EVALUATION = "CANDIDATE_EVALUATION"
    CANDIDATE_RANKING = "CANDIDATE_RANKING"
    RECOMMENDATION_GENERATED = "RECOMMENDATION_GENERATED"
    HUMAN_REVIEW_PENDING = "HUMAN_REVIEW_PENDING"
    WORKFLOW_COMPLETED = "WORKFLOW_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_WORKFLOW_STATES: frozenset[WorkflowState] = frozenset(
    {
        WorkflowState.WORKFLOW_COMPLETED,
        WorkflowState.FAILED,
        WorkflowState.CANCELLED,
    }
)

WORKFLOW_STAGE_ORDER: tuple[WorkflowState, ...] = (
    WorkflowState.WORKFLOW_CREATED,
    WorkflowState.DATA_VALIDATION,
    WorkflowState.FEATURE_SELECTION,
    WorkflowState.CANDIDATE_EVALUATION,
    WorkflowState.CANDIDATE_RANKING,
    WorkflowState.RECOMMENDATION_GENERATED,
    WorkflowState.HUMAN_REVIEW_PENDING,
    WorkflowState.WORKFLOW_COMPLETED,
)

ALLOWED_WORKFLOW_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.WORKFLOW_CREATED: frozenset(
        {
            WorkflowState.DATA_VALIDATION,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.DATA_VALIDATION: frozenset(
        {
            WorkflowState.FEATURE_SELECTION,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.FEATURE_SELECTION: frozenset(
        {
            WorkflowState.CANDIDATE_EVALUATION,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.CANDIDATE_EVALUATION: frozenset(
        {
            WorkflowState.CANDIDATE_RANKING,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.CANDIDATE_RANKING: frozenset(
        {
            WorkflowState.RECOMMENDATION_GENERATED,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.RECOMMENDATION_GENERATED: frozenset(
        {
            WorkflowState.HUMAN_REVIEW_PENDING,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.HUMAN_REVIEW_PENDING: frozenset(
        {
            WorkflowState.WORKFLOW_COMPLETED,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.WORKFLOW_COMPLETED: frozenset(),
    WorkflowState.FAILED: frozenset(),
    WorkflowState.CANCELLED: frozenset(),
}


class InvalidWorkflowTransitionError(ValueError):
    """Raised when a workflow attempts an illegal or stage-skipping transition."""


def validate_workflow_transition(
    current: WorkflowState,
    target: WorkflowState,
) -> WorkflowState:
    """Validate that ``current -> target`` obeys the Module 16.1 state machine."""
    allowed = ALLOWED_WORKFLOW_TRANSITIONS[current]
    if target not in allowed:
        allowed_labels = sorted(state.value for state in allowed)
        raise InvalidWorkflowTransitionError(
            f"Invalid workflow state transition {current.value} -> {target.value}. "
            f"Allowed next states: {allowed_labels}"
        )
    return target

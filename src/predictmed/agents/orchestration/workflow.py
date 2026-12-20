"""High-level coordinator for Module 16.1/16.2 durable workflow orchestration & recovery."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

import pandas as pd

from predictmed.agents.orchestration.schemas import (
    HumanReviewRecord,
    WorkflowEventsResponse,
    WorkflowExecutionStatus,
    WorkflowHealthResponse,
    WorkflowListResponse,
    WorkflowRunRequest,
    WorkflowStatusResponse,
)
from predictmed.agents.orchestration.workflow_context import WorkflowExecutionContext
from predictmed.agents.orchestration.workflow_events import (
    WorkflowEventType,
    create_workflow_event,
)
from predictmed.agents.orchestration.workflow_executor import CancelCheck, WorkflowExecutor
from predictmed.agents.orchestration.workflow_state import (
    WorkflowState,
    validate_workflow_transition,
)
from predictmed.agents.orchestration.workflow_store import (
    InMemoryWorkflowStore,
    WorkflowIdempotencyConflictError,
    WorkflowRecoveryItem,
    WorkflowResumeError,
    WorkflowStorageIOError,
    WorkflowStore,
    WorkflowStoreError,
    compute_request_fingerprint,
    evaluate_resume_eligibility,
)
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateStatus,
    transition_approval_status,
)
from predictmed.mlops.tracking import MlflowTracker


class WorkflowNotFoundError(KeyError):
    """Raised when querying an unknown ``workflow_id``."""

    def __init__(self, workflow_id: str) -> None:
        super().__init__(f"Workflow '{workflow_id}' was not found.")
        self.workflow_id = workflow_id


class DuplicateWorkflowIdError(ValueError):
    """Raised when attempting to reuse an existing ``workflow_id``."""


class WorkflowCoordinator:
    """Coordinates workflow execution, durable state storage, idempotency, recovery, and HIL review."""

    def __init__(
        self,
        *,
        store: WorkflowStore | None = None,
        executor: WorkflowExecutor | None = None,
        recover_on_init: bool = True,
    ) -> None:
        self._store: WorkflowStore = store or InMemoryWorkflowStore()
        self._executor = executor or WorkflowExecutor()
        self._startup_recovered: list[WorkflowRecoveryItem] = []
        self._startup_recovery_error: str | None = None
        if recover_on_init:
            try:
                self._startup_recovered = self._store.recover_interrupted_workflows()
            except WorkflowStoreError as exc:
                # Preserve exact storage error for health/error reporting without silent fallback
                self._startup_recovery_error = str(exc)

    @property
    def store(self) -> WorkflowStore:
        return self._store

    @property
    def startup_recovered_workflows(self) -> list[WorkflowRecoveryItem]:
        return list(self._startup_recovered)

    def recover_workflows(self) -> list[WorkflowRecoveryItem]:
        """Scan storage for incomplete active workflows and compute resume eligibility."""
        recovered = self._store.recover_interrupted_workflows()
        self._startup_recovered = list(recovered)
        self._startup_recovery_error = None
        return recovered

    def run_workflow(
        self,
        request: WorkflowRunRequest,
        *,
        train_df: pd.DataFrame | None = None,
        val_df: pd.DataFrame | None = None,
        cancel_check: CancelCheck | None = None,
    ) -> WorkflowStatusResponse:
        """Create and execute a workflow safely with idempotency protection."""
        if request.idempotency_key:
            fingerprint = compute_request_fingerprint(request)
            existing = self._store.find_by_idempotency_key(
                request.idempotency_key,
                request_fingerprint=fingerprint,
            )
            if existing is not None:
                events = self._store.get_events(existing.workflow_id)
                replay_evt = create_workflow_event(
                    workflow_id=existing.workflow_id,
                    execution_id=existing.execution_id,
                    event_type=WorkflowEventType.IDEMPOTENT_REPLAY,
                    stage=existing.current_state,
                    from_state=existing.current_state,
                    to_state=existing.current_state,
                    message=(
                        f"Returned persisted workflow for idempotency_key={request.idempotency_key!r} "
                        "without re-executing."
                    ),
                )
                self._store.append_events(existing.workflow_id, [replay_evt])
                ctx_existing = WorkflowExecutionContext.from_stored_record(
                    existing,
                    events=events + [replay_evt],
                    store=self._store,
                )
                return ctx_existing.to_status_response(deduplicated=True)

        if request.workflow_id and self._store.exists(request.workflow_id):
            raise DuplicateWorkflowIdError(
                f"Workflow '{request.workflow_id}' already exists in orchestration store."
            )

        ctx = WorkflowExecutionContext.create(request, store=self._store)
        self._executor.execute(
            ctx,
            train_df=train_df,
            val_df=val_df,
            cancel_check=cancel_check,
        )
        return ctx.to_status_response()

    def register_created_workflow(self, request: WorkflowRunRequest) -> WorkflowExecutionContext:
        """Register a workflow in ``WORKFLOW_CREATED`` without executing stages yet."""
        if request.workflow_id and self._store.exists(request.workflow_id):
            raise DuplicateWorkflowIdError(
                f"Workflow '{request.workflow_id}' already exists in orchestration store."
            )
        return WorkflowExecutionContext.create(request, store=self._store)

    def resume_workflow(
        self,
        workflow_id: str,
        *,
        reason: str = "Controlled resume requested after interruption detection",
        train_df: pd.DataFrame | None = None,
        val_df: pd.DataFrame | None = None,
        cancel_check: CancelCheck | None = None,
    ) -> WorkflowStatusResponse:
        """Safely resume an eligible interrupted workflow with fresh validation and execution_id."""
        stored = self._store.get_workflow(workflow_id)
        if stored is None:
            raise WorkflowNotFoundError(workflow_id)

        eligible, err_reason = evaluate_resume_eligibility(stored)
        if not eligible:
            reject_msg = err_reason or f"Workflow '{workflow_id}' is not eligible for resume."
            self._store.append_events(
                workflow_id,
                [
                    create_workflow_event(
                        workflow_id=workflow_id,
                        execution_id=stored.execution_id,
                        event_type=WorkflowEventType.WORKFLOW_RESUME_REJECTED,
                        stage=stored.current_state,
                        from_state=stored.current_state,
                        to_state=stored.current_state,
                        message=reject_msg,
                        details={"requested_reason": reason},
                    )
                ],
            )
            raise WorkflowResumeError(reject_msg)

        new_exec_id = f"exec-{uuid4().hex[:12]}"
        events = self._store.get_events(workflow_id)
        ctx = WorkflowExecutionContext.from_stored_record(
            stored,
            events=events,
            store=self._store,
        )
        ctx.execution_id = new_exec_id
        ctx.execution_attempt = stored.execution_attempt + 1
        ctx.execution_status = WorkflowExecutionStatus.ACTIVE
        ctx.interrupted = False
        ctx.resume_eligible = False
        ctx.resume_ineligible_reason = None
        ctx.updated_at_utc = datetime.now(UTC)
        ctx.record_event(
            event_type=WorkflowEventType.WORKFLOW_RESUMED,
            message=(
                f"Resuming interrupted workflow from state {ctx.current_state.value} "
                f"(attempt={ctx.execution_attempt}, new execution_id={new_exec_id}): {reason}"
            ),
            details={
                "previous_execution_id": stored.execution_id,
                "interrupted_from_state": (
                    stored.interrupted_from_state.value if stored.interrupted_from_state else None
                ),
                "new_execution_id": new_exec_id,
            },
        )
        self._executor.execute(
            ctx,
            train_df=train_df,
            val_df=val_df,
            cancel_check=cancel_check,
            resuming=True,
        )
        return ctx.to_status_response()

    def complete_human_review(
        self,
        workflow_id: str,
        *,
        reviewer_id: str,
        decision: Literal[
            "acknowledged_pending",
            "approved_for_experiment",
            "rejected",
        ] = "acknowledged_pending",
        notes: str = "Human review recorded without serving promotion",
    ) -> WorkflowStatusResponse:
        """Transition ``HUMAN_REVIEW_PENDING -> WORKFLOW_COMPLETED`` with durable HIL tracking."""
        stored = self._store.get_workflow(workflow_id)
        if stored is None:
            raise WorkflowNotFoundError(workflow_id)
        if stored.human_review is None:
            raise ValueError(
                f"Workflow '{workflow_id}' has no HumanReviewRecord (state={stored.current_state.value})."
            )
        clean_reviewer = reviewer_id.strip()
        if not clean_reviewer:
            raise ValueError("reviewer_id must be a non-empty identifier.")

        validate_workflow_transition(stored.current_state, WorkflowState.WORKFLOW_COMPLETED)

        events = self._store.get_events(workflow_id)
        ctx = WorkflowExecutionContext.from_stored_record(
            stored,
            events=events,
            store=self._store,
        )
        preserved_status = ctx.human_review.candidate_approval_status  # type: ignore[union-attr]
        new_review_status: Literal[
            "HUMAN_REVIEW_PENDING",
            "REVIEW_ACKNOWLEDGED_PENDING_APPROVAL",
            "APPROVED_FOR_EXPERIMENT",
            "REJECTED",
        ] = "REVIEW_ACKNOWLEDGED_PENDING_APPROVAL"

        if ctx.recommended_candidate_record is not None:
            rec = ctx.recommended_candidate_record
            if decision == "approved_for_experiment":
                if rec.approval.status == CandidateStatus.VALIDATION_PENDING:
                    rec = transition_approval_status(
                        rec,
                        CandidateStatus.VALIDATED,
                        reviewer_decision="human_validated",
                        approval_reason=notes,
                        reviewer_id=clean_reviewer,
                    )
                if rec.approval.status == CandidateStatus.VALIDATED:
                    rec = transition_approval_status(
                        rec,
                        CandidateStatus.APPROVED_FOR_EXPERIMENT,
                        reviewer_decision="approved_for_experiment",
                        approval_reason=notes,
                        reviewer_id=clean_reviewer,
                    )
                ctx.recommended_candidate_record = rec
                preserved_status = rec.approval.status
                new_review_status = "APPROVED_FOR_EXPERIMENT"
            elif decision == "rejected":
                rec = transition_approval_status(
                    rec,
                    CandidateStatus.REJECTED,
                    reviewer_decision="rejected_by_reviewer",
                    approval_reason=notes,
                    reviewer_id=clean_reviewer,
                )
                ctx.recommended_candidate_record = rec
                preserved_status = rec.approval.status
                new_review_status = "REJECTED"
            else:
                preserved_status = rec.approval.status
                new_review_status = "REVIEW_ACKNOWLEDGED_PENDING_APPROVAL"

        assert ctx.human_review is not None
        ctx.human_review = HumanReviewRecord(
            review_id=ctx.human_review.review_id,
            workflow_id=ctx.workflow_id,
            review_status=new_review_status,
            recommended_candidate_id=ctx.human_review.recommended_candidate_id,
            recommended_feature_count=ctx.human_review.recommended_feature_count,
            recommended_subset_sha256=ctx.human_review.recommended_subset_sha256,
            candidate_approval_status=preserved_status,
            reviewer_id=clean_reviewer,
            reviewer_notes=notes,
            created_at_utc=ctx.human_review.created_at_utc,
            reviewed_at_utc=datetime.now(UTC),
        )
        self._store.save_human_review(
            ctx.workflow_id,
            ctx.human_review,
            candidate_record=ctx.recommended_candidate_record,
        )
        ctx.record_event(
            event_type=WorkflowEventType.HUMAN_REVIEW_DECISION_RECORDED,
            message=(
                f"Reviewer '{clean_reviewer}' recorded decision='{decision}' "
                f"(candidate_approval_status={preserved_status.value}, auto_promoted_to_serving=False)."
            ),
            details={
                "reviewer_id": clean_reviewer,
                "decision": decision,
                "candidate_approval_status": preserved_status.value,
                "auto_promoted_to_serving": False,
            },
        )
        ctx.transition(
            WorkflowState.WORKFLOW_COMPLETED,
            reason=f"Workflow completed after human review decision={decision!r} (auto_promoted_to_serving=False)",
            event_type=WorkflowEventType.WORKFLOW_COMPLETED,
        )

        if ctx.mlflow_orchestration_run_id:
            tracker = MlflowTracker(
                enabled=ctx.request.track_mlflow,
                tracking_uri=ctx.request.mlflow_tracking_uri,
            )
            if tracker.available and tracker._client is not None:
                for tag_k, tag_v in (
                    ("workflow_state", WorkflowState.WORKFLOW_COMPLETED.value),
                    ("human_review_status", new_review_status),
                    ("candidate_approval_status", preserved_status.value),
                    ("reviewer_id", clean_reviewer),
                ):
                    tracker._safe_call(
                        "update_orchestration_review_tag",
                        tracker._client.set_tag,
                        ctx.mlflow_orchestration_run_id,
                        tag_k,
                        tag_v,
                    )

        return ctx.to_status_response()

    def cancel_workflow(
        self,
        workflow_id: str,
        *,
        reason: str = "Workflow cancelled by user request.",
    ) -> WorkflowStatusResponse:
        """Transition an active or interrupted workflow cleanly to terminal ``CANCELLED``."""
        stored = self._store.get_workflow(workflow_id)
        if stored is None:
            raise WorkflowNotFoundError(workflow_id)
        events = self._store.get_events(workflow_id)
        ctx = WorkflowExecutionContext.from_stored_record(
            stored,
            events=events,
            store=self._store,
        )
        ctx.cancel_requested = True
        ctx.cancel_reason = reason
        ctx.transition(
            WorkflowState.CANCELLED,
            reason=reason,
            event_type=WorkflowEventType.WORKFLOW_CANCELLED,
        )
        return ctx.to_status_response()

    def get_workflow(self, workflow_id: str) -> WorkflowStatusResponse:
        """Retrieve current workflow record from configured store."""
        stored = self._store.get_workflow(workflow_id)
        if stored is None:
            raise WorkflowNotFoundError(workflow_id)
        return stored.to_status_response(
            storage_backend=self._store.backend_type,
            persistence_mode=self._store.persistence_mode,
        )

    def list_workflows(
        self,
        *,
        state: WorkflowState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> WorkflowListResponse:
        """List stored workflows sorted newest-first."""
        records, total = self._store.list_workflows(state=state, limit=limit, offset=offset)
        items = [
            rec.to_status_response(
                storage_backend=self._store.backend_type,
                persistence_mode=self._store.persistence_mode,
            )
            for rec in records
        ]
        return WorkflowListResponse(
            total=total,
            limit=limit,
            offset=offset,
            returned=len(items),
            workflows=items,
            storage_backend=self._store.backend_type,
            persistence_mode=self._store.persistence_mode,
        )

    def get_workflow_events(self, workflow_id: str) -> WorkflowEventsResponse:
        """Retrieve ordered immutable audit events from configured store."""
        stored = self._store.get_workflow(workflow_id)
        if stored is None:
            raise WorkflowNotFoundError(workflow_id)
        events = self._store.get_events(workflow_id)
        return WorkflowEventsResponse(
            workflow_id=workflow_id,
            execution_id=stored.execution_id,
            current_state=stored.current_state,
            event_count=len(events),
            events=events,
            storage_backend=self._store.backend_type,
            persistence_mode=self._store.persistence_mode,
        )

    def check_health(
        self,
        *,
        track_mlflow: bool | None = None,
        mlflow_tracking_uri: str | None = None,
    ) -> WorkflowHealthResponse:
        """Report orchestrator readiness, MLflow connectivity, and accurate storage health."""
        tracker = MlflowTracker(enabled=track_mlflow, tracking_uri=mlflow_tracking_uri)
        storage_info = self._store.check_storage_health()
        counts = self._store.counts() if storage_info.storage_healthy else {
            "total": 0,
            "active": 0,
            "interrupted": 0,
        }
        storage_error = storage_info.storage_error or self._startup_recovery_error
        healthy = storage_info.storage_healthy and self._startup_recovery_error is None
        return WorkflowHealthResponse(
            status="ok" if healthy else "degraded",
            orchestrator_ready=healthy,
            supported_modules=["module11", "module13"],
            supported_horizons=[90, 180],
            mlflow_experiment_name=AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
            mlflow_available=tracker.available,
            mlflow_degraded_reason=tracker.degraded_reason,
            storage_backend=storage_info.storage_backend,
            storage_healthy=healthy,
            storage_location=storage_info.storage_location,
            storage_error=storage_error,
            persistence_mode=storage_info.persistence_mode,
            persistence_limitation=storage_info.persistence_limitation,
            active_workflows=counts["active"],
            interrupted_workflows=counts["interrupted"],
            recovered_workflows_count=len(self._startup_recovered),
            total_workflows=counts["total"],
        )

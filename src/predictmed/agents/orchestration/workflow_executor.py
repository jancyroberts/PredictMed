"""Stage execution & controlled recovery coordinator for Module 16.1/16.2 orchestration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from predictmed.agents.feature_selection import (
    FeatureSelectionAgent,
    FeatureSelectionRequest,
)
from predictmed.agents.orchestration.schemas import (
    HumanReviewRecord,
    WorkflowExecutionStatus,
)
from predictmed.agents.orchestration.workflow_context import (
    WorkflowExecutionContext,
    WorkflowValidationError,
    validate_workflow_inputs,
)
from predictmed.agents.orchestration.workflow_events import WorkflowEventType
from predictmed.agents.orchestration.workflow_state import (
    TERMINAL_WORKFLOW_STATES,
    WorkflowState,
)
from predictmed.agents.orchestration.workflow_store import WorkflowStorageIOError
from predictmed.mlops.feature_selection_contract import CandidateStatus
from predictmed.mlops.tracking import (
    PROVENANCE_FEATURE_SELECTION,
    MlflowTracker,
    build_live_run_tags,
)


class WorkflowCancelledError(RuntimeError):
    """Raised cleanly when caller cancellation is signaled between workflow stages."""


CancelCheck = Callable[[], bool]


class WorkflowExecutor:
    """Executes validated feature-selection workflow stages and MLflow orchestration logging."""

    def __init__(
        self,
        *,
        feature_selection_agent: FeatureSelectionAgent | None = None,
        tracker_factory: Callable[..., MlflowTracker] | None = None,
    ) -> None:
        self._agent = feature_selection_agent or FeatureSelectionAgent()
        self._tracker_factory = tracker_factory or MlflowTracker

    def execute(
        self,
        ctx: WorkflowExecutionContext,
        *,
        train_df: pd.DataFrame | None = None,
        val_df: pd.DataFrame | None = None,
        cancel_check: CancelCheck | None = None,
        resuming: bool = False,
    ) -> WorkflowExecutionContext:
        """Execute stages safely from ``WORKFLOW_CREATED`` or resume from pre-evaluation stages.

        When ``resuming=True`` from ``DATA_VALIDATION`` or ``FEATURE_SELECTION``, inputs and
        feature contracts are always re-validated before calling ``FeatureSelectionAgent``.
        """

        def _check_cancel(stage_label: str) -> None:
            if ctx.cancel_requested or (cancel_check is not None and cancel_check()):
                reason = ctx.cancel_reason or f"Workflow cancelled during {stage_label}"
                raise WorkflowCancelledError(reason)

        try:
            # Stage 1 -> 2: DATA_VALIDATION (mandatory; always executed or re-verified on resume)
            _check_cancel("DATA_VALIDATION")
            if ctx.current_state == WorkflowState.WORKFLOW_CREATED:
                ctx.transition(
                    WorkflowState.DATA_VALIDATION,
                    reason=(
                        "Starting pre-execution dataset, contract, and locked-test validation"
                        if not resuming
                        else f"Re-entering DATA_VALIDATION on resume (execution_id={ctx.execution_id})"
                    ),
                )

            validation_result, resolved_train, resolved_val = validate_workflow_inputs(
                ctx.request,
                train_df=train_df,
                val_df=val_df,
            )
            ctx.data_validation = validation_result
            ctx.record_event(
                event_type=WorkflowEventType.VALIDATION_PASSED,
                message="Dataset manifests, contract hashes, and patient-level isolation verified.",
                details={
                    "checks_passed": validation_result.checks_passed,
                    "train_rows": validation_result.train_rows,
                    "train_patients": validation_result.train_patients,
                    "validation_rows": validation_result.validation_rows,
                    "validation_patients": validation_result.validation_patients,
                    "resuming": resuming,
                },
            )

            # Stage 2 -> 3: FEATURE_SELECTION (invokes Module 15.1 agent)
            _check_cancel("FEATURE_SELECTION")
            if ctx.current_state == WorkflowState.DATA_VALIDATION:
                ctx.transition(
                    WorkflowState.FEATURE_SELECTION,
                    reason="Executing Module 15.1 FeatureSelectionAgent on approved train/validation splits",
                )
            elif ctx.current_state != WorkflowState.FEATURE_SELECTION:
                raise RuntimeError(
                    f"Cannot execute FEATURE_SELECTION from state {ctx.current_state.value}."
                )

            ctx.record_event(
                event_type=WorkflowEventType.AGENT_EXECUTION_STARTED,
                message="Invoking FeatureSelectionAgent.run().",
                details={
                    "target_module": ctx.request.target_module,
                    "target_horizon_days": ctx.request.target_horizon_days,
                    "model_family": ctx.request.resolved_model_family(),
                    "execution_attempt": ctx.execution_attempt,
                },
            )
            fs_request = FeatureSelectionRequest(
                workflow_id=ctx.workflow_id,
                target_module=ctx.request.target_module,
                target_horizon_days=ctx.request.target_horizon_days,
                model_family=ctx.request.resolved_model_family(),
                strategies=ctx.request.strategies,
                max_missing_rate_pct=ctx.request.max_missing_rate_pct,
                min_target_abs_corr=ctx.request.min_target_abs_corr,
                redundancy_corr_threshold=ctx.request.redundancy_corr_threshold,
                importance_min_cum_weight=ctx.request.importance_min_cum_weight,
                importance_top_k=ctx.request.importance_top_k,
                n_splits=ctx.request.n_splits,
                random_seed=ctx.request.random_seed,
                selection_split=ctx.request.selection_split,
                dataset_version=ctx.request.dataset_version,
                split_manifest_sha256=validation_result.split_manifest_sha256,
                track_mlflow=ctx.request.track_mlflow,
                mlflow_tracking_uri=ctx.request.mlflow_tracking_uri,
                mlflow_experiment_name=ctx.request.mlflow_experiment_name,
            )
            agent_resp = self._agent.run(
                fs_request,
                train_df=resolved_train,
                val_df=resolved_val,
            )
            ctx.agent_response = agent_resp
            ctx.mlflow_agent_workflow_run_id = agent_resp.mlflow_workflow_run_id
            ctx.mlflow_candidate_run_ids = dict(agent_resp.mlflow_candidate_run_ids)
            if agent_resp.mlflow_degraded_reason and not ctx.mlflow_degraded_reason:
                ctx.mlflow_degraded_reason = agent_resp.mlflow_degraded_reason
            ctx.warnings.extend(agent_resp.warnings)
            ctx.validation_limitations.extend(agent_resp.validation_limitations)

            ctx.record_event(
                event_type=WorkflowEventType.AGENT_EXECUTION_COMPLETED,
                message=f"FeatureSelectionAgent generated {len(agent_resp.candidates)} candidate(s).",
                details={
                    "candidate_count": len(agent_resp.candidates),
                    "mlflow_agent_workflow_run_id": agent_resp.mlflow_workflow_run_id,
                },
            )

            # Stage 3 -> 4: CANDIDATE_EVALUATION
            _check_cancel("CANDIDATE_EVALUATION")
            if not agent_resp.candidates:
                raise RuntimeError("FeatureSelectionAgent returned zero evaluated candidates.")
            ctx.transition(
                WorkflowState.CANDIDATE_EVALUATION,
                reason=f"Verified patient-grouped CV & validation evaluation for {len(agent_resp.candidates)} candidates",
                event_type=WorkflowEventType.CANDIDATE_EVALUATION_RECORDED,
                details={"candidate_count": len(agent_resp.candidates)},
            )

            # Stage 4 -> 5: CANDIDATE_RANKING
            _check_cancel("CANDIDATE_RANKING")
            ctx.transition(
                WorkflowState.CANDIDATE_RANKING,
                reason=f"Recorded deterministic multi-factor ranking across {len(agent_resp.ranked_candidates)} candidates",
                event_type=WorkflowEventType.CANDIDATE_RANKING_RECORDED,
                details={
                    "ranked_ids": [r.candidate_id for r in agent_resp.ranked_candidates],
                },
            )

            # Stage 5 -> 6: RECOMMENDATION_GENERATED
            _check_cancel("RECOMMENDATION_GENERATED")
            rec = agent_resp.recommended_candidate
            rec_id = rec.candidate_id if rec is not None else None
            preserved_status = (
                rec.record.approval.status if rec is not None else CandidateStatus.VALIDATION_PENDING
            )
            if rec is not None:
                ctx.recommended_candidate_record = rec.record
            ctx.human_review = HumanReviewRecord(
                workflow_id=ctx.workflow_id,
                review_status="HUMAN_REVIEW_PENDING",
                recommended_candidate_id=rec_id,
                recommended_feature_count=rec.feature_count if rec is not None else None,
                recommended_subset_sha256=rec.feature_subset_sha256 if rec is not None else None,
                candidate_approval_status=preserved_status,
            )
            ctx.transition(
                WorkflowState.RECOMMENDATION_GENERATED,
                reason=(
                    f"Generated recommendation {rec_id!r} (approval preserved as {preserved_status.value})"
                    if rec_id
                    else "Completed ranking without eligible recommendation"
                ),
                event_type=WorkflowEventType.RECOMMENDATION_RECORDED,
                details={
                    "recommended_candidate_id": rec_id,
                    "candidate_approval_status": preserved_status.value,
                    "auto_promoted_to_serving": False,
                },
            )

            # Stage 6 -> 7: HUMAN_REVIEW_PENDING (mandatory HIL gate)
            _check_cancel("HUMAN_REVIEW_PENDING")
            ctx.transition(
                WorkflowState.HUMAN_REVIEW_PENDING,
                reason="Awaiting explicit human review; candidates remain unapproved and not promoted to serving",
                event_type=WorkflowEventType.HUMAN_REVIEW_PENDING_SET,
                details={
                    "review_id": ctx.human_review.review_id,
                    "candidate_approval_status": preserved_status.value,
                    "requires_explicit_human_approval": True,
                },
            )
            if ctx.store is not None:
                ctx.store.save_human_review(
                    ctx.workflow_id,
                    ctx.human_review,
                    candidate_record=ctx.recommended_candidate_record,
                )
        except WorkflowStorageIOError:
            # Never mask persistent storage errors or silently fall back
            raise
        except WorkflowCancelledError as exc:
            ctx.cancel_requested = True
            ctx.cancel_reason = str(exc)
            ctx.warnings.append(str(exc))
            if ctx.current_state not in TERMINAL_WORKFLOW_STATES:
                ctx.transition(
                    WorkflowState.CANCELLED,
                    reason=str(exc),
                    event_type=WorkflowEventType.WORKFLOW_CANCELLED,
                )
        except WorkflowValidationError as exc:
            ctx.data_validation = exc.result
            ctx.errors.append(str(exc))
            ctx.record_event(
                event_type=WorkflowEventType.VALIDATION_FAILED,
                message=str(exc),
                details=exc.result.model_dump(mode="json"),
            )
            if ctx.current_state not in TERMINAL_WORKFLOW_STATES:
                ctx.transition(
                    WorkflowState.FAILED,
                    reason=f"Data validation failed: {exc}",
                    event_type=WorkflowEventType.WORKFLOW_FAILED,
                )
        except Exception as exc:
            msg = f"Workflow execution failed in stage {ctx.current_state.value}: {exc}"
            ctx.errors.append(msg)
            if ctx.current_state not in TERMINAL_WORKFLOW_STATES:
                ctx.transition(
                    WorkflowState.FAILED,
                    reason=msg,
                    event_type=WorkflowEventType.WORKFLOW_FAILED,
                    details={"exception_type": type(exc).__name__},
                )

        self.log_orchestration_mlflow(ctx)
        return ctx

    def log_orchestration_mlflow(self, ctx: WorkflowExecutionContext) -> None:
        """Create orchestration parent MLflow run linking downstream agent runs (zero test access)."""
        tracker = self._tracker_factory(
            enabled=ctx.request.track_mlflow,
            tracking_uri=ctx.request.mlflow_tracking_uri,
        )
        if not tracker.requested_enabled:
            return
        if not tracker.available:
            ctx.mlflow_degraded_reason = tracker.degraded_reason
            ctx.flush_to_store()
            return

        tags = build_live_run_tags(
            provenance_origin=PROVENANCE_FEATURE_SELECTION,
            predictmed_module=f"{ctx.request.target_module}_orchestration",
            horizon_days=ctx.request.target_horizon_days,
            model_version="module16-orch-v1",
            feature_contract_count=(67 if ctx.request.target_module == "module13" else 55),
            feature_contract_sha256=ctx.feature_contract_sha256,
            dataset_version=ctx.request.dataset_version,
            extra_tags={
                "orchestration_layer": "module16_2",
                "workflow_id": ctx.workflow_id,
                "execution_id": ctx.execution_id,
                "execution_attempt": str(ctx.execution_attempt),
                "workflow_state": ctx.current_state.value,
                "human_review_status": (
                    ctx.human_review.review_status if ctx.human_review else "NOT_REACHED"
                ),
                "candidate_approval_status": (
                    ctx.human_review.candidate_approval_status.value
                    if ctx.human_review
                    else "NOT_APPLICABLE"
                ),
                "linked_agent_workflow_run_id": ctx.mlflow_agent_workflow_run_id,
                "locked_test_access": "FORBIDDEN",
                "auto_promotion": "DISABLED",
            },
        )
        tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

        run_name = (
            f"orch_workflow_{ctx.workflow_id}_{ctx.request.target_module}_{ctx.request.target_horizon_days}d"
        )
        with tracker.start_run(
            experiment_name=ctx.request.mlflow_experiment_name,
            run_name=run_name,
            tags=tags,
            nested=False,
            allow_locked_test=False,
            experiment_tags={
                "governance_status": "SYNTHETIC_DATA_VALIDATION_ONLY",
                "purpose": "autonomous_feature_selection_candidates",
            },
        ) as orch_run:
            ctx.mlflow_orchestration_run_id = orch_run.run_id
            status_snapshot = ctx.to_status_response()
            params: dict[str, Any] = {
                "workflow_id": ctx.workflow_id,
                "execution_id": ctx.execution_id,
                "execution_attempt": ctx.execution_attempt,
                "target_module": ctx.request.target_module,
                "target_horizon_days": ctx.request.target_horizon_days,
                "task_type": ctx.request.resolved_task_type(),
                "model_family": ctx.request.resolved_model_family(),
                "final_orchestration_state": ctx.current_state.value,
                "feature_contract_sha256": ctx.feature_contract_sha256,
                "dataset_manifest_sha256": status_snapshot.dataset_manifest_sha256,
                "split_manifest_sha256": status_snapshot.split_manifest_sha256,
                "linked_agent_workflow_run_id": ctx.mlflow_agent_workflow_run_id,
                "recommended_candidate_id": status_snapshot.recommended_candidate_id,
                "human_review_status": (
                    ctx.human_review.review_status if ctx.human_review else "NOT_REACHED"
                ),
                "candidate_count": status_snapshot.candidate_count,
                "transition_count": len(ctx.state_history),
            }
            orch_run.log_params(params)

            orch_run.log_dict_artifact(
                [entry.model_dump(mode="json") for entry in ctx.state_history],
                "state_transitions.json",
                artifact_path="orchestration",
            )
            orch_run.log_dict_artifact(
                [evt.model_dump(mode="json") for evt in ctx.events],
                "workflow_events.json",
                artifact_path="orchestration",
            )
            if ctx.data_validation is not None:
                orch_run.log_dict_artifact(
                    ctx.data_validation.model_dump(mode="json"),
                    "data_validation.json",
                    artifact_path="orchestration",
                )
            orch_run.log_dict_artifact(
                {
                    "recommended_candidate_id": status_snapshot.recommended_candidate_id,
                    "recommended_candidate_score": status_snapshot.recommended_candidate_score,
                    "recommendation_explanation": status_snapshot.recommendation_explanation,
                    "ranked_candidates": [
                        r.model_dump(mode="json") for r in status_snapshot.ranked_candidates
                    ],
                    "warnings": ctx.warnings,
                    "errors": ctx.errors,
                },
                "orchestration_summary.json",
                artifact_path="orchestration",
            )
            if ctx.human_review is not None:
                orch_run.log_dict_artifact(
                    ctx.human_review.model_dump(mode="json"),
                    "human_review_record.json",
                    artifact_path="governance",
                )
            orch_run.log_dict_artifact(
                {
                    "orchestration_run_id": orch_run.run_id,
                    "linked_agent_workflow_run_id": ctx.mlflow_agent_workflow_run_id,
                    "linked_candidate_run_ids": ctx.mlflow_candidate_run_ids,
                },
                "linked_runs.json",
                artifact_path="orchestration",
            )

        if (
            ctx.mlflow_orchestration_run_id
            and ctx.mlflow_agent_workflow_run_id
            and tracker.available
            and tracker._client is not None
        ):
            tracker._safe_call(
                "link_agent_run_to_orchestration",
                tracker._client.set_tag,
                ctx.mlflow_agent_workflow_run_id,
                "orchestration_parent_run_id",
                ctx.mlflow_orchestration_run_id,
            )

        if tracker.degraded_reason and not ctx.mlflow_degraded_reason:
            ctx.mlflow_degraded_reason = tracker.degraded_reason
            ctx.flush_to_store()
        elif ctx.mlflow_orchestration_run_id:
            ctx.record_event(
                event_type=WorkflowEventType.MLFLOW_LOGGED,
                message="Logged orchestration workflow parent run and linked run identifiers to MLflow.",
                details={
                    "orchestration_run_id": ctx.mlflow_orchestration_run_id,
                    "agent_workflow_run_id": ctx.mlflow_agent_workflow_run_id,
                },
            )

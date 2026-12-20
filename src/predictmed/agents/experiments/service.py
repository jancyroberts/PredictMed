"""Orchestrated service & MLflow integration for Module 17.1 candidate experiments."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

import pandas as pd

from predictmed.agents.experiments.approval_gate import authorize_candidate_experiment
from predictmed.agents.experiments.runner import CandidateExperimentRunner
from predictmed.agents.experiments.schemas import (
    CandidateExperimentResult,
    CandidateExperimentRunRequest,
    ExperimentListResponse,
)
from predictmed.agents.experiments.store import ExperimentStore, InMemoryExperimentStore
from predictmed.agents.orchestration.workflow_store import InMemoryWorkflowStore, WorkflowStore
from predictmed.mlops.tracking import (
    PROVENANCE_LIVE_TRAINING,
    MlflowTracker,
    build_live_run_tags,
)

# Existing MLflow experiment names matching running server (no serving registry/aliases created)
MODULE_11_EXISTING_EXPERIMENT = "PredictMed_Module11_CKD_Risk"
MODULE_13_EXISTING_EXPERIMENT = "PredictMed_Module13_eGFR_Forecasting"


class ExperimentNotFoundError(KeyError):
    """Raised when querying an unknown ``experiment_id``."""

    def __init__(self, experiment_id: str) -> None:
        super().__init__(f"Experiment '{experiment_id}' was not found.")
        self.experiment_id = experiment_id


class WorkflowReferenceNotFoundError(KeyError):
    """Raised when ``workflow_id`` referenced by an experiment run is absent."""

    def __init__(self, workflow_id: str) -> None:
        super().__init__(f"Referenced workflow '{workflow_id}' was not found.")
        self.workflow_id = workflow_id


class DuplicateExperimentIdError(ValueError):
    """Raised when attempting to reuse an existing ``experiment_id``."""


class CandidateExperimentService:
    """Approval-gated coordinator running experimental vs baseline comparisons."""

    def __init__(
        self,
        *,
        workflow_store: WorkflowStore | None = None,
        experiment_store: ExperimentStore | None = None,
        runner: CandidateExperimentRunner | None = None,
        tracker_factory: Callable[..., MlflowTracker] | None = None,
    ) -> None:
        self._workflow_store = workflow_store or InMemoryWorkflowStore()
        self._experiment_store = experiment_store or InMemoryExperimentStore()
        self._runner = runner or CandidateExperimentRunner()
        self._tracker_factory = tracker_factory or MlflowTracker

    @property
    def experiment_store(self) -> ExperimentStore:
        return self._experiment_store

    def run_experiment(
        self,
        request: CandidateExperimentRunRequest,
        *,
        train_df: pd.DataFrame | None = None,
        val_df: pd.DataFrame | None = None,
    ) -> CandidateExperimentResult:
        """Enforce human approval gates, execute baseline vs experimental run, and persist."""
        stored_wf = self._workflow_store.get_workflow(request.workflow_id)
        if stored_wf is None:
            raise WorkflowReferenceNotFoundError(request.workflow_id)

        cand_rec, authorization = authorize_candidate_experiment(request, stored_wf)

        exp_id = (
            request.experiment_id
            or f"exp-{stored_wf.target_module}-{stored_wf.target_horizon_days}d-{uuid4().hex[:8]}"
        )
        if self._experiment_store.exists(exp_id):
            raise DuplicateExperimentIdError(
                f"Experiment '{exp_id}' already exists in experiment store."
            )

        result = self._runner.run(
            experiment_id=exp_id,
            request=request,
            stored_workflow=stored_wf,
            candidate_record=cand_rec,
            authorization=authorization,
            train_df=train_df,
            val_df=val_df,
        )
        self._log_mlflow_experiment(request, stored_wf, result)
        self._experiment_store.save_experiment(result)
        return result

    def _log_mlflow_experiment(
        self,
        request: CandidateExperimentRunRequest,
        stored_wf: Any,
        result: CandidateExperimentResult,
    ) -> None:
        exp_name = request.mlflow_experiment_name or (
            MODULE_11_EXISTING_EXPERIMENT
            if result.target_module == "module11"
            else MODULE_13_EXISTING_EXPERIMENT
        )
        result.mlflow_experiment_name = exp_name

        tracker = self._tracker_factory(
            enabled=request.track_mlflow,
            tracking_uri=request.mlflow_tracking_uri,
        )
        if not tracker.requested_enabled:
            return
        if not tracker.available:
            result.mlflow_degraded_reason = tracker.degraded_reason
            return

        auth = result.authorization
        cand_sha = result.candidate_metadata.get("feature_subset_sha256")
        cand_count = int(result.candidate_metadata.get("feature_count") or 0)
        parent_tags = build_live_run_tags(
            provenance_origin=PROVENANCE_LIVE_TRAINING,
            predictmed_module=f"{result.target_module}_candidate_experiment",
            horizon_days=result.target_horizon_days,
            model_version="module17-experimental-unregistered",
            feature_contract_count=cand_count,
            feature_contract_sha256=str(cand_sha) if cand_sha else None,
            dataset_version=str(result.dataset_provenance.get("dataset_version") or "v1.1"),
            extra_tags={
                "experiment_id": result.experiment_id,
                "workflow_id": result.workflow_id,
                "linked_orchestration_run_id": stored_wf.mlflow_orchestration_run_id,
                "linked_agent_workflow_run_id": stored_wf.mlflow_agent_workflow_run_id,
                "candidate_id": result.candidate_metadata.get("candidate_id"),
                "approval_record_id": auth.approval_record_id if auth else None,
                "reviewer_id": auth.reviewer_id if auth else None,
                "feature_subset_sha256": cand_sha,
                "model_family": result.model_family,
                "experiment_decision": result.decision.value,
                "experimental_only": "true",
                "serving_model_registered": "false",
                "locked_test_access": "FORBIDDEN",
                "auto_promotion": "DISABLED",
            },
        )
        parent_tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

        with tracker.start_run(
            experiment_name=exp_name,
            run_name=f"exp_eval_{result.experiment_id}_{result.target_module}_{result.target_horizon_days}d",
            tags=parent_tags,
            nested=False,
            allow_locked_test=False,
        ) as parent_run:
            result.mlflow_run_id = parent_run.run_id
            parent_run.log_params(
                {
                    "experiment_id": result.experiment_id,
                    "workflow_id": result.workflow_id,
                    "candidate_id": result.candidate_metadata.get("candidate_id"),
                    "approval_record_id": auth.approval_record_id if auth else None,
                    "target_module": result.target_module,
                    "target_horizon_days": result.target_horizon_days,
                    "model_family": result.model_family,
                    "feature_subset_sha256": cand_sha,
                    "dataset_manifest_sha256": result.dataset_provenance.get("dataset_manifest_sha256"),
                    "split_manifest_sha256": result.dataset_provenance.get("split_manifest_sha256"),
                    "linked_orchestration_run_id": stored_wf.mlflow_orchestration_run_id,
                    "linked_agent_workflow_run_id": stored_wf.mlflow_agent_workflow_run_id,
                    "decision": result.decision.value,
                }
            )
            parent_run.log_metrics(
                {
                    **{k: v for k, v in result.metric_deltas.items()},
                    "duration_seconds": result.duration_seconds,
                },
                allow_locked_test=False,
            )
            parent_run.log_dict_artifact(
                result.model_dump(mode="json"),
                "experiment_result.json",
                artifact_path="comparison",
            )

            for role_name, bundle in (
                ("baseline_full", result.baseline_results),
                ("candidate_experimental", result.experimental_results),
            ):
                if bundle is None:
                    continue
                child_tags = build_live_run_tags(
                    provenance_origin=PROVENANCE_LIVE_TRAINING,
                    predictmed_module=f"{result.target_module}_candidate_experiment",
                    horizon_days=result.target_horizon_days,
                    model_version="module17-experimental-unregistered",
                    feature_contract_count=bundle.feature_count,
                    feature_contract_sha256=bundle.feature_subset_sha256,
                    dataset_version=str(result.dataset_provenance.get("dataset_version") or "v1.1"),
                    extra_tags={
                        "experiment_id": result.experiment_id,
                        "run_role": role_name,
                        "serving_model_registered": "false",
                    },
                )
                child_tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"
                with tracker.start_run(
                    experiment_name=exp_name,
                    run_name=f"{result.experiment_id}_{role_name}",
                    tags=child_tags,
                    nested=True,
                    allow_locked_test=False,
                ) as child_run:
                    if role_name == "baseline_full":
                        result.mlflow_baseline_run_id = child_run.run_id
                    else:
                        result.mlflow_experimental_run_id = child_run.run_id
                    child_run.log_params(
                        {
                            "run_role": role_name,
                            "feature_count": bundle.feature_count,
                            "feature_subset_sha256": bundle.feature_subset_sha256,
                            **bundle.training_config,
                        }
                    )
                    child_run.log_metrics(
                        {
                            **{f"cv.{k}": v for k, v in bundle.cv_metrics.items()},
                            **{f"val.{k}": v for k, v in bundle.validation_metrics.items()},
                        },
                        allow_locked_test=False,
                    )

        if tracker.degraded_reason and not result.mlflow_degraded_reason:
            result.mlflow_degraded_reason = tracker.degraded_reason

    def get_experiment(self, experiment_id: str) -> CandidateExperimentResult:
        """Retrieve a persisted experiment comparison by ID."""
        rec = self._experiment_store.get_experiment(experiment_id)
        if rec is None:
            raise ExperimentNotFoundError(experiment_id)
        return rec

    def list_experiments(
        self,
        *,
        workflow_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> ExperimentListResponse:
        """List stored experimental runs newest-first."""
        items, total = self._experiment_store.list_experiments(
            workflow_id=workflow_id,
            limit=limit,
            offset=offset,
        )
        return ExperimentListResponse(
            total=total,
            limit=limit,
            offset=offset,
            returned=len(items),
            experiments=items,
            storage_backend=self._experiment_store.backend_type,
            persistence_mode=self._experiment_store.persistence_mode,
        )

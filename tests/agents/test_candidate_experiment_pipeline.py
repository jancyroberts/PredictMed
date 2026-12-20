"""Focused unit, approval-gate, MLflow, and regression tests for Module 17.1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from predictmed.agents.experiments import (
    MODULE_11_EXISTING_EXPERIMENT,
    MODULE_13_EXISTING_EXPERIMENT,
    ApprovalGateError,
    CandidateExperimentResult,
    CandidateExperimentRunRequest,
    CandidateExperimentRunner,
    CandidateExperimentService,
    ExperimentDecision,
    JsonFileExperimentStore,
)
from predictmed.agents.feature_selection import FeatureSelectionStrategy
from predictmed.agents.orchestration import (
    InMemoryWorkflowStore,
    JsonFileWorkflowStore,
    WorkflowCoordinator,
    WorkflowRunRequest,
)
from predictmed.mlops.feature_selection_contract import CandidateStatus
from tests.agents.test_workflow_orchestration import (
    _FakeClient,
    _FakeTracker,
    _synthetic_panel,
    _write_isolated_parquet_bundle,
)


def _prepare_workflow(
    tmp_path: Path,
    *,
    workflow_id: str,
    module: str,
    horizon_days: int,
    review_decision: str | None = "approved_for_experiment",
    strategies: tuple[FeatureSelectionStrategy, ...] = (
        FeatureSelectionStrategy.BASELINE_FULL,
        FeatureSelectionStrategy.REDUNDANCY_REDUCTION,
    ),
    seed: int = 42,
) -> tuple[WorkflowCoordinator, str, str, dict[str, Path]]:
    bundle_dir = tmp_path / workflow_id
    bundle = _write_isolated_parquet_bundle(bundle_dir, module=module, horizon_days=horizon_days)
    wf_store = InMemoryWorkflowStore()
    coord = WorkflowCoordinator(store=wf_store)
    req = WorkflowRunRequest(
        workflow_id=workflow_id,
        target_module=module,  # type: ignore[arg-type]
        target_horizon_days=horizon_days,  # type: ignore[arg-type]
        model_family="logistic_regression" if module == "module11" else "ridge",
        strategies=strategies,
        dataset_manifest_path=str(bundle["dataset_manifest"]),
        split_manifest_path=str(bundle["split_manifest"]),
        train_path=str(bundle["train"]),
        validation_path=str(bundle["validation"]),
        n_splits=3,
        random_seed=seed,
        track_mlflow=False,
    )
    status = coord.run_workflow(req)
    assert status.recommended_candidate_id is not None
    cand_id = status.recommended_candidate_id
    if review_decision is not None:
        coord.complete_human_review(
            workflow_id,
            reviewer_id="clinical_governance_lead",
            decision=review_decision,  # type: ignore[arg-type]
            notes=f"Decision={review_decision}",
        )
    return coord, workflow_id, cand_id, bundle


def test_approval_gate_blocks_unapproved_acknowledged_rejected_and_mismatched(
    tmp_path: Path,
) -> None:
    # 1. Recommendation alone (HUMAN_REVIEW_PENDING) cannot authorize training
    coord_pending, wf_p, cand_p, _ = _prepare_workflow(
        tmp_path,
        workflow_id="wf-pending",
        module="module11",
        horizon_days=90,
        review_decision=None,
    )
    svc_pending = CandidateExperimentService(workflow_store=coord_pending.store)
    with pytest.raises(ApprovalGateError) as exc_pending:
        svc_pending.run_experiment(
            CandidateExperimentRunRequest(workflow_id=wf_p, candidate_id=cand_p, track_mlflow=False)
        )
    assert exc_pending.value.code == "EXPERIMENT_HUMAN_APPROVAL_REQUIRED"

    # 2. Workflow completed with acknowledged_pending (not approved) is still blocked
    coord_ack, wf_ack, cand_ack, _ = _prepare_workflow(
        tmp_path,
        workflow_id="wf-ack",
        module="module11",
        horizon_days=90,
        review_decision="acknowledged_pending",
    )
    svc_ack = CandidateExperimentService(workflow_store=coord_ack.store)
    with pytest.raises(ApprovalGateError) as exc_ack:
        svc_ack.run_experiment(
            CandidateExperimentRunRequest(workflow_id=wf_ack, candidate_id=cand_ack, track_mlflow=False)
        )
    assert exc_ack.value.code == "EXPERIMENT_HUMAN_APPROVAL_REQUIRED"

    # 3. Rejected candidate is blocked
    coord_rej, wf_rej, cand_rej, _ = _prepare_workflow(
        tmp_path,
        workflow_id="wf-rej",
        module="module11",
        horizon_days=90,
        review_decision="rejected",
    )
    svc_rej = CandidateExperimentService(workflow_store=coord_rej.store)
    with pytest.raises(ApprovalGateError) as exc_rej:
        svc_rej.run_experiment(
            CandidateExperimentRunRequest(workflow_id=wf_rej, candidate_id=cand_rej, track_mlflow=False)
        )
    assert exc_rej.value.code == "EXPERIMENT_CANDIDATE_REJECTED"

    # 4. Approved candidate still rejects hash, module, and horizon mismatches
    coord_ok, wf_ok, cand_ok, _ = _prepare_workflow(
        tmp_path,
        workflow_id="wf-ok",
        module="module11",
        horizon_days=180,
        review_decision="approved_for_experiment",
    )
    svc_ok = CandidateExperimentService(workflow_store=coord_ok.store)

    with pytest.raises(ApprovalGateError) as exc_hash:
        svc_ok.run_experiment(
            CandidateExperimentRunRequest(
                workflow_id=wf_ok,
                candidate_id=cand_ok,
                expected_feature_subset_sha256="a" * 64,
                track_mlflow=False,
            )
        )
    assert exc_hash.value.code == "EXPERIMENT_HASH_MISMATCH"

    with pytest.raises(ApprovalGateError) as exc_mod:
        svc_ok.run_experiment(
            CandidateExperimentRunRequest(
                workflow_id=wf_ok,
                candidate_id=cand_ok,
                target_module="module13",
                track_mlflow=False,
            )
        )
    assert exc_mod.value.code == "EXPERIMENT_MODULE_MISMATCH"

    with pytest.raises(ApprovalGateError) as exc_hor:
        svc_ok.run_experiment(
            CandidateExperimentRunRequest(
                workflow_id=wf_ok,
                candidate_id=cand_ok,
                target_horizon_days=90,
                track_mlflow=False,
            )
        )
    assert exc_hor.value.code == "EXPERIMENT_HORIZON_MISMATCH"

    # 5. Tampered / corrupted stored feature hash or failed leakage audit rejected
    stored_ok = coord_ok.store.get_workflow(wf_ok)
    assert stored_ok is not None and stored_ok.recommended_candidate_record is not None
    bad_leak = stored_ok.recommended_candidate_record.model_copy(
        update={
            "metadata": stored_ok.recommended_candidate_record.metadata.model_copy(
                update={
                    "leakage_audit": stored_ok.recommended_candidate_record.metadata.leakage_audit.model_copy(
                        update={
                            "passed": False,
                            "flagged_features": ["post_index_creatinine"],
                        }
                    )
                }
            )
        }
    )
    coord_ok.store.save_human_review(
        wf_ok,
        stored_ok.human_review,  # type: ignore[arg-type]
        candidate_record=bad_leak,
    )
    with pytest.raises(ApprovalGateError) as exc_leak:
        svc_ok.run_experiment(
            CandidateExperimentRunRequest(workflow_id=wf_ok, candidate_id=cand_ok, track_mlflow=False)
        )
    assert exc_leak.value.code == "EXPERIMENT_LEAKAGE_AUDIT_FAILED"


def test_classification_and_regression_experiments_mlflow_and_persistence(tmp_path: Path) -> None:
    logged_runs: list[dict[str, Any]] = []
    fake_client = _FakeClient()

    # Classification (Module 11, 180d, XGBoost) with durable experiment store + MLflow mock
    coord_m11, wf_m11, cand_m11, _ = _prepare_workflow(
        tmp_path / "m11_data",
        workflow_id="wf-exp-m11-180d",
        module="module11",
        horizon_days=180,
        review_decision="approved_for_experiment",
        strategies=(FeatureSelectionStrategy.REDUNDANCY_REDUCTION,),
    )
    exp_store = JsonFileExperimentStore(tmp_path / "exp_store")
    svc_m11 = CandidateExperimentService(
        workflow_store=coord_m11.store,
        experiment_store=exp_store,
        tracker_factory=lambda **_kw: _FakeTracker(logged_runs, fake_client),  # type: ignore[arg-type]
    )
    res_m11 = svc_m11.run_experiment(
        CandidateExperimentRunRequest(
            experiment_id="exp-m11-180d-01",
            workflow_id=wf_m11,
            candidate_id=cand_m11,
            use_frozen_model_hyperparams=False,  # fast bounded test config
            track_mlflow=True,
        )
    )
    assert res_m11.target_module == "module11"
    assert res_m11.target_horizon_days == 180
    assert res_m11.model_family == "xgboost"
    assert res_m11.authorization is not None
    assert res_m11.authorization.reviewer_id == "clinical_governance_lead"
    assert res_m11.baseline_results is not None and res_m11.experimental_results is not None
    assert res_m11.baseline_results.feature_count == 55
    assert res_m11.experimental_results.feature_count < 55
    assert {"pr_auc", "roc_auc", "brier_score", "ece"}.issubset(
        res_m11.experimental_results.validation_metrics.keys()
    )
    assert res_m11.decision in {
        ExperimentDecision.EXPERIMENT_BETTER,
        ExperimentDecision.EXPERIMENT_COMPARABLE,
        ExperimentDecision.BASELINE_BETTER,
    }
    assert res_m11.auto_approved is False
    assert res_m11.auto_registered_for_serving is False
    assert res_m11.dataset_provenance["locked_test_accessed"] is False
    assert res_m11.dataset_provenance["patient_overlap_count"] == 0
    assert res_m11.mlflow_experiment_name == MODULE_11_EXISTING_EXPERIMENT
    assert res_m11.mlflow_run_id is not None
    assert res_m11.mlflow_baseline_run_id is not None
    assert res_m11.mlflow_experimental_run_id is not None
    assert (tmp_path / "exp_store" / "exp-m11-180d-01.json").exists()

    # Check parent MLflow tags ensure zero serving registration
    m11_parent = [r for r in logged_runs if r["run_id"] == res_m11.mlflow_run_id][0]
    assert m11_parent["tags"]["serving_model_registered"] == "false"
    assert m11_parent["tags"]["auto_promotion"] == "DISABLED"
    assert m11_parent["allow_locked_test"] is False

    # Regression (Module 13, 90d, HistGradientBoosting + OOF conformal intervals)
    coord_m13, wf_m13, cand_m13, _ = _prepare_workflow(
        tmp_path / "m13_data",
        workflow_id="wf-exp-m13-90d",
        module="module13",
        horizon_days=90,
        review_decision="approved_for_experiment",
        strategies=(FeatureSelectionStrategy.REDUNDANCY_REDUCTION,),
    )
    svc_m13 = CandidateExperimentService(
        workflow_store=coord_m13.store,
        experiment_store=exp_store,
        tracker_factory=lambda **_kw: _FakeTracker(logged_runs, fake_client),  # type: ignore[arg-type]
    )
    res_m13 = svc_m13.run_experiment(
        CandidateExperimentRunRequest(
            experiment_id="exp-m13-90d-01",
            workflow_id=wf_m13,
            candidate_id=cand_m13,
            use_frozen_model_hyperparams=False,
            track_mlflow=True,
        )
    )
    assert res_m13.target_module == "module13"
    assert res_m13.target_horizon_days == 90
    assert res_m13.model_family == "hist_gradient_boosting"
    assert res_m13.baseline_results is not None and res_m13.experimental_results is not None
    assert res_m13.baseline_results.feature_count == 67
    assert res_m13.experimental_results.feature_count < 67
    assert {"mae_patient_balanced", "rmse_patient_balanced"}.issubset(
        res_m13.experimental_results.validation_metrics.keys()
    )
    assert res_m13.experimental_results.interval_metrics is not None
    assert res_m13.experimental_results.interval_metrics["calibrator_source"] == "training_oof_conformal"
    assert res_m13.mlflow_experiment_name == MODULE_13_EXISTING_EXPERIMENT
    assert res_m13.auto_approved is False
    assert res_m13.auto_registered_for_serving is False

    # Reload persisted results cleanly across fresh JsonFileExperimentStore
    reloaded = JsonFileExperimentStore(tmp_path / "exp_store").get_experiment("exp-m13-90d-01")
    assert reloaded is not None and reloaded.experiment_id == "exp-m13-90d-01"


def test_locked_test_exclusion_and_failure_handling(tmp_path: Path) -> None:
    coord, wf_id, cand_id, bundle = _prepare_workflow(
        tmp_path,
        workflow_id="wf-fail-safe",
        module="module11",
        horizon_days=90,
        review_decision="approved_for_experiment",
    )

    # Inject locked test rows directly via val_df -> must return EXPERIMENT_FAILED cleanly
    train_df = pd.read_parquet(bundle["train"])
    val_test = pd.read_parquet(bundle["validation"]).copy()
    val_test["split"] = "test"

    svc = CandidateExperimentService(workflow_store=coord.store)
    res_test = svc.run_experiment(
        CandidateExperimentRunRequest(workflow_id=wf_id, candidate_id=cand_id, track_mlflow=False),
        train_df=train_df,
        val_df=val_test,
    )
    assert res_test.decision == ExperimentDecision.EXPERIMENT_FAILED
    assert any("test" in err.lower() for err in res_test.errors)
    assert res_test.auto_approved is False

    # Simulated internal estimator crash returns EXPERIMENT_FAILED cleanly
    class _BrokenRunner(CandidateExperimentRunner):
        def _run_classification_model(self, **_kw):  # type: ignore[override]
            raise RuntimeError("Simulated training failure")

    svc_broken = CandidateExperimentService(
        workflow_store=coord.store,
        runner=_BrokenRunner(),
    )
    res_err = svc_broken.run_experiment(
        CandidateExperimentRunRequest(workflow_id=wf_id, candidate_id=cand_id, track_mlflow=False)
    )
    assert res_err.decision == ExperimentDecision.EXPERIMENT_FAILED
    assert any("Simulated training failure" in err for err in res_err.errors)

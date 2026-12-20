"""Module 17.2: Bounded End-to-End Integration Verification (Modules 15 + 16 + 17.1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from predictmed.agents.experiments import (
    MODULE_11_EXISTING_EXPERIMENT,
    CandidateExperimentResult,
    CandidateExperimentService,
    ExperimentDecision,
    ExperimentListResponse,
    JsonFileExperimentStore,
)
from predictmed.agents.feature_selection import (
    FeatureSelectionAgent,
    FeatureSelectionStrategy,
)
from predictmed.agents.orchestration import (
    JsonFileWorkflowStore,
    WorkflowCoordinator,
    WorkflowEventsResponse,
    WorkflowEventType,
    WorkflowExecutor,
    WorkflowRunRequest,
    WorkflowState,
    WorkflowStatusResponse,
)
from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.forecasting.inference import EgfrForecastingService
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateStatus,
    FeatureSelectionExperimentContract,
)
from tests.agents.test_workflow_orchestration import (
    _FakeClient,
    _FakeTracker,
    _write_isolated_parquet_bundle,
)
from tests.api.conftest import FakeLakehouseRepository


class _SharedSeqTracker(_FakeTracker):
    def __init__(
        self,
        shared_log: list[dict[str, Any]],
        shared_client: _FakeClient,
        seq_counter: dict[str, int],
    ) -> None:
        super().__init__(shared_log, shared_client)
        self._seq = seq_counter

    def start_run(
        self,
        *,
        experiment_name: str,
        run_name: str,
        tags: dict[str, Any] | None = None,
        nested: bool = False,
        allow_locked_test: bool = False,
        experiment_tags: dict[str, Any] | None = None,
    ):
        from contextlib import contextmanager
        from tests.agents.test_workflow_orchestration import _FakeRunHandle

        @contextmanager
        def _cm():
            self._seq["n"] += 1
            run_id = f"e2e-run-{self._seq['n']:03d}"
            handle = _FakeRunHandle(run_id, self._shared_log, allow_locked_test=allow_locked_test)
            self._shared_log.append(
                {
                    "run_id": run_id,
                    "experiment_name": experiment_name,
                    "run_name": run_name,
                    "tags": dict(tags or {}),
                    "nested": nested,
                    "allow_locked_test": allow_locked_test,
                    "handle": handle,
                }
            )
            yield handle

        return _cm()


def test_module_17_2_end_to_end_controlled_m11_180d_lifecycle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify full 12-step Modules 15 -> 16 -> 17.1 workflow + API + HIL + MLflow + integrity."""
    logged_runs: list[dict[str, Any]] = []
    fake_client = _FakeClient()
    seq_counter = {"n": 0}

    def _tracker_factory(**_kw: Any) -> _SharedSeqTracker:
        return _SharedSeqTracker(logged_runs, fake_client, seq_counter)

    monkeypatch.setattr(
        "predictmed.agents.orchestration.workflow.MlflowTracker",
        _tracker_factory,
    )

    def _make_shared_stack(
        wf_dir: Path,
        exp_dir: Path,
    ) -> tuple[WorkflowCoordinator, CandidateExperimentService, TestClient]:
        wf_store = JsonFileWorkflowStore(wf_dir)
        exp_store = JsonFileExperimentStore(exp_dir)

        contract = FeatureSelectionExperimentContract(track_mlflow=False)
        contract.tracker = _tracker_factory()  # type: ignore[assignment]
        agent = FeatureSelectionAgent(contract=contract)
        executor = WorkflowExecutor(
            feature_selection_agent=agent,
            tracker_factory=_tracker_factory,  # type: ignore[arg-type]
        )
        coordinator = WorkflowCoordinator(store=wf_store, executor=executor)
        exp_service = CandidateExperimentService(
            workflow_store=wf_store,
            experiment_store=exp_store,
            tracker_factory=_tracker_factory,  # type: ignore[arg-type]
        )
        app = create_app(
            settings=ApiSettings(
                workflow_store_backend="json",
                workflow_storage_dir=str(wf_dir),
                experiment_storage_dir=str(exp_dir),
            ),
            repository=FakeLakehouseRepository(),
            workflow_coordinator=coordinator,
            experiment_service=exp_service,
        )
        return coordinator, exp_service, TestClient(app)

    wf_dir = tmp_path / "durable_workflows"
    exp_dir = tmp_path / "durable_experiments"
    bundle = _write_isolated_parquet_bundle(
        tmp_path / "isolated_m11_180d",
        module="module11",
        horizon_days=180,
    )

    _, _, client1 = _make_shared_stack(wf_dir, exp_dir)

    # 1-6. Create & execute bounded Module 11 180d workflow via API -> stops in HUMAN_REVIEW_PENDING
    wf_id = "e2e-m11-180d-01"
    wf_run_resp = client1.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": wf_id,
            "idempotency_key": "e2e-idem-m11-180d",
            "target_module": "module11",
            "target_horizon_days": 180,
            "model_family": "logistic_regression",
            "strategies": [FeatureSelectionStrategy.REDUNDANCY_REDUCTION.value],
            "dataset_manifest_path": str(bundle["dataset_manifest"]),
            "split_manifest_path": str(bundle["split_manifest"]),
            "train_path": str(bundle["train"]),
            "validation_path": str(bundle["validation"]),
            "n_splits": 3,
            "track_mlflow": True,
        },
    )
    assert wf_run_resp.status_code == 200
    wf_status = WorkflowStatusResponse.model_validate(wf_run_resp.json())
    assert wf_status.target_module == "module11"
    assert wf_status.target_horizon_days == 180
    assert wf_status.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert wf_status.data_validation is not None and wf_status.data_validation.passed is True
    assert wf_status.data_validation.patient_overlap_count == 0
    assert wf_status.data_validation.locked_test_rejected is False
    assert wf_status.recommended_candidate_id is not None
    cand_id = wf_status.recommended_candidate_id
    assert wf_status.human_review is not None
    assert wf_status.human_review.review_status == "HUMAN_REVIEW_PENDING"
    assert wf_status.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert wf_status.human_review.auto_promoted_to_serving is False

    observed_states = [s.to_state for s in wf_status.state_history]
    assert observed_states == [
        WorkflowState.WORKFLOW_CREATED,
        WorkflowState.DATA_VALIDATION,
        WorkflowState.FEATURE_SELECTION,
        WorkflowState.CANDIDATE_EVALUATION,
        WorkflowState.CANDIDATE_RANKING,
        WorkflowState.RECOMMENDATION_GENERATED,
        WorkflowState.HUMAN_REVIEW_PENDING,
    ]

    # Recommendation alone MUST NOT trigger experiment execution
    blocked_pending = client1.post(
        "/api/v1/agents/experiments/run",
        json={"workflow_id": wf_id, "candidate_id": cand_id, "track_mlflow": True},
    )
    assert blocked_pending.status_code == 403
    assert blocked_pending.json()["error"]["code"] == "EXPERIMENT_HUMAN_APPROVAL_REQUIRED"

    # Simulate backend restart with fresh persistent stores & app
    coord2, _, client2 = _make_shared_stack(wf_dir, exp_dir)
    assert coord2.startup_recovered_workflows == []  # HUMAN_REVIEW_PENDING cleanly preserved

    # Verify status & events persisted across restart and still blocked before explicit approval
    reloaded_status = WorkflowStatusResponse.model_validate(
        client2.get(f"/api/v1/agents/workflow/{wf_id}").json()
    )
    assert reloaded_status.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert (
        client2.post(
            "/api/v1/agents/experiments/run",
            json={"workflow_id": wf_id, "candidate_id": cand_id, "track_mlflow": True},
        ).status_code
        == 403
    )

    # Also verify rejected sibling candidate is strictly blocked from experimental execution
    rej_wf_resp = client2.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": "e2e-m11-rejected",
            "target_module": "module11",
            "target_horizon_days": 180,
            "model_family": "logistic_regression",
            "strategies": [FeatureSelectionStrategy.REDUNDANCY_REDUCTION.value],
            "dataset_manifest_path": str(bundle["dataset_manifest"]),
            "split_manifest_path": str(bundle["split_manifest"]),
            "train_path": str(bundle["train"]),
            "validation_path": str(bundle["validation"]),
            "n_splits": 3,
            "track_mlflow": False,
        },
    )
    assert rej_wf_resp.status_code == 200
    rej_cand = rej_wf_resp.json()["recommended_candidate_id"]
    coord2.complete_human_review(
        "e2e-m11-rejected",
        reviewer_id="clinical_reviewer_99",
        decision="rejected",
        notes="Rejected during clinical review",
    )
    blocked_rej = client2.post(
        "/api/v1/agents/experiments/run",
        json={"workflow_id": "e2e-m11-rejected", "candidate_id": rej_cand, "track_mlflow": False},
    )
    assert blocked_rej.status_code == 403
    assert blocked_rej.json()["error"]["code"] == "EXPERIMENT_CANDIDATE_REJECTED"

    # 7. Submit explicit human approval decision with reviewer provenance
    completed_wf = coord2.complete_human_review(
        wf_id,
        reviewer_id="clinical_board_chair_01",
        decision="approved_for_experiment",
        notes="Explicitly authorized for Module 17 experimental comparison only",
    )
    assert completed_wf.current_state == WorkflowState.WORKFLOW_COMPLETED
    assert completed_wf.human_review is not None
    assert completed_wf.human_review.review_status == "APPROVED_FOR_EXPERIMENT"
    assert completed_wf.human_review.candidate_approval_status == CandidateStatus.APPROVED_FOR_EXPERIMENT
    assert completed_wf.human_review.auto_promoted_to_serving is False

    wf_events = WorkflowEventsResponse.model_validate(
        client2.get(f"/api/v1/agents/workflow/{wf_id}/events").json()
    )
    event_types = [e.event_type for e in wf_events.events]
    assert WorkflowEventType.HUMAN_REVIEW_PENDING_SET in event_types
    assert WorkflowEventType.HUMAN_REVIEW_DECISION_RECORDED in event_types
    assert WorkflowEventType.WORKFLOW_COMPLETED in event_types

    # 8-12. Execute CandidateExperimentRunner via API after authorization -> compare vs baseline
    cand_sha = completed_wf.ranked_candidates[0].feature_subset_sha256
    exp_run_resp = client2.post(
        "/api/v1/agents/experiments/run",
        json={
            "experiment_id": "e2e-exp-m11-180d-01",
            "workflow_id": wf_id,
            "candidate_id": cand_id,
            "expected_feature_subset_sha256": cand_sha,
            "target_module": "module11",
            "target_horizon_days": 180,
            "use_frozen_model_hyperparams": False,
            "track_mlflow": True,
        },
    )
    assert exp_run_resp.status_code == 200
    exp_res = CandidateExperimentResult.model_validate(exp_run_resp.json())
    assert exp_res.experiment_id == "e2e-exp-m11-180d-01"
    assert exp_res.workflow_id == wf_id
    assert exp_res.authorization is not None
    assert exp_res.authorization.reviewer_id == "clinical_board_chair_01"
    assert exp_res.authorization.feature_subset_sha256 == cand_sha
    assert exp_res.baseline_results is not None and exp_res.experimental_results is not None
    assert exp_res.baseline_results.feature_count == 55
    assert exp_res.experimental_results.feature_count < 55
    assert {"pr_auc", "roc_auc", "brier_score", "ece"}.issubset(
        exp_res.experimental_results.validation_metrics.keys()
    )
    assert exp_res.decision in {
        ExperimentDecision.EXPERIMENT_BETTER,
        ExperimentDecision.EXPERIMENT_COMPARABLE,
        ExperimentDecision.BASELINE_BETTER,
    }
    assert exp_res.dataset_provenance["locked_test_accessed"] is False
    assert exp_res.dataset_provenance["patient_overlap_count"] == 0
    assert exp_res.auto_approved is False
    assert exp_res.auto_registered_for_serving is False

    # Verify experiment retrieval across a third fresh restart client
    _, _, client3 = _make_shared_stack(wf_dir, exp_dir)
    get_exp = client3.get("/api/v1/agents/experiments/e2e-exp-m11-180d-01")
    assert get_exp.status_code == 200
    assert CandidateExperimentResult.model_validate(get_exp.json()).experiment_id == "e2e-exp-m11-180d-01"

    list_exp = client3.get("/api/v1/agents/experiments", params={"workflow_id": wf_id})
    assert list_exp.status_code == 200
    listed = ExperimentListResponse.model_validate(list_exp.json())
    assert listed.total == 1
    assert listed.experiments[0].experiment_id == "e2e-exp-m11-180d-01"

    # Verify end-to-end MLflow parent & child linkage across Module 15 -> 16 -> 17
    by_id = {r["run_id"]: r for r in logged_runs}
    agent_wf_run = by_id[wf_status.mlflow_agent_workflow_run_id]
    orch_run = by_id[wf_status.mlflow_orchestration_run_id]
    exp_parent_run = by_id[exp_res.mlflow_run_id]
    exp_base_child = by_id[exp_res.mlflow_baseline_run_id]
    exp_cand_child = by_id[exp_res.mlflow_experimental_run_id]

    assert agent_wf_run["experiment_name"] == AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    assert orch_run["experiment_name"] == AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    assert orch_run["tags"]["linked_agent_workflow_run_id"] == wf_status.mlflow_agent_workflow_run_id
    assert (
        wf_status.mlflow_agent_workflow_run_id,
        "orchestration_parent_run_id",
        wf_status.mlflow_orchestration_run_id,
    ) in fake_client.tags_written

    assert exp_parent_run["experiment_name"] == MODULE_11_EXISTING_EXPERIMENT
    assert exp_parent_run["tags"]["workflow_id"] == wf_id
    assert exp_parent_run["tags"]["experiment_id"] == "e2e-exp-m11-180d-01"
    assert exp_parent_run["tags"]["linked_orchestration_run_id"] == wf_status.mlflow_orchestration_run_id
    assert exp_parent_run["tags"]["linked_agent_workflow_run_id"] == wf_status.mlflow_agent_workflow_run_id
    assert exp_parent_run["tags"]["serving_model_registered"] == "false"
    assert exp_base_child["nested"] is True
    assert exp_cand_child["nested"] is True

    # Verify locked test partition rejection inside orchestration workflow
    locked_resp = client3.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": "e2e-reject-test",
            "target_module": "module11",
            "target_horizon_days": 180,
            "train_path": str(tmp_path / "test.parquet"),
            "track_mlflow": False,
        },
    )
    assert locked_resp.status_code == 200
    assert locked_resp.json()["current_state"] == WorkflowState.FAILED.value
    assert locked_resp.json()["data_validation"]["locked_test_rejected"] is True

    # Verify frozen Module 11 & Module 13 serving registries & checksums remain intact
    m11_health = CkdDeteriorationInferenceService().check_health()
    assert m11_health.models_ready is True
    assert m11_health.artifact_integrity_verified is True

    m13_health = EgfrForecastingService().check_health()
    assert m13_health.models_ready is True
    assert m13_health.artifact_integrity_verified is True

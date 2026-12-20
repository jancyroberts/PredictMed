"""FastAPI endpoint tests for Module 17.1 Candidate Experiment Evaluation routes."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from predictmed.agents.experiments import (
    CandidateExperimentResult,
    CandidateExperimentService,
    ExperimentDecision,
    ExperimentListResponse,
    InMemoryExperimentStore,
)
from predictmed.agents.orchestration import (
    InMemoryWorkflowStore,
    WorkflowCoordinator,
)
from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from tests.agents.test_candidate_experiment_pipeline import _prepare_workflow
from tests.api.conftest import FakeLakehouseRepository


def _build_api_client(
    coordinator: WorkflowCoordinator,
    exp_service: CandidateExperimentService,
) -> TestClient:
    app = create_app(
        settings=ApiSettings(workflow_store_backend="memory"),
        repository=FakeLakehouseRepository(),
        workflow_coordinator=coordinator,
        experiment_service=exp_service,
    )
    return TestClient(app)


def test_experiments_api_approval_gating_run_list_and_get(tmp_path: Path) -> None:
    # Prepare one pending workflow and one explicitly approved workflow sharing the same store
    coord_p, wf_pending, cand_pending, _ = _prepare_workflow(
        tmp_path / "p",
        workflow_id="api-exp-wf-pending",
        module="module11",
        horizon_days=90,
        review_decision=None,
    )
    coord_a, wf_approved, cand_approved, _ = _prepare_workflow(
        tmp_path / "a",
        workflow_id="api-exp-wf-approved",
        module="module11",
        horizon_days=90,
        review_decision="approved_for_experiment",
    )
    shared_store = InMemoryWorkflowStore()
    pending_rec = coord_p.store.get_workflow(wf_pending)
    approved_rec = coord_a.store.get_workflow(wf_approved)
    assert pending_rec is not None and approved_rec is not None
    shared_store.save_workflow(pending_rec)
    shared_store.save_workflow(approved_rec)

    shared_coord = WorkflowCoordinator(store=shared_store, recover_on_init=False)
    exp_service = CandidateExperimentService(
        workflow_store=shared_store,
        experiment_store=InMemoryExperimentStore(),
    )
    client = _build_api_client(shared_coord, exp_service)

    # 1. Missing workflow -> 404
    missing_wf = client.post(
        "/api/v1/agents/experiments/run",
        json={"workflow_id": "missing-wf", "candidate_id": cand_approved, "track_mlflow": False},
    )
    assert missing_wf.status_code == 404

    # 2. Unapproved candidate (HUMAN_REVIEW_PENDING) -> 403
    unapproved_resp = client.post(
        "/api/v1/agents/experiments/run",
        json={"workflow_id": wf_pending, "candidate_id": cand_pending, "track_mlflow": False},
    )
    assert unapproved_resp.status_code == 403
    assert unapproved_resp.json()["error"]["code"] == "EXPERIMENT_HUMAN_APPROVAL_REQUIRED"

    # 3. Module mismatch -> 409
    mismatch_resp = client.post(
        "/api/v1/agents/experiments/run",
        json={
            "workflow_id": wf_approved,
            "candidate_id": cand_approved,
            "target_module": "module13",
            "track_mlflow": False,
        },
    )
    assert mismatch_resp.status_code == 409
    assert mismatch_resp.json()["error"]["code"] == "EXPERIMENT_MODULE_MISMATCH"

    # 4. Approved candidate runs cleanly -> 200
    run_resp = client.post(
        "/api/v1/agents/experiments/run",
        json={
            "experiment_id": "api-exp-001",
            "workflow_id": wf_approved,
            "candidate_id": cand_approved,
            "use_frozen_model_hyperparams": False,
            "track_mlflow": False,
        },
    )
    assert run_resp.status_code == 200
    parsed = CandidateExperimentResult.model_validate(run_resp.json())
    assert parsed.experiment_id == "api-exp-001"
    assert parsed.decision != ExperimentDecision.EXPERIMENT_FAILED
    assert parsed.auto_approved is False
    assert parsed.auto_registered_for_serving is False

    # 5. Duplicate experiment_id -> 409
    dup_resp = client.post(
        "/api/v1/agents/experiments/run",
        json={
            "experiment_id": "api-exp-001",
            "workflow_id": wf_approved,
            "candidate_id": cand_approved,
            "track_mlflow": False,
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "EXPERIMENT_CONFLICT"

    # 6. GET by ID & GET list
    get_resp = client.get("/api/v1/agents/experiments/api-exp-001")
    assert get_resp.status_code == 200
    assert CandidateExperimentResult.model_validate(get_resp.json()).experiment_id == "api-exp-001"

    assert client.get("/api/v1/agents/experiments/unknown-exp").status_code == 404

    list_resp = client.get("/api/v1/agents/experiments", params={"workflow_id": wf_approved})
    assert list_resp.status_code == 200
    listed = ExperimentListResponse.model_validate(list_resp.json())
    assert listed.total == 1
    assert listed.experiments[0].experiment_id == "api-exp-001"

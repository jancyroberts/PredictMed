"""FastAPI endpoint tests for Module 16.1 Agent Workflow Orchestration."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from predictmed.agents.orchestration import (
    JsonFileWorkflowStore,
    WorkflowCoordinator,
    WorkflowEventsResponse,
    WorkflowHealthResponse,
    WorkflowListResponse,
    WorkflowState,
    WorkflowStatusResponse,
    compute_file_sha256,
)
from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.ml.dataset_prep import MODEL_FEATURES
from tests.agents.test_workflow_orchestration import _synthetic_panel
from tests.api.conftest import FakeLakehouseRepository


def _build_api_client(coordinator: WorkflowCoordinator | None = None) -> TestClient:
    app = create_app(
        settings=ApiSettings(workflow_store_backend="memory"),
        repository=FakeLakehouseRepository(),
        workflow_coordinator=coordinator,
    )
    return TestClient(app)


def test_agent_workflow_health_and_not_found() -> None:
    client = _build_api_client(WorkflowCoordinator())
    resp = client.get("/api/v1/agents/workflow/health")
    assert resp.status_code == 200
    health = WorkflowHealthResponse.model_validate(resp.json())
    assert health.status == "ok"
    assert health.orchestrator_ready is True
    assert health.supported_modules == ["module11", "module13"]
    assert health.supported_horizons == [90, 180]
    assert health.storage_backend == "in_memory"
    assert health.storage_healthy is True
    assert health.persistence_mode == "in_memory_process_local"
    assert "in-memory" in health.persistence_limitation.lower()
    assert "SYNTHETIC_DATA_VALIDATION_ONLY" in health.governance_disclaimer

    missing_status = client.get("/api/v1/agents/workflow/does-not-exist")
    assert missing_status.status_code == 404
    assert missing_status.json()["error"]["code"] == "WORKFLOW_NOT_FOUND"

    missing_events = client.get("/api/v1/agents/workflow/does-not-exist/events")
    assert missing_events.status_code == 404
    assert missing_events.json()["error"]["code"] == "WORKFLOW_NOT_FOUND"


def test_agent_workflow_api_run_status_events_and_validation(tmp_path: Path) -> None:
    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="APITR",
        n_patients=12,
        visits_per_patient=2,
        module="module11",
        seed=91,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="APIVA",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=92,
    )
    train_path = tmp_path / "train.parquet"
    val_path = tmp_path / "validation.parquet"
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)

    manifest_path = tmp_path / "dataset_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "horizon_days": 90,
                "splits": {
                    "train": {"sha256": compute_file_sha256(train_path)},
                    "validation": {"sha256": compute_file_sha256(val_path)},
                },
            }
        ),
        encoding="utf-8",
    )

    client = _build_api_client()

    # Schema rejection: test split forbidden (422)
    bad_split = client.post(
        "/api/v1/agents/workflow/run",
        json={
            "target_module": "module11",
            "target_horizon_days": 90,
            "selection_split": "test",
            "track_mlflow": False,
        },
    )
    assert bad_split.status_code == 422
    assert bad_split.json()["error"]["code"] == "VALIDATION_ERROR"

    # Schema rejection: incompatible model_family for module13 (422)
    bad_family = client.post(
        "/api/v1/agents/workflow/run",
        json={
            "target_module": "module13",
            "target_horizon_days": 180,
            "model_family": "xgboost",
            "track_mlflow": False,
        },
    )
    assert bad_family.status_code == 422

    # Valid run
    run_resp = client.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": "api-orch-m11-90d",
            "target_module": "module11",
            "target_horizon_days": 90,
            "model_family": "logistic_regression",
            "strategies": ["baseline_complete_contract", "redundancy_reduction"],
            "dataset_manifest_path": str(manifest_path),
            "split_manifest_path": str(manifest_path),
            "train_path": str(train_path),
            "validation_path": str(val_path),
            "n_splits": 3,
            "track_mlflow": False,
        },
    )
    assert run_resp.status_code == 200
    status = WorkflowStatusResponse.model_validate(run_resp.json())
    assert status.workflow_id == "api-orch-m11-90d"
    assert status.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert status.candidate_count == 2
    assert status.human_review is not None
    assert status.human_review.auto_promoted_to_serving is False

    # Duplicate workflow_id rejected (409)
    dup_resp = client.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": "api-orch-m11-90d",
            "target_module": "module11",
            "target_horizon_days": 90,
            "track_mlflow": False,
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "WORKFLOW_CONFLICT"

    # Retrieve status and events
    get_resp = client.get("/api/v1/agents/workflow/api-orch-m11-90d")
    assert get_resp.status_code == 200
    assert WorkflowStatusResponse.model_validate(get_resp.json()).workflow_id == "api-orch-m11-90d"

    ev_resp = client.get("/api/v1/agents/workflow/api-orch-m11-90d/events")
    assert ev_resp.status_code == 200
    events_payload = WorkflowEventsResponse.model_validate(ev_resp.json())
    assert events_payload.event_count >= 7
    assert events_payload.current_state == WorkflowState.HUMAN_REVIEW_PENDING

    # List endpoint returns workflow
    list_resp = client.get("/api/v1/agents/workflows")
    assert list_resp.status_code == 200
    listed = WorkflowListResponse.model_validate(list_resp.json())
    assert listed.total == 1
    assert listed.workflows[0].workflow_id == "api-orch-m11-90d"


def test_agent_workflow_api_durable_persistence_idempotency_resume_and_storage_failure(
    tmp_path: Path,
) -> None:
    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="DPTR",
        n_patients=12,
        visits_per_patient=2,
        module="module11",
        seed=51,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="DPVA",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=52,
    )
    train_path = tmp_path / "train.parquet"
    val_path = tmp_path / "validation.parquet"
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    manifest_path = tmp_path / "dataset_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "horizon_days": 90,
                "splits": {
                    "train": {"sha256": compute_file_sha256(train_path)},
                    "validation": {"sha256": compute_file_sha256(val_path)},
                },
            }
        ),
        encoding="utf-8",
    )

    storage_dir = tmp_path / "api_wf_store"
    app1 = create_app(
        settings=ApiSettings(
            workflow_store_backend="json",
            workflow_storage_dir=str(storage_dir),
        ),
        repository=FakeLakehouseRepository(),
    )
    client1 = TestClient(app1)

    health1 = client1.get("/api/v1/agents/workflow/health")
    assert health1.status_code == 200
    parsed_h1 = WorkflowHealthResponse.model_validate(health1.json())
    assert parsed_h1.storage_backend == "json_file"
    assert parsed_h1.storage_healthy is True

    run_body = {
        "workflow_id": "api-durable-01",
        "idempotency_key": "api-idem-001",
        "target_module": "module11",
        "target_horizon_days": 90,
        "model_family": "logistic_regression",
        "strategies": ["baseline_complete_contract", "redundancy_reduction"],
        "dataset_manifest_path": str(manifest_path),
        "split_manifest_path": str(manifest_path),
        "train_path": str(train_path),
        "validation_path": str(val_path),
        "n_splits": 3,
        "track_mlflow": False,
    }
    first = client1.post("/api/v1/agents/workflow/run", json=run_body)
    assert first.status_code == 200
    first_parsed = WorkflowStatusResponse.model_validate(first.json())
    assert first_parsed.deduplicated_from_idempotency_key is False

    # Simulate backend restart with a brand-new FastAPI app pointing to same storage_dir
    app2 = create_app(
        settings=ApiSettings(
            workflow_store_backend="json",
            workflow_storage_dir=str(storage_dir),
        ),
        repository=FakeLakehouseRepository(),
    )
    client2 = TestClient(app2)

    # Persisted workflow visible on list & status endpoints after restart
    after_restart = client2.get("/api/v1/agents/workflow/api-durable-01")
    assert after_restart.status_code == 200
    assert (
        WorkflowStatusResponse.model_validate(after_restart.json()).execution_id
        == first_parsed.execution_id
    )

    # Idempotent replay returns existing workflow cleanly
    replay = client2.post("/api/v1/agents/workflow/run", json=run_body)
    assert replay.status_code == 200
    replay_parsed = WorkflowStatusResponse.model_validate(replay.json())
    assert replay_parsed.deduplicated_from_idempotency_key is True
    assert replay_parsed.execution_id == first_parsed.execution_id

    # Idempotency conflict returns 409
    conflicting = {**run_body, "model_family": "xgboost"}
    conflict_resp = client2.post("/api/v1/agents/workflow/run", json=conflicting)
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["error"]["code"] == "WORKFLOW_IDEMPOTENCY_CONFLICT"

    # Attempting to resume a workflow in HUMAN_REVIEW_PENDING is rejected (409)
    unsafe_resume = client2.post("/api/v1/agents/workflow/api-durable-01/resume")
    assert unsafe_resume.status_code == 409
    assert unsafe_resume.json()["error"]["code"] == "WORKFLOW_RESUME_REJECTED"

    # Persistent storage failure returns 503 degraded without silent in-memory fallback
    bad_path = tmp_path / "blocker_file.txt"
    bad_path.write_text("not a dir", encoding="utf-8")
    bad_app = create_app(
        settings=ApiSettings(
            workflow_store_backend="json",
            workflow_storage_dir=str(bad_path),
        ),
        repository=FakeLakehouseRepository(),
        workflow_coordinator=WorkflowCoordinator(
            store=JsonFileWorkflowStore(bad_path, strict_init=False)
        ),
    )
    bad_client = TestClient(bad_app)
    bad_health = bad_client.get("/api/v1/agents/workflow/health")
    assert bad_health.status_code == 503
    assert bad_health.json()["storage_healthy"] is False
    assert bad_health.json()["status"] == "degraded"
    assert bad_client.post("/api/v1/agents/workflow/run", json=run_body).status_code == 503


def test_agent_strategies_mlflow_overview_and_human_review_action(tmp_path: Path) -> None:
    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="REVTR",
        n_patients=12,
        visits_per_patient=2,
        module="module11",
        seed=101,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="REVVA",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=102,
    )
    train_path = tmp_path / "train.parquet"
    val_path = tmp_path / "validation.parquet"
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    manifest_path = tmp_path / "dataset_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "horizon_days": 90,
                "splits": {
                    "train": {"sha256": compute_file_sha256(train_path)},
                    "validation": {"sha256": compute_file_sha256(val_path)},
                },
            }
        ),
        encoding="utf-8",
    )

    # Use unreachable port for MLflow fail-open test so no accidental local dependency
    app = create_app(
        settings=ApiSettings(
            workflow_store_backend="memory",
            mlflow_tracking_uri="http://127.0.0.1:59991",
        ),
        repository=FakeLakehouseRepository(),
    )
    client = TestClient(app)

    strat_resp = client.get("/api/v1/agents/strategies")
    assert strat_resp.status_code == 200
    strat_body = strat_resp.json()
    assert "combined_feature_selection" in strat_body["strategies"]
    assert "module11" in strat_body["supported_modules"]
    assert "module13" in strat_body["supported_modules"]

    mlflow_resp = client.get("/api/v1/agents/mlflow/overview")
    assert mlflow_resp.status_code == 200
    mlflow_body = mlflow_resp.json()
    assert mlflow_body["mlflow_available"] is False
    assert mlflow_body["experiments"] == []
    assert mlflow_body["recent_runs"] == []

    run_resp = client.post(
        "/api/v1/agents/workflow/run",
        json={
            "workflow_id": "wf-hil-api-01",
            "target_module": "module11",
            "target_horizon_days": 90,
            "model_family": "logistic_regression",
            "dataset_manifest_path": str(manifest_path),
            "split_manifest_path": str(manifest_path),
            "train_path": str(train_path),
            "validation_path": str(val_path),
            "n_splits": 3,
            "track_mlflow": False,
        },
    )
    assert run_resp.status_code == 200
    assert run_resp.json()["current_state"] == WorkflowState.HUMAN_REVIEW_PENDING.value

    rev_resp = client.post(
        "/api/v1/agents/workflow/wf-hil-api-01/review",
        json={
            "reviewer_id": "reviewer_ui",
            "decision": "approved_for_experiment",
            "notes": "Approved via API for Module 17 benchmark evaluation.",
        },
    )
    assert rev_resp.status_code == 200
    rev_body = WorkflowStatusResponse.model_validate(rev_resp.json())
    assert rev_body.current_state == WorkflowState.WORKFLOW_COMPLETED.value
    assert rev_body.human_review is not None
    assert rev_body.human_review.review_status == "APPROVED_FOR_EXPERIMENT"
    assert rev_body.human_review.auto_promoted_to_serving is False

    # Re-submitting after completion is rejected (409)
    dup_rev = client.post(
        "/api/v1/agents/workflow/wf-hil-api-01/review",
        json={
            "reviewer_id": "reviewer_ui",
            "decision": "rejected",
            "notes": "Cannot review after completion.",
        },
    )
    assert dup_rev.status_code == 409

    # Unknown workflow returns 404
    missing_rev = client.post(
        "/api/v1/agents/workflow/wf-does-not-exist/review",
        json={
            "reviewer_id": "reviewer_ui",
            "decision": "acknowledged_pending",
            "notes": "Missing workflow.",
        },
    )
    assert missing_rev.status_code == 404

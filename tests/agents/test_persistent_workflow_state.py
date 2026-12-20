"""Focused unit and reliability tests for Module 16.2 persistent workflow storage."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from predictmed.agents.feature_selection import FeatureSelectionAgent, FeatureSelectionStrategy
from predictmed.agents.orchestration import (
    DEFAULT_WORKFLOW_STORAGE_DIR,
    InMemoryWorkflowStore,
    JsonFileWorkflowStore,
    StoredWorkflowRecord,
    WorkflowCoordinator,
    WorkflowEventType,
    WorkflowExecutionStatus,
    WorkflowExecutor,
    WorkflowIdempotencyConflictError,
    WorkflowRecordCorruptedError,
    WorkflowResumeError,
    WorkflowRunRequest,
    WorkflowState,
    WorkflowStorageIOError,
    WorkflowStoreError,
    build_workflow_store,
    compute_request_fingerprint,
)
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    CandidateStatus,
    compute_frozen_contract_sha256,
)
from tests.agents.test_workflow_orchestration import (
    _synthetic_panel,
    _write_isolated_parquet_bundle,
)


def _create_m11_req(
    tmp_path: Path,
    *,
    workflow_id: str,
    idempotency_key: str | None = None,
    seed: int = 42,
) -> tuple[WorkflowRunRequest, dict[str, Path]]:
    bundle_dir = tmp_path / workflow_id
    bundle = _write_isolated_parquet_bundle(bundle_dir, module="module11", horizon_days=90)
    req = WorkflowRunRequest(
        workflow_id=workflow_id,
        idempotency_key=idempotency_key,
        target_module="module11",
        target_horizon_days=90,
        model_family="logistic_regression",
        strategies=(
            FeatureSelectionStrategy.BASELINE_FULL,
            FeatureSelectionStrategy.REDUNDANCY_REDUCTION,
        ),
        dataset_manifest_path=str(bundle["dataset_manifest"]),
        split_manifest_path=str(bundle["split_manifest"]),
        train_path=str(bundle["train"]),
        validation_path=str(bundle["validation"]),
        n_splits=3,
        random_seed=seed,
        track_mlflow=False,
    )
    return req, bundle


def test_persistent_save_reload_events_and_hil_preservation_across_restart(tmp_path: Path) -> None:
    storage_dir = tmp_path / "wf_store"
    req, _ = _create_m11_req(tmp_path / "data", workflow_id="dur-m11-restart")

    store1 = JsonFileWorkflowStore(storage_dir)
    coord1 = WorkflowCoordinator(store=store1)
    status1 = coord1.run_workflow(req)

    assert status1.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert status1.execution_id is not None
    assert status1.storage_backend == "json_file"
    assert status1.human_review is not None
    assert status1.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert (storage_dir / "workflows" / "dur-m11-restart.json").exists()
    assert (storage_dir / "events" / "dur-m11-restart.events.json").exists()

    # Recreate brand-new store & coordinator to simulate backend restart
    store2 = JsonFileWorkflowStore(storage_dir)
    coord2 = WorkflowCoordinator(store=store2)
    # HUMAN_REVIEW_PENDING must NOT be flagged as interrupted or auto-approved on restart
    assert coord2.startup_recovered_workflows == []

    reloaded = coord2.get_workflow("dur-m11-restart")
    assert reloaded.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert reloaded.execution_id == status1.execution_id
    assert reloaded.human_review is not None
    assert reloaded.human_review.review_id == status1.human_review.review_id
    assert reloaded.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert reloaded.human_review.auto_promoted_to_serving is False

    # Chronological event ordering preserved
    events_resp = coord2.get_workflow_events("dur-m11-restart")
    assert events_resp.event_count >= 7
    timestamps = [evt.timestamp_utc for evt in events_resp.events]
    assert timestamps == sorted(timestamps)
    assert all(evt.execution_id == status1.execution_id for evt in events_resp.events)

    # Complete human review after restart using reloaded CandidateExperimentRecord
    completed = coord2.complete_human_review(
        "dur-m11-restart",
        reviewer_id="post_restart_reviewer",
        decision="acknowledged_pending",
        notes="Reviewed after process restart",
    )
    assert completed.current_state == WorkflowState.WORKFLOW_COMPLETED
    assert completed.human_review is not None
    assert completed.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert completed.human_review.auto_promoted_to_serving is False

    # Verify list_workflows pagination across store restart
    store3 = JsonFileWorkflowStore(storage_dir)
    coord3 = WorkflowCoordinator(store=store3)
    listed = coord3.list_workflows()
    assert listed.total == 1
    assert listed.workflows[0].workflow_id == "dur-m11-restart"
    assert listed.workflows[0].current_state == WorkflowState.WORKFLOW_COMPLETED


def test_atomic_write_preserves_previous_file_on_replace_failure(tmp_path: Path) -> None:
    storage_dir = tmp_path / "atomic_store"
    store = JsonFileWorkflowStore(storage_dir)
    coord = WorkflowCoordinator(store=store)
    req, _ = _create_m11_req(tmp_path / "data", workflow_id="atomic-wf")
    coord.run_workflow(req)

    wf_file = storage_dir / "workflows" / "atomic-wf.json"
    original_bytes = wf_file.read_bytes()
    stored = store.get_workflow("atomic-wf")
    assert stored is not None

    with patch("predictmed.agents.orchestration.workflow_store.os.replace", side_effect=OSError("Simulated disk full")):
        with pytest.raises(WorkflowStorageIOError):
            store.save_workflow(stored.model_copy(update={"candidate_count": 999}))

    # Original file must remain intact and zero leftover .tmp files should remain
    assert wf_file.read_bytes() == original_bytes
    leftover_tmps = list((storage_dir / "workflows").glob("*.tmp"))
    assert leftover_tmps == []


def test_idempotency_key_deduplication_across_restart_and_conflict_rejection(tmp_path: Path) -> None:
    storage_dir = tmp_path / "idemp_store"
    call_counter = {"runs": 0}

    class _CountingAgent(FeatureSelectionAgent):
        def run(self, request, *, train_df, val_df):  # type: ignore[override]
            call_counter["runs"] += 1
            return super().run(request, train_df=train_df, val_df=val_df)

    req, bundle = _create_m11_req(
        tmp_path / "data",
        workflow_id="idemp-wf-1",
        idempotency_key="client-idem-abc-123",
    )
    store1 = JsonFileWorkflowStore(storage_dir)
    coord1 = WorkflowCoordinator(
        store=store1,
        executor=WorkflowExecutor(feature_selection_agent=_CountingAgent()),
    )
    first = coord1.run_workflow(req)
    assert first.deduplicated_from_idempotency_key is False
    assert call_counter["runs"] == 1

    # Replay after restart with fresh coordinator & same idempotency_key + same params
    store2 = JsonFileWorkflowStore(storage_dir)
    coord2 = WorkflowCoordinator(
        store=store2,
        executor=WorkflowExecutor(feature_selection_agent=_CountingAgent()),
    )
    replay = coord2.run_workflow(req)
    assert replay.workflow_id == "idemp-wf-1"
    assert replay.execution_id == first.execution_id
    assert replay.deduplicated_from_idempotency_key is True
    assert call_counter["runs"] == 1  # Agent was NOT re-executed

    # Reusing same idempotency_key with changed parameters must raise conflict
    changed_req = WorkflowRunRequest(
        workflow_id="idemp-wf-other",
        idempotency_key="client-idem-abc-123",
        target_module="module11",
        target_horizon_days=90,
        model_family="xgboost",  # different family
        dataset_manifest_path=str(bundle["dataset_manifest"]),
        split_manifest_path=str(bundle["split_manifest"]),
        train_path=str(bundle["train"]),
        validation_path=str(bundle["validation"]),
        track_mlflow=False,
    )
    with pytest.raises(WorkflowIdempotencyConflictError):
        coord2.run_workflow(changed_req)


def _persist_simulated_crash_record(
    store: JsonFileWorkflowStore,
    *,
    workflow_id: str,
    state: WorkflowState,
    req: WorkflowRunRequest,
) -> StoredWorkflowRecord:
    now = datetime.now(UTC)
    exec_id = f"exec-crashed-{workflow_id}"
    rec = StoredWorkflowRecord(
        workflow_id=workflow_id,
        execution_id=exec_id,
        execution_attempt=1,
        execution_status=WorkflowExecutionStatus.ACTIVE,
        idempotency_key=req.idempotency_key,
        request_fingerprint=compute_request_fingerprint(req),
        request=req,
        target_module=req.target_module,
        target_horizon_days=req.target_horizon_days,
        task_type=req.resolved_task_type(),
        model_family=req.resolved_model_family(),
        current_state=state,
        created_at_utc=now,
        updated_at_utc=now,
        feature_contract_sha256=compute_frozen_contract_sha256(req.target_module),
    )
    store.save_workflow(rec)
    return rec


def test_interrupted_detection_safe_resume_and_unsafe_resume_rejection(tmp_path: Path) -> None:
    storage_dir = tmp_path / "recovery_store"
    store1 = JsonFileWorkflowStore(storage_dir)

    req_resumable, _ = _create_m11_req(tmp_path / "data1", workflow_id="crashed-in-fs")
    req_unsafe, _ = _create_m11_req(tmp_path / "data2", workflow_id="crashed-in-rank")

    crashed_fs = _persist_simulated_crash_record(
        store1,
        workflow_id="crashed-in-fs",
        state=WorkflowState.FEATURE_SELECTION,
        req=req_resumable,
    )
    _persist_simulated_crash_record(
        store1,
        workflow_id="crashed-in-rank",
        state=WorkflowState.CANDIDATE_RANKING,
        req=req_unsafe,
    )

    # Restart store & coordinator -> detects both interruptions honestly without fabricating stages
    store2 = JsonFileWorkflowStore(storage_dir)
    coord2 = WorkflowCoordinator(store=store2)
    recovered_ids = {item.workflow_id for item in coord2.startup_recovered_workflows}
    assert recovered_ids == {"crashed-in-fs", "crashed-in-rank"}

    fs_status = coord2.get_workflow("crashed-in-fs")
    assert fs_status.current_state == WorkflowState.FEATURE_SELECTION
    assert fs_status.execution_status == WorkflowExecutionStatus.INTERRUPTED
    assert fs_status.interrupted is True
    assert fs_status.interrupted_from_state == WorkflowState.FEATURE_SELECTION
    assert fs_status.resume_eligible is True

    rank_status = coord2.get_workflow("crashed-in-rank")
    assert rank_status.current_state == WorkflowState.CANDIDATE_RANKING
    assert rank_status.execution_status == WorkflowExecutionStatus.INTERRUPTED
    assert rank_status.resume_eligible is False
    assert "cannot fabricate stages" in (rank_status.resume_ineligible_reason or "")

    # Unsafe resume on CANDIDATE_RANKING must be rejected & recorded
    with pytest.raises(WorkflowResumeError):
        coord2.resume_workflow("crashed-in-rank", reason="Attempt unsafe resume")
    rank_events = coord2.get_workflow_events("crashed-in-rank").events
    assert any(e.event_type == WorkflowEventType.WORKFLOW_RESUME_REJECTED for e in rank_events)

    # Safe resume on FEATURE_SELECTION re-validates inputs and executes cleanly with new execution_id
    resumed = coord2.resume_workflow("crashed-in-fs", reason="Authorized safe resume")
    assert resumed.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert resumed.execution_attempt == 2
    assert resumed.execution_id != crashed_fs.execution_id
    assert resumed.interrupted is False
    assert resumed.data_validation is not None and resumed.data_validation.passed is True
    assert resumed.human_review is not None
    assert resumed.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert resumed.human_review.auto_promoted_to_serving is False

    # Already awaiting human review -> further resume must fail
    with pytest.raises(WorkflowResumeError):
        coord2.resume_workflow("crashed-in-fs")


def test_storage_failure_does_not_fall_back_silently_and_in_memory_compat(tmp_path: Path) -> None:
    # Existing in-memory backend continues working
    mem_store = build_workflow_store(backend="memory")
    assert isinstance(mem_store, InMemoryWorkflowStore)
    assert mem_store.check_storage_health().storage_healthy is True

    # Invalid storage path (regular file instead of dir) fails explicitly on strict init
    bad_file = tmp_path / "not_a_dir.txt"
    bad_file.write_text("blocker", encoding="utf-8")
    with pytest.raises(WorkflowStorageIOError):
        JsonFileWorkflowStore(bad_file, strict_init=True)

    # Non-strict init exposes accurate degraded health without falling back to InMemoryWorkflowStore
    degraded_store = JsonFileWorkflowStore(bad_file, strict_init=False)
    coord = WorkflowCoordinator(store=degraded_store)
    health = coord.check_health()
    assert health.storage_backend == "json_file"
    assert health.storage_healthy is False
    assert health.status == "degraded"
    assert health.storage_error is not None

    req, _ = _create_m11_req(tmp_path / "data", workflow_id="fail-on-bad-disk")
    with pytest.raises(WorkflowStorageIOError):
        coord.run_workflow(req)

    # Corrupted workflow JSON raises explicit WorkflowRecordCorruptedError
    good_dir = tmp_path / "corrupt_store"
    good_store = JsonFileWorkflowStore(good_dir)
    (good_dir / "workflows" / "broken.json").write_text("{corrupt", encoding="utf-8")
    with pytest.raises(WorkflowRecordCorruptedError):
        good_store.get_workflow("broken")
    with pytest.raises(WorkflowStoreError):
        good_store.list_workflows()

"""Focused unit, safety, MLflow-tracking, and HIL tests for Module 16.1 orchestration."""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from predictmed.agents.feature_selection import (
    FeatureSelectionAgent,
    FeatureSelectionRequest,
    FeatureSelectionStrategy,
)
from predictmed.agents.orchestration import (
    InvalidWorkflowTransitionError,
    WorkflowCoordinator,
    WorkflowEventType,
    WorkflowExecutor,
    WorkflowNotFoundError,
    WorkflowRunRequest,
    WorkflowState,
    compute_file_sha256,
    validate_workflow_transition,
)
from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import BINARY_FEATURES, CATEGORICAL_FEATURES, MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateStatus,
    FeatureSelectionExperimentContract,
    compute_frozen_contract_sha256,
)


def _synthetic_panel(
    *,
    features: tuple[str, ...],
    patient_prefix: str,
    n_patients: int,
    visits_per_patient: int,
    module: str,
    seed: int,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for p_idx in range(n_patients):
        pid = f"{patient_prefix}_{p_idx:04d}"
        base_egfr = float(rng.uniform(22.0, 82.0))
        risk_signal = 1 if p_idx % 3 == 0 else 0
        for v_idx in range(visits_per_patient):
            row: dict[str, object] = {"patient_id": pid}
            egfr = float(
                np.clip(
                    base_egfr - v_idx * (3.8 if risk_signal else 0.4) + rng.normal(0.0, 0.8),
                    8.0,
                    125.0,
                )
            )
            for feat in features:
                if feat in CATEGORICAL_FEATURES:
                    if feat == "sex":
                        row[feat] = "F" if p_idx % 2 == 0 else "M"
                    elif feat in {"confirmed_ckd_stage", "latest_egfr_category"}:
                        row[feat] = "G3b" if egfr < 45 else "G3a"
                    else:
                        row[feat] = "A2"
                elif feat in BINARY_FEATURES or feat == "egfr_prior_drop_with_recovery_flag":
                    row[feat] = int((p_idx + v_idx) % 2)
                elif feat == "latest_egfr":
                    row[feat] = egfr
                elif feat == "baseline_egfr":
                    row[feat] = base_egfr
                elif feat == "latest_creatinine":
                    row[feat] = round(120.0 / max(egfr, 5.0), 4)
                elif feat == "egfr_min_365d":
                    row[feat] = egfr * 0.98 + float(rng.normal(0.0, 0.01))
                elif feat == "egfr_count_365d":
                    row[feat] = 3 + v_idx
                else:
                    row[feat] = float(
                        rng.normal(0.0, 1.0)
                        + (0.7 * risk_signal if feat == "egfr_slope_per_year_365d" else 0.0)
                    )
            if module == "module11":
                row["label"] = int(risk_signal)
            else:
                row["target_egfr"] = float(
                    np.clip(egfr - (3.5 if risk_signal else 0.2), 5.0, 140.0)
                )
            rows.append(row)
    return pd.DataFrame(rows)


def _write_isolated_parquet_bundle(
    tmp_path: Path,
    *,
    module: str,
    horizon_days: int,
) -> dict[str, Path]:
    features = MODEL_FEATURES if module == "module11" else FORECASTING_MODEL_FEATURES
    train_df = _synthetic_panel(
        features=features,
        patient_prefix=f"TR_{module}",
        n_patients=12,
        visits_per_patient=2,
        module=module,
        seed=11,
    )
    val_df = _synthetic_panel(
        features=features,
        patient_prefix=f"VA_{module}",
        n_patients=6,
        visits_per_patient=2,
        module=module,
        seed=22,
    )
    train_path = tmp_path / f"horizon_{horizon_days}d" / "train.parquet"
    val_path = tmp_path / f"horizon_{horizon_days}d" / "validation.parquet"
    train_path.parent.mkdir(parents=True, exist_ok=True)
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)

    tr_sha = compute_file_sha256(train_path)
    va_sha = compute_file_sha256(val_path)
    if module == "module11":
        manifest_path = tmp_path / "dataset_manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "horizon_days": horizon_days,
                    "splits": {
                        "train": {"path": str(train_path), "sha256": tr_sha},
                        "validation": {"path": str(val_path), "sha256": va_sha},
                    },
                }
            ),
            encoding="utf-8",
        )
        return {
            "dataset_manifest": manifest_path,
            "split_manifest": manifest_path,
            "train": train_path,
            "validation": val_path,
        }

    ds_manifest = tmp_path / "target_generation_config.json"
    ds_manifest.write_text(json.dumps({"horizon_days": horizon_days}), encoding="utf-8")
    sp_manifest = tmp_path / "patient_split_manifest.json"
    sp_manifest.write_text(
        json.dumps(
            {
                "zero_patient_overlap_verified": True,
                "artifact_sha256": {
                    f"horizon_{horizon_days}d/train.parquet": tr_sha,
                    f"horizon_{horizon_days}d/validation.parquet": va_sha,
                },
            }
        ),
        encoding="utf-8",
    )
    return {
        "dataset_manifest": ds_manifest,
        "split_manifest": sp_manifest,
        "train": train_path,
        "validation": val_path,
    }


def test_valid_workflow_execution_m11_and_m13_and_human_review_completion(
    tmp_path: Path,
) -> None:
    m11_bundle = _write_isolated_parquet_bundle(tmp_path / "m11", module="module11", horizon_days=90)
    coordinator = WorkflowCoordinator()

    req_m11 = WorkflowRunRequest(
        workflow_id="orch-valid-m11-90d",
        target_module="module11",
        target_horizon_days=90,
        model_family="logistic_regression",
        strategies=(
            FeatureSelectionStrategy.BASELINE_FULL,
            FeatureSelectionStrategy.REDUNDANCY_REDUCTION,
        ),
        dataset_manifest_path=str(m11_bundle["dataset_manifest"]),
        split_manifest_path=str(m11_bundle["split_manifest"]),
        train_path=str(m11_bundle["train"]),
        validation_path=str(m11_bundle["validation"]),
        n_splits=3,
        track_mlflow=False,
    )
    status = coordinator.run_workflow(req_m11)
    assert status.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert status.is_terminal is False
    assert status.data_validation is not None and status.data_validation.passed is True
    assert status.candidate_count == 2
    assert status.recommended_candidate_id is not None
    assert status.human_review is not None
    assert status.human_review.review_status == "HUMAN_REVIEW_PENDING"
    assert status.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert status.human_review.auto_promoted_to_serving is False

    observed_states = [entry.to_state for entry in status.state_history]
    assert observed_states == [
        WorkflowState.WORKFLOW_CREATED,
        WorkflowState.DATA_VALIDATION,
        WorkflowState.FEATURE_SELECTION,
        WorkflowState.CANDIDATE_EVALUATION,
        WorkflowState.CANDIDATE_RANKING,
        WorkflowState.RECOMMENDATION_GENERATED,
        WorkflowState.HUMAN_REVIEW_PENDING,
    ]

    # Completing workflow after acknowledgement keeps candidate unapproved & unpromoted
    completed = coordinator.complete_human_review(
        "orch-valid-m11-90d",
        reviewer_id="clinical_lead_01",
        decision="acknowledged_pending",
        notes="Acknowledged discovery workflow; candidate requires separate approval.",
    )
    assert completed.current_state == WorkflowState.WORKFLOW_COMPLETED
    assert completed.is_terminal is True
    assert completed.human_review is not None
    assert completed.human_review.review_status == "REVIEW_ACKNOWLEDGED_PENDING_APPROVAL"
    assert completed.human_review.candidate_approval_status == CandidateStatus.VALIDATION_PENDING
    assert completed.human_review.auto_promoted_to_serving is False

    # Separate Module 13 180d regression workflow + explicit approval for experiment
    m13_bundle = _write_isolated_parquet_bundle(tmp_path / "m13", module="module13", horizon_days=180)
    req_m13 = WorkflowRunRequest(
        workflow_id="orch-valid-m13-180d",
        target_module="module13",
        target_horizon_days=180,
        model_family="ridge",
        strategies=(
            FeatureSelectionStrategy.BASELINE_FULL,
            FeatureSelectionStrategy.REDUNDANCY_REDUCTION,
        ),
        dataset_manifest_path=str(m13_bundle["dataset_manifest"]),
        split_manifest_path=str(m13_bundle["split_manifest"]),
        train_path=str(m13_bundle["train"]),
        validation_path=str(m13_bundle["validation"]),
        n_splits=3,
        track_mlflow=False,
    )
    m13_pending = coordinator.run_workflow(req_m13)
    assert m13_pending.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert m13_pending.task_type == "regression"

    m13_completed = coordinator.complete_human_review(
        "orch-valid-m13-180d",
        reviewer_id="mlops_reviewer_02",
        decision="approved_for_experiment",
        notes="Approved for downstream offline experiment only; no serving deployment.",
    )
    assert m13_completed.current_state == WorkflowState.WORKFLOW_COMPLETED
    assert m13_completed.human_review is not None
    assert m13_completed.human_review.candidate_approval_status == CandidateStatus.APPROVED_FOR_EXPERIMENT
    assert m13_completed.human_review.auto_promoted_to_serving is False


def test_invalid_state_transitions_and_module_task_separation() -> None:
    # Cannot skip DATA_VALIDATION from WORKFLOW_CREATED
    with pytest.raises(InvalidWorkflowTransitionError):
        validate_workflow_transition(
            WorkflowState.WORKFLOW_CREATED,
            WorkflowState.FEATURE_SELECTION,
        )
    # Cannot skip HUMAN_REVIEW_PENDING from RECOMMENDATION_GENERATED
    with pytest.raises(InvalidWorkflowTransitionError):
        validate_workflow_transition(
            WorkflowState.RECOMMENDATION_GENERATED,
            WorkflowState.WORKFLOW_COMPLETED,
        )
    # Terminal states allow zero outgoing transitions
    for terminal in (
        WorkflowState.WORKFLOW_COMPLETED,
        WorkflowState.FAILED,
        WorkflowState.CANCELLED,
    ):
        with pytest.raises(InvalidWorkflowTransitionError):
            validate_workflow_transition(terminal, WorkflowState.DATA_VALIDATION)

    # Reject combining classification & regression model families across modules
    with pytest.raises(ValidationError):
        WorkflowRunRequest(
            target_module="module11",
            target_horizon_days=90,
            model_family="ridge",
        )
    with pytest.raises(ValidationError):
        WorkflowRunRequest(
            target_module="module13",
            target_horizon_days=180,
            model_family="xgboost",
        )


def test_dataset_validation_failure_hash_mismatch_and_overlap(tmp_path: Path) -> None:
    coordinator = WorkflowCoordinator()

    # 1. Missing dataset manifest
    res_missing = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-missing-manifest",
            target_module="module11",
            target_horizon_days=90,
            dataset_manifest_path=str(tmp_path / "does_not_exist.json"),
            split_manifest_path=str(tmp_path / "does_not_exist.json"),
            track_mlflow=False,
        )
    )
    assert res_missing.current_state == WorkflowState.FAILED
    assert res_missing.data_validation is not None and res_missing.data_validation.passed is False
    assert "not found" in (res_missing.data_validation.failure_reason or "").lower()

    # 2. Tampered partition SHA-256 against manifest
    bundle = _write_isolated_parquet_bundle(tmp_path / "tamper", module="module11", horizon_days=90)
    manifest_payload = json.loads(bundle["dataset_manifest"].read_text(encoding="utf-8"))
    manifest_payload["splits"]["train"]["sha256"] = "0" * 64
    bundle["dataset_manifest"].write_text(json.dumps(manifest_payload), encoding="utf-8")

    res_sha = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-sha-mismatch",
            target_module="module11",
            target_horizon_days=90,
            dataset_manifest_path=str(bundle["dataset_manifest"]),
            split_manifest_path=str(bundle["split_manifest"]),
            train_path=str(bundle["train"]),
            validation_path=str(bundle["validation"]),
            track_mlflow=False,
        )
    )
    assert res_sha.current_state == WorkflowState.FAILED
    assert "SHA-256 mismatch" in (res_sha.data_validation.failure_reason or "")

    # 3. Feature contract SHA-256 mismatch
    res_contract = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-contract-mismatch",
            target_module="module11",
            target_horizon_days=180,
            expected_feature_contract_sha256="f" * 64,
            track_mlflow=False,
        )
    )
    assert res_contract.current_state == WorkflowState.FAILED
    assert "Feature contract SHA-256 mismatch" in (res_contract.data_validation.failure_reason or "")

    # 4. Patient overlap between train and validation DataFrames
    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="SHARED",
        n_patients=8,
        visits_per_patient=2,
        module="module11",
        seed=5,
    )
    val_df = train_df.copy()
    res_overlap = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-patient-overlap",
            target_module="module11",
            target_horizon_days=90,
            track_mlflow=False,
        ),
        train_df=train_df,
        val_df=val_df,
    )
    assert res_overlap.current_state == WorkflowState.FAILED
    assert res_overlap.data_validation is not None
    assert res_overlap.data_validation.patient_overlap_count == 8


def test_locked_test_and_future_feature_rejection(tmp_path: Path) -> None:
    coordinator = WorkflowCoordinator()

    # Schema rejection of test selection_split
    with pytest.raises(ValidationError):
        WorkflowRunRequest(
            target_module="module11",
            target_horizon_days=90,
            selection_split="locked_test",
        )

    # Validation stage rejection of test.parquet path
    res_path = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-reject-test-path",
            target_module="module11",
            target_horizon_days=90,
            train_path=str(tmp_path / "test.parquet"),
            track_mlflow=False,
        )
    )
    assert res_path.current_state == WorkflowState.FAILED
    assert res_path.data_validation is not None
    assert res_path.data_validation.locked_test_rejected is True

    # Validation stage rejection of DataFrame rows tagged split='test'
    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="TR",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=1,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="VA",
        n_patients=4,
        visits_per_patient=2,
        module="module11",
        seed=2,
    )
    val_with_test = val_df.copy()
    val_with_test["split"] = "test"
    res_df_test = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-reject-test-rows",
            target_module="module11",
            target_horizon_days=90,
            track_mlflow=False,
        ),
        train_df=train_df,
        val_df=val_with_test,
    )
    assert res_df_test.current_state == WorkflowState.FAILED
    assert res_df_test.data_validation is not None
    assert res_df_test.data_validation.locked_test_rejected is True

    # Validation stage rejection of future_ / post_index_ column
    train_future = train_df.copy()
    train_future["future_egfr_180d"] = 40.0
    res_future = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-reject-future-col",
            target_module="module11",
            target_horizon_days=90,
            track_mlflow=False,
        ),
        train_df=train_future,
        val_df=val_df,
    )
    assert res_future.current_state == WorkflowState.FAILED
    assert res_future.data_validation is not None
    assert "future_egfr_180d" in res_future.data_validation.future_features_detected


def test_agent_execution_failure_and_cancellation() -> None:
    class _FailingAgent(FeatureSelectionAgent):
        def run(self, request: FeatureSelectionRequest, *, train_df: pd.DataFrame, val_df: pd.DataFrame):  # type: ignore[override]
            raise RuntimeError("Simulated XGBoost execution error")

    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="TR",
        n_patients=8,
        visits_per_patient=2,
        module="module11",
        seed=7,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="VA",
        n_patients=5,
        visits_per_patient=2,
        module="module11",
        seed=8,
    )

    fail_coord = WorkflowCoordinator(
        executor=WorkflowExecutor(feature_selection_agent=_FailingAgent())
    )
    failed = fail_coord.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-agent-failure",
            target_module="module11",
            target_horizon_days=90,
            n_splits=3,
            track_mlflow=False,
        ),
        train_df=train_df,
        val_df=val_df,
    )
    assert failed.current_state == WorkflowState.FAILED
    assert any("Simulated XGBoost execution error" in err for err in failed.errors)
    events = fail_coord.get_workflow_events("orch-agent-failure")
    assert any(evt.event_type == WorkflowEventType.WORKFLOW_FAILED for evt in events.events)

    # Mid-flight cancellation right before FEATURE_SELECTION
    stage_counter = {"calls": 0}

    def _cancel_after_validation() -> bool:
        stage_counter["calls"] += 1
        return stage_counter["calls"] >= 2

    cancel_coord = WorkflowCoordinator()
    cancelled = cancel_coord.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-midflight-cancel",
            target_module="module11",
            target_horizon_days=90,
            n_splits=3,
            track_mlflow=False,
        ),
        train_df=train_df,
        val_df=val_df,
        cancel_check=_cancel_after_validation,
    )
    assert cancelled.current_state == WorkflowState.CANCELLED
    assert cancelled.is_terminal is True

    # Explicit workflow cancellation from HUMAN_REVIEW_PENDING + unknown lookup 404 check
    created = cancel_coord.register_created_workflow(
        WorkflowRunRequest(
            workflow_id="orch-explicit-cancel",
            target_module="module13",
            target_horizon_days=90,
        )
    )
    manual_cancelled = cancel_coord.cancel_workflow(created.workflow_id, reason="Stopped by reviewer")
    assert manual_cancelled.current_state == WorkflowState.CANCELLED
    with pytest.raises(WorkflowNotFoundError):
        cancel_coord.get_workflow("nonexistent-wf")


class _FakeRunHandle:
    def __init__(self, run_id: str, collector: list[dict[str, Any]], *, allow_locked_test: bool) -> None:
        self.run_id = run_id
        self.experiment_id = "3"
        self.active = True
        self.allow_locked_test = allow_locked_test
        self._collector = collector
        self.params: dict[str, Any] = {}
        self.metrics: dict[str, float] = {}
        self.artifacts: list[tuple[str, str | None, Any]] = []

    def log_params(self, params: dict[str, Any]) -> None:
        self.params.update(params)

    def log_metrics(self, metrics: dict[str, Any], **_kw: Any) -> None:
        self.metrics.update(metrics)

    def log_dict_artifact(self, payload: Any, filename: str, artifact_path: str | None = None) -> None:
        self.artifacts.append((filename, artifact_path, payload))


class _FakeClient:
    def __init__(self) -> None:
        self.tags_written: list[tuple[str, str, str]] = []

    def set_tag(self, run_id: str, key: str, value: str) -> None:
        self.tags_written.append((run_id, key, value))


class _FakeTracker:
    def __init__(self, shared_log: list[dict[str, Any]], shared_client: _FakeClient) -> None:
        self.requested_enabled = True
        self.available = True
        self.degraded_reason = None
        self._client = shared_client
        self._shared_log = shared_log
        self._counter = 0

    def _safe_call(self, _op: str, fn: Any, *args: Any, **kwargs: Any) -> Any:
        return fn(*args, **kwargs)

    @contextmanager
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
        self._counter += 1
        run_id = f"fake-run-{self._counter:03d}"
        handle = _FakeRunHandle(run_id, self._shared_log, allow_locked_test=allow_locked_test)
        record = {
            "run_id": run_id,
            "experiment_name": experiment_name,
            "run_name": run_name,
            "tags": dict(tags or {}),
            "nested": nested,
            "allow_locked_test": allow_locked_test,
            "handle": handle,
        }
        self._shared_log.append(record)
        yield handle


def test_mlflow_orchestration_parent_run_and_linked_agent_runs() -> None:
    logged_runs: list[dict[str, Any]] = []
    fake_client = _FakeClient()
    agent_tracker = _FakeTracker(logged_runs, fake_client)
    orch_tracker = _FakeTracker(logged_runs, fake_client)

    contract = FeatureSelectionExperimentContract(track_mlflow=False)
    contract.tracker = agent_tracker  # type: ignore[assignment]
    agent = FeatureSelectionAgent(contract=contract)
    executor = WorkflowExecutor(
        feature_selection_agent=agent,
        tracker_factory=lambda **_kw: orch_tracker,  # type: ignore[arg-type]
    )
    coordinator = WorkflowCoordinator(executor=executor)

    train_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="MLTR",
        n_patients=10,
        visits_per_patient=2,
        module="module11",
        seed=31,
    )
    val_df = _synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="MLVA",
        n_patients=5,
        visits_per_patient=2,
        module="module11",
        seed=32,
    )
    status = coordinator.run_workflow(
        WorkflowRunRequest(
            workflow_id="orch-mlflow-test",
            target_module="module11",
            target_horizon_days=180,
            model_family="logistic_regression",
            strategies=(
                FeatureSelectionStrategy.BASELINE_FULL,
                FeatureSelectionStrategy.MISSINGNESS_FILTER,
            ),
            n_splits=3,
            track_mlflow=True,
        ),
        train_df=train_df,
        val_df=val_df,
    )

    assert status.current_state == WorkflowState.HUMAN_REVIEW_PENDING
    assert status.mlflow_experiment_name == AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    assert status.mlflow_agent_workflow_run_id is not None
    assert status.mlflow_orchestration_run_id is not None
    assert len(status.mlflow_candidate_run_ids) == 2

    orch_runs = [r for r in logged_runs if r["run_name"].startswith("orch_workflow_")]
    assert len(orch_runs) == 1
    orch_rec = orch_runs[0]
    assert orch_rec["experiment_name"] == AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    assert orch_rec["allow_locked_test"] is False
    assert orch_rec["tags"]["human_review_status"] == "HUMAN_REVIEW_PENDING"
    assert orch_rec["tags"]["linked_agent_workflow_run_id"] == status.mlflow_agent_workflow_run_id
    artifact_names = {name for name, _, _ in orch_rec["handle"].artifacts}
    assert {
        "state_transitions.json",
        "workflow_events.json",
        "data_validation.json",
        "orchestration_summary.json",
        "human_review_record.json",
        "linked_runs.json",
    }.issubset(artifact_names)
    # Bi-directional tag link written on downstream agent workflow run
    assert (
        status.mlflow_agent_workflow_run_id,
        "orchestration_parent_run_id",
        status.mlflow_orchestration_run_id,
    ) in fake_client.tags_written

"""Shared workflow execution context and input safety validation guards (Module 16.1/16.2)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd

from predictmed.agents.feature_selection.feature_analyzer import assert_no_locked_test_rows
from predictmed.agents.feature_selection.schemas import FeatureSelectionResponse
from predictmed.agents.orchestration.schemas import (
    DataValidationResult,
    HumanReviewRecord,
    RankedCandidateSnapshot,
    StateTransitionEntry,
    WorkflowEventsResponse,
    WorkflowExecutionStatus,
    WorkflowRunRequest,
    WorkflowStatusResponse,
)
from predictmed.agents.orchestration.workflow_events import (
    WorkflowEvent,
    WorkflowEventType,
    create_workflow_event,
)
from predictmed.agents.orchestration.workflow_state import (
    TERMINAL_WORKFLOW_STATES,
    WorkflowState,
    validate_workflow_transition,
)
from predictmed.agents.orchestration.workflow_store import (
    IN_MEMORY_PERSISTENCE_LIMITATION,
    IN_MEMORY_PERSISTENCE_MODE,
    InMemoryWorkflowStore,
    StoredWorkflowRecord,
    WorkflowStore,
    compute_request_fingerprint,
)
from predictmed.forecasting.config import (
    DEFAULT_FORECASTING_OUT_DIR,
    FORECASTING_MODEL_FEATURES,
)
from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR, MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    CandidateExperimentRecord,
    CandidateStatus,
    TargetModule,
    compute_frozen_contract_sha256,
    detect_forbidden_future_features,
)

PERSISTENCE_MODE = IN_MEMORY_PERSISTENCE_MODE
PERSISTENCE_LIMITATION = IN_MEMORY_PERSISTENCE_LIMITATION

_LOCKED_TEST_PATH_TOKENS: tuple[str, ...] = (
    "test.parquet",
    "locked_test",
    "holdout_test",
    "/test/",
    "\\test\\",
)

_POST_INDEX_DF_COLUMN_PREFIXES: tuple[str, ...] = ("future_", "post_index_")


class WorkflowValidationError(ValueError):
    """Raised when pre-execution dataset, contract, or safety validation fails."""

    def __init__(self, message: str, *, result: DataValidationResult) -> None:
        super().__init__(message)
        self.result = result


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest for a file without loading all chunks at once."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _path_looks_like_locked_test(path_str: str | None) -> bool:
    if not path_str:
        return False
    p = Path(path_str.strip())
    stem = p.stem.lower()
    name = p.name.lower()
    if name == "test.parquet" or stem in {"test", "locked_test", "holdout_test"} or stem.endswith("_test"):
        return True
    # Check ancestor folder segments cleanly without matching unrelated pytest tmp prefixes
    return any(
        part.lower() in {"test", "locked_test", "holdout_test"}
        for part in p.parts[:-1]
    )


def resolve_default_module_paths(
    *,
    target_module: TargetModule,
    horizon_days: int,
) -> dict[str, Path]:
    """Resolve canonical non-test manifests and train/validation parquet paths."""
    horizon_dir = f"horizon_{int(horizon_days)}d"
    if target_module == "module11":
        base_dir = DEFAULT_ML_DATASETS_DIR / horizon_dir
        manifest_path = base_dir / "dataset_manifest.json"
        return {
            "dataset_manifest_path": manifest_path,
            "split_manifest_path": manifest_path,
            "train_path": base_dir / "train.parquet",
            "validation_path": base_dir / "validation.parquet",
        }
    return {
        "dataset_manifest_path": DEFAULT_FORECASTING_OUT_DIR / "target_generation_config.json",
        "split_manifest_path": DEFAULT_FORECASTING_OUT_DIR / "patient_split_manifest.json",
        "train_path": DEFAULT_FORECASTING_OUT_DIR / horizon_dir / "train.parquet",
        "validation_path": DEFAULT_FORECASTING_OUT_DIR / horizon_dir / "validation.parquet",
    }


def _extract_expected_split_sha256(
    *,
    target_module: TargetModule,
    horizon_days: int,
    split_manifest: dict[str, Any],
) -> tuple[str | None, str | None]:
    if target_module == "module11":
        splits = split_manifest.get("splits")
        if not isinstance(splits, dict):
            return None, None
        tr = splits.get("train")
        va = splits.get("validation")
        return (
            tr.get("sha256") if isinstance(tr, dict) else None,
            va.get("sha256") if isinstance(va, dict) else None,
        )
    artifact_sha = split_manifest.get("artifact_sha256")
    if not isinstance(artifact_sha, dict):
        return None, None
    h_prefix = f"horizon_{int(horizon_days)}d"
    return (
        artifact_sha.get(f"{h_prefix}/train.parquet"),
        artifact_sha.get(f"{h_prefix}/validation.parquet"),
    )


def validate_workflow_inputs(
    request: WorkflowRunRequest,
    *,
    train_df: pd.DataFrame | None = None,
    val_df: pd.DataFrame | None = None,
) -> tuple[DataValidationResult, pd.DataFrame, pd.DataFrame]:
    """Verify manifests, contract hashes, split isolation, and absence of locked test/future data."""
    checks_passed: list[str] = []
    defaults = resolve_default_module_paths(
        target_module=request.target_module,
        horizon_days=request.target_horizon_days,
    )
    dataset_manifest_path = (
        Path(request.dataset_manifest_path)
        if request.dataset_manifest_path
        else defaults["dataset_manifest_path"]
    )
    split_manifest_path = (
        Path(request.split_manifest_path)
        if request.split_manifest_path
        else defaults["split_manifest_path"]
    )
    train_path = Path(request.train_path) if request.train_path else defaults["train_path"]
    validation_path = (
        Path(request.validation_path) if request.validation_path else defaults["validation_path"]
    )

    expected_contract_features = (
        MODEL_FEATURES if request.target_module == "module11" else FORECASTING_MODEL_FEATURES
    )
    expected_contract_sha = compute_frozen_contract_sha256(request.target_module)
    target_col = "label" if request.target_module == "module11" else "target_egfr"

    def _fail(
        reason: str,
        *,
        locked_test_rejected: bool = False,
        future_features: list[str] | None = None,
        observed_sha: str | None = None,
        ds_manifest_sha: str | None = None,
        sp_manifest_sha: str | None = None,
        tr_sha: str | None = None,
        va_sha: str | None = None,
        overlap: int = 0,
    ) -> WorkflowValidationError:
        res = DataValidationResult(
            passed=False,
            target_module=request.target_module,
            target_horizon_days=request.target_horizon_days,
            dataset_manifest_path=str(dataset_manifest_path),
            dataset_manifest_sha256=ds_manifest_sha,
            split_manifest_path=str(split_manifest_path),
            split_manifest_sha256=sp_manifest_sha,
            train_path=str(train_path),
            train_sha256=tr_sha,
            validation_path=str(validation_path),
            validation_sha256=va_sha,
            expected_feature_contract_sha256=expected_contract_sha,
            observed_feature_contract_sha256=observed_sha,
            patient_overlap_count=overlap,
            future_features_detected=future_features or [],
            locked_test_rejected=locked_test_rejected,
            checks_passed=list(checks_passed),
            failure_reason=reason,
        )
        return WorkflowValidationError(reason, result=res)

    for label, p_str in (("train_path", request.train_path), ("validation_path", request.validation_path)):
        if _path_looks_like_locked_test(p_str):
            raise _fail(
                f"{label}={p_str!r} targets a locked test partition, which is strictly forbidden.",
                locked_test_rejected=True,
            )
    checks_passed.append("locked_test_path_exclusion")

    if (
        request.expected_feature_contract_sha256 is not None
        and request.expected_feature_contract_sha256 != expected_contract_sha
    ):
        raise _fail(
            f"Feature contract SHA-256 mismatch for {request.target_module}: "
            f"expected={expected_contract_sha}, got={request.expected_feature_contract_sha256}",
            observed_sha=request.expected_feature_contract_sha256,
        )
    checks_passed.append("feature_contract_sha256_verified")

    contract_future = detect_forbidden_future_features(expected_contract_features)
    if contract_future:
        raise _fail(
            f"Forbidden future feature pattern in contract: {contract_future}",
            future_features=contract_future,
        )

    using_disk_files = train_df is None or val_df is None
    explicit_manifest = (
        request.dataset_manifest_path is not None or request.split_manifest_path is not None
    )

    ds_manifest_sha: str | None = None
    sp_manifest_sha: str | None = None
    split_manifest_json: dict[str, Any] = {}

    if using_disk_files or explicit_manifest:
        if not dataset_manifest_path.exists():
            raise _fail(f"Dataset manifest not found: {dataset_manifest_path}")
        if not split_manifest_path.exists():
            raise _fail(f"Split manifest not found: {split_manifest_path}")
        ds_manifest_sha = compute_file_sha256(dataset_manifest_path)
        sp_manifest_sha = compute_file_sha256(split_manifest_path)
        try:
            ds_payload = json.loads(dataset_manifest_path.read_text(encoding="utf-8"))
            split_manifest_json = json.loads(split_manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise _fail(
                f"Failed to parse dataset/split manifest JSON: {exc}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
            ) from exc

        if request.target_module == "module11" and "horizon_days" in ds_payload:
            if int(ds_payload["horizon_days"]) != int(request.target_horizon_days):
                raise _fail(
                    f"Dataset manifest horizon_days={ds_payload['horizon_days']} mismatches requested {request.target_horizon_days}",
                    ds_manifest_sha=ds_manifest_sha,
                    sp_manifest_sha=sp_manifest_sha,
                )
        if (
            request.target_module == "module13"
            and "zero_patient_overlap_verified" in split_manifest_json
        ):
            if not bool(split_manifest_json["zero_patient_overlap_verified"]):
                raise _fail(
                    "Split manifest failed zero_patient_overlap_verified check.",
                    ds_manifest_sha=ds_manifest_sha,
                    sp_manifest_sha=sp_manifest_sha,
                )
        checks_passed.append("manifests_loaded_and_verified")
    else:
        if dataset_manifest_path.exists():
            ds_manifest_sha = compute_file_sha256(dataset_manifest_path)
        if split_manifest_path.exists():
            sp_manifest_sha = compute_file_sha256(split_manifest_path)

    tr_sha: str | None = None
    va_sha: str | None = None
    if using_disk_files:
        if not train_path.exists():
            raise _fail(
                f"Training partition not found: {train_path}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
            )
        if not validation_path.exists():
            raise _fail(
                f"Validation partition not found: {validation_path}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
            )
        tr_sha = compute_file_sha256(train_path)
        va_sha = compute_file_sha256(validation_path)
        exp_tr_sha, exp_va_sha = _extract_expected_split_sha256(
            target_module=request.target_module,
            horizon_days=request.target_horizon_days,
            split_manifest=split_manifest_json,
        )
        if exp_tr_sha and tr_sha != exp_tr_sha:
            raise _fail(
                f"Train partition SHA-256 mismatch: expected={exp_tr_sha}, observed={tr_sha}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
                tr_sha=tr_sha,
                va_sha=va_sha,
            )
        if exp_va_sha and va_sha != exp_va_sha:
            raise _fail(
                f"Validation partition SHA-256 mismatch: expected={exp_va_sha}, observed={va_sha}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
                tr_sha=tr_sha,
                va_sha=va_sha,
            )
        checks_passed.append("partition_checksums_verified")
        resolved_train_df = pd.read_parquet(train_path) if train_df is None else train_df
        resolved_val_df = pd.read_parquet(validation_path) if val_df is None else val_df
    else:
        assert train_df is not None and val_df is not None
        resolved_train_df = train_df
        resolved_val_df = val_df

    try:
        assert_no_locked_test_rows(resolved_train_df, context="validate_workflow_inputs(train_df)")
        assert_no_locked_test_rows(resolved_val_df, context="validate_workflow_inputs(val_df)")
    except ValueError as exc:
        raise _fail(
            str(exc),
            locked_test_rejected=True,
            ds_manifest_sha=ds_manifest_sha,
            sp_manifest_sha=sp_manifest_sha,
            tr_sha=tr_sha,
            va_sha=va_sha,
        ) from exc
    checks_passed.append("zero_locked_test_rows")

    bad_post_index_cols = sorted(
        {
            col
            for df_part in (resolved_train_df, resolved_val_df)
            for col in df_part.columns
            if any(str(col).lower().startswith(prefix) for prefix in _POST_INDEX_DF_COLUMN_PREFIXES)
        }
    )
    if bad_post_index_cols:
        raise _fail(
            f"Forbidden future/post-index columns detected in input partition: {bad_post_index_cols}",
            future_features=bad_post_index_cols,
            ds_manifest_sha=ds_manifest_sha,
            sp_manifest_sha=sp_manifest_sha,
            tr_sha=tr_sha,
            va_sha=va_sha,
        )
    checks_passed.append("zero_future_post_index_features")

    for split_name, df_part in (("train", resolved_train_df), ("validation", resolved_val_df)):
        if df_part.empty:
            raise _fail(
                f"{split_name} partition is empty.",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
                tr_sha=tr_sha,
                va_sha=va_sha,
            )
        missing_cols = [
            col
            for col in ("patient_id", target_col, *expected_contract_features)
            if col not in df_part.columns
        ]
        if missing_cols:
            raise _fail(
                f"{split_name} partition missing required columns: {missing_cols[:10]}",
                ds_manifest_sha=ds_manifest_sha,
                sp_manifest_sha=sp_manifest_sha,
                tr_sha=tr_sha,
                va_sha=va_sha,
            )

    observed_contract_sha = hashlib.sha256(
        json.dumps(list(expected_contract_features), separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    checks_passed.append("required_contract_columns_present")

    train_patients = set(resolved_train_df["patient_id"].astype(str))
    val_patients = set(resolved_val_df["patient_id"].astype(str))
    overlap_count = len(train_patients & val_patients)
    if overlap_count > 0:
        raise _fail(
            f"Patient-level leakage detected: {overlap_count} patient_id values appear in both train and validation.",
            overlap=overlap_count,
            observed_sha=observed_contract_sha,
            ds_manifest_sha=ds_manifest_sha,
            sp_manifest_sha=sp_manifest_sha,
            tr_sha=tr_sha,
            va_sha=va_sha,
        )
    if len(train_patients) < 2:
        raise _fail(
            f"Patient-grouped CV requires at least 2 unique training patients, got {len(train_patients)}.",
            observed_sha=observed_contract_sha,
            ds_manifest_sha=ds_manifest_sha,
            sp_manifest_sha=sp_manifest_sha,
            tr_sha=tr_sha,
            va_sha=va_sha,
        )
    checks_passed.append("patient_grouped_isolation_verified")

    result = DataValidationResult(
        passed=True,
        target_module=request.target_module,
        target_horizon_days=request.target_horizon_days,
        dataset_manifest_path=str(dataset_manifest_path),
        dataset_manifest_sha256=ds_manifest_sha,
        split_manifest_path=str(split_manifest_path),
        split_manifest_sha256=sp_manifest_sha,
        train_path=str(train_path) if train_df is None else "<in_memory_train_df>",
        train_sha256=tr_sha,
        validation_path=str(validation_path) if val_df is None else "<in_memory_val_df>",
        validation_sha256=va_sha,
        expected_feature_contract_sha256=expected_contract_sha,
        observed_feature_contract_sha256=observed_contract_sha,
        patient_overlap_count=0,
        future_features_detected=[],
        locked_test_rejected=False,
        train_rows=int(len(resolved_train_df)),
        train_patients=int(len(train_patients)),
        validation_rows=int(len(resolved_val_df)),
        validation_patients=int(len(val_patients)),
        patient_grouped_cv_verified=True,
        checks_passed=checks_passed,
        failure_reason=None,
    )
    return result, resolved_train_df, resolved_val_df


def _build_ranked_snapshots(
    agent_response: FeatureSelectionResponse | None,
    human_review: HumanReviewRecord | None,
) -> tuple[list[RankedCandidateSnapshot], str | None, float | None, str | None, int]:
    if agent_response is None:
        return [], None, None, None, 0
    snaps: list[RankedCandidateSnapshot] = []
    rec = agent_response.recommended_candidate
    for item in agent_response.ranked_candidates:
        snaps.append(
            RankedCandidateSnapshot(
                rank=item.rank,
                candidate_id=item.candidate_id,
                candidate_version=item.candidate_version,
                strategy=item.strategy.value,
                feature_count=item.feature_count,
                feature_subset_sha256=item.feature_subset_sha256,
                composite_score=item.composite_score,
                validation_primary_metric_name=item.validation_primary_metric_name,
                validation_primary_metric_value=item.validation_primary_metric_value,
                cv_primary_metric_name=item.cv_primary_metric_name,
                cv_primary_metric_value=item.cv_primary_metric_value,
                leakage_audit_passed=item.leakage_audit_passed,
                approval_status=(
                    human_review.candidate_approval_status
                    if (human_review is not None and rec is not None and item.candidate_id == rec.candidate_id)
                    else item.record.approval.status
                ),
                auto_promoted_to_serving=False,
                ranking_reason=item.ranking_reason,
            )
        )
    return (
        snaps,
        rec.candidate_id if rec is not None else None,
        rec.composite_score if rec is not None else None,
        agent_response.recommendation_explanation,
        len(agent_response.candidates),
    )


@dataclass
class WorkflowExecutionContext:
    """Mutable runtime context backed incrementally by a configured ``WorkflowStore``."""

    workflow_id: str
    execution_id: str
    request: WorkflowRunRequest
    feature_contract_sha256: str
    request_fingerprint: str
    execution_attempt: int = 1
    execution_status: WorkflowExecutionStatus = WorkflowExecutionStatus.ACTIVE
    current_state: WorkflowState = WorkflowState.WORKFLOW_CREATED
    interrupted: bool = False
    interrupted_from_state: WorkflowState | None = None
    resume_eligible: bool = False
    resume_ineligible_reason: str | None = None
    created_at_utc: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at_utc: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at_utc: datetime | None = None
    state_history: list[StateTransitionEntry] = field(default_factory=list)
    events: list[WorkflowEvent] = field(default_factory=list)
    data_validation: DataValidationResult | None = None
    agent_response: FeatureSelectionResponse | None = None
    recommended_candidate_record: CandidateExperimentRecord | None = None
    ranked_candidates_snapshot: list[RankedCandidateSnapshot] = field(default_factory=list)
    recommended_candidate_id: str | None = None
    recommended_candidate_score: float | None = None
    candidate_count: int = 0
    recommendation_explanation: str | None = None
    human_review: HumanReviewRecord | None = None
    mlflow_orchestration_run_id: str | None = None
    mlflow_agent_workflow_run_id: str | None = None
    mlflow_candidate_run_ids: dict[str, str | None] = field(default_factory=dict)
    mlflow_degraded_reason: str | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    validation_limitations: list[str] = field(default_factory=list)
    cancel_requested: bool = False
    cancel_reason: str | None = None
    store: WorkflowStore | None = None

    @classmethod
    def create(
        cls,
        request: WorkflowRunRequest,
        *,
        store: WorkflowStore | None = None,
    ) -> "WorkflowExecutionContext":
        wf_id = (
            request.workflow_id
            or f"orch-{request.target_module}-{request.target_horizon_days}d-{uuid4().hex[:8]}"
        )
        exec_id = f"exec-{uuid4().hex[:12]}"
        now = datetime.now(UTC)
        ctx = cls(
            workflow_id=wf_id,
            execution_id=exec_id,
            request=request,
            feature_contract_sha256=compute_frozen_contract_sha256(request.target_module),
            request_fingerprint=compute_request_fingerprint(request),
            execution_attempt=1,
            execution_status=WorkflowExecutionStatus.ACTIVE,
            current_state=WorkflowState.WORKFLOW_CREATED,
            created_at_utc=now,
            updated_at_utc=now,
            state_history=[
                StateTransitionEntry(
                    execution_id=exec_id,
                    from_state=None,
                    to_state=WorkflowState.WORKFLOW_CREATED,
                    timestamp_utc=now,
                    reason="Workflow initialized",
                )
            ],
            events=[
                create_workflow_event(
                    workflow_id=wf_id,
                    execution_id=exec_id,
                    event_type=WorkflowEventType.WORKFLOW_CREATED,
                    stage=WorkflowState.WORKFLOW_CREATED,
                    from_state=None,
                    to_state=WorkflowState.WORKFLOW_CREATED,
                    message=(
                        f"Initialized orchestration workflow for {request.target_module} "
                        f"({request.target_horizon_days}d, model_family={request.resolved_model_family()})."
                    ),
                    details={
                        "target_module": request.target_module,
                        "target_horizon_days": request.target_horizon_days,
                        "task_type": request.resolved_task_type(),
                        "model_family": request.resolved_model_family(),
                        "idempotency_key": request.idempotency_key,
                    },
                )
            ],
            store=store,
        )
        ctx.flush_to_store()
        if store is not None and request.idempotency_key:
            store.register_idempotency_key(
                request.idempotency_key,
                workflow_id=wf_id,
                request_fingerprint=ctx.request_fingerprint,
            )
        return ctx

    @classmethod
    def from_stored_record(
        cls,
        record: StoredWorkflowRecord,
        *,
        events: list[WorkflowEvent],
        store: WorkflowStore | None = None,
    ) -> "WorkflowExecutionContext":
        return cls(
            workflow_id=record.workflow_id,
            execution_id=record.execution_id,
            request=record.request,
            feature_contract_sha256=record.feature_contract_sha256,
            request_fingerprint=record.request_fingerprint,
            execution_attempt=record.execution_attempt,
            execution_status=record.execution_status,
            current_state=record.current_state,
            interrupted=record.interrupted,
            interrupted_from_state=record.interrupted_from_state,
            resume_eligible=record.resume_eligible,
            resume_ineligible_reason=record.resume_ineligible_reason,
            created_at_utc=record.created_at_utc,
            updated_at_utc=record.updated_at_utc,
            completed_at_utc=record.completed_at_utc,
            state_history=list(record.state_history),
            events=list(events),
            data_validation=record.data_validation,
            agent_response=None,
            recommended_candidate_record=record.recommended_candidate_record,
            ranked_candidates_snapshot=list(record.ranked_candidates),
            recommended_candidate_id=record.recommended_candidate_id,
            recommended_candidate_score=record.recommended_candidate_score,
            candidate_count=record.candidate_count,
            recommendation_explanation=record.recommendation_explanation,
            human_review=record.human_review,
            mlflow_orchestration_run_id=record.mlflow_orchestration_run_id,
            mlflow_agent_workflow_run_id=record.mlflow_agent_workflow_run_id,
            mlflow_candidate_run_ids=dict(record.mlflow_candidate_run_ids),
            mlflow_degraded_reason=record.mlflow_degraded_reason,
            warnings=list(record.warnings),
            errors=list(record.errors),
            validation_limitations=list(record.validation_limitations),
            store=store,
        )

    def to_stored_record(self) -> StoredWorkflowRecord:
        if self.agent_response is not None:
            snaps, rec_id, rec_score, rec_expl, cand_count = _build_ranked_snapshots(
                self.agent_response,
                self.human_review,
            )
            rec_record = (
                self.agent_response.recommended_candidate.record
                if self.agent_response.recommended_candidate is not None
                else self.recommended_candidate_record
            )
        else:
            snaps = list(self.ranked_candidates_snapshot)
            rec_id = self.recommended_candidate_id
            rec_score = self.recommended_candidate_score
            rec_expl = self.recommendation_explanation
            cand_count = self.candidate_count
            rec_record = self.recommended_candidate_record

        return StoredWorkflowRecord(
            workflow_id=self.workflow_id,
            execution_id=self.execution_id,
            execution_attempt=self.execution_attempt,
            execution_status=self.execution_status,
            idempotency_key=self.request.idempotency_key,
            request_fingerprint=self.request_fingerprint,
            request=self.request,
            target_module=self.request.target_module,
            target_horizon_days=self.request.target_horizon_days,
            task_type=self.request.resolved_task_type(),
            model_family=self.request.resolved_model_family(),
            current_state=self.current_state,
            is_terminal=self.current_state in TERMINAL_WORKFLOW_STATES,
            interrupted=self.interrupted,
            interrupted_from_state=self.interrupted_from_state,
            resume_eligible=self.resume_eligible,
            resume_ineligible_reason=self.resume_ineligible_reason,
            created_at_utc=self.created_at_utc,
            updated_at_utc=self.updated_at_utc,
            completed_at_utc=self.completed_at_utc,
            state_history=list(self.state_history),
            data_validation=self.data_validation,
            feature_contract_sha256=self.feature_contract_sha256,
            dataset_manifest_sha256=(
                self.data_validation.dataset_manifest_sha256 if self.data_validation else None
            ),
            split_manifest_sha256=(
                self.data_validation.split_manifest_sha256 if self.data_validation else None
            ),
            recommended_candidate_id=rec_id,
            recommended_candidate_score=rec_score,
            candidate_count=cand_count,
            ranked_candidates=snaps,
            recommended_candidate_record=rec_record,
            recommendation_explanation=rec_expl,
            human_review=self.human_review,
            mlflow_experiment_name=self.request.mlflow_experiment_name,
            mlflow_orchestration_run_id=self.mlflow_orchestration_run_id,
            mlflow_agent_workflow_run_id=self.mlflow_agent_workflow_run_id,
            mlflow_candidate_run_ids=dict(self.mlflow_candidate_run_ids),
            mlflow_degraded_reason=self.mlflow_degraded_reason,
            warnings=list(self.warnings),
            errors=list(self.errors),
            validation_limitations=list(self.validation_limitations),
        )

    def flush_to_store(self) -> None:
        """Persist current workflow record and events atomically if a store is attached."""
        if self.store is None:
            return
        rec = self.to_stored_record()
        self.store.save_workflow(rec)
        if self.events:
            self.store.append_events(self.workflow_id, self.events)

    def transition(
        self,
        next_state: WorkflowState,
        *,
        reason: str,
        event_type: WorkflowEventType = WorkflowEventType.STAGE_TRANSITION,
        details: dict[str, Any] | None = None,
    ) -> WorkflowState:
        """Apply a strictly validated transition, record an audit event, and persist."""
        prev_state = self.current_state
        validate_workflow_transition(prev_state, next_state)
        now = datetime.now(UTC)
        self.current_state = next_state
        self.updated_at_utc = now

        if next_state == WorkflowState.WORKFLOW_COMPLETED:
            self.completed_at_utc = now
            self.execution_status = WorkflowExecutionStatus.COMPLETED
            self.interrupted = False
            self.resume_eligible = False
        elif next_state == WorkflowState.FAILED:
            self.completed_at_utc = now
            self.execution_status = WorkflowExecutionStatus.FAILED
            self.interrupted = False
            self.resume_eligible = False
        elif next_state == WorkflowState.CANCELLED:
            self.completed_at_utc = now
            self.execution_status = WorkflowExecutionStatus.CANCELLED
            self.interrupted = False
            self.resume_eligible = False
        elif next_state == WorkflowState.HUMAN_REVIEW_PENDING:
            self.execution_status = WorkflowExecutionStatus.AWAITING_HUMAN_REVIEW
            self.interrupted = False
            self.resume_eligible = False
        else:
            self.execution_status = WorkflowExecutionStatus.ACTIVE

        self.state_history.append(
            StateTransitionEntry(
                execution_id=self.execution_id,
                from_state=prev_state,
                to_state=next_state,
                timestamp_utc=now,
                reason=reason,
            )
        )
        self.events.append(
            create_workflow_event(
                workflow_id=self.workflow_id,
                execution_id=self.execution_id,
                event_type=event_type,
                stage=next_state,
                from_state=prev_state,
                to_state=next_state,
                message=reason,
                details=details,
            )
        )
        self.flush_to_store()
        return next_state

    def record_event(
        self,
        *,
        event_type: WorkflowEventType,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.updated_at_utc = datetime.now(UTC)
        evt = create_workflow_event(
            workflow_id=self.workflow_id,
            execution_id=self.execution_id,
            event_type=event_type,
            stage=self.current_state,
            from_state=self.current_state,
            to_state=self.current_state,
            message=message,
            details=details,
        )
        self.events.append(evt)
        self.flush_to_store()

    def to_status_response(self, *, deduplicated: bool = False) -> WorkflowStatusResponse:
        backend = self.store.backend_type if self.store is not None else "in_memory"
        mode = self.store.persistence_mode if self.store is not None else IN_MEMORY_PERSISTENCE_MODE
        return self.to_stored_record().to_status_response(
            storage_backend=backend,
            persistence_mode=mode,
            deduplicated=deduplicated,
        )

    def to_events_response(self) -> WorkflowEventsResponse:
        backend = self.store.backend_type if self.store is not None else "in_memory"
        mode = self.store.persistence_mode if self.store is not None else IN_MEMORY_PERSISTENCE_MODE
        return WorkflowEventsResponse(
            workflow_id=self.workflow_id,
            execution_id=self.execution_id,
            current_state=self.current_state,
            event_count=len(self.events),
            events=list(self.events),
            storage_backend=backend,
            persistence_mode=mode,
        )

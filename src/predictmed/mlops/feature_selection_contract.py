"""Reusable MLflow experiment contract for Module 15 autonomous feature selection.

This module defines the typed schemas, deterministic subset hashing, temporal/locked-test
leakage safeguards, human approval state machine, and parent/nested MLflow run helpers
reusing ``predictmed.mlops.tracking.MlflowTracker``. It does not implement the feature
selection agent itself and never modifies frozen Module 11 (55f) or Module 13 (67f) contracts.
"""

from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Iterator, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.mlops.tracking import (
    PROVENANCE_FEATURE_SELECTION,
    PROVENANCE_LIVE_EVALUATION,
    MlflowTracker,
    TrackingRunHandle,
    build_live_run_tags,
)

AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME = "PredictMed_Autonomous_Feature_Selection"
CONTRACT_SCHEMA_VERSION = "1.0.0"

TaskType = Literal["classification", "regression"]
TargetModule = Literal["module11", "module13"]

# Metrics allowed per task type (never log mismatched metrics for a model family).
CLASSIFICATION_ALLOWED_METRICS: frozenset[str] = frozenset(
    {
        "pr_auc",
        "roc_auc",
        "brier_score",
        "ece",
        "calibration_error",
        "f1",
        "precision",
        "recall",
        "specificity",
        "log_loss",
    }
)
REGRESSION_ALLOWED_METRICS: frozenset[str] = frozenset(
    {
        "mae",
        "mae_patient_balanced",
        "mae_visit_weighted",
        "rmse",
        "rmse_patient_balanced",
        "rmse_visit_weighted",
        "r2",
        "r2_patient_balanced",
        "r2_visit_weighted",
        "median_abs_error",
        "p95_abs_error",
        "bias_patient_balanced",
        "dir_accuracy_patient_balanced",
        "dir_macro_f1",
        "worsen_recall",
    }
)

# Forbidden post-index, target-leakage, or future-derived column name patterns.
FORBIDDEN_FUTURE_FEATURE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^target_.*", re.IGNORECASE),
    re.compile(r"^future_.*", re.IGNORECASE),
    re.compile(r"^post_index_.*", re.IGNORECASE),
    re.compile(r"^outcome_.*", re.IGNORECASE),
    re.compile(r"^label$", re.IGNORECASE),
    re.compile(r"^dialysis_date$", re.IGNORECASE),
    re.compile(r"^censored_.*", re.IGNORECASE),
    re.compile(r"^lost_to_followup$", re.IGNORECASE),
)

_FORBIDDEN_SELECTION_SPLITS: frozenset[str] = frozenset({"test", "locked_test", "holdout_test"})


class CandidateStatus(str, Enum):
    """Human-in-the-loop lifecycle state for a feature-selection candidate."""

    GENERATED = "GENERATED"
    VALIDATION_PENDING = "VALIDATION_PENDING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    APPROVED_FOR_EXPERIMENT = "APPROVED_FOR_EXPERIMENT"
    FINAL_EVALUATION_PENDING = "FINAL_EVALUATION_PENDING"


ALLOWED_STATUS_TRANSITIONS: dict[CandidateStatus, frozenset[CandidateStatus]] = {
    CandidateStatus.GENERATED: frozenset(
        {CandidateStatus.VALIDATION_PENDING, CandidateStatus.REJECTED}
    ),
    CandidateStatus.VALIDATION_PENDING: frozenset(
        {CandidateStatus.VALIDATED, CandidateStatus.REJECTED}
    ),
    CandidateStatus.VALIDATED: frozenset(
        {CandidateStatus.APPROVED_FOR_EXPERIMENT, CandidateStatus.REJECTED}
    ),
    CandidateStatus.APPROVED_FOR_EXPERIMENT: frozenset(
        {CandidateStatus.FINAL_EVALUATION_PENDING, CandidateStatus.REJECTED}
    ),
    CandidateStatus.FINAL_EVALUATION_PENDING: frozenset({CandidateStatus.REJECTED}),
    CandidateStatus.REJECTED: frozenset(),
}

_GATED_APPROVAL_STATUSES: frozenset[CandidateStatus] = frozenset(
    {
        CandidateStatus.VALIDATED,
        CandidateStatus.APPROVED_FOR_EXPERIMENT,
        CandidateStatus.FINAL_EVALUATION_PENDING,
    }
)


def compute_feature_subset_sha256(feature_names: list[str] | tuple[str, ...]) -> str:
    """Compute a deterministic, order-invariant SHA-256 for a unique feature subset."""
    cleaned = [str(f).strip() for f in feature_names if str(f).strip()]
    if len(cleaned) != len(set(cleaned)):
        raise ValueError("Duplicate feature names detected while hashing feature subset")
    if not cleaned:
        raise ValueError("Feature subset must contain at least one feature")
    payload = json.dumps(sorted(cleaned), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compute_frozen_contract_sha256(target_module: TargetModule) -> str:
    """Return canonical SHA-256 for preserved Module 11 (55f) or Module 13 (67f) contract."""
    feats = MODEL_FEATURES if target_module == "module11" else FORECASTING_MODEL_FEATURES
    payload = json.dumps(list(feats), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def detect_forbidden_future_features(feature_names: list[str] | tuple[str, ...]) -> list[str]:
    """Identify any candidate feature names indicative of future or post-index leakage."""
    flagged: list[str] = []
    for name in feature_names:
        if any(pat.match(name) for pat in FORBIDDEN_FUTURE_FEATURE_PATTERNS):
            flagged.append(name)
    return flagged


class WorkflowSessionConfig(BaseModel):
    """Parent MLflow run configuration for one autonomous feature-selection workflow."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str = Field(..., min_length=3, max_length=120)
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    model_family: str = Field(..., min_length=2, max_length=64)
    task_type: TaskType
    feature_contract_version: str = Field(..., min_length=3, max_length=64)
    base_feature_contract_sha256: str = Field(..., min_length=64, max_length=64)
    dataset_version: str = Field(
        default="PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1",
        min_length=3,
    )
    split_manifest_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    cv_strategy: str = Field(..., min_length=5)
    group_column: Literal["patient_id"] = "patient_id"
    selection_split: str = Field(default="train_cv+validation")
    search_strategy: str = Field(..., min_length=3)
    max_candidates: int = Field(..., ge=1, le=500)
    governance_status: Literal["SYNTHETIC_DATA_VALIDATION_ONLY"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

    @field_validator("selection_split")
    @classmethod
    def _forbid_locked_test_selection_split(cls, value: str) -> str:
        norm = value.strip().lower()
        if any(tok in norm for tok in _FORBIDDEN_SELECTION_SPLITS):
            raise ValueError(
                f"selection_split={value!r} is forbidden: locked test partitions must never "
                "be used for feature selection or tuning."
            )
        return value

    @model_validator(mode="after")
    def _validate_module_contract_consistency(self) -> "WorkflowSessionConfig":
        expected_task = "classification" if self.target_module == "module11" else "regression"
        if self.task_type != expected_task:
            raise ValueError(
                f"target_module={self.target_module!r} requires task_type={expected_task!r}, "
                f"got {self.task_type!r}"
            )
        expected_sha = compute_frozen_contract_sha256(self.target_module)
        if self.base_feature_contract_sha256 != expected_sha:
            raise ValueError(
                f"base_feature_contract_sha256 mismatch for {self.target_module}: "
                f"expected={expected_sha}, got={self.base_feature_contract_sha256}"
            )
        return self


class CorrelationRedundancySummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_abs_correlation: float | None = Field(default=None, ge=0.0, le=1.0)
    mean_abs_correlation: float | None = Field(default=None, ge=0.0, le=1.0)
    redundant_pairs_removed: int = Field(default=0, ge=0)
    correlation_threshold: float | None = Field(default=None, gt=0.0, le=1.0)


class MissingnessAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_missing_rate_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    mean_missing_rate_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    features_exceeding_threshold: list[str] = Field(default_factory=list)
    missingness_threshold_pct: float | None = Field(default=None, gt=0.0, le=100.0)


class FeatureStabilitySummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cv_folds_evaluated: int = Field(..., ge=2, le=50)
    mean_jaccard_similarity: float | None = Field(default=None, ge=0.0, le=1.0)
    min_bootstrap_selection_freq: float | None = Field(default=None, ge=0.0, le=1.0)


class LeakageAuditResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    checked_against_index_cutoff: bool = True
    checked_against_patient_overlap: bool = True
    checked_against_locked_test: bool = True
    flagged_features: list[str] = Field(default_factory=list)
    audit_notes: str | None = None

    @model_validator(mode="after")
    def _validate_leakage_consistency(self) -> "LeakageAuditResult":
        if self.passed and (
            not self.checked_against_index_cutoff
            or not self.checked_against_patient_overlap
            or not self.checked_against_locked_test
            or len(self.flagged_features) > 0
        ):
            raise ValueError(
                "leakage_audit.passed=True requires all 3 checks enabled and 0 flagged_features"
            )
        return self


class PatientGroupedValidationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cv_strategy: str = Field(..., min_length=5)
    n_splits: int = Field(..., ge=2, le=20)
    group_column: Literal["patient_id"] = "patient_id"
    patient_overlap_count: int = Field(default=0, ge=0)

    @field_validator("patient_overlap_count")
    @classmethod
    def _require_zero_patient_overlap(cls, value: int) -> int:
        if value != 0:
            raise ValueError(f"Patient-grouped validation requires patient_overlap_count=0, got {value}")
        return value


class CandidateFeatureSetMetadata(BaseModel):
    """Validated metadata describing one candidate feature subset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate_id: str = Field(..., min_length=2, max_length=120)
    candidate_version: str = Field(default="cand-v1", min_length=2, max_length=64)
    selected_features: list[str] = Field(..., min_length=1)
    feature_count: int = Field(..., ge=1)
    feature_subset_sha256: str = Field(..., min_length=64, max_length=64)
    excluded_features: dict[str, str] = Field(default_factory=dict)
    selection_method: str = Field(..., min_length=3)
    correlation_redundancy: CorrelationRedundancySummary | None = None
    missingness_assessment: MissingnessAssessment | None = None
    stability_summary: FeatureStabilitySummary | None = None
    leakage_audit: LeakageAuditResult
    patient_grouped_cv: PatientGroupedValidationConfig

    @model_validator(mode="after")
    def _validate_features_and_hash(self) -> "CandidateFeatureSetMetadata":
        if len(self.selected_features) != len(set(self.selected_features)):
            raise ValueError("selected_features must not contain duplicates")
        if self.feature_count != len(self.selected_features):
            raise ValueError(
                f"feature_count={self.feature_count} does not match len(selected_features)={len(self.selected_features)}"
            )
        expected_hash = compute_feature_subset_sha256(self.selected_features)
        if self.feature_subset_sha256 != expected_hash:
            raise ValueError(
                f"feature_subset_sha256 mismatch: expected={expected_hash}, got={self.feature_subset_sha256}"
            )
        forbidden = detect_forbidden_future_features(self.selected_features)
        if forbidden:
            raise ValueError(
                f"Forbidden future/post-index candidate features detected: {forbidden}"
            )
        overlap_sel_exc = set(self.selected_features) & set(self.excluded_features.keys())
        if overlap_sel_exc:
            raise ValueError(
                f"Features cannot appear in both selected and excluded: {sorted(overlap_sel_exc)}"
            )
        return self


class CandidateEvaluationMetrics(BaseModel):
    """Task-scoped CV, validation, and separately authorized final-evaluation metrics."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    task_type: TaskType
    cv_metrics: dict[str, float] = Field(default_factory=dict)
    validation_metrics: dict[str, float] = Field(default_factory=dict)
    locked_test_metrics: dict[str, float] | None = None

    @model_validator(mode="after")
    def _validate_task_metrics(self) -> "CandidateEvaluationMetrics":
        allowed = (
            CLASSIFICATION_ALLOWED_METRICS
            if self.task_type == "classification"
            else REGRESSION_ALLOWED_METRICS
        )
        for bucket_name, bucket in (
            ("cv_metrics", self.cv_metrics),
            ("validation_metrics", self.validation_metrics),
            ("locked_test_metrics", self.locked_test_metrics or {}),
        ):
            bad = sorted(set(bucket.keys()) - allowed)
            if bad:
                raise ValueError(
                    f"Metrics {bad} in {bucket_name} are not valid for task_type={self.task_type!r}. "
                    f"Allowed: {sorted(allowed)}"
                )
        return self


class ApprovalDecisionRecord(BaseModel):
    """Human-in-the-loop review and approval audit record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: CandidateStatus = CandidateStatus.GENERATED
    reviewer_decision: str = Field(default="pending_review", min_length=2)
    decision_timestamp_utc: datetime = Field(default_factory=lambda: datetime.now(UTC))
    approval_reason: str = Field(default="Initial candidate generated by selection workflow", min_length=3)
    candidate_version: str = Field(default="cand-v1", min_length=2, max_length=64)
    reviewer_id: str | None = None
    auto_promoted_to_serving: Literal[False] = False


class CandidateExperimentRecord(BaseModel):
    """Full validated candidate payload logged to a nested child MLflow run."""

    model_config = ConfigDict(extra="forbid")

    metadata: CandidateFeatureSetMetadata
    evaluation: CandidateEvaluationMetrics
    approval: ApprovalDecisionRecord = Field(default_factory=ApprovalDecisionRecord)

    @model_validator(mode="after")
    def _enforce_approval_and_locked_test_gates(self) -> "CandidateExperimentRecord":
        if self.approval.status in _GATED_APPROVAL_STATUSES and not self.metadata.leakage_audit.passed:
            raise ValueError(
                f"Cannot set status={self.approval.status.value} when leakage_audit.passed=False"
            )
        if self.approval.candidate_version != self.metadata.candidate_version:
            raise ValueError(
                "approval.candidate_version must match metadata.candidate_version"
            )
        if self.evaluation.locked_test_metrics is not None and (
            self.approval.status != CandidateStatus.FINAL_EVALUATION_PENDING
        ):
            raise ValueError(
                "locked_test_metrics cannot be attached before status=FINAL_EVALUATION_PENDING"
            )
        return self


def transition_approval_status(
    record: CandidateExperimentRecord,
    new_status: CandidateStatus,
    *,
    reviewer_decision: str,
    approval_reason: str,
    reviewer_id: str | None = None,
) -> CandidateExperimentRecord:
    """Apply a validated human-approval transition without ever mutating frozen serving contracts."""
    current = record.approval.status
    allowed_next = ALLOWED_STATUS_TRANSITIONS[current]
    if new_status not in allowed_next:
        raise ValueError(
            f"Invalid candidate status transition {current.value} -> {new_status.value}. "
            f"Allowed next states: {[s.value for s in sorted(allowed_next, key=lambda x: x.value)]}"
        )
    if new_status in _GATED_APPROVAL_STATUSES and not record.metadata.leakage_audit.passed:
        raise ValueError(
            f"Cannot transition candidate {record.metadata.candidate_id!r} to {new_status.value}: "
            "leakage_audit.passed is False"
        )

    updated_approval = ApprovalDecisionRecord(
        status=new_status,
        reviewer_decision=reviewer_decision,
        decision_timestamp_utc=datetime.now(UTC),
        approval_reason=approval_reason,
        candidate_version=record.metadata.candidate_version,
        reviewer_id=reviewer_id,
        auto_promoted_to_serving=False,
    )
    return CandidateExperimentRecord(
        metadata=record.metadata,
        evaluation=record.evaluation,
        approval=updated_approval,
    )


class FeatureSelectionSessionHandle:
    """Active parent-run session returned by ``FeatureSelectionExperimentContract.start_workflow``."""

    def __init__(
        self,
        *,
        contract: "FeatureSelectionExperimentContract",
        config: WorkflowSessionConfig,
        parent_run: TrackingRunHandle,
        experiment_name: str,
    ) -> None:
        self.contract = contract
        self.config = config
        self.parent_run = parent_run
        self.experiment_name = experiment_name
        self.logged_candidates: dict[str, str | None] = {}

    def log_candidate(self, record: CandidateExperimentRecord) -> dict[str, Any]:
        return self.contract.log_candidate(self, record)


class FeatureSelectionExperimentContract:
    """Reusable MLflow experiment contract helper wrapping ``MlflowTracker``."""

    def __init__(
        self,
        *,
        track_mlflow: bool | None = None,
        tracking_uri: str | None = None,
        experiment_name: str = AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    ) -> None:
        self.experiment_name = experiment_name
        self.tracker = MlflowTracker(enabled=track_mlflow, tracking_uri=tracking_uri)

    @contextmanager
    def start_workflow(
        self,
        config: WorkflowSessionConfig,
    ) -> Iterator[FeatureSelectionSessionHandle]:
        """Start a parent MLflow run for one feature-selection workflow."""
        parent_tags = build_live_run_tags(
            provenance_origin=PROVENANCE_FEATURE_SELECTION,
            predictmed_module=f"{config.target_module}_feature_selection",
            horizon_days=config.target_horizon_days,
            model_version=config.feature_contract_version,
            feature_contract_count=(
                len(MODEL_FEATURES)
                if config.target_module == "module11"
                else len(FORECASTING_MODEL_FEATURES)
            ),
            feature_contract_sha256=config.base_feature_contract_sha256,
            dataset_version=config.dataset_version,
            extra_tags={
                "contract_schema_version": CONTRACT_SCHEMA_VERSION,
                "workflow_id": config.workflow_id,
                "model_family": config.model_family,
                "task_type": config.task_type,
                "selection_split": config.selection_split,
                "locked_test_access": "FORBIDDEN",
                "auto_promotion": "DISABLED",
            },
        )
        parent_tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

        with self.tracker.start_run(
            experiment_name=self.experiment_name,
            run_name=f"fs_workflow_{config.workflow_id}_{config.target_module}_{config.target_horizon_days}d",
            tags=parent_tags,
            nested=False,
            allow_locked_test=False,
            experiment_tags={
                "contract_schema_version": CONTRACT_SCHEMA_VERSION,
                "governance_status": "SYNTHETIC_DATA_VALIDATION_ONLY",
                "purpose": "autonomous_feature_selection_candidates",
            },
        ) as parent_run:
            parent_run.log_params(
                {
                    "workflow_id": config.workflow_id,
                    "target_module": config.target_module,
                    "target_horizon_days": config.target_horizon_days,
                    "model_family": config.model_family,
                    "task_type": config.task_type,
                    "feature_contract_version": config.feature_contract_version,
                    "base_feature_contract_sha256": config.base_feature_contract_sha256,
                    "dataset_version": config.dataset_version,
                    "split_manifest_sha256": config.split_manifest_sha256,
                    "cv_strategy": config.cv_strategy,
                    "group_column": config.group_column,
                    "selection_split": config.selection_split,
                    "search_strategy": config.search_strategy,
                    "max_candidates": config.max_candidates,
                }
            )
            parent_run.log_dict_artifact(
                config.model_dump(mode="json"),
                "workflow_config.json",
                artifact_path="contract",
            )
            yield FeatureSelectionSessionHandle(
                contract=self,
                config=config,
                parent_run=parent_run,
                experiment_name=self.experiment_name,
            )

    def log_candidate(
        self,
        session: FeatureSelectionSessionHandle,
        record: CandidateExperimentRecord,
    ) -> dict[str, Any]:
        """Validate and log one candidate subset as a nested child run under the workflow run."""
        if record.evaluation.task_type != session.config.task_type:
            raise ValueError(
                f"Candidate task_type={record.evaluation.task_type!r} mismatches "
                f"workflow task_type={session.config.task_type!r}"
            )
        if record.evaluation.locked_test_metrics is not None:
            raise ValueError(
                "Candidate log_candidate() forbids locked_test_metrics; locked test metrics may only "
                "be logged through authorize_and_log_final_evaluation()."
            )

        meta = record.metadata
        child_tags = build_live_run_tags(
            provenance_origin=PROVENANCE_FEATURE_SELECTION,
            predictmed_module=f"{session.config.target_module}_feature_selection",
            horizon_days=session.config.target_horizon_days,
            model_version=meta.candidate_version,
            feature_contract_count=meta.feature_count,
            feature_contract_sha256=meta.feature_subset_sha256,
            dataset_version=session.config.dataset_version,
            extra_tags={
                "workflow_id": session.config.workflow_id,
                "candidate_id": meta.candidate_id,
                "candidate_version": meta.candidate_version,
                "feature_subset_sha256": meta.feature_subset_sha256,
                "selection_method": meta.selection_method,
                "leakage_audit_passed": str(meta.leakage_audit.passed).lower(),
                "approval_status": record.approval.status.value,
                "reviewer_decision": record.approval.reviewer_decision,
                "auto_promotion": "DISABLED",
            },
        )
        child_tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

        with self.tracker.start_run(
            experiment_name=session.experiment_name,
            run_name=f"cand_{meta.candidate_id}_{meta.candidate_version}",
            tags=child_tags,
            nested=True,
            allow_locked_test=False,
        ) as child:
            params: dict[str, Any] = {
                "workflow_id": session.config.workflow_id,
                "candidate_id": meta.candidate_id,
                "candidate_version": meta.candidate_version,
                "feature_count": meta.feature_count,
                "feature_subset_sha256": meta.feature_subset_sha256,
                "excluded_feature_count": len(meta.excluded_features),
                "selection_method": meta.selection_method,
                "leakage_audit_passed": meta.leakage_audit.passed,
                "cv_strategy": meta.patient_grouped_cv.cv_strategy,
                "cv_n_splits": meta.patient_grouped_cv.n_splits,
                "cv_group_column": meta.patient_grouped_cv.group_column,
                "patient_overlap_count": meta.patient_grouped_cv.patient_overlap_count,
                "approval_status": record.approval.status.value,
                "reviewer_decision": record.approval.reviewer_decision,
            }
            if meta.correlation_redundancy is not None:
                params["max_abs_correlation"] = meta.correlation_redundancy.max_abs_correlation
                params["redundant_pairs_removed"] = meta.correlation_redundancy.redundant_pairs_removed
            if meta.missingness_assessment is not None:
                params["max_missing_rate_pct"] = meta.missingness_assessment.max_missing_rate_pct
            if meta.stability_summary is not None:
                params["mean_jaccard_similarity"] = meta.stability_summary.mean_jaccard_similarity
            child.log_params(params)

            prefixed_metrics: dict[str, float] = {
                **{f"cv.{k}": v for k, v in record.evaluation.cv_metrics.items()},
                **{f"val.{k}": v for k, v in record.evaluation.validation_metrics.items()},
            }
            child.log_metrics(prefixed_metrics, allow_locked_test=False)

            child.log_dict_artifact(
                {
                    "candidate_id": meta.candidate_id,
                    "candidate_version": meta.candidate_version,
                    "feature_count": meta.feature_count,
                    "feature_subset_sha256": meta.feature_subset_sha256,
                    "selected_features": meta.selected_features,
                    "selection_method": meta.selection_method,
                },
                "selected_features.json",
                artifact_path="candidate",
            )
            child.log_dict_artifact(
                meta.excluded_features,
                "excluded_features.json",
                artifact_path="candidate",
            )
            child.log_dict_artifact(
                meta.leakage_audit.model_dump(mode="json"),
                "leakage_audit.json",
                artifact_path="governance",
            )
            child.log_dict_artifact(
                record.approval.model_dump(mode="json"),
                "approval_state.json",
                artifact_path="governance",
            )
            session.logged_candidates[meta.candidate_id] = child.run_id
            return {
                "tracked": child.active,
                "experiment_id": child.experiment_id,
                "parent_run_id": session.parent_run.run_id,
                "candidate_run_id": child.run_id,
                "candidate_id": meta.candidate_id,
                "feature_subset_sha256": meta.feature_subset_sha256,
                "approval_status": record.approval.status.value,
                "degraded_reason": self.tracker.degraded_reason,
            }

    def record_approval_update(
        self,
        record: CandidateExperimentRecord,
        new_status: CandidateStatus,
        *,
        reviewer_decision: str,
        approval_reason: str,
        reviewer_id: str | None = None,
        candidate_run_id: str | None = None,
    ) -> CandidateExperimentRecord:
        """Transition a candidate status and persist updated approval tags to its MLflow run."""
        updated = transition_approval_status(
            record,
            new_status,
            reviewer_decision=reviewer_decision,
            approval_reason=approval_reason,
            reviewer_id=reviewer_id,
        )
        if candidate_run_id and self.tracker.available and self.tracker._client is not None:
            self.tracker._safe_call(
                "set_approval_tags",
                self._write_approval_tags_to_run,
                candidate_run_id,
                updated,
            )
        return updated

    def _write_approval_tags_to_run(
        self,
        candidate_run_id: str,
        updated: CandidateExperimentRecord,
    ) -> None:
        client = self.tracker._client
        for k, v in (
            ("approval_status", updated.approval.status.value),
            ("reviewer_decision", updated.approval.reviewer_decision),
            ("approval_reason", updated.approval.approval_reason),
            ("decision_timestamp_utc", updated.approval.decision_timestamp_utc.isoformat()),
            ("candidate_version", updated.approval.candidate_version),
            ("reviewer_id", updated.approval.reviewer_id or "unspecified"),
        ):
            client.set_tag(candidate_run_id, k, v)

    def authorize_and_log_final_evaluation(
        self,
        session_config: WorkflowSessionConfig,
        record: CandidateExperimentRecord,
        locked_test_metrics: Mapping[str, float],
        *,
        authorized_final_eval: bool = False,
        reviewer_id: str | None = None,
    ) -> dict[str, Any]:
        """Log locked test metrics strictly inside a separate, human-authorized evaluation run."""
        if not authorized_final_eval:
            raise PermissionError(
                "Locked test evaluation requires explicit authorized_final_eval=True."
            )
        if record.approval.status != CandidateStatus.FINAL_EVALUATION_PENDING:
            raise ValueError(
                "Candidate must be in FINAL_EVALUATION_PENDING before logging locked test metrics "
                f"(current status: {record.approval.status.value})."
            )
        if not record.metadata.leakage_audit.passed:
            raise ValueError("Cannot authorize final evaluation for a candidate that failed leakage audit.")

        eval_bundle = CandidateEvaluationMetrics(
            task_type=session_config.task_type,
            locked_test_metrics={k: float(v) for k, v in locked_test_metrics.items()},
        )
        tags = build_live_run_tags(
            provenance_origin=PROVENANCE_LIVE_EVALUATION,
            predictmed_module=f"{session_config.target_module}_feature_selection_final_eval",
            horizon_days=session_config.target_horizon_days,
            model_version=record.metadata.candidate_version,
            feature_contract_count=record.metadata.feature_count,
            feature_contract_sha256=record.metadata.feature_subset_sha256,
            dataset_version=session_config.dataset_version,
            extra_tags={
                "workflow_id": session_config.workflow_id,
                "candidate_id": record.metadata.candidate_id,
                "authorized_by_reviewer": reviewer_id or record.approval.reviewer_id or "unspecified",
            },
        )
        tags["governance_status"] = "SYNTHETIC_DATA_VALIDATION_ONLY"

        with self.tracker.start_run(
            experiment_name=self.experiment_name,
            run_name=f"authorized_final_eval_{record.metadata.candidate_id}",
            tags=tags,
            nested=False,
            allow_locked_test=True,
        ) as eval_run:
            eval_run.log_params(
                {
                    "workflow_id": session_config.workflow_id,
                    "candidate_id": record.metadata.candidate_id,
                    "candidate_version": record.metadata.candidate_version,
                    "feature_subset_sha256": record.metadata.feature_subset_sha256,
                    "authorized_final_eval": True,
                }
            )
            eval_run.log_metrics(
                {f"locked_test.{k}": v for k, v in (eval_bundle.locked_test_metrics or {}).items()},
                allow_locked_test=True,
            )
            return {
                "tracked": eval_run.active,
                "run_id": eval_run.run_id,
                "experiment_id": eval_run.experiment_id,
                "degraded_reason": self.tracker.degraded_reason,
            }

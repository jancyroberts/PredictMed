"""Agent request, analysis, ranking, and response schemas for Module 15.1."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateExperimentRecord,
    CorrelationRedundancySummary,
    FeatureStabilitySummary,
    MissingnessAssessment,
    TargetModule,
    WorkflowSessionConfig,
)

CLINICAL_GOVERNANCE_DISCLAIMER = (
    "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — "
    "NOT_APPROVED_FOR_CLINICAL_USE. Candidate feature subsets and rankings are research "
    "outputs generated strictly from training/validation data and require explicit human "
    "review before experimental progression."
)


class FeatureSelectionStrategy(str, Enum):
    """Supported deterministic feature-selection strategies."""

    BASELINE_FULL = "baseline_complete_contract"
    CORRELATION_FILTER = "correlation_based_selection"
    MISSINGNESS_FILTER = "missingness_based_filtering"
    REDUNDANCY_REDUCTION = "redundancy_reduction"
    MODEL_IMPORTANCE = "model_based_feature_importance"
    COMBINED = "combined_feature_selection"


DEFAULT_STRATEGIES: tuple[FeatureSelectionStrategy, ...] = (
    FeatureSelectionStrategy.BASELINE_FULL,
    FeatureSelectionStrategy.CORRELATION_FILTER,
    FeatureSelectionStrategy.MISSINGNESS_FILTER,
    FeatureSelectionStrategy.REDUNDANCY_REDUCTION,
    FeatureSelectionStrategy.MODEL_IMPORTANCE,
    FeatureSelectionStrategy.COMBINED,
)


class FeatureSelectionRequest(BaseModel):
    """Validated input request configuring an autonomous feature-selection run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str = Field(..., min_length=3, max_length=120)
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    model_family: Literal[
        "logistic_regression",
        "random_forest",
        "xgboost",
        "ridge",
        "hist_gradient_boosting",
    ]
    strategies: tuple[FeatureSelectionStrategy, ...] = DEFAULT_STRATEGIES
    max_missing_rate_pct: float = Field(default=40.0, gt=0.0, le=100.0)
    min_target_abs_corr: float = Field(default=0.02, ge=0.0, lt=1.0)
    redundancy_corr_threshold: float = Field(default=0.90, gt=0.0, le=1.0)
    importance_min_cum_weight: float = Field(default=0.95, gt=0.1, le=1.0)
    importance_top_k: int | None = Field(default=None, ge=3, le=67)
    n_splits: int = Field(default=5, ge=2, le=10)
    random_seed: int = Field(default=42)
    selection_split: str = Field(default="train_cv+validation")
    dataset_version: str = Field(default="PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1")
    split_manifest_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    track_mlflow: bool | None = None
    mlflow_tracking_uri: str | None = None
    mlflow_experiment_name: str = AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME

    @field_validator("selection_split")
    @classmethod
    def _reject_test_splits(cls, value: str) -> str:
        norm = value.strip().lower()
        if any(tok in norm for tok in ("test", "locked_test", "holdout_test")):
            raise ValueError(
                f"selection_split={value!r} is forbidden: locked test partitions cannot be used."
            )
        return value


class DataAnalysisReport(BaseModel):
    """Empirical train-only feature statistics computed without fabricating missing data."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sample_count: int = Field(..., ge=1)
    patient_count: int = Field(..., ge=1)
    missingness_rates_pct: dict[str, float]
    missingness_assessment: MissingnessAssessment
    target_abs_correlations: dict[str, float] | None = None
    high_correlation_pairs: list[dict[str, Any]] = Field(default_factory=list)
    correlation_redundancy: CorrelationRedundancySummary | None = None
    model_importance_scores: dict[str, float] | None = None
    fold_stability: FeatureStabilitySummary | None = None
    unavailable_analyses: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RankedCandidateSummary(BaseModel):
    """Transparent scoring and explanation for one evaluated candidate feature subset."""

    model_config = ConfigDict(extra="forbid")

    rank: int = Field(..., ge=1)
    candidate_id: str
    candidate_version: str
    strategy: FeatureSelectionStrategy
    feature_count: int = Field(..., ge=1)
    feature_subset_sha256: str
    composite_score: float
    score_components: dict[str, float]
    validation_primary_metric_name: str
    validation_primary_metric_value: float | None = None
    cv_primary_metric_name: str
    cv_primary_metric_value: float | None = None
    leakage_audit_passed: bool
    ranking_reason: str
    record: CandidateExperimentRecord


class FeatureSelectionResponse(BaseModel):
    """Structured end-to-end output returned by ``FeatureSelectionAgent.run``."""

    model_config = ConfigDict(extra="forbid")

    workflow_config: WorkflowSessionConfig
    analysis_report: DataAnalysisReport
    candidates: list[CandidateExperimentRecord]
    ranked_candidates: list[RankedCandidateSummary]
    recommended_candidate: RankedCandidateSummary | None
    recommendation_explanation: str
    warnings: list[str] = Field(default_factory=list)
    validation_limitations: list[str] = Field(default_factory=list)
    mlflow_workflow_run_id: str | None = None
    mlflow_candidate_run_ids: dict[str, str | None] = Field(default_factory=dict)
    mlflow_degraded_reason: str | None = None
    governance_disclaimer: str = CLINICAL_GOVERNANCE_DISCLAIMER

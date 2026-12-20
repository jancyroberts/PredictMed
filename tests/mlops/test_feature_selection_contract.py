"""Unit and safety-guard tests for Module 14.5 autonomous feature-selection contract."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    ApprovalDecisionRecord,
    CandidateEvaluationMetrics,
    CandidateExperimentRecord,
    CandidateFeatureSetMetadata,
    CandidateStatus,
    CorrelationRedundancySummary,
    FeatureSelectionExperimentContract,
    FeatureStabilitySummary,
    LeakageAuditResult,
    MissingnessAssessment,
    PatientGroupedValidationConfig,
    WorkflowSessionConfig,
    compute_feature_subset_sha256,
    compute_frozen_contract_sha256,
    detect_forbidden_future_features,
    transition_approval_status,
)


def _sample_m11_workflow(workflow_id: str = "wf-unit-01") -> WorkflowSessionConfig:
    return WorkflowSessionConfig(
        workflow_id=workflow_id,
        target_module="module11",
        target_horizon_days=90,
        model_family="xgboost",
        task_type="classification",
        feature_contract_version="module11-55f-v1",
        base_feature_contract_sha256=compute_frozen_contract_sha256("module11"),
        cv_strategy="StratifiedGroupKFold(n_splits=5, group=patient_id)",
        selection_split="train_cv+validation",
        search_strategy="grouped_cv_stepwise_filter",
        max_candidates=10,
    )


def _sample_candidate(
    features: list[str] | None = None,
    *,
    leakage_passed: bool = True,
    task_type: str = "classification",
) -> CandidateExperimentRecord:
    feats = features or ["latest_egfr", "egfr_slope_per_year_365d", "latest_uacr"]
    return CandidateExperimentRecord(
        metadata=CandidateFeatureSetMetadata(
            candidate_id="cand-001",
            candidate_version="cand-v1",
            selected_features=feats,
            feature_count=len(feats),
            feature_subset_sha256=compute_feature_subset_sha256(feats),
            excluded_features={"missing_albumin_365d": "redundant_with_latest_serum_albumin"},
            selection_method="mrmr_plus_grouped_cv_ablation",
            correlation_redundancy=CorrelationRedundancySummary(
                max_abs_correlation=0.72,
                mean_abs_correlation=0.28,
                redundant_pairs_removed=3,
                correlation_threshold=0.90,
            ),
            missingness_assessment=MissingnessAssessment(
                max_missing_rate_pct=18.5,
                mean_missing_rate_pct=4.1,
                features_exceeding_threshold=[],
                missingness_threshold_pct=40.0,
            ),
            stability_summary=FeatureStabilitySummary(
                cv_folds_evaluated=5,
                mean_jaccard_similarity=0.92,
                min_bootstrap_selection_freq=0.80,
            ),
            leakage_audit=LeakageAuditResult(
                passed=leakage_passed,
                checked_against_index_cutoff=True,
                checked_against_patient_overlap=True,
                checked_against_locked_test=True,
                flagged_features=[] if leakage_passed else ["suspected_post_index"],
            ),
            patient_grouped_cv=PatientGroupedValidationConfig(
                cv_strategy="StratifiedGroupKFold(n_splits=5, group=patient_id)",
                n_splits=5,
                group_column="patient_id",
                patient_overlap_count=0,
            ),
        ),
        evaluation=CandidateEvaluationMetrics(
            task_type=task_type,
            cv_metrics={"pr_auc": 0.56, "roc_auc": 0.96} if task_type == "classification" else {"mae_patient_balanced": 1.6},
            validation_metrics={"pr_auc": 0.58, "brier_score": 0.02} if task_type == "classification" else {"mae_patient_balanced": 1.55},
        ),
    )


def test_frozen_contracts_preserved_and_subset_hash_consistent() -> None:
    assert AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME == "PredictMed_Autonomous_Feature_Selection"
    assert len(MODEL_FEATURES) == 55
    assert len(FORECASTING_MODEL_FEATURES) == 67

    h1 = compute_feature_subset_sha256(["latest_uacr", "latest_egfr", "age_years"])
    h2 = compute_feature_subset_sha256(["age_years", "latest_egfr", "latest_uacr"])
    assert h1 == h2

    with pytest.raises(ValueError, match="Duplicate"):
        compute_feature_subset_sha256(["latest_egfr", "latest_egfr"])


def test_workflow_locked_test_and_contract_hash_safeguards() -> None:
    with pytest.raises(ValidationError, match="locked test"):
        WorkflowSessionConfig(
            workflow_id="bad-wf",
            target_module="module11",
            target_horizon_days=90,
            model_family="xgboost",
            task_type="classification",
            feature_contract_version="module11-55f-v1",
            base_feature_contract_sha256=compute_frozen_contract_sha256("module11"),
            cv_strategy="StratifiedGroupKFold",
            selection_split="locked_test",
            search_strategy="greedy",
            max_candidates=5,
        )

    with pytest.raises(ValidationError, match="base_feature_contract_sha256"):
        WorkflowSessionConfig(
            workflow_id="bad-sha",
            target_module="module13",
            target_horizon_days=180,
            model_family="hist_gradient_boosting",
            task_type="regression",
            feature_contract_version="module13-67f-v1",
            base_feature_contract_sha256="0" * 64,
            cv_strategy="GroupKFold",
            search_strategy="greedy",
            max_candidates=5,
        )


def test_leakage_future_feature_and_task_metric_guards() -> None:
    assert detect_forbidden_future_features(["latest_egfr", "target_egfr", "future_uacr"]) == [
        "target_egfr",
        "future_uacr",
    ]

    with pytest.raises(ValidationError, match="future/post-index"):
        _sample_candidate(["latest_egfr", "target_egfr"])

    with pytest.raises(ValidationError, match="not valid for task_type"):
        CandidateEvaluationMetrics(
            task_type="classification",
            cv_metrics={"mae_patient_balanced": 2.0},
        )

    with pytest.raises(ValidationError, match="patient_overlap_count"):
        PatientGroupedValidationConfig(
            cv_strategy="GroupKFold",
            n_splits=5,
            patient_overlap_count=2,
        )


def test_human_approval_state_transitions_and_final_eval_gating() -> None:
    cand = _sample_candidate(leakage_passed=True)
    assert cand.approval.status == CandidateStatus.GENERATED

    s1 = transition_approval_status(
        cand,
        CandidateStatus.VALIDATION_PENDING,
        reviewer_decision="queued",
        approval_reason="Ready for grouped CV validation",
        reviewer_id="mlops-lead",
    )
    s2 = transition_approval_status(
        s1,
        CandidateStatus.VALIDATED,
        reviewer_decision="validated",
        approval_reason="Grouped CV and leakage checks passed",
        reviewer_id="mlops-lead",
    )
    s3 = transition_approval_status(
        s2,
        CandidateStatus.APPROVED_FOR_EXPERIMENT,
        reviewer_decision="approved",
        approval_reason="Approved for isolated synthetic validation experiment",
        reviewer_id="clinical-ai-reviewer",
    )
    s4 = transition_approval_status(
        s3,
        CandidateStatus.FINAL_EVALUATION_PENDING,
        reviewer_decision="approved_for_final_eval",
        approval_reason="Human sign-off obtained for final evaluation protocol",
        reviewer_id="clinical-ai-reviewer",
    )
    assert s4.approval.auto_promoted_to_serving is False

    # Invalid skip transition rejected
    with pytest.raises(ValueError, match="Invalid candidate status transition"):
        transition_approval_status(
            cand,
            CandidateStatus.APPROVED_FOR_EXPERIMENT,
            reviewer_decision="skip",
            approval_reason="Skipping validation",
        )

    # Leaky candidate cannot be validated or approved
    leaky_cand = _sample_candidate(leakage_passed=False)
    leaky_pending = transition_approval_status(
        leaky_cand,
        CandidateStatus.VALIDATION_PENDING,
        reviewer_decision="queued",
        approval_reason="Pending audit review",
    )
    with pytest.raises(ValueError, match="leakage_audit.passed"):
        transition_approval_status(
            leaky_pending,
            CandidateStatus.VALIDATED,
            reviewer_decision="approved",
            approval_reason="Should fail leakage gate",
        )

    # Locked test requires explicit authorization + FINAL_EVALUATION_PENDING
    wf = _sample_m11_workflow()
    contract = FeatureSelectionExperimentContract(track_mlflow=False)
    with pytest.raises(PermissionError, match="authorized_final_eval=True"):
        contract.authorize_and_log_final_evaluation(
            wf, s4, {"pr_auc": 0.55}, authorized_final_eval=False
        )
    with pytest.raises(ValueError, match="FINAL_EVALUATION_PENDING"):
        contract.authorize_and_log_final_evaluation(
            wf, s3, {"pr_auc": 0.55}, authorized_final_eval=True
        )


def test_offline_fallback_when_tracking_server_unavailable() -> None:
    wf = _sample_m11_workflow("wf-offline-fallback")
    contract = FeatureSelectionExperimentContract(
        track_mlflow=True,
        tracking_uri="http://127.0.0.1:59999",
    )
    assert contract.tracker.available is False

    cand = _sample_candidate()
    with contract.start_workflow(wf) as session:
        assert session.parent_run.active is False
        res = session.log_candidate(cand)
        assert res["tracked"] is False
        assert res["feature_subset_sha256"] == cand.metadata.feature_subset_sha256

    updated = contract.record_approval_update(
        cand,
        CandidateStatus.VALIDATION_PENDING,
        reviewer_decision="queued",
        approval_reason="Offline transition works cleanly",
        candidate_run_id=None,
    )
    assert updated.approval.status == CandidateStatus.VALIDATION_PENDING

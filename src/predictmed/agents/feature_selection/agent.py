"""Core Autonomous Feature Selection Agent (Module 15.1).

Coordinates empirical train-only analysis, deterministic candidate generation,
patient-grouped CV & validation evaluation, transparent multi-factor ranking, and
MLflow logging under the Module 14.5 experiment contract without ever accessing locked
test data or automatically approving/promoting candidates.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from predictmed.agents.feature_selection.candidate_evaluator import (
    evaluate_candidate_subset,
)
from predictmed.agents.feature_selection.candidate_generator import (
    GeneratedCandidateSpec,
    generate_candidate_subsets,
)
from predictmed.agents.feature_selection.feature_analyzer import (
    analyze_training_features,
    assert_no_locked_test_rows,
)
from predictmed.agents.feature_selection.schemas import (
    FeatureSelectionRequest,
    FeatureSelectionResponse,
    FeatureSelectionStrategy,
    RankedCandidateSummary,
)
from predictmed.forecasting.baselines import (
    FORECASTING_BINARY_FEATURES,
    FORECASTING_CATEGORICAL_FEATURES,
)
from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import (
    BINARY_FEATURES,
    CATEGORICAL_FEATURES,
    MODEL_FEATURES,
)
from predictmed.mlops.feature_selection_contract import (
    CandidateExperimentRecord,
    FeatureSelectionExperimentContract,
    WorkflowSessionConfig,
    compute_frozen_contract_sha256,
)


def _rank_candidates(
    *,
    evaluated: list[tuple[GeneratedCandidateSpec, CandidateExperimentRecord]],
    base_feature_count: int,
    target_module: str,
) -> list[RankedCandidateSummary]:
    """Rank evaluated candidates transparently using only observed, non-test signals."""
    val_primary_name = "pr_auc" if target_module == "module11" else "mae_patient_balanced"
    cv_primary_name = "pr_auc" if target_module == "module11" else "mae_patient_balanced"

    # Compute min-max range over eligible validation primary metric values
    valid_vals = [
        rec.evaluation.validation_metrics.get(val_primary_name)
        for _, rec in evaluated
        if rec.metadata.leakage_audit.passed
        and rec.evaluation.validation_metrics.get(val_primary_name) is not None
    ]
    min_v = min(valid_vals) if valid_vals else 0.0
    max_v = max(valid_vals) if valid_vals else 1.0
    span = max_v - min_v

    prelim: list[tuple[float, RankedCandidateSummary]] = []
    for spec, rec in evaluated:
        val_metric = rec.evaluation.validation_metrics.get(val_primary_name)
        cv_metric = rec.evaluation.cv_metrics.get(cv_primary_name)

        if not rec.metadata.leakage_audit.passed:
            summary = RankedCandidateSummary(
                rank=999,
                candidate_id=rec.metadata.candidate_id,
                candidate_version=rec.metadata.candidate_version,
                strategy=spec.strategy,
                feature_count=rec.metadata.feature_count,
                feature_subset_sha256=rec.metadata.feature_subset_sha256,
                composite_score=-1e9,
                score_components={"leakage_disqualified": -1e9},
                validation_primary_metric_name=f"val.{val_primary_name}",
                validation_primary_metric_value=val_metric,
                cv_primary_metric_name=f"cv.{cv_primary_name}",
                cv_primary_metric_value=cv_metric,
                leakage_audit_passed=False,
                ranking_reason="Disqualified: failed temporal/post-index leakage audit.",
                record=rec,
            )
            prelim.append((-1e9, summary))
            continue

        weighted_terms: list[tuple[str, float, float]] = []
        if val_metric is not None:
            if target_module == "module11":
                # Higher PR-AUC is better
                perf_norm = (float(val_metric) - min_v) / span if span > 1e-12 else 1.0
            else:
                # Lower patient-balanced MAE is better
                perf_norm = (max_v - float(val_metric)) / span if span > 1e-12 else 1.0
            weighted_terms.append(("validation_performance", 0.55, perf_norm))

        parsimony_norm = max(0.0, 1.0 - (float(rec.metadata.feature_count) / max(base_feature_count, 1)))
        weighted_terms.append(("feature_parsimony", 0.15, parsimony_norm))

        if rec.metadata.missingness_assessment.mean_missing_rate_pct is not None:
            miss_norm = max(0.0, 1.0 - (rec.metadata.missingness_assessment.mean_missing_rate_pct / 100.0))
            weighted_terms.append(("low_missingness", 0.10, miss_norm))

        if rec.metadata.correlation_redundancy is not None and rec.metadata.correlation_redundancy.max_abs_correlation is not None:
            red_norm = max(0.0, 1.0 - float(rec.metadata.correlation_redundancy.max_abs_correlation))
            weighted_terms.append(("low_redundancy", 0.10, red_norm))

        if rec.metadata.stability_summary is not None and rec.metadata.stability_summary.mean_jaccard_similarity is not None:
            weighted_terms.append(
                ("cv_stability", 0.10, float(rec.metadata.stability_summary.mean_jaccard_similarity))
            )

        total_w = sum(w for _, w, _ in weighted_terms)
        composite = sum(w * v for _, w, v in weighted_terms) / total_w if total_w > 0 else 0.0
        components = {name: round(val, 4) for name, _, val in weighted_terms}
        components["composite_score"] = round(composite, 6)

        reason_parts = [
            f"val.{val_primary_name}={val_metric:.4f}" if val_metric is not None else f"val.{val_primary_name}=unavailable",
            f"cv.{cv_primary_name}={cv_metric:.4f}" if cv_metric is not None else f"cv.{cv_primary_name}=unavailable",
            f"features={rec.metadata.feature_count}/{base_feature_count}",
            f"excluded={len(rec.metadata.excluded_features)}",
            f"leakage_audit=PASS",
        ]
        summary = RankedCandidateSummary(
            rank=1,
            candidate_id=rec.metadata.candidate_id,
            candidate_version=rec.metadata.candidate_version,
            strategy=spec.strategy,
            feature_count=rec.metadata.feature_count,
            feature_subset_sha256=rec.metadata.feature_subset_sha256,
            composite_score=round(composite, 6),
            score_components=components,
            validation_primary_metric_name=f"val.{val_primary_name}",
            validation_primary_metric_value=val_metric,
            cv_primary_metric_name=f"cv.{cv_primary_name}",
            cv_primary_metric_value=cv_metric,
            leakage_audit_passed=True,
            ranking_reason="; ".join(reason_parts),
            record=rec,
        )
        prelim.append((composite, summary))

    # Deterministic tie-break: higher score, fewer features, canonical ID
    prelim.sort(
        key=lambda item: (
            -item[0],
            item[1].feature_count,
            item[1].candidate_id,
        )
    )
    ranked: list[RankedCandidateSummary] = []
    for r_idx, (_, summ) in enumerate(prelim, start=1):
        ranked.append(summ.model_copy(update={"rank": r_idx}))
    return ranked


class FeatureSelectionAgent:
    """Autonomous candidate feature-selection & ranking agent built on Module 14.5 contract."""

    def __init__(self, *, contract: FeatureSelectionExperimentContract | None = None) -> None:
        self._contract_override = contract

    def run(
        self,
        request: FeatureSelectionRequest,
        *,
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
    ) -> FeatureSelectionResponse:
        """Analyze training data, generate & evaluate subsets, rank transparently, and log to MLflow."""
        assert_no_locked_test_rows(train_df, context="FeatureSelectionAgent.run(train_df)")
        assert_no_locked_test_rows(val_df, context="FeatureSelectionAgent.run(val_df)")

        if request.target_module == "module11":
            base_features = MODEL_FEATURES
            binary_cands = frozenset(BINARY_FEATURES)
            cat_cands = frozenset(CATEGORICAL_FEATURES)
            target_col = "label"
            task_type = "classification"
            contract_version = "module11-55f-v1"
            cv_label_base = "StratifiedGroupKFold"
        else:
            base_features = FORECASTING_MODEL_FEATURES
            binary_cands = frozenset(FORECASTING_BINARY_FEATURES)
            cat_cands = frozenset(FORECASTING_CATEGORICAL_FEATURES)
            target_col = "target_egfr"
            task_type = "regression"
            contract_version = "module13-67f-v1"
            cv_label_base = "GroupKFold"

        actual_n_splits = min(request.n_splits, int(train_df["patient_id"].nunique()))
        cv_strategy_label = f"{cv_label_base}(n_splits={actual_n_splits}, group=patient_id)"
        base_sha = compute_frozen_contract_sha256(request.target_module)

        wf_config = WorkflowSessionConfig(
            workflow_id=request.workflow_id,
            target_module=request.target_module,
            target_horizon_days=request.target_horizon_days,
            model_family=request.model_family,
            task_type=task_type,
            feature_contract_version=contract_version,
            base_feature_contract_sha256=base_sha,
            dataset_version=request.dataset_version,
            split_manifest_sha256=request.split_manifest_sha256,
            cv_strategy=cv_strategy_label,
            group_column="patient_id",
            selection_split=request.selection_split,
            search_strategy="multi_strategy_empirical_selection",
            max_candidates=max(len(request.strategies), 1),
        )

        # 1. Empirical train-only analysis
        analysis = analyze_training_features(
            train_df,
            features=base_features,
            target_col=target_col,
            target_module=request.target_module,
            model_family=request.model_family,
            binary_candidates=binary_cands,
            categorical_candidates=cat_cands,
            group_col="patient_id",
            max_missing_rate_pct=request.max_missing_rate_pct,
            redundancy_corr_threshold=request.redundancy_corr_threshold,
            random_seed=request.random_seed,
        )

        # 2. Generate candidate feature subsets cleanly
        specs, gen_warnings = generate_candidate_subsets(
            base_features=base_features,
            categorical_features=cat_cands,
            request=request,
            analysis=analysis,
            actual_n_splits=actual_n_splits,
            cv_strategy_label=cv_strategy_label,
        )

        all_warnings = list(analysis.warnings) + list(gen_warnings)
        limitations = [
            "SYNTHETIC_DATA_VALIDATION_ONLY: Evaluated strictly on permitted synthetic training/validation splits.",
            "NOT_APPROVED_FOR_CLINICAL_USE: Candidate recommendations require human review via CandidateStatus workflow.",
            "Locked test partitions were never accessed or used during feature analysis, generation, or ranking.",
        ]
        if actual_n_splits < request.n_splits:
            limitations.append(
                f"Requested n_splits={request.n_splits} was capped to {actual_n_splits} based on unique training patients."
            )
        if analysis.unavailable_analyses:
            all_warnings.append(
                f"Unavailable training analyses reported explicitly without fabrication: {analysis.unavailable_analyses}"
            )

        # 3. Evaluate every candidate on patient-grouped CV + validation
        evaluated_pairs: list[tuple[GeneratedCandidateSpec, CandidateExperimentRecord]] = []
        for spec in specs:
            all_warnings.extend(spec.warnings)
            rec = evaluate_candidate_subset(
                spec=spec,
                train_df=train_df,
                val_df=val_df,
                target_col=target_col,
                request=request,
                binary_candidates=binary_cands,
                categorical_candidates=cat_cands,
            )
            evaluated_pairs.append((spec, rec))

        # 4. Transparently rank evaluated candidates
        ranked = _rank_candidates(
            evaluated=evaluated_pairs,
            base_feature_count=len(base_features),
            target_module=request.target_module,
        )
        eligible_ranked = [r for r in ranked if r.leakage_audit_passed]
        recommended = eligible_ranked[0] if eligible_ranked else None

        if recommended is not None:
            explanation = (
                f"Recommended {recommended.candidate_id} ({recommended.strategy.value}, "
                f"{recommended.feature_count}/{len(base_features)} features, composite_score={recommended.composite_score:.4f}) "
                f"with {recommended.ranking_reason}. Candidate remains in {recommended.record.approval.status.value}; "
                "not automatically approved or promoted."
            )
        else:
            explanation = (
                "No candidate qualified for recommendation (all candidates failed leakage safeguards or skipped due to unavailable analyses)."
            )

        # 5. Log parent workflow run, nested candidate runs & reports via Module 14.5 contract
        contract = self._contract_override or FeatureSelectionExperimentContract(
            track_mlflow=request.track_mlflow,
            tracking_uri=request.mlflow_tracking_uri,
            experiment_name=request.mlflow_experiment_name,
        )
        mlflow_workflow_run_id: str | None = None
        mlflow_candidate_runs: dict[str, str | None] = {}

        with contract.start_workflow(wf_config) as session:
            mlflow_workflow_run_id = session.parent_run.run_id
            session.parent_run.log_dict_artifact(
                analysis.model_dump(mode="json"),
                "analysis_report.json",
                artifact_path="analysis",
            )
            for _, rec in evaluated_pairs:
                log_res = session.log_candidate(rec)
                mlflow_candidate_runs[rec.metadata.candidate_id] = log_res.get("candidate_run_id")

            ranking_payload = [
                {
                    "rank": r.rank,
                    "candidate_id": r.candidate_id,
                    "strategy": r.strategy.value,
                    "feature_count": r.feature_count,
                    "feature_subset_sha256": r.feature_subset_sha256,
                    "composite_score": r.composite_score,
                    "score_components": r.score_components,
                    "validation_primary_metric": {
                        r.validation_primary_metric_name: r.validation_primary_metric_value
                    },
                    "cv_primary_metric": {
                        r.cv_primary_metric_name: r.cv_primary_metric_value
                    },
                    "leakage_audit_passed": r.leakage_audit_passed,
                    "approval_status": r.record.approval.status.value,
                    "ranking_reason": r.ranking_reason,
                }
                for r in ranked
            ]
            session.parent_run.log_dict_artifact(
                ranking_payload,
                "ranking_summary.json",
                artifact_path="recommendation",
            )
            session.parent_run.log_dict_artifact(
                {
                    "recommended_candidate_id": recommended.candidate_id if recommended else None,
                    "recommendation_explanation": explanation,
                    "warnings": all_warnings,
                    "validation_limitations": limitations,
                },
                "recommendation.json",
                artifact_path="recommendation",
            )

        return FeatureSelectionResponse(
            workflow_config=wf_config,
            analysis_report=analysis,
            candidates=[rec for _, rec in evaluated_pairs],
            ranked_candidates=ranked,
            recommended_candidate=recommended,
            recommendation_explanation=explanation,
            warnings=all_warnings,
            validation_limitations=limitations,
            mlflow_workflow_run_id=mlflow_workflow_run_id,
            mlflow_candidate_run_ids=mlflow_candidate_runs,
            mlflow_degraded_reason=contract.tracker.degraded_reason,
        )

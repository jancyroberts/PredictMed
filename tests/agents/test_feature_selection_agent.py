"""Focused unit and safety tests for Module 15.1 Feature Selection Agent."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from predictmed.agents.feature_selection import (
    FeatureSelectionAgent,
    FeatureSelectionRequest,
    FeatureSelectionStrategy,
)
from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import BINARY_FEATURES, CATEGORICAL_FEATURES, MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    CandidateStatus,
    transition_approval_status,
)


def _build_synthetic_panel(
    *,
    features: tuple[str, ...],
    patient_prefix: str,
    n_patients: int,
    visits_per_patient: int,
    module: str,
    seed: int,
    zero_variance_target: bool = False,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for p_idx in range(n_patients):
        pid = f"{patient_prefix}_{p_idx:04d}"
        base_egfr = float(rng.uniform(20.0, 85.0))
        risk_signal = 1 if p_idx % 3 == 0 else 0
        for v_idx in range(visits_per_patient):
            row: dict[str, object] = {"patient_id": pid}
            egfr = float(np.clip(base_egfr - v_idx * (4.0 if risk_signal else 0.3) + rng.normal(0.0, 1.0), 8.0, 130.0))
            for feat in features:
                if feat in CATEGORICAL_FEATURES:
                    if feat == "sex":
                        row[feat] = "F" if p_idx % 2 == 0 else "M"
                    elif feat == "confirmed_ckd_stage":
                        row[feat] = "G3b" if egfr < 45 else "G3a"
                    elif feat == "latest_egfr_category":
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
                    # Strongly inversely correlated with latest_egfr (tests redundancy reduction)
                    row[feat] = round(120.0 / max(egfr, 5.0), 4)
                elif feat == "egfr_min_365d":
                    # Nearly collinear with latest_egfr (r ~ 0.999)
                    row[feat] = egfr * 0.98 + float(rng.normal(0.0, 0.01))
                elif feat == "latest_phosphorus":
                    # Deliberately high missingness (~70%) to exercise missingness filter
                    row[feat] = np.nan if (p_idx + v_idx) % 10 < 7 else float(rng.uniform(2.5, 5.0))
                elif feat == "egfr_count_365d":
                    row[feat] = 3 + v_idx
                else:
                    row[feat] = float(rng.normal(0.0, 1.0) + (0.8 * risk_signal if feat == "egfr_slope_per_year_365d" else 0.0))

            if module == "module11":
                row["label"] = 0 if zero_variance_target else int(risk_signal)
            else:
                row["target_egfr"] = 45.0 if zero_variance_target else float(np.clip(egfr - (3.5 if risk_signal else 0.2), 5.0, 140.0))
            rows.append(row)
    return pd.DataFrame(rows)


def test_agent_m11_generation_determinism_filtering_ranking_and_approval() -> None:
    train_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="TR",
        n_patients=15,
        visits_per_patient=2,
        module="module11",
        seed=101,
    )
    val_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="VA",
        n_patients=8,
        visits_per_patient=2,
        module="module11",
        seed=202,
    )
    req = FeatureSelectionRequest(
        workflow_id="test-m11-wf",
        target_module="module11",
        target_horizon_days=90,
        model_family="logistic_regression",
        max_missing_rate_pct=40.0,
        redundancy_corr_threshold=0.90,
        track_mlflow=False,
    )

    agent = FeatureSelectionAgent()
    resp1 = agent.run(req, train_df=train_df, val_df=val_df)
    resp2 = agent.run(req, train_df=train_df, val_df=val_df)

    # All 6 strategies produced candidates cleanly
    assert len(resp1.candidates) == 6
    ids = [c.metadata.candidate_id for c in resp1.candidates]
    assert len(ids) == len(set(ids))

    # Deterministic IDs & feature subset SHA-256 across repeats
    assert [c.metadata.candidate_id for c in resp1.candidates] == [
        c.metadata.candidate_id for c in resp2.candidates
    ]
    assert [c.metadata.feature_subset_sha256 for c in resp1.candidates] == [
        c.metadata.feature_subset_sha256 for c in resp2.candidates
    ]

    # Missingness filter explicitly excluded latest_phosphorus (~70% > 40%)
    miss_cand = next(
        c for c in resp1.candidates if c.metadata.selection_method == FeatureSelectionStrategy.MISSINGNESS_FILTER.value
    )
    assert "latest_phosphorus" in miss_cand.metadata.excluded_features
    assert "latest_phosphorus" not in miss_cand.metadata.selected_features

    # Redundancy reduction caught collinear pair involving egfr_min_365d / latest_egfr
    red_cand = next(
        c for c in resp1.candidates if c.metadata.selection_method == FeatureSelectionStrategy.REDUNDANCY_REDUCTION.value
    )
    assert len(red_cand.metadata.excluded_features) >= 1
    assert any("redundant_with_" in r for r in red_cand.metadata.excluded_features.values())

    # Ranking, locked-test isolation & approval safety
    assert resp1.recommended_candidate is not None
    assert resp1.recommended_candidate.rank == 1
    assert resp1.recommended_candidate.leakage_audit_passed is True
    assert resp1.ranked_candidates[0].ranking_reason
    for cand in resp1.candidates:
        assert cand.evaluation.locked_test_metrics is None
        assert cand.approval.status == CandidateStatus.VALIDATION_PENDING
        assert cand.approval.auto_promoted_to_serving is False

    # Frozen 55-feature contract untouched; approval workflow only advances manually
    assert len(MODEL_FEATURES) == 55
    manual = transition_approval_status(
        resp1.recommended_candidate.record,
        CandidateStatus.VALIDATED,
        reviewer_decision="validated",
        approval_reason="Reviewed synthetic validation results",
        reviewer_id="human-reviewer",
    )
    assert manual.approval.status == CandidateStatus.VALIDATED


def test_agent_m13_regression_evaluation_and_offline_fallback() -> None:
    train_df = _build_synthetic_panel(
        features=FORECASTING_MODEL_FEATURES,
        patient_prefix="M13_TR",
        n_patients=12,
        visits_per_patient=2,
        module="module13",
        seed=303,
    )
    val_df = _build_synthetic_panel(
        features=FORECASTING_MODEL_FEATURES,
        patient_prefix="M13_VA",
        n_patients=6,
        visits_per_patient=2,
        module="module13",
        seed=404,
    )
    req = FeatureSelectionRequest(
        workflow_id="test-m13-fallback",
        target_module="module13",
        target_horizon_days=180,
        model_family="ridge",
        max_missing_rate_pct=40.0,
        redundancy_corr_threshold=0.90,
        track_mlflow=True,
        mlflow_tracking_uri="http://127.0.0.1:59999",
    )

    resp = FeatureSelectionAgent().run(req, train_df=train_df, val_df=val_df)
    assert len(resp.candidates) == 6
    assert resp.recommended_candidate is not None
    assert "mae_patient_balanced" in resp.recommended_candidate.record.evaluation.validation_metrics
    assert resp.mlflow_workflow_run_id is None
    assert resp.mlflow_degraded_reason is not None
    assert len(FORECASTING_MODEL_FEATURES) == 67


def test_leakage_and_locked_test_guards() -> None:
    train_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="LK_TR",
        n_patients=10,
        visits_per_patient=2,
        module="module11",
        seed=505,
    )
    val_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="LK_VA",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=606,
    )
    req = FeatureSelectionRequest(
        workflow_id="test-leakage",
        target_module="module11",
        target_horizon_days=90,
        model_family="logistic_regression",
        strategies=(FeatureSelectionStrategy.BASELINE_FULL,),
        track_mlflow=False,
    )
    agent = FeatureSelectionAgent()

    # Reject test rows injected in train_df / val_df
    bad_train = train_df.copy()
    bad_train["split"] = "locked_test"
    with pytest.raises(ValueError, match="locked_test"):
        agent.run(req, train_df=bad_train, val_df=val_df)

    # Reject patient overlap between train_df and val_df
    overlapping_val = val_df.copy()
    overlapping_val.iloc[0, overlapping_val.columns.get_loc("patient_id")] = train_df["patient_id"].iloc[0]
    with pytest.raises(ValueError, match="Patient-level leakage"):
        agent.run(req, train_df=train_df, val_df=overlapping_val)


def test_unavailable_analysis_reported_honestly_without_fabrication() -> None:
    train_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="ZV_TR",
        n_patients=10,
        visits_per_patient=2,
        module="module11",
        seed=707,
        zero_variance_target=True,
    )
    val_df = _build_synthetic_panel(
        features=MODEL_FEATURES,
        patient_prefix="ZV_VA",
        n_patients=6,
        visits_per_patient=2,
        module="module11",
        seed=808,
        zero_variance_target=False,
    )
    req = FeatureSelectionRequest(
        workflow_id="test-unavailable",
        target_module="module11",
        target_horizon_days=90,
        model_family="logistic_regression",
        track_mlflow=False,
    )

    resp = FeatureSelectionAgent().run(req, train_df=train_df, val_df=val_df)
    assert resp.analysis_report.target_abs_correlations is None
    assert resp.analysis_report.model_importance_scores is None
    assert any("target_correlation" in u for u in resp.analysis_report.unavailable_analyses)
    assert any("model_importance" in u for u in resp.analysis_report.unavailable_analyses)
    # Correlation & importance strategies gracefully skipped rather than inventing scores
    methods_run = {c.metadata.selection_method for c in resp.candidates}
    assert FeatureSelectionStrategy.CORRELATION_FILTER.value not in methods_run
    assert FeatureSelectionStrategy.MODEL_IMPORTANCE.value not in methods_run
    assert FeatureSelectionStrategy.BASELINE_FULL.value in methods_run

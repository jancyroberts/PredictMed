"""Patient-grouped CV and validation evaluator for candidate feature subsets."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from predictmed.agents.feature_selection.candidate_generator import GeneratedCandidateSpec
from predictmed.agents.feature_selection.feature_analyzer import (
    _split_feature_types,
    assert_no_locked_test_rows,
    build_subset_preprocessor,
)
from predictmed.agents.feature_selection.schemas import FeatureSelectionRequest
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
)
from predictmed.forecasting.evaluation_baselines import compute_regression_metrics
from predictmed.ml.metrics import evaluate_probabilities
from predictmed.mlops.feature_selection_contract import (
    ApprovalDecisionRecord,
    CandidateEvaluationMetrics,
    CandidateExperimentRecord,
    CandidateStatus,
    FeatureStabilitySummary,
)


def _prepare_subset_frame(
    df: pd.DataFrame,
    features: Sequence[str],
    *,
    numeric_cols: list[str],
    binary_cols: list[str],
    categorical_cols: list[str],
) -> pd.DataFrame:
    X = df[list(features)].copy()
    for col in numeric_cols + binary_cols:
        X[col] = pd.to_numeric(X[col], errors="coerce").astype(np.float64)
    for col in categorical_cols:
        s = X[col].astype(object)
        X[col] = s.where(pd.notna(s), other=np.nan)
    return X


def _build_candidate_pipeline(
    *,
    model_family: str,
    target_module: str,
    numeric_cols: list[str],
    binary_cols: list[str],
    categorical_cols: list[str],
    scale_pos_weight: float,
    random_seed: int,
) -> Pipeline:
    scale_numeric = model_family in {"logistic_regression", "ridge"}
    pre = build_subset_preprocessor(
        numeric_cols=numeric_cols,
        binary_cols=binary_cols,
        categorical_cols=categorical_cols,
        scale_numeric=scale_numeric,
    )
    if target_module == "module11":
        if model_family == "logistic_regression":
            clf: Any = LogisticRegression(
                alpha=5.0,
                class_weight="balanced",
                solver="lbfgs",
                max_iter=1000,
                random_state=random_seed,
            )
        elif model_family == "random_forest":
            clf = RandomForestClassifier(
                n_estimators=100,
                max_depth=8,
                min_samples_leaf=5,
                class_weight="balanced_subsample",
                random_state=random_seed,
                n_jobs=2,
            )
        elif model_family == "xgboost":
            clf = XGBClassifier(
                n_estimators=120,
                max_depth=5,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
                objective="binary:logistic",
                eval_metric="aucpr",
                tree_method="hist",
                scale_pos_weight=scale_pos_weight,
                random_state=random_seed,
                n_jobs=2,
            )
        else:
            raise ValueError(
                f"model_family={model_family!r} is incompatible with module11 classification"
            )
        return Pipeline(steps=[("preprocessor", pre), ("estimator", clf)])

    if model_family == "ridge":
        reg: Any = Ridge(alpha=10.0, random_state=random_seed)
    elif model_family == "random_forest":
        reg = RandomForestRegressor(
            n_estimators=100, max_depth=8, min_samples_leaf=5, random_state=random_seed, n_jobs=2
        )
    elif model_family == "hist_gradient_boosting":
        reg = HistGradientBoostingRegressor(
            loss="absolute_error",
            learning_rate=0.05,
            max_iter=150,
            max_leaf_nodes=31,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=random_seed,
        )
    else:
        raise ValueError(
            f"model_family={model_family!r} is incompatible with module13 regression"
        )
    return Pipeline(steps=[("preprocessor", pre), ("estimator", reg)])


def _fit_and_predict_regression(
    pipe: Pipeline,
    *,
    X_tr: pd.DataFrame,
    y_tr: np.ndarray,
    X_ev: pd.DataFrame,
) -> np.ndarray:
    use_residual = "latest_egfr" in X_tr.columns and X_tr["latest_egfr"].notna().all() and X_ev["latest_egfr"].notna().all()
    if use_residual:
        anchor_tr = X_tr["latest_egfr"].to_numpy(dtype=np.float64)
        anchor_ev = X_ev["latest_egfr"].to_numpy(dtype=np.float64)
        pipe.fit(X_tr, y_tr - anchor_tr)
        preds = anchor_ev + np.asarray(pipe.predict(X_ev), dtype=np.float64)
    else:
        pipe.fit(X_tr, y_tr)
        preds = np.asarray(pipe.predict(X_ev), dtype=np.float64)
    return np.clip(preds, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)


def _patient_balanced_weights(df: pd.DataFrame) -> np.ndarray:
    """Inverse-visit-count weight per patient matching Module 13.3 evaluation_baselines."""
    return 1.0 / df.groupby("patient_id")["patient_id"].transform("count").to_numpy(
        dtype=np.float64
    )


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    return float(len(a & b) / len(union)) if union else 0.0


def evaluate_candidate_subset(
    *,
    spec: GeneratedCandidateSpec,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    target_col: str,
    request: FeatureSelectionRequest,
    binary_candidates: frozenset[str],
    categorical_candidates: frozenset[str],
) -> CandidateExperimentRecord:
    """Evaluate a candidate subset strictly on patient-isolated train and validation splits."""
    assert_no_locked_test_rows(train_df, context="evaluate_candidate_subset(train_df)")
    assert_no_locked_test_rows(val_df, context="evaluate_candidate_subset(val_df)")

    train_patients = set(train_df["patient_id"].tolist())
    val_patients = set(val_df["patient_id"].tolist())
    overlap_tv = train_patients & val_patients
    if overlap_tv:
        raise ValueError(
            f"Patient-level leakage detected between train and validation splits ({len(overlap_tv)} shared patients)"
        )

    num_cols, bin_cols, cat_cols = _split_feature_types(
        train_df,
        spec.selected_features,
        binary_candidates=binary_candidates,
        categorical_candidates=categorical_candidates,
    )
    X_train = _prepare_subset_frame(
        train_df,
        spec.selected_features,
        numeric_cols=num_cols,
        binary_cols=bin_cols,
        categorical_cols=cat_cols,
    )
    X_val = _prepare_subset_frame(
        val_df,
        spec.selected_features,
        numeric_cols=num_cols,
        binary_cols=bin_cols,
        categorical_cols=cat_cols,
    )

    groups_train = train_df["patient_id"].to_numpy()
    n_splits = min(request.n_splits, int(train_df["patient_id"].nunique()))
    if n_splits < 2:
        raise ValueError("Patient-grouped CV requires at least 2 unique patients in train_df")

    fold_top_sets: list[set[str]] = []

    if request.target_module == "module11":
        y_train = train_df[target_col].to_numpy(dtype=np.int64)
        y_val = val_df[target_col].to_numpy(dtype=np.int64)
        n_pos = max(int((y_train == 1).sum()), 1)
        n_neg = max(int((y_train == 0).sum()), 1)
        spw = float(n_neg / n_pos)

        cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=request.random_seed)
        folds = list(cv.split(X_train, y_train, groups_train))

        fold_pr: list[float] = []
        fold_roc: list[float] = []
        fold_brier: list[float] = []
        fold_ece: list[float] = []

        for f_idx, (tr_idx, va_idx) in enumerate(folds):
            if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
                raise AssertionError(f"Patient overlap detected in CV fold {f_idx}")
            y_tr_f = y_train[tr_idx]
            y_va_f = y_train[va_idx]
            if len(np.unique(y_tr_f)) < 2 or len(np.unique(y_va_f)) < 2:
                continue
            pipe = _build_candidate_pipeline(
                model_family=request.model_family,
                target_module="module11",
                numeric_cols=num_cols,
                binary_cols=bin_cols,
                categorical_cols=cat_cols,
                scale_pos_weight=spw,
                random_seed=request.random_seed + f_idx,
            )
            pipe.fit(X_train.iloc[tr_idx], y_tr_f)
            probs_f = pipe.predict_proba(X_train.iloc[va_idx])[:, 1]
            ev_f = evaluate_probabilities(y_va_f, probs_f)
            fold_pr.append(float(ev_f["pr_auc"]))
            fold_roc.append(float(ev_f["roc_auc"]))
            fold_brier.append(float(ev_f["brier_score"]))
            fold_ece.append(float(ev_f["ece"]))
            fold_top_sets.append(set(spec.selected_features))

        cv_metrics: dict[str, float] = {}
        if fold_pr:
            cv_metrics = {
                "pr_auc": round(float(np.mean(fold_pr)), 6),
                "roc_auc": round(float(np.mean(fold_roc)), 6),
                "brier_score": round(float(np.mean(fold_brier)), 6),
                "ece": round(float(np.mean(fold_ece)), 6),
            }

        if len(np.unique(y_train)) < 2:
            val_metrics = {}
        else:
            full_pipe = _build_candidate_pipeline(
                model_family=request.model_family,
                target_module="module11",
                numeric_cols=num_cols,
                binary_cols=bin_cols,
                categorical_cols=cat_cols,
                scale_pos_weight=spw,
                random_seed=request.random_seed,
            )
            full_pipe.fit(X_train, y_train)
            val_probs = full_pipe.predict_proba(X_val)[:, 1]
            val_metrics_raw = evaluate_probabilities(y_val, val_probs)
            val_metrics = {
                "pr_auc": float(val_metrics_raw["pr_auc"]),
                "roc_auc": float(val_metrics_raw["roc_auc"]),
                "brier_score": float(val_metrics_raw["brier_score"]),
                "ece": float(val_metrics_raw["ece"]),
            }
        eval_bundle = CandidateEvaluationMetrics(
            task_type="classification",
            cv_metrics=cv_metrics,
            validation_metrics=val_metrics,
            locked_test_metrics=None,
        )
    else:
        y_train_f = train_df[target_col].to_numpy(dtype=np.float64)
        y_val_f = val_df[target_col].to_numpy(dtype=np.float64)
        cv_reg = GroupKFold(n_splits=n_splits)
        folds = list(cv_reg.split(X_train, y_train_f, groups_train))

        fold_mae_pb: list[float] = []
        fold_rmse_pb: list[float] = []
        fold_mae_vw: list[float] = []

        for f_idx, (tr_idx, va_idx) in enumerate(folds):
            if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
                raise AssertionError(f"Patient overlap detected in regression CV fold {f_idx}")
            pipe = _build_candidate_pipeline(
                model_family=request.model_family,
                target_module="module13",
                numeric_cols=num_cols,
                binary_cols=bin_cols,
                categorical_cols=cat_cols,
                scale_pos_weight=1.0,
                random_seed=request.random_seed + f_idx,
            )
            preds_f = _fit_and_predict_regression(
                pipe,
                X_tr=X_train.iloc[tr_idx],
                y_tr=y_train_f[tr_idx],
                X_ev=X_train.iloc[va_idx],
            )
            w_va = _patient_balanced_weights(train_df.iloc[va_idx])
            m_f = compute_regression_metrics(y_train_f[va_idx], preds_f, weights=w_va)
            fold_mae_pb.append(float(m_f["mae_patient_balanced"]))
            fold_rmse_pb.append(float(m_f["rmse_patient_balanced"]))
            fold_mae_vw.append(float(m_f["mae_visit_weighted"]))
            fold_top_sets.append(set(spec.selected_features))

        cv_metrics = {
            "mae_patient_balanced": round(float(np.mean(fold_mae_pb)), 4),
            "rmse_patient_balanced": round(float(np.mean(fold_rmse_pb)), 4),
            "mae_visit_weighted": round(float(np.mean(fold_mae_vw)), 4),
        }

        full_pipe = _build_candidate_pipeline(
            model_family=request.model_family,
            target_module="module13",
            numeric_cols=num_cols,
            binary_cols=bin_cols,
            categorical_cols=cat_cols,
            scale_pos_weight=1.0,
            random_seed=request.random_seed,
        )
        val_preds = _fit_and_predict_regression(
            full_pipe,
            X_tr=X_train,
            y_tr=y_train_f,
            X_ev=X_val,
        )
        w_val = _patient_balanced_weights(val_df)
        val_raw = compute_regression_metrics(y_val_f, val_preds, weights=w_val)
        val_metrics = {
            k: float(val_raw[k])
            for k in (
                "mae_patient_balanced",
                "rmse_patient_balanced",
                "r2_patient_balanced",
                "mae_visit_weighted",
                "rmse_visit_weighted",
                "median_abs_error",
                "p95_abs_error",
            )
            if val_raw.get(k) is not None
        }
        eval_bundle = CandidateEvaluationMetrics(
            task_type="regression",
            cv_metrics=cv_metrics,
            validation_metrics=val_metrics,
            locked_test_metrics=None,
        )

    # Stability measured empirically across folds
    jaccards = [
        _jaccard(fold_top_sets[i], fold_top_sets[j])
        for i in range(len(fold_top_sets))
        for j in range(i + 1, len(fold_top_sets))
    ]
    stability = FeatureStabilitySummary(
        cv_folds_evaluated=max(len(fold_top_sets), 2),
        mean_jaccard_similarity=round(float(np.mean(jaccards)), 4) if jaccards else None,
        min_bootstrap_selection_freq=None,
    )

    updated_meta = spec_with_stability_and_metadata(spec, stability)
    status = (
        CandidateStatus.VALIDATION_PENDING
        if updated_meta.leakage_audit.passed
        else CandidateStatus.REJECTED
    )
    approval = ApprovalDecisionRecord(
        status=status,
        reviewer_decision="pending_review" if status == CandidateStatus.VALIDATION_PENDING else "auto_rejected_leakage",
        approval_reason=(
            "Evaluated strictly on patient-grouped train/validation splits; awaiting human validation approval."
            if status == CandidateStatus.VALIDATION_PENDING
            else "Rejected automatically: failed leakage audit."
        ),
        candidate_version=spec.candidate_version,
        reviewer_id=None,
        auto_promoted_to_serving=False,
    )

    return CandidateExperimentRecord(
        metadata=updated_meta,
        evaluation=eval_bundle,
        approval=approval,
    )


def spec_with_stability_and_metadata(
    spec: GeneratedCandidateSpec,
    stability: FeatureStabilitySummary,
) -> Any:
    from predictmed.mlops.feature_selection_contract import CandidateFeatureSetMetadata

    return CandidateFeatureSetMetadata(
        candidate_id=spec.candidate_id,
        candidate_version=spec.candidate_version,
        selected_features=spec.selected_features,
        feature_count=len(spec.selected_features),
        feature_subset_sha256=spec.feature_subset_sha256,
        excluded_features=spec.excluded_features,
        selection_method=spec.strategy.value,
        correlation_redundancy=spec.correlation_redundancy,
        missingness_assessment=spec.missingness_assessment,
        stability_summary=stability,
        leakage_audit=spec.leakage_audit,
        patient_grouped_cv=spec.patient_grouped_cv,
    )

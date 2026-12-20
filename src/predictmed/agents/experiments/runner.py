"""Bounded baseline-vs-candidate experiment runner reusing Module 11 & 13 utilities."""

from __future__ import annotations

import math
import time
from datetime import UTC, datetime
from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from xgboost import XGBClassifier

from predictmed.agents.experiments.schemas import (
    CLASSIFICATION_PR_AUC_COMPARABILITY_BAND,
    REGRESSION_MAE_COMPARABILITY_BAND,
    ApprovalAuthorizationProvenance,
    CandidateExperimentResult,
    CandidateExperimentRunRequest,
    ExperimentDecision,
    ModelRunMetricsBundle,
)
from predictmed.agents.feature_selection.candidate_evaluator import (
    _patient_balanced_weights,
    _prepare_subset_frame,
)
from predictmed.agents.feature_selection.feature_analyzer import (
    _split_feature_types,
    assert_no_locked_test_rows,
    build_subset_preprocessor,
)
from predictmed.agents.orchestration.workflow_context import validate_workflow_inputs
from predictmed.agents.orchestration.workflow_store import StoredWorkflowRecord
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    FORECASTING_BINARY_FEATURES,
    FORECASTING_CATEGORICAL_FEATURES,
)
from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.forecasting.evaluation_baselines import compute_regression_metrics
from predictmed.forecasting.uncertainty import (
    STAGE_BAND_NAMES,
    assign_stage_band,
    weighted_finite_sample_conformal_quantile,
)
from predictmed.ml.dataset_prep import BINARY_FEATURES, CATEGORICAL_FEATURES, MODEL_FEATURES
from predictmed.ml.metrics import evaluate_probabilities
from predictmed.mlops.feature_selection_contract import (
    CandidateExperimentRecord,
    compute_feature_subset_sha256,
    compute_frozen_contract_sha256,
)

# Frozen selected XGBoost configuration from Module 11 Steps 11.2 / 11.6
MODULE_11_XGBOOST_CONFIG: dict[str, Any] = {
    "n_estimators": 250,
    "max_depth": 6,
    "learning_rate": 0.03,
    "subsample": 0.8,
    "colsample_bytree": 0.7,
    "min_child_weight": 15,
    "reg_lambda": 10.0,
    "objective": "binary:logistic",
    "eval_metric": "aucpr",
    "tree_method": "hist",
}

# Frozen selected HistGradientBoosting configuration from Module 13 Steps 13.4 / 13.6
MODULE_13_HGBR_CONFIG: dict[str, Any] = {
    "loss": "absolute_error",
    "learning_rate": 0.05,
    "max_iter": 300,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
}


class CandidateExperimentRunner:
    """Executes matched baseline vs approved-candidate experiments on train/val splits."""

    def _run_classification_model(
        self,
        *,
        run_role: str,
        features: Sequence[str],
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        n_splits: int,
        random_seed: int,
        use_frozen_hyperparams: bool,
    ) -> tuple[ModelRunMetricsBundle, list[str]]:
        t0 = time.perf_counter()
        warnings: list[str] = []
        num_cols, bin_cols, cat_cols = _split_feature_types(
            train_df,
            features,
            binary_candidates=frozenset(BINARY_FEATURES),
            categorical_candidates=frozenset(CATEGORICAL_FEATURES),
        )
        X_train = _prepare_subset_frame(
            train_df,
            features,
            numeric_cols=num_cols,
            binary_cols=bin_cols,
            categorical_cols=cat_cols,
        )
        X_val = _prepare_subset_frame(
            val_df,
            features,
            numeric_cols=num_cols,
            binary_cols=bin_cols,
            categorical_cols=cat_cols,
        )
        y_train = train_df["label"].to_numpy(dtype=np.int64)
        y_val = val_df["label"].to_numpy(dtype=np.int64)
        groups_train = train_df["patient_id"].to_numpy()
        n_pos = max(int((y_train == 1).sum()), 1)
        n_neg = max(int((y_train == 0).sum()), 1)
        spw = float(n_neg / n_pos)

        xgb_params = dict(MODULE_11_XGBOOST_CONFIG) if use_frozen_hyperparams else {
            "n_estimators": 100,
            "max_depth": 4,
            "learning_rate": 0.05,
            "subsample": 0.8,
            "colsample_bytree": 0.8,
            "objective": "binary:logistic",
            "eval_metric": "aucpr",
            "tree_method": "hist",
        }

        def _make_pipe(seed_offset: int) -> Pipeline:
            pre = build_subset_preprocessor(
                numeric_cols=num_cols,
                binary_cols=bin_cols,
                categorical_cols=cat_cols,
                scale_numeric=False,
            )
            clf = XGBClassifier(
                scale_pos_weight=spw,
                random_state=random_seed + seed_offset,
                n_jobs=2,
                **xgb_params,
            )
            return Pipeline(steps=[("preprocessor", pre), ("classifier", clf)])

        eff_splits = min(n_splits, int(train_df["patient_id"].nunique()))
        cv = StratifiedGroupKFold(n_splits=eff_splits, shuffle=True, random_state=random_seed)
        fold_pr: list[float] = []
        fold_roc: list[float] = []
        fold_brier: list[float] = []
        fold_ece: list[float] = []

        for f_idx, (tr_idx, va_idx) in enumerate(cv.split(X_train, y_train, groups_train)):
            if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
                raise AssertionError(f"Patient overlap detected inside CV fold {f_idx}")
            y_tr_f = y_train[tr_idx]
            y_va_f = y_train[va_idx]
            if len(np.unique(y_tr_f)) < 2 or len(np.unique(y_va_f)) < 2:
                continue
            pipe = _make_pipe(f_idx)
            pipe.fit(X_train.iloc[tr_idx], y_tr_f)
            probs = pipe.predict_proba(X_train.iloc[va_idx])[:, 1]
            ev = evaluate_probabilities(y_va_f, probs)
            fold_pr.append(float(ev["pr_auc"]))
            fold_roc.append(float(ev["roc_auc"]))
            fold_brier.append(float(ev["brier_score"]))
            fold_ece.append(float(ev["ece"]))

        cv_metrics: dict[str, float] = {}
        if fold_pr:
            cv_metrics = {
                "pr_auc": round(float(np.mean(fold_pr)), 6),
                "roc_auc": round(float(np.mean(fold_roc)), 6),
                "brier_score": round(float(np.mean(fold_brier)), 6),
                "ece": round(float(np.mean(fold_ece)), 6),
                "cv_folds_evaluated": float(len(fold_pr)),
            }
        else:
            warnings.append(f"{run_role}: too few single-class stratified folds produced valid CV metrics.")

        val_metrics: dict[str, float] = {}
        if len(np.unique(y_train)) >= 2 and len(np.unique(y_val)) >= 2:
            full_pipe = _make_pipe(0)
            full_pipe.fit(X_train, y_train)
            val_probs = full_pipe.predict_proba(X_val)[:, 1]
            val_raw = evaluate_probabilities(y_val, val_probs)
            val_metrics = {
                "pr_auc": float(val_raw["pr_auc"]),
                "roc_auc": float(val_raw["roc_auc"]),
                "brier_score": float(val_raw["brier_score"]),
                "ece": float(val_raw["ece"]),
            }
        else:
            warnings.append(f"{run_role}: single-class train/validation targets prevented classification validation.")

        bundle = ModelRunMetricsBundle(
            run_role=run_role,  # type: ignore[arg-type]
            feature_count=len(features),
            feature_names=list(features),
            feature_subset_sha256=compute_feature_subset_sha256(features),
            cv_metrics=cv_metrics,
            validation_metrics=val_metrics,
            interval_metrics=None,
            training_config={
                "model_family": "xgboost",
                "cv_strategy": f"StratifiedGroupKFold(n_splits={eff_splits}, group=patient_id)",
                "scale_pos_weight": round(spw, 4),
                "hyperparameters": xgb_params,
            },
            duration_seconds=round(time.perf_counter() - t0, 4),
        )
        return bundle, warnings

    def _run_regression_model(
        self,
        *,
        run_role: str,
        features: Sequence[str],
        train_df: pd.DataFrame,
        val_df: pd.DataFrame,
        n_splits: int,
        random_seed: int,
        use_frozen_hyperparams: bool,
        compute_intervals: bool,
    ) -> tuple[ModelRunMetricsBundle, list[str]]:
        t0 = time.perf_counter()
        warnings: list[str] = []
        num_cols, bin_cols, cat_cols = _split_feature_types(
            train_df,
            features,
            binary_candidates=frozenset(FORECASTING_BINARY_FEATURES),
            categorical_candidates=frozenset(FORECASTING_CATEGORICAL_FEATURES),
        )
        X_train = _prepare_subset_frame(
            train_df,
            features,
            numeric_cols=num_cols,
            binary_cols=bin_cols,
            categorical_cols=cat_cols,
        )
        X_val = _prepare_subset_frame(
            val_df,
            features,
            numeric_cols=num_cols,
            binary_cols=bin_cols,
            categorical_cols=cat_cols,
        )
        y_train = train_df["target_egfr"].to_numpy(dtype=np.float64)
        y_val = val_df["target_egfr"].to_numpy(dtype=np.float64)
        groups_train = train_df["patient_id"].to_numpy()
        w_train = _patient_balanced_weights(train_df)
        w_val = _patient_balanced_weights(val_df)

        use_residual = (
            "latest_egfr" in X_train.columns
            and X_train["latest_egfr"].notna().all()
            and X_val["latest_egfr"].notna().all()
        )
        if not use_residual and run_role == "candidate_experimental":
            warnings.append(
                "Candidate subset excluded latest_egfr; experimental regression used direct target fit while baseline used residual_delta."
            )

        hgbr_params = dict(MODULE_13_HGBR_CONFIG) if use_frozen_hyperparams else {
            "loss": "absolute_error",
            "learning_rate": 0.05,
            "max_iter": 150,
            "max_leaf_nodes": 31,
            "min_samples_leaf": 20,
            "l2_regularization": 1.0,
        }

        def _make_pipe(seed_offset: int) -> Pipeline:
            pre = build_subset_preprocessor(
                numeric_cols=num_cols,
                binary_cols=bin_cols,
                categorical_cols=cat_cols,
                scale_numeric=False,
            )
            reg = HistGradientBoostingRegressor(
                random_state=random_seed + seed_offset,
                **hgbr_params,
            )
            return Pipeline(steps=[("preprocessor", pre), ("regressor", reg)])

        def _fit_pred(pipe: Pipeline, X_tr: pd.DataFrame, y_tr: np.ndarray, w_tr: np.ndarray, X_ev: pd.DataFrame) -> np.ndarray:
            if use_residual:
                a_tr = X_tr["latest_egfr"].to_numpy(dtype=np.float64)
                a_ev = X_ev["latest_egfr"].to_numpy(dtype=np.float64)
                pipe.fit(X_tr, y_tr - a_tr, regressor__sample_weight=w_tr)
                preds = a_ev + np.asarray(pipe.predict(X_ev), dtype=np.float64)
            else:
                pipe.fit(X_tr, y_tr, regressor__sample_weight=w_tr)
                preds = np.asarray(pipe.predict(X_ev), dtype=np.float64)
            return np.clip(preds, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)

        eff_splits = min(n_splits, int(train_df["patient_id"].nunique()))
        cv = GroupKFold(n_splits=eff_splits)
        fold_mae_pb: list[float] = []
        fold_rmse_pb: list[float] = []
        fold_mae_vw: list[float] = []
        oof_preds = np.full(len(train_df), np.nan, dtype=np.float64)

        for f_idx, (tr_idx, va_idx) in enumerate(cv.split(X_train, y_train, groups_train)):
            if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
                raise AssertionError(f"Patient overlap detected inside regression CV fold {f_idx}")
            pipe = _make_pipe(f_idx)
            w_tr_fold = _patient_balanced_weights(train_df.iloc[tr_idx])
            w_va_fold = _patient_balanced_weights(train_df.iloc[va_idx])
            preds_f = _fit_pred(
                pipe,
                X_train.iloc[tr_idx],
                y_train[tr_idx],
                w_tr_fold,
                X_train.iloc[va_idx],
            )
            oof_preds[va_idx] = preds_f
            m_f = compute_regression_metrics(y_train[va_idx], preds_f, weights=w_va_fold)
            fold_mae_pb.append(float(m_f["mae_patient_balanced"]))
            fold_rmse_pb.append(float(m_f["rmse_patient_balanced"]))
            fold_mae_vw.append(float(m_f["mae_visit_weighted"]))

        cv_metrics = {
            "mae_patient_balanced": round(float(np.mean(fold_mae_pb)), 4),
            "rmse_patient_balanced": round(float(np.mean(fold_rmse_pb)), 4),
            "mae_visit_weighted": round(float(np.mean(fold_mae_vw)), 4),
            "cv_folds_evaluated": float(len(fold_mae_pb)),
        }

        full_pipe = _make_pipe(0)
        val_preds = _fit_pred(full_pipe, X_train, y_train, w_train, X_val)
        val_raw = compute_regression_metrics(y_val, val_preds, weights=w_val)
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

        interval_metrics: dict[str, Any] | None = None
        if compute_intervals:
            valid_oof_mask = np.isfinite(oof_preds)
            if int(valid_oof_mask.sum()) >= 5:
                oof_abs_err = np.abs(y_train[valid_oof_mask] - oof_preds[valid_oof_mask])
                oof_w = w_train[valid_oof_mask]
                global_q90 = weighted_finite_sample_conformal_quantile(oof_abs_err, oof_w, alpha=0.10)
                if "latest_egfr" in train_df.columns and "latest_egfr" in val_df.columns:
                    oof_bands = assign_stage_band(train_df.loc[valid_oof_mask, "latest_egfr"])
                    val_bands = assign_stage_band(val_df["latest_egfr"])
                    q_by_band: dict[str, float] = {}
                    for b in STAGE_BAND_NAMES:
                        b_mask = oof_bands == b
                        if int(b_mask.sum()) >= 5:
                            q_by_band[b] = weighted_finite_sample_conformal_quantile(
                                oof_abs_err[b_mask], oof_w[b_mask], alpha=0.10
                            )
                        else:
                            q_by_band[b] = global_q90
                    val_q = np.array([q_by_band.get(str(b), global_q90) for b in val_bands], dtype=np.float64)
                else:
                    val_q = np.full(len(val_df), global_q90, dtype=np.float64)
                lo = np.clip(val_preds - val_q, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)
                hi = np.clip(val_preds + val_q, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)
                covered = ((y_val >= lo) & (y_val <= hi)).astype(np.float64)
                w_sum = float(np.sum(w_val))
                interval_metrics = {
                    "nominal_level": 0.90,
                    "calibrator_source": "training_oof_conformal",
                    "coverage_visit_weighted": round(float(np.mean(covered)), 4),
                    "coverage_patient_balanced": (
                        round(float(np.sum(w_val * covered) / w_sum), 4) if w_sum > 0 else None
                    ),
                    "mean_width_egfr": round(float(np.mean(hi - lo)), 4),
                }
            else:
                warnings.append(
                    f"{run_role}: insufficient training OOF samples (<5) for conformal interval evaluation."
                )

        bundle = ModelRunMetricsBundle(
            run_role=run_role,  # type: ignore[arg-type]
            feature_count=len(features),
            feature_names=list(features),
            feature_subset_sha256=compute_feature_subset_sha256(features),
            cv_metrics=cv_metrics,
            validation_metrics=val_metrics,
            interval_metrics=interval_metrics,
            training_config={
                "model_family": "hist_gradient_boosting",
                "target_mode": "residual_delta" if use_residual else "direct",
                "sample_weight_mode": "patient_balanced",
                "cv_strategy": f"GroupKFold(n_splits={eff_splits}, group=patient_id)",
                "hyperparameters": hgbr_params,
            },
            duration_seconds=round(time.perf_counter() - t0, 4),
        )
        return bundle, warnings

    @staticmethod
    def _decide_comparison(
        *,
        target_module: str,
        baseline: ModelRunMetricsBundle,
        experimental: ModelRunMetricsBundle,
        validation_rows: int,
    ) -> tuple[ExperimentDecision, dict[str, float], str, str]:
        deltas: dict[str, float] = {}
        for k, exp_v in experimental.validation_metrics.items():
            base_v = baseline.validation_metrics.get(k)
            if base_v is not None and math.isfinite(exp_v) and math.isfinite(base_v):
                deltas[f"val.{k}_delta"] = round(float(exp_v - base_v), 6)
        for k, exp_v in experimental.cv_metrics.items():
            if k == "cv_folds_evaluated":
                continue
            base_v = baseline.cv_metrics.get(k)
            if base_v is not None and math.isfinite(exp_v) and math.isfinite(base_v):
                deltas[f"cv.{k}_delta"] = round(float(exp_v - base_v), 6)

        if target_module == "module11":
            b_pr = baseline.validation_metrics.get("pr_auc")
            e_pr = experimental.validation_metrics.get("pr_auc")
            if (
                validation_rows < 5
                or b_pr is None
                or e_pr is None
                or baseline.cv_metrics.get("cv_folds_evaluated", 0) < 2
            ):
                return (
                    ExperimentDecision.INSUFFICIENT_EVIDENCE,
                    deltas,
                    "Insufficient classification validation rows or folds to determine baseline vs experiment winner.",
                    "Collect larger permitted validation evidence before drawing conclusions; frozen Module 11 baseline remains unchanged.",
                )
            diff = e_pr - b_pr
            if diff > CLASSIFICATION_PR_AUC_COMPARABILITY_BAND:
                return (
                    ExperimentDecision.EXPERIMENT_BETTER,
                    deltas,
                    f"Experimental subset improved validation PR-AUC by {diff:+.4f} ({e_pr:.4f} vs {b_pr:.4f}) using {experimental.feature_count}/{baseline.feature_count} features.",
                    "Experimental subset outperformed full baseline on synthetic validation PR-AUC; requires separate governance approval before any training/serving progression.",
                )
            if diff < -CLASSIFICATION_PR_AUC_COMPARABILITY_BAND:
                return (
                    ExperimentDecision.BASELINE_BETTER,
                    deltas,
                    f"Full-feature baseline outperformed experimental subset on validation PR-AUC ({b_pr:.4f} vs {e_pr:.4f}, delta={diff:+.4f}).",
                    "Retain the existing full-feature baseline contract; do not progress the experimental subset.",
                )
            return (
                ExperimentDecision.EXPERIMENT_COMPARABLE,
                deltas,
                f"Validation PR-AUC was within +/-{CLASSIFICATION_PR_AUC_COMPARABILITY_BAND:.4f} ({e_pr:.4f} vs {b_pr:.4f}, delta={diff:+.4f}) with {baseline.feature_count - experimental.feature_count} fewer features.",
                "Experimental subset achieved comparable validation discrimination with lower dimensionality; human review required before next experiment.",
            )

        b_mae = baseline.validation_metrics.get("mae_patient_balanced")
        e_mae = experimental.validation_metrics.get("mae_patient_balanced")
        if (
            validation_rows < 5
            or b_mae is None
            or e_mae is None
            or baseline.cv_metrics.get("cv_folds_evaluated", 0) < 2
        ):
            return (
                ExperimentDecision.INSUFFICIENT_EVIDENCE,
                deltas,
                "Insufficient regression validation rows or folds to compare baseline vs experimental model.",
                "Collect larger permitted validation evidence before drawing conclusions; frozen Module 13 baseline remains unchanged.",
            )
        diff_mae = e_mae - b_mae  # Negative means lower error -> better
        if diff_mae < -REGRESSION_MAE_COMPARABILITY_BAND:
            return (
                ExperimentDecision.EXPERIMENT_BETTER,
                deltas,
                f"Experimental subset reduced validation patient-balanced MAE by {-diff_mae:.4f} ({e_mae:.4f} vs {b_mae:.4f}) using {experimental.feature_count}/{baseline.feature_count} features.",
                "Experimental subset lowered patient-balanced error on synthetic validation; requires separate governance approval before any progression.",
            )
        if diff_mae > REGRESSION_MAE_COMPARABILITY_BAND:
            return (
                ExperimentDecision.BASELINE_BETTER,
                deltas,
                f"Full-feature baseline achieved lower validation patient-balanced MAE ({b_mae:.4f} vs {e_mae:.4f}, delta={diff_mae:+.4f}).",
                "Retain the existing 67-feature Module 13 baseline contract; do not replace with reduced subset.",
            )
        return (
            ExperimentDecision.EXPERIMENT_COMPARABLE,
            deltas,
            f"Validation patient-balanced MAE was within +/-{REGRESSION_MAE_COMPARABILITY_BAND:.2f} ({e_mae:.4f} vs {b_mae:.4f}, delta={diff_mae:+.4f}) with {baseline.feature_count - experimental.feature_count} fewer features.",
            "Experimental subset performed comparably on synthetic validation with fewer features; human review required before any progression.",
        )

    def run(
        self,
        *,
        experiment_id: str,
        request: CandidateExperimentRunRequest,
        stored_workflow: StoredWorkflowRecord,
        candidate_record: CandidateExperimentRecord,
        authorization: ApprovalAuthorizationProvenance,
        train_df: pd.DataFrame | None = None,
        val_df: pd.DataFrame | None = None,
    ) -> CandidateExperimentResult:
        """Execute matched baseline vs approved-candidate experiment strictly off locked test data."""
        created_at = datetime.now(UTC)
        t_start = time.perf_counter()
        target_module = stored_workflow.target_module
        horizon_days = stored_workflow.target_horizon_days
        task_type = stored_workflow.task_type
        baseline_features = (
            MODEL_FEATURES if target_module == "module11" else FORECASTING_MODEL_FEATURES
        )
        candidate_features = tuple(candidate_record.metadata.selected_features)
        model_family = "xgboost" if target_module == "module11" else "hist_gradient_boosting"
        warnings: list[str] = []
        errors: list[str] = []

        feature_reduction = {
            "baseline_features": len(baseline_features),
            "experimental_features": len(candidate_features),
            "features_removed": len(baseline_features) - len(candidate_features),
            "reduction_pct": round(
                100.0 * (len(baseline_features) - len(candidate_features)) / len(baseline_features),
                2,
            ),
        }
        cand_meta = {
            "candidate_id": candidate_record.metadata.candidate_id,
            "candidate_version": candidate_record.metadata.candidate_version,
            "selection_method": candidate_record.metadata.selection_method,
            "feature_count": len(candidate_features),
            "feature_subset_sha256": candidate_record.metadata.feature_subset_sha256,
            "selected_features": list(candidate_features),
            "leakage_audit_passed": candidate_record.metadata.leakage_audit.passed,
        }

        try:
            # Mandatory pre-execution safety validation via Module 16 guard (forbids locked test!)
            val_res, resolved_train, resolved_val = validate_workflow_inputs(
                stored_workflow.request,
                train_df=train_df,
                val_df=val_df,
            )
            assert_no_locked_test_rows(resolved_train, context="CandidateExperimentRunner(train_df)")
            assert_no_locked_test_rows(resolved_val, context="CandidateExperimentRunner(val_df)")

            dataset_provenance = {
                "dataset_version": stored_workflow.request.dataset_version,
                "dataset_manifest_path": val_res.dataset_manifest_path,
                "dataset_manifest_sha256": val_res.dataset_manifest_sha256,
                "split_manifest_path": val_res.split_manifest_path,
                "split_manifest_sha256": val_res.split_manifest_sha256,
                "train_sha256": val_res.train_sha256,
                "validation_sha256": val_res.validation_sha256,
                "base_feature_contract_sha256": compute_frozen_contract_sha256(target_module),
                "train_rows": val_res.train_rows,
                "train_patients": val_res.train_patients,
                "validation_rows": val_res.validation_rows,
                "validation_patients": val_res.validation_patients,
                "patient_overlap_count": val_res.patient_overlap_count,
                "locked_test_accessed": False,
            }

            if stored_workflow.model_family != model_family:
                warnings.append(
                    f"Discovery workflow used model_family={stored_workflow.model_family!r}; "
                    f"experimental benchmark evaluated frozen target family={model_family!r} "
                    "on identical train/validation splits."
                )

            if target_module == "module11":
                base_bundle, w_b = self._run_classification_model(
                    run_role="baseline_full",
                    features=baseline_features,
                    train_df=resolved_train,
                    val_df=resolved_val,
                    n_splits=stored_workflow.request.n_splits,
                    random_seed=stored_workflow.request.random_seed,
                    use_frozen_hyperparams=request.use_frozen_model_hyperparams,
                )
                exp_bundle, w_e = self._run_classification_model(
                    run_role="candidate_experimental",
                    features=candidate_features,
                    train_df=resolved_train,
                    val_df=resolved_val,
                    n_splits=stored_workflow.request.n_splits,
                    random_seed=stored_workflow.request.random_seed,
                    use_frozen_hyperparams=request.use_frozen_model_hyperparams,
                )
            else:
                base_bundle, w_b = self._run_regression_model(
                    run_role="baseline_full",
                    features=baseline_features,
                    train_df=resolved_train,
                    val_df=resolved_val,
                    n_splits=stored_workflow.request.n_splits,
                    random_seed=stored_workflow.request.random_seed,
                    use_frozen_hyperparams=request.use_frozen_model_hyperparams,
                    compute_intervals=request.compute_regression_intervals,
                )
                exp_bundle, w_e = self._run_regression_model(
                    run_role="candidate_experimental",
                    features=candidate_features,
                    train_df=resolved_train,
                    val_df=resolved_val,
                    n_splits=stored_workflow.request.n_splits,
                    random_seed=stored_workflow.request.random_seed,
                    use_frozen_hyperparams=request.use_frozen_model_hyperparams,
                    compute_intervals=request.compute_regression_intervals,
                )

            warnings.extend(w_b)
            warnings.extend(w_e)

            decision, deltas, rationale, recommendation = self._decide_comparison(
                target_module=target_module,
                baseline=base_bundle,
                experimental=exp_bundle,
                validation_rows=val_res.validation_rows,
            )
            return CandidateExperimentResult(
                experiment_id=experiment_id,
                workflow_id=stored_workflow.workflow_id,
                target_module=target_module,
                target_horizon_days=horizon_days,
                task_type=task_type,
                model_family=model_family,
                authorization=authorization,
                candidate_metadata=cand_meta,
                baseline_results=base_bundle,
                experimental_results=exp_bundle,
                metric_deltas=deltas,
                feature_reduction=feature_reduction,
                decision=decision,
                decision_rationale=rationale,
                recommendation=recommendation,
                dataset_provenance=dataset_provenance,
                warnings=warnings,
                errors=[],
                duration_seconds=round(time.perf_counter() - t_start, 4),
                created_at_utc=created_at,
                completed_at_utc=datetime.now(UTC),
            )
        except Exception as exc:
            err_msg = f"Experimental evaluation failed: {exc}"
            errors.append(err_msg)
            return CandidateExperimentResult(
                experiment_id=experiment_id,
                workflow_id=stored_workflow.workflow_id,
                target_module=target_module,
                target_horizon_days=horizon_days,
                task_type=task_type,
                model_family=model_family,
                authorization=authorization,
                candidate_metadata=cand_meta,
                baseline_results=None,
                experimental_results=None,
                metric_deltas={},
                feature_reduction=feature_reduction,
                decision=ExperimentDecision.EXPERIMENT_FAILED,
                decision_rationale=err_msg,
                recommendation="Experimental execution failed; frozen baseline remains active and unaffected.",
                dataset_provenance={"locked_test_accessed": False},
                warnings=warnings,
                errors=errors,
                duration_seconds=round(time.perf_counter() - t_start, 4),
                created_at_utc=created_at,
                completed_at_utc=datetime.now(UTC),
            )

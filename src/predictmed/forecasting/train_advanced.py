"""Module 13.4 advanced nonlinear eGFR forecasting training, CV tuning & selection."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.model_selection import GroupKFold

from predictmed.forecasting.advanced_models import (
    build_regressor_instance,
    make_advanced_pipeline,
)
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    build_forecasting_preprocessor,
    prepare_forecast_feature_frame,
)
from predictmed.forecasting.config import (
    DATASET_VERSION,
    DEFAULT_FORECASTING_OUT_DIR,
    FORECASTING_MODEL_FEATURES,
    MODULE_13_SPLIT_SEED,
    SUPPORTED_HORIZONS,
)
from predictmed.forecasting.evaluation_baselines import (
    DIRECTION_STABILITY_BANDS,
    compute_regression_metrics,
    evaluate_predictions_comprehensive,
    write_pred_vs_obs_svg,
    write_stage_mae_comparison_svg,
)
from predictmed.forecasting.quality import (
    sha256_file,
    verify_module11_locked_checksums,
)
from predictmed.forecasting.train_baselines import (
    CV_FOLDS,
    DEFAULT_M13_DOCS_DIR,
    DEFAULT_M13_MODELS_DIR,
    DEFAULT_M13_PLOTS_DIR,
)


DEFAULT_M13_ADVANCED_MODELS_DIR = Path("models/module13/step4_advanced")
BASELINE_MODELS_ORDER: tuple[str, ...] = (
    "persistence",
    "linear_trend",
    "ridge",
    "elastic_net",
)
ADVANCED_MODELS_ORDER: tuple[str, ...] = (
    "random_forest",
    "hist_gradient_boosting",
    "xgboost",
)


def controlled_advanced_param_grids() -> dict[str, list[dict[str, Any]]]:
    """Compact, regularization-balanced hyperparameter grids for RF, HGBR, and XGBoost."""
    return {
        "random_forest": [
            {
                "target_mode": "direct",
                "sample_weight_mode": "patient_balanced",
                "n_estimators": 200,
                "max_depth": 12,
                "min_samples_leaf": 10,
                "max_features": 0.6,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "n_estimators": 200,
                "max_depth": 8,
                "min_samples_leaf": 15,
                "max_features": 0.6,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "n_estimators": 200,
                "max_depth": 12,
                "min_samples_leaf": 10,
                "max_features": 0.6,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "uniform",
                "n_estimators": 200,
                "max_depth": 10,
                "min_samples_leaf": 10,
                "max_features": 0.6,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "n_estimators": 250,
                "max_depth": 14,
                "min_samples_leaf": 5,
                "max_features": "sqrt",
            },
        ],
        "hist_gradient_boosting": [
            {
                "target_mode": "direct",
                "sample_weight_mode": "patient_balanced",
                "loss": "squared_error",
                "learning_rate": 0.05,
                "max_iter": 250,
                "max_leaf_nodes": 31,
                "min_samples_leaf": 20,
                "l2_regularization": 1.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "loss": "squared_error",
                "learning_rate": 0.05,
                "max_iter": 250,
                "max_leaf_nodes": 31,
                "min_samples_leaf": 20,
                "l2_regularization": 1.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "loss": "absolute_error",
                "learning_rate": 0.05,
                "max_iter": 300,
                "max_leaf_nodes": 31,
                "min_samples_leaf": 20,
                "l2_regularization": 1.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "loss": "absolute_error",
                "learning_rate": 0.03,
                "max_iter": 350,
                "max_leaf_nodes": 15,
                "min_samples_leaf": 30,
                "l2_regularization": 5.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "uniform",
                "loss": "absolute_error",
                "learning_rate": 0.05,
                "max_iter": 300,
                "max_leaf_nodes": 31,
                "min_samples_leaf": 20,
                "l2_regularization": 1.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "uniform",
                "loss": "squared_error",
                "learning_rate": 0.03,
                "max_iter": 300,
                "max_leaf_nodes": 15,
                "min_samples_leaf": 30,
                "l2_regularization": 5.0,
            },
        ],
        "xgboost": [
            {
                "target_mode": "direct",
                "sample_weight_mode": "patient_balanced",
                "objective": "reg:squarederror",
                "n_estimators": 250,
                "max_depth": 4,
                "learning_rate": 0.05,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 10,
                "reg_lambda": 5.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "objective": "reg:squarederror",
                "n_estimators": 250,
                "max_depth": 4,
                "learning_rate": 0.05,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 10,
                "reg_lambda": 5.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "objective": "reg:absoluteerror",
                "n_estimators": 300,
                "max_depth": 4,
                "learning_rate": 0.05,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 10,
                "reg_lambda": 5.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "patient_balanced",
                "objective": "reg:absoluteerror",
                "n_estimators": 350,
                "max_depth": 3,
                "learning_rate": 0.03,
                "subsample": 0.85,
                "colsample_bytree": 0.75,
                "min_child_weight": 15,
                "reg_lambda": 10.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "uniform",
                "objective": "reg:absoluteerror",
                "n_estimators": 300,
                "max_depth": 5,
                "learning_rate": 0.03,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 10,
                "reg_lambda": 5.0,
            },
            {
                "target_mode": "residual_delta",
                "sample_weight_mode": "uniform",
                "objective": "reg:squarederror",
                "n_estimators": 300,
                "max_depth": 3,
                "learning_rate": 0.05,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 15,
                "reg_lambda": 10.0,
            },
        ],
    }


def _extract_top_feature_importances(
    model: Any,
    model_name: str,
    X_val: pd.DataFrame,
    y_val: np.ndarray,
    top_k: int = 15,
) -> list[dict[str, Any]]:
    inner = model.pipeline
    pre = inner.named_steps["preprocessor"]
    reg = inner.named_steps["regressor"]
    if model_name in ("random_forest", "xgboost"):
        names = list(pre.get_feature_names_out())
        imps = np.asarray(reg.feature_importances_, dtype=np.float64)
        order = np.argsort(imps)[::-1][:top_k]
        return [
            {"feature": str(names[i]), "importance": round(float(imps[i]), 6), "method": "gain_or_gini"}
            for i in order
        ]
    # HistGradientBoosting uses permutation importance on input columns (raw 67 causal features)
    n_sub = min(1500, len(X_val))
    perm = permutation_importance(
        model,
        X_val.iloc[:n_sub],
        y_val[:n_sub],
        scoring="neg_mean_absolute_error",
        n_repeats=3,
        random_state=MODULE_13_SPLIT_SEED,
        n_jobs=2,
    )
    cols = list(X_val.columns)
    order = np.argsort(perm.importances_mean)[::-1][:top_k]
    return [
        {
            "feature": str(cols[i]),
            "importance": round(float(perm.importances_mean[i]), 6),
            "method": "validation_permutation_mae",
        }
        for i in order
    ]


def _select_best_model_against_ridge(
    all_val_evals: dict[str, dict[str, Any]],
    *,
    advanced_names: tuple[str, ...] = ADVANCED_MODELS_ORDER,
) -> dict[str, Any]:
    """Select an advanced model over Ridge ONLY on reliable patient-balanced gains.

    Prioritizes:
      1. Patient-balanced MAE strictly better than Ridge (> 0.015 improvement)
      2. Patient-balanced RMSE not materially worse than Ridge (<= Ridge RMSE + 0.02)
      3. Consistency across G1-G2, G3a-G3b, G4-G5 (no band degrades > +0.15 MAE vs Ridge)
      4. Low bias & outlier stability (|bias| <= 0.75 and P95 <= Ridge P95 + 0.35)
    Otherwise honestly retains Ridge as selected model.
    """
    ridge = all_val_evals["ridge"]
    r_mae = float(ridge["overall"]["mae_patient_balanced"])
    r_rmse = float(ridge["overall"]["rmse_patient_balanced"])
    r_p95 = float(ridge["overall"]["p95_abs_error"])
    r_bands = ridge["by_egfr_range"]

    candidates: list[tuple[float, float, str, dict[str, Any]]] = []
    notes: list[str] = []

    for m_name in advanced_names:
        m = all_val_evals[m_name]
        m_mae = float(m["overall"]["mae_patient_balanced"])
        m_rmse = float(m["overall"]["rmse_patient_balanced"])
        m_p95 = float(m["overall"]["p95_abs_error"])
        m_bias = float(m["overall"]["bias_patient_balanced"])

        beats_mae = (r_mae - m_mae) > 0.015
        rmse_ok = m_rmse <= r_rmse + 0.02
        bias_ok = abs(m_bias) <= 0.75
        p95_ok = m_p95 <= r_p95 + 0.35

        band_deltas: dict[str, float] = {}
        bands_ok = True
        for b_key in ("G1-G2 (>=60)", "G3a-G3b (30-59)", "G4-G5 (<30)"):
            b_m = m["by_egfr_range"].get(b_key, {})
            b_r = r_bands.get(b_key, {})
            if b_m.get("count", 0) == 0 or b_r.get("count", 0) == 0:
                continue
            d = float(b_m["mae_patient_balanced"]) - float(b_r["mae_patient_balanced"])
            band_deltas[b_key] = round(d, 4)
            if d > 0.15:
                bands_ok = False

        if beats_mae and rmse_ok and bias_ok and p95_ok and bands_ok:
            candidates.append((m_mae, m_rmse, m_name, {"band_deltas_vs_ridge": band_deltas}))
        else:
            reasons: list[str] = []
            if not beats_mae:
                reasons.append(f"Pat-Bal MAE {m_mae:.4f} vs Ridge {r_mae:.4f}")
            if not rmse_ok:
                reasons.append(f"Pat-Bal RMSE {m_rmse:.4f} exceeds Ridge {r_rmse:.4f}")
            if not bands_ok:
                reasons.append(f"stage-band check failed vs Ridge: {band_deltas}")
            if not bias_ok:
                reasons.append(f"|bias| {abs(m_bias):.4f} > 0.75")
            if not p95_ok:
                reasons.append(f"P95 {m_p95:.4f} > Ridge P95 {r_p95:.4f} + 0.35")
            notes.append(f"{m_name}: not preferred over Ridge ({'; '.join(reasons)})")

    if candidates:
        candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, winner, extra = candidates[0]
        w_m = all_val_evals[winner]
        return {
            "selected_model": winner,
            "beats_ridge_reliably": True,
            "justification": (
                f"{winner} selected over Ridge: reduces patient-balanced validation MAE from "
                f"{r_mae:.4f} (Ridge) to {w_m['overall']['mae_patient_balanced']:.4f} and "
                f"patient-balanced RMSE from {r_rmse:.4f} to {w_m['overall']['rmse_patient_balanced']:.4f} "
                f"with consistent stage-band deltas vs Ridge ({extra['band_deltas_vs_ridge']})."
            ),
            "non_selected_notes": notes,
        }

    return {
        "selected_model": "ridge",
        "beats_ridge_reliably": False,
        "justification": (
            "Retaining Ridge baseline: no nonlinear candidate outperformed Ridge reliably on "
            "patient-balanced MAE/RMSE without stage-band degradation or outlier inflation."
        ),
        "non_selected_notes": notes,
    }


def _baseline_checksum_snapshot(baseline_h_dir: Path) -> dict[str, str]:
    files = (
        "persistence.joblib",
        "linear_trend.joblib",
        "ridge.joblib",
        "elastic_net.joblib",
        "model_metadata.json",
        "feature_manifest.json",
        "validation_evaluation_report.json",
    )
    return {f: sha256_file(baseline_h_dir / f) for f in files}


def train_and_evaluate_advanced_horizon(
    horizon_days: int,
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    baseline_models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
    advanced_models_dir: Path | str = DEFAULT_M13_ADVANCED_MODELS_DIR,
    plots_dir: Path | str = DEFAULT_M13_PLOTS_DIR,
    project_root: Path | str = Path("."),
    n_splits: int = CV_FOLDS,
    param_grids: dict[str, list[dict[str, Any]]] | None = None,
    generate_plots: bool = True,
    check_module11_locks: bool = True,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Train & tune RF, HGBR, and XGBoost on train.parquet and compare vs Module 13.3 baselines."""
    proj = Path(project_root)
    f_dir = Path(forecasting_dir)
    h_data_dir = f_dir / f"horizon_{horizon_days}d"
    h_base_dir = Path(baseline_models_dir) / f"horizon_{horizon_days}d"
    h_adv_dir = Path(advanced_models_dir) / f"horizon_{horizon_days}d"
    h_adv_dir.mkdir(parents=True, exist_ok=True)

    # 1. Verify sealed test.parquet & prior baseline/Module 11 locks BEFORE training
    manifest = json.loads((f_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))
    expected_test_sha = manifest["artifact_sha256"][f"horizon_{horizon_days}d/test.parquet"]
    test_path = h_data_dir / "test.parquet"
    test_sha_before = sha256_file(test_path)
    if test_sha_before != expected_test_sha:
        raise RuntimeError(f"Sealed test.parquet altered BEFORE training ({horizon_days}d)")
    base_hashes_before = _baseline_checksum_snapshot(h_base_dir)
    m11_locks = verify_module11_locked_checksums(proj) if check_module11_locks else {}

    # 2. Load strictly train & validation (never load test.parquet)
    train_df = pd.read_parquet(h_data_dir / "train.parquet")
    val_df = pd.read_parquet(h_data_dir / "validation.parquet")
    train_pids = set(train_df["patient_id"].unique())
    val_pids = set(val_df["patient_id"].unique())
    if train_pids & val_pids:
        raise ValueError(f"Train/val patient overlap in {horizon_days}d")

    X_train = prepare_forecast_feature_frame(train_df)
    y_train = train_df["target_egfr"].to_numpy(dtype=np.float64)
    w_train_pat = train_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    anchor_train = pd.to_numeric(X_train["latest_egfr"], errors="coerce").to_numpy(dtype=np.float64)
    groups_train = train_df["patient_id"].to_numpy()

    X_val = prepare_forecast_feature_frame(val_df)
    y_val = val_df["target_egfr"].to_numpy(dtype=np.float64)

    cv = GroupKFold(n_splits=n_splits)
    folds = list(cv.split(X_train, y_train, groups_train))
    for fold_idx, (tr_idx, va_idx) in enumerate(folds):
        if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
            raise AssertionError(f"Patient overlap in CV fold {fold_idx}")

    # Precompute fold-local tree preprocessing matrices ONCE per fold (strictly on tr_idx)
    fold_cache: list[
        tuple[
            np.ndarray,
            np.ndarray,
            np.ndarray,
            np.ndarray,
            np.ndarray,
            np.ndarray,
            np.ndarray,
            np.ndarray,
        ]
    ] = []
    for tr_idx, va_idx in folds:
        fold_pre = build_forecasting_preprocessor(scale_numeric=False)
        X_tr_f = fold_pre.fit_transform(X_train.iloc[tr_idx])
        X_va_f = fold_pre.transform(X_train.iloc[va_idx])
        va_fold_df = train_df.iloc[va_idx]
        fold_pat_w = (
            1.0
            / va_fold_df.groupby("patient_id")["patient_id"]
            .transform("count")
            .to_numpy(dtype=np.float64)
        )
        fold_cache.append(
            (
                X_tr_f,
                y_train[tr_idx],
                anchor_train[tr_idx],
                w_train_pat[tr_idx],
                X_va_f,
                y_train[va_idx],
                anchor_train[va_idx],
                fold_pat_w,
            )
        )

    # 3. Load frozen Module 13.3 baselines read-only for side-by-side validation comparison
    all_val_evals: dict[str, dict[str, Any]] = {}
    all_val_preds: dict[str, np.ndarray] = {}
    baseline_summaries: dict[str, Any] = {}
    base_val_rep = json.loads(
        (h_base_dir / "validation_evaluation_report.json").read_text(encoding="utf-8")
    )
    for b_name in BASELINE_MODELS_ORDER:
        b_est = joblib.load(h_base_dir / f"{b_name}.joblib")
        all_val_preds[b_name] = b_est.predict(X_val)
        all_val_evals[b_name] = base_val_rep["models"][b_name]["validation_evaluation"]
        baseline_summaries[b_name] = {
            "artifact_path": str(h_base_dir / f"{b_name}.joblib").replace("\\", "/"),
            "artifact_sha256": base_hashes_before[f"{b_name}.joblib"],
            "train_evaluation": base_val_rep["models"][b_name]["train_evaluation"],
            "validation_evaluation": all_val_evals[b_name],
        }

    # 4. Tune & fit RF, HGBR, and XGBoost on train.parquet
    grids = param_grids if param_grids is not None else controlled_advanced_param_grids()
    adv_reports: dict[str, Any] = {}
    search_results: dict[str, list[dict[str, Any]]] = {}

    for m_name in ADVANCED_MODELS_ORDER:
        candidates = grids[m_name]
        trials: list[dict[str, Any]] = []
        best_cv_mae = float("inf")
        best_params: dict[str, Any] = {}

        for params in candidates:
            fold_pat_maes: list[float] = []
            fold_visit_maes: list[float] = []
            t_mode = params["target_mode"]
            w_mode = params["sample_weight_mode"]

            for (
                X_tr_f,
                y_tr_f,
                anc_tr_f,
                sw_tr_f,
                X_va_f,
                y_va_f,
                anc_va_f,
                fold_pat_w,
            ) in fold_cache:
                reg = build_regressor_instance(m_name, params, random_state=MODULE_13_SPLIT_SEED)
                y_fit_f = (y_tr_f - anc_tr_f) if t_mode == "residual_delta" else y_tr_f
                sw = sw_tr_f if w_mode == "patient_balanced" else None
                reg.fit(X_tr_f, y_fit_f, sample_weight=sw)
                raw_pred = np.asarray(reg.predict(X_va_f), dtype=np.float64)
                pred_f = (anc_va_f + raw_pred) if t_mode == "residual_delta" else raw_pred
                pred_f = np.clip(pred_f, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)
                fm = compute_regression_metrics(y_va_f, pred_f, weights=fold_pat_w)
                fold_pat_maes.append(float(fm["mae_patient_balanced"]))
                fold_visit_maes.append(float(fm["mae_visit_weighted"]))

            mean_pat = float(np.mean(fold_pat_maes))
            mean_vis = float(np.mean(fold_visit_maes))
            trials.append(
                {
                    "params": params,
                    "cv_mae_patient_balanced_mean": round(mean_pat, 4),
                    "cv_mae_patient_balanced_std": round(float(np.std(fold_pat_maes)), 4),
                    "cv_mae_visit_weighted_mean": round(mean_vis, 4),
                    "fold_mae_patient_balanced": [round(v, 4) for v in fold_pat_maes],
                }
            )
            if mean_pat < best_cv_mae:
                best_cv_mae = mean_pat
                best_params = dict(params)

        search_results[m_name] = trials

        # Refit winning configuration on full train_df
        final_model = make_advanced_pipeline(
            m_name, best_params, random_state=MODULE_13_SPLIT_SEED
        )
        sw_full = w_train_pat if best_params["sample_weight_mode"] == "patient_balanced" else None
        final_model.fit(X_train, y_train, sample_weight=sw_full)

        tr_pred = final_model.predict(X_train)
        va_pred = final_model.predict(X_val)
        va_raw = final_model.predict_unclipped(X_val)
        oob_count = int(
            ((va_raw < EGFR_MIN_PLAUSIBLE) | (va_raw > EGFR_MAX_PLAUSIBLE)).sum()
        )

        artifact_path = h_adv_dir / f"{m_name}.joblib"
        joblib.dump(final_model, artifact_path)
        reloaded = joblib.load(artifact_path)
        if not np.allclose(va_pred[:64], reloaded.predict(X_val.iloc[:64]), atol=1e-12):
            raise RuntimeError(f"Reloaded artifact mismatch for {artifact_path}")

        tr_eval = evaluate_predictions_comprehensive(
            df=train_df, y_pred=tr_pred, horizon_days=horizon_days
        )
        va_eval = evaluate_predictions_comprehensive(
            df=val_df, y_pred=va_pred, horizon_days=horizon_days
        )
        all_val_evals[m_name] = va_eval
        all_val_preds[m_name] = va_pred

        adv_reports[m_name] = {
            "artifact_path": str(artifact_path).replace("\\", "/"),
            "artifact_sha256": sha256_file(artifact_path),
            "best_hyperparameters": best_params,
            "best_cv_mae_patient_balanced": round(best_cv_mae, 4),
            "top_feature_importances": _extract_top_feature_importances(
                final_model, m_name, X_val, y_val, top_k=15
            ),
            "cv_trials": trials,
            "train_evaluation": tr_eval,
            "validation_evaluation": va_eval,
            "train_val_mae_gap": round(
                float(va_eval["overall"]["mae_patient_balanced"])
                - float(tr_eval["overall"]["mae_patient_balanced"]),
                4,
            ),
            "unclipped_validation_out_of_bounds_count": oob_count,
        }

    # 5. Conservative selection vs Ridge
    selection_res = _select_best_model_against_ridge(all_val_evals)

    if generate_plots:
        p_dir = Path(plots_dir)
        plot_models_4 = {
            "ridge": all_val_preds["ridge"],
            "random_forest": all_val_preds["random_forest"],
            "hist_gradient_boosting": all_val_preds["hist_gradient_boosting"],
            "xgboost": all_val_preds["xgboost"],
        }
        write_pred_vs_obs_svg(
            y_true=y_val,
            preds_by_model=plot_models_4,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_advanced_pred_vs_obs.svg",
        )
        bar_evals = {
            "persistence": all_val_evals["persistence"],
            "ridge": all_val_evals["ridge"],
            "random_forest": all_val_evals["random_forest"],
            "hist_gradient_boosting": all_val_evals["hist_gradient_boosting"],
            "xgboost": all_val_evals["xgboost"],
        }
        write_stage_mae_comparison_svg(
            eval_by_model=bar_evals,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_advanced_comparison.svg",
        )

    # 6. Verify all seals & baseline artifacts remain completely untouched
    if sha256_file(test_path) != test_sha_before:
        raise RuntimeError(f"Sealed test.parquet altered after {horizon_days}d training")
    if _baseline_checksum_snapshot(h_base_dir) != base_hashes_before:
        raise RuntimeError(f"Module 13.3 baseline artifacts modified during {horizon_days}d training")
    if check_module11_locks:
        verify_module11_locked_checksums(proj)

    metadata = {
        "module": "Module 13.4 — Advanced eGFR Forecasting Models",
        "dataset_version": DATASET_VERSION,
        "horizon_days": horizon_days,
        "horizon_role": "PRIMARY" if horizon_days == 180 else "SECONDARY",
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "random_seed": MODULE_13_SPLIT_SEED,
        "cv_strategy": f"GroupKFold(n_splits={n_splits}, group=patient_id)",
        "primary_benchmark": "ridge (Module 13.3)",
        "reference_baseline": "persistence (Module 13.3)",
        "train_examples": int(len(train_df)),
        "train_patients": int(len(train_pids)),
        "validation_examples": int(len(val_df)),
        "validation_patients": int(len(val_pids)),
        "sealed_test_parquet_sha256": test_sha_before,
        "sealed_test_status": "SEALED_UNINSPECTED",
        "module11_locks_verified": m11_locks,
        "baseline_hashes_verified": base_hashes_before,
        "feature_count": len(FORECASTING_MODEL_FEATURES),
        "feature_names": list(FORECASTING_MODEL_FEATURES),
        "direction_stability_band_egfr": DIRECTION_STABILITY_BANDS[horizon_days],
        "selected_model": selection_res["selected_model"],
        "selection_summary": selection_res,
        "status": "SYNTHETIC_DATA_VALIDATION_ONLY",
        "clinical_validation_status": "NOT_CLINICALLY_VALIDATED",
        "deployment_status": "NOT_APPROVED_FOR_CLINICAL_USE",
    }

    (h_adv_dir / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    (h_adv_dir / "feature_manifest.json").write_text(
        json.dumps(
            {
                "horizon_days": horizon_days,
                "feature_count": len(FORECASTING_MODEL_FEATURES),
                "features": list(FORECASTING_MODEL_FEATURES),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (h_adv_dir / "hyperparameter_search_results.json").write_text(
        json.dumps(search_results, indent=2), encoding="utf-8"
    )
    (h_adv_dir / "validation_evaluation_report.json").write_text(
        json.dumps(
            {
                "metadata": metadata,
                "baselines_reference": baseline_summaries,
                "advanced_models": adv_reports,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    from predictmed.mlops.pipeline_tracking import track_module13_training

    mlflow_summary = track_module13_training(
        horizon_days=horizon_days,
        stage_label="module13_step4_advanced",
        metadata=metadata,
        model_reports=adv_reports,
        models_dir=h_adv_dir,
        plots_dir=Path(plots_dir) if generate_plots else None,
        plot_filenames=(
            f"horizon_{horizon_days}d_advanced_pred_vs_obs.svg",
            f"horizon_{horizon_days}d_advanced_comparison.svg",
        ),
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )

    return {
        "metadata": metadata,
        "baselines_reference": baseline_summaries,
        "advanced_models": adv_reports,
        "mlflow_tracking": mlflow_summary,
    }


def write_module13_4_summary_reports(
    results: dict[str, Any],
    *,
    docs_dir: Path | str = DEFAULT_M13_DOCS_DIR,
) -> dict[str, Any]:
    """Serialize module13_4_advanced_metrics.json and module13_4_advanced_comparison.csv."""
    out_docs = Path(docs_dir)
    out_docs.mkdir(parents=True, exist_ok=True)
    (out_docs / "module13_4_advanced_metrics.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8"
    )

    csv_rows: list[dict[str, Any]] = []
    full_order = BASELINE_MODELS_ORDER + ADVANCED_MODELS_ORDER
    for _, h_res in results.items():
        h_days = h_res["metadata"]["horizon_days"]
        selected_name = h_res["metadata"]["selected_model"]
        combined_models = {
            **h_res["baselines_reference"],
            **h_res["advanced_models"],
        }
        for m_name in full_order:
            m_res = combined_models[m_name]
            ov = m_res["validation_evaluation"]["overall"]
            da = m_res["validation_evaluation"]["direction_agreement"]
            rng = m_res["validation_evaluation"]["by_egfr_range"]
            tr_mae = m_res["train_evaluation"]["overall"]["mae_patient_balanced"]
            csv_rows.append(
                {
                    "horizon_days": h_days,
                    "horizon_role": h_res["metadata"]["horizon_role"],
                    "model": m_name,
                    "family": "baseline" if m_name in BASELINE_MODELS_ORDER else "advanced_nonlinear",
                    "selected": m_name == selected_name,
                    "val_examples": ov["count"],
                    "val_patients": ov["unique_patients"],
                    "train_mae_patient_balanced": tr_mae,
                    "mae_patient_balanced": ov["mae_patient_balanced"],
                    "rmse_patient_balanced": ov["rmse_patient_balanced"],
                    "r2_patient_balanced": ov["r2_patient_balanced"],
                    "mae_visit_weighted": ov["mae_visit_weighted"],
                    "rmse_visit_weighted": ov["rmse_visit_weighted"],
                    "r2_visit_weighted": ov["r2_visit_weighted"],
                    "bias_patient_balanced": ov["bias_patient_balanced"],
                    "median_abs_error": ov["median_abs_error"],
                    "p95_abs_error": ov["p95_abs_error"],
                    "max_abs_error": ov["max_abs_error"],
                    "abs_error_gt_10_count": ov["abs_error_gt_10_count"],
                    "abs_error_gt_20_count": ov["abs_error_gt_20_count"],
                    "mae_pat_g1_g2": rng["G1-G2 (>=60)"].get("mae_patient_balanced"),
                    "mae_pat_g3a_g3b": rng["G3a-G3b (30-59)"].get("mae_patient_balanced"),
                    "mae_pat_g4_g5": rng["G4-G5 (<30)"].get("mae_patient_balanced"),
                    "dir_acc_pat_balanced": da["accuracy_patient_balanced"],
                    "dir_macro_f1": da["macro_f1"],
                    "worsen_recall": da["per_class"]["worsening"]["recall"],
                }
            )
    pd.DataFrame(csv_rows).to_csv(
        out_docs / "module13_4_advanced_comparison.csv", index=False
    )
    return results


def run_step13_4_advanced_training(
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    baseline_models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
    advanced_models_dir: Path | str = DEFAULT_M13_ADVANCED_MODELS_DIR,
    docs_dir: Path | str = DEFAULT_M13_DOCS_DIR,
    plots_dir: Path | str = DEFAULT_M13_PLOTS_DIR,
    project_root: Path | str = Path("."),
    horizons: tuple[int, ...] = SUPPORTED_HORIZONS,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Train, validate, and compare RF, HGBR, and XGBoost against Module 13.3 baselines."""
    results: dict[str, Any] = {}
    for h in horizons:
        results[f"horizon_{h}d"] = train_and_evaluate_advanced_horizon(
            h,
            forecasting_dir=forecasting_dir,
            baseline_models_dir=baseline_models_dir,
            advanced_models_dir=advanced_models_dir,
            plots_dir=plots_dir,
            project_root=project_root,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )
    return write_module13_4_summary_reports(results, docs_dir=docs_dir)


if __name__ == "__main__":
    summary = run_step13_4_advanced_training()
    for h_key, h_res in summary.items():
        meta = h_res["metadata"]
        print(f"=== {h_key} ({meta['horizon_role']}) | Selected: {meta['selected_model']} ===")
        combined = {**h_res["baselines_reference"], **h_res["advanced_models"]}
        for m_name in BASELINE_MODELS_ORDER + ADVANCED_MODELS_ORDER:
            ov = combined[m_name]["validation_evaluation"]["overall"]
            da = combined[m_name]["validation_evaluation"]["direction_agreement"]
            print(
                f"  {m_name:23s} | Pat-MAE={ov['mae_patient_balanced']:.4f} Pat-RMSE={ov['rmse_patient_balanced']:.4f} "
                f"| Visit-MAE={ov['mae_visit_weighted']:.4f} P95={ov['p95_abs_error']:.2f} "
                f"Bias={ov['bias_patient_balanced']:+.3f} DirAcc={da['accuracy_patient_balanced']:.4f}"
            )

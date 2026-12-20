"""Module 13.3 baseline model training, CV tuning, validation comparison, and selection."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.model_selection import GroupKFold

from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    LinearTrendBaselineRegressor,
    PersistenceBaselineRegressor,
    build_forecasting_preprocessor,
    make_regularized_pipeline,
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


DEFAULT_M13_MODELS_DIR = Path("models/module13/step3_baselines")
DEFAULT_M13_DOCS_DIR = Path("docs/module13")
DEFAULT_M13_PLOTS_DIR = Path("docs/plots/module13")
CV_FOLDS = 5


def controlled_param_grids() -> dict[str, list[dict[str, Any]]]:
    """Controlled small hyperparameter grids for Ridge and ElasticNet baselines."""
    ridge_grid = [
        {"alpha": a, "sample_weight_mode": w}
        for w in ("patient_balanced", "uniform")
        for a in (0.1, 1.0, 10.0, 50.0, 200.0)
    ]
    enet_grid = [
        {"alpha": a, "l1_ratio": l1, "sample_weight_mode": w}
        for w in ("patient_balanced", "uniform")
        for a in (0.05, 0.25, 1.0, 5.0)
        for l1 in (0.2, 0.5, 0.8)
    ]
    return {"ridge": ridge_grid, "elastic_net": enet_grid}


def _extract_top_coefficients(model: Any, top_k: int = 20) -> list[dict[str, Any]]:
    inner_pipe = model.pipeline
    pre = inner_pipe.named_steps["preprocessor"]
    reg = inner_pipe.named_steps["regressor"]
    names = list(pre.get_feature_names_out())
    coefs = np.asarray(reg.coef_, dtype=np.float64)
    order = np.argsort(np.abs(coefs))[::-1][:top_k]
    return [
        {
            "feature": str(names[i]),
            "coefficient": round(float(coefs[i]), 6),
            "abs_coefficient": round(float(abs(coefs[i])), 6),
        }
        for i in order
    ]


def _select_best_baseline_conservatively(
    val_evals: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Select best baseline prioritizing patient-balanced MAE, cross-stage consistency, and outliers.

    A regularized or trend model is selected over persistence only if it strictly improves
    patient-balanced validation MAE by > 0.01 AND does not degrade any major CKD eGFR band
    (G1-G2, G3a-G3b, G4-G5) beyond persistence by more than 0.25 MAE, nor inflate P95/max outlier
    error dramatically.
    """
    persist = val_evals["persistence"]
    p_pat_mae = float(persist["overall"]["mae_patient_balanced"])
    p_pat_rmse = float(persist["overall"]["rmse_patient_balanced"])
    p_bands = persist["by_egfr_range"]
    p_p95 = float(persist["overall"]["p95_abs_error"])

    eligible_winners: list[tuple[float, str, dict[str, Any]]] = []
    honesty_notes: list[str] = []

    for m_name in ("elastic_net", "ridge", "linear_trend"):
        m = val_evals[m_name]
        m_mae = float(m["overall"]["mae_patient_balanced"])
        m_rmse = float(m["overall"]["rmse_patient_balanced"])
        m_p95 = float(m["overall"]["p95_abs_error"])

        improves_pat_mae = (p_pat_mae - m_mae) > 0.01
        improves_pat_rmse = m_rmse <= p_pat_rmse + 0.02

        band_checks: dict[str, float] = {}
        bands_ok = True
        for b_key in ("G1-G2 (>=60)", "G3a-G3b (30-59)", "G4-G5 (<30)"):
            b_m = m["by_egfr_range"].get(b_key, {})
            b_p = p_bands.get(b_key, {})
            if b_m.get("count", 0) == 0 or b_p.get("count", 0) == 0:
                continue
            diff = float(b_m["mae_patient_balanced"]) - float(b_p["mae_patient_balanced"])
            band_checks[b_key] = round(diff, 4)
            if diff > 0.25:
                bands_ok = False

        outlier_ok = m_p95 <= p_p95 + 0.50

        if improves_pat_mae and improves_pat_rmse and bands_ok and outlier_ok:
            eligible_winners.append((m_mae, m_name, {"delta_by_band": band_checks}))
        else:
            reasons: list[str] = []
            if not improves_pat_mae:
                reasons.append(
                    f"patient-balanced MAE {m_mae:.4f} does not beat persistence {p_pat_mae:.4f}"
                )
            if not improves_pat_rmse:
                reasons.append(
                    f"patient-balanced RMSE {m_rmse:.4f} exceeds persistence {p_pat_rmse:.4f}"
                )
            if not bands_ok:
                reasons.append(f"stage-band regression check failed: {band_checks}")
            if not outlier_ok:
                reasons.append(f"P95 abs error {m_p95:.4f} exceeds persistence {p_p95:.4f} + 0.50")
            honesty_notes.append(f"{m_name}: not selected over persistence ({'; '.join(reasons)})")

    if eligible_winners:
        eligible_winners.sort(key=lambda item: item[0])
        _, chosen, extra = eligible_winners[0]
        chosen_m = val_evals[chosen]
        return {
            "selected_model": chosen,
            "beats_persistence_reliably": True,
            "justification": (
                f"{chosen} selected cleanly: lowers patient-balanced validation MAE from "
                f"{p_pat_mae:.4f} (persistence) to {chosen_m['overall']['mae_patient_balanced']:.4f} "
                f"and patient-balanced RMSE from {p_pat_rmse:.4f} to "
                f"{chosen_m['overall']['rmse_patient_balanced']:.4f} without severe cross-stage "
                f"degradation ({extra['delta_by_band']})."
            ),
            "rejected_notes": honesty_notes,
        }

    return {
        "selected_model": "persistence",
        "beats_persistence_reliably": False,
        "justification": (
            "No candidate baseline reliably beat persistence across patient-balanced MAE/RMSE "
            "and CKD stage bands without regression/outlier trade-offs; retaining persistence "
            "as the conservative benchmark."
        ),
        "rejected_notes": honesty_notes,
    }


def train_and_evaluate_baseline_horizon(
    horizon_days: int,
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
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
    """Train and evaluate Module 13.3 baselines strictly on train + validation."""
    proj = Path(project_root)
    f_dir = Path(forecasting_dir)
    h_data_dir = f_dir / f"horizon_{horizon_days}d"

    manifest = json.loads((f_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))
    expected_test_sha = manifest["artifact_sha256"][f"horizon_{horizon_days}d/test.parquet"]
    test_path = h_data_dir / "test.parquet"
    test_sha_before = sha256_file(test_path)
    if test_sha_before != expected_test_sha:
        raise RuntimeError(
            f"Sealed test.parquet checksum mismatch BEFORE training for {horizon_days}d"
        )

    m11_locks_before = (
        verify_module11_locked_checksums(proj) if check_module11_locks else {}
    )

    # Strictly load ONLY train and validation partitions; never open test.parquet
    train_df = pd.read_parquet(h_data_dir / "train.parquet")
    val_df = pd.read_parquet(h_data_dir / "validation.parquet")

    train_pids = set(train_df["patient_id"].unique())
    val_pids = set(val_df["patient_id"].unique())
    if train_pids & val_pids:
        raise ValueError(
            f"Patient overlap between train and validation in {horizon_days}d: "
            f"{len(train_pids & val_pids)}"
        )

    X_train = prepare_forecast_feature_frame(train_df)
    y_train = train_df["target_egfr"].to_numpy(dtype=np.float64)
    w_train_pat = train_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    groups_train = train_df["patient_id"].to_numpy()

    X_val = prepare_forecast_feature_frame(val_df)
    y_val = val_df["target_egfr"].to_numpy(dtype=np.float64)

    cv = GroupKFold(n_splits=n_splits)
    folds = list(cv.split(X_train, y_train, groups_train))
    for fold_idx, (tr_idx, va_idx) in enumerate(folds):
        if set(groups_train[tr_idx]) & set(groups_train[va_idx]):
            raise AssertionError(f"Patient leakage detected inside CV fold {fold_idx}")

    h_models_dir = Path(models_dir) / f"horizon_{horizon_days}d"
    h_models_dir.mkdir(parents=True, exist_ok=True)

    fitted_models: dict[str, Any] = {}
    model_reports: dict[str, Any] = {}
    val_evals: dict[str, dict[str, Any]] = {}
    val_preds: dict[str, np.ndarray] = {}

    # 1 & 2. Deterministic Persistence & Linear Trend Baselines
    deterministic_specs = {
        "persistence": PersistenceBaselineRegressor(),
        "linear_trend": LinearTrendBaselineRegressor(horizon_days=horizon_days),
    }
    for m_name, est in deterministic_specs.items():
        est.fit(X_train, y_train)
        tr_pred = est.predict(X_train)
        va_pred = est.predict(X_val)

        artifact_path = h_models_dir / f"{m_name}.joblib"
        joblib.dump(est, artifact_path)
        reloaded = joblib.load(artifact_path)
        if not np.allclose(va_pred[:64], reloaded.predict(X_val.iloc[:64]), atol=1e-12):
            raise RuntimeError(f"Reloaded artifact mismatch for {artifact_path}")

        tr_eval = evaluate_predictions_comprehensive(
            df=train_df, y_pred=tr_pred, horizon_days=horizon_days
        )
        va_eval = evaluate_predictions_comprehensive(
            df=val_df, y_pred=va_pred, horizon_days=horizon_days
        )
        fitted_models[m_name] = est
        val_evals[m_name] = va_eval
        val_preds[m_name] = va_pred
        model_reports[m_name] = {
            "artifact_path": str(artifact_path).replace("\\", "/"),
            "artifact_sha256": sha256_file(artifact_path),
            "hyperparameters": {"horizon_days": horizon_days} if m_name == "linear_trend" else {},
            "cv_trials": [],
            "train_evaluation": tr_eval,
            "validation_evaluation": va_eval,
            "unclipped_validation_out_of_bounds_count": 0,
        }

    # 3 & 4. Ridge & Elastic Net (5-fold patient-grouped CV strictly inside train ONLY)
    # Fit fold-local preprocessor strictly on each fold's training rows once per fold.
    fold_cache: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for tr_idx, va_idx in folds:
        fold_pre = build_forecasting_preprocessor(scale_numeric=True)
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
            (X_tr_f, y_train[tr_idx], w_train_pat[tr_idx], X_va_f, y_train[va_idx], fold_pat_w)
        )

    grids = param_grids if param_grids is not None else controlled_param_grids()
    for m_name in ("ridge", "elastic_net"):
        candidates = grids[m_name]
        cv_trials: list[dict[str, Any]] = []
        best_cv_mae = float("inf")
        best_params: dict[str, Any] = {}

        for params in candidates:
            fold_pat_maes: list[float] = []
            fold_visit_maes: list[float] = []
            w_mode = params["sample_weight_mode"]

            for X_tr_f, y_tr_f, sw_tr_f, X_va_f, y_va_f, fold_pat_w in fold_cache:
                if m_name == "ridge":
                    reg = Ridge(
                        alpha=float(params["alpha"]),
                        solver="auto",
                        random_state=MODULE_13_SPLIT_SEED,
                    )
                else:
                    reg = ElasticNet(
                        alpha=float(params["alpha"]),
                        l1_ratio=float(params["l1_ratio"]),
                        max_iter=15000,
                        tol=5e-4,
                        random_state=MODULE_13_SPLIT_SEED,
                    )
                sw = sw_tr_f if w_mode == "patient_balanced" else None
                reg.fit(X_tr_f, y_tr_f, sample_weight=sw)
                va_fold_pred = np.clip(
                    np.asarray(reg.predict(X_va_f), dtype=np.float64),
                    EGFR_MIN_PLAUSIBLE,
                    EGFR_MAX_PLAUSIBLE,
                )
                fm = compute_regression_metrics(
                    y_va_f, va_fold_pred, weights=fold_pat_w
                )
                fold_pat_maes.append(float(fm["mae_patient_balanced"]))
                fold_visit_maes.append(float(fm["mae_visit_weighted"]))

            mean_pat_mae = float(np.mean(fold_pat_maes))
            mean_visit_mae = float(np.mean(fold_visit_maes))
            cv_trials.append(
                {
                    "params": params,
                    "cv_mae_patient_balanced_mean": round(mean_pat_mae, 4),
                    "cv_mae_patient_balanced_std": round(float(np.std(fold_pat_maes)), 4),
                    "cv_mae_visit_weighted_mean": round(mean_visit_mae, 4),
                    "fold_mae_patient_balanced": [round(v, 4) for v in fold_pat_maes],
                }
            )
            if mean_pat_mae < best_cv_mae:
                best_cv_mae = mean_pat_mae
                best_params = dict(params)

        # Refit winning configuration strictly on full train_df
        final_pipe = make_regularized_pipeline(
            m_name, best_params, random_state=MODULE_13_SPLIT_SEED
        )
        sw_full = w_train_pat if best_params["sample_weight_mode"] == "patient_balanced" else None
        final_pipe.fit(X_train, y_train, sample_weight=sw_full)

        tr_pred = final_pipe.predict(X_train)
        va_pred = final_pipe.predict(X_val)
        va_raw = final_pipe.predict_unclipped(X_val)
        oob_count = int(
            ((va_raw < EGFR_MIN_PLAUSIBLE) | (va_raw > EGFR_MAX_PLAUSIBLE)).sum()
        )

        artifact_path = h_models_dir / f"{m_name}.joblib"
        joblib.dump(final_pipe, artifact_path)
        reloaded = joblib.load(artifact_path)
        if not np.allclose(va_pred[:64], reloaded.predict(X_val.iloc[:64]), atol=1e-12):
            raise RuntimeError(f"Reloaded artifact mismatch for {artifact_path}")

        tr_eval = evaluate_predictions_comprehensive(
            df=train_df, y_pred=tr_pred, horizon_days=horizon_days
        )
        va_eval = evaluate_predictions_comprehensive(
            df=val_df, y_pred=va_pred, horizon_days=horizon_days
        )
        fitted_models[m_name] = final_pipe
        val_evals[m_name] = va_eval
        val_preds[m_name] = va_pred

        # Check transformed feature count & nonzero coefficients for ElasticNet sparsity diagnostics
        reg = final_pipe.pipeline.named_steps["regressor"]
        coefs = np.asarray(reg.coef_, dtype=np.float64)
        model_reports[m_name] = {
            "artifact_path": str(artifact_path).replace("\\", "/"),
            "artifact_sha256": sha256_file(artifact_path),
            "best_hyperparameters": best_params,
            "best_cv_mae_patient_balanced": round(best_cv_mae, 4),
            "transformed_feature_count": int(len(coefs)),
            "nonzero_coefficient_count": int((np.abs(coefs) > 1e-8).sum()),
            "top_coefficients": _extract_top_coefficients(final_pipe, top_k=20),
            "cv_trials": cv_trials,
            "train_evaluation": tr_eval,
            "validation_evaluation": va_eval,
            "unclipped_validation_out_of_bounds_count": oob_count,
        }

    selection_res = _select_best_baseline_conservatively(val_evals)

    if generate_plots:
        p_dir = Path(plots_dir)
        write_pred_vs_obs_svg(
            y_true=y_val,
            preds_by_model=val_preds,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_pred_vs_obs.svg",
        )
        write_stage_mae_comparison_svg(
            eval_by_model=val_evals,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_baseline_comparison.svg",
        )

    # Confirm locked files untouched
    test_sha_after = sha256_file(test_path)
    if test_sha_after != test_sha_before:
        raise RuntimeError(f"Sealed test.parquet altered during {horizon_days}d baseline training")
    if check_module11_locks:
        verify_module11_locked_checksums(proj)

    metadata = {
        "module": "Module 13.3 — Baseline eGFR Forecasting Models",
        "dataset_version": DATASET_VERSION,
        "horizon_days": horizon_days,
        "horizon_role": "PRIMARY" if horizon_days == 180 else "SECONDARY",
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "random_seed": MODULE_13_SPLIT_SEED,
        "cv_strategy": f"GroupKFold(n_splits={n_splits}, group=patient_id)",
        "split_manifest_reference": str(f_dir / "patient_split_manifest.json").replace("\\", "/"),
        "train_examples": int(len(train_df)),
        "train_patients": int(len(train_pids)),
        "validation_examples": int(len(val_df)),
        "validation_patients": int(len(val_pids)),
        "sealed_test_parquet_sha256": test_sha_after,
        "sealed_test_status": "SEALED_UNINSPECTED",
        "module11_locks_verified": m11_locks_before,
        "feature_count": len(FORECASTING_MODEL_FEATURES),
        "feature_names": list(FORECASTING_MODEL_FEATURES),
        "direction_stability_band_egfr": DIRECTION_STABILITY_BANDS[horizon_days],
        "selected_baseline_model": selection_res["selected_model"],
        "selection_summary": selection_res,
        "status": "SYNTHETIC_DATA_VALIDATION_ONLY",
        "clinical_validation_status": "NOT_CLINICALLY_VALIDATED",
        "deployment_status": "NOT_APPROVED_FOR_CLINICAL_USE",
    }
    (h_models_dir / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    (h_models_dir / "feature_manifest.json").write_text(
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
    (h_models_dir / "validation_evaluation_report.json").write_text(
        json.dumps({"metadata": metadata, "models": model_reports}, indent=2),
        encoding="utf-8",
    )

    from predictmed.mlops.pipeline_tracking import track_module13_training

    mlflow_summary = track_module13_training(
        horizon_days=horizon_days,
        stage_label="module13_step3_baselines",
        metadata=metadata,
        model_reports=model_reports,
        models_dir=h_models_dir,
        plots_dir=Path(plots_dir) if generate_plots else None,
        plot_filenames=(
            f"horizon_{horizon_days}d_pred_vs_obs.svg",
            f"horizon_{horizon_days}d_baseline_comparison.svg",
        ),
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )

    return {"metadata": metadata, "models": model_reports, "mlflow_tracking": mlflow_summary}


def run_step13_3_baseline_training(
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
    docs_dir: Path | str = DEFAULT_M13_DOCS_DIR,
    plots_dir: Path | str = DEFAULT_M13_PLOTS_DIR,
    project_root: Path | str = Path("."),
    horizons: tuple[int, ...] = SUPPORTED_HORIZONS,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Train, validate, and summarize Module 13.3 baseline models for 180d & 90d."""
    results: dict[str, Any] = {}
    for h in horizons:
        results[f"horizon_{h}d"] = train_and_evaluate_baseline_horizon(
            h,
            forecasting_dir=forecasting_dir,
            models_dir=models_dir,
            plots_dir=plots_dir,
            project_root=project_root,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )

    out_docs = Path(docs_dir)
    out_docs.mkdir(parents=True, exist_ok=True)
    report_json = out_docs / "module13_3_baseline_metrics.json"
    report_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Compact stage-wise & overall CSV comparison table
    csv_rows: list[dict[str, Any]] = []
    for h_key, h_res in results.items():
        h_days = h_res["metadata"]["horizon_days"]
        for m_name, m_res in h_res["models"].items():
            ov = m_res["validation_evaluation"]["overall"]
            da = m_res["validation_evaluation"]["direction_agreement"]
            rng = m_res["validation_evaluation"]["by_egfr_range"]
            csv_rows.append(
                {
                    "horizon_days": h_days,
                    "horizon_role": h_res["metadata"]["horizon_role"],
                    "model": m_name,
                    "selected": m_name == h_res["metadata"]["selected_baseline_model"],
                    "val_examples": ov["count"],
                    "val_patients": ov["unique_patients"],
                    "mae_patient_balanced": ov["mae_patient_balanced"],
                    "rmse_patient_balanced": ov["rmse_patient_balanced"],
                    "r2_patient_balanced": ov["r2_patient_balanced"],
                    "mae_visit_weighted": ov["mae_visit_weighted"],
                    "rmse_visit_weighted": ov["rmse_visit_weighted"],
                    "r2_visit_weighted": ov["r2_visit_weighted"],
                    "p95_abs_error": ov["p95_abs_error"],
                    "max_abs_error": ov["max_abs_error"],
                    "abs_err_gt_10_count": ov["abs_error_gt_10_count"],
                    "mae_pat_g1_g2": rng["G1-G2 (>=60)"].get("mae_patient_balanced"),
                    "mae_pat_g3a_g3b": rng["G3a-G3b (30-59)"].get("mae_patient_balanced"),
                    "mae_pat_g4_g5": rng["G4-G5 (<30)"].get("mae_patient_balanced"),
                    "dir_acc_pat_balanced": da["accuracy_patient_balanced"],
                    "dir_macro_f1": da["macro_f1"],
                }
            )
    pd.DataFrame(csv_rows).to_csv(
        out_docs / "module13_3_baseline_comparison.csv", index=False
    )
    return results


if __name__ == "__main__":
    summary = run_step13_3_baseline_training()
    for h_key, h_res in summary.items():
        meta = h_res["metadata"]
        print(f"=== {h_key} ({meta['horizon_role']}) | Selected: {meta['selected_baseline_model']} ===")
        for m_name, m_res in h_res["models"].items():
            ov = m_res["validation_evaluation"]["overall"]
            da = m_res["validation_evaluation"]["direction_agreement"]
            print(
                f"  {m_name:13s} | Pat-MAE={ov['mae_patient_balanced']:.4f} Pat-RMSE={ov['rmse_patient_balanced']:.4f} "
                f"| Visit-MAE={ov['mae_visit_weighted']:.4f} R2={ov['r2_patient_balanced']:.4f} "
                f"| P95={ov['p95_abs_error']:.2f} DirAcc={da['accuracy_patient_balanced']:.4f}"
            )

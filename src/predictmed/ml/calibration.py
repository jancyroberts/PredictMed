"""Step 11.3 leakage-safe probability calibration, SVG plots, and model selection."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from predictmed.ml.calibrators import (
    CalibratedModelPipeline,
    IdentityCalibrator,
    IsotonicCalibrator,
    PlattSigmoidCalibrator,
)
from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR
from predictmed.ml.metrics import compute_ece
from predictmed.ml.thresholds import select_operating_thresholds
from predictmed.ml.training import (
    CV_SPLITS,
    DEFAULT_MODELS_DIR,
    DEFAULT_STEP2_METRICS_PATH,
    RANDOM_SEED,
    _make_estimator,
    prepare_feature_frame,
)

DEFAULT_STEP3_METRICS_PATH = Path("docs/MODULE_11_STEP_3_CALIBRATION_METRICS.json")
DEFAULT_PLOTS_DIR = Path("docs/plots")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _probability_distribution_summary(probs: np.ndarray) -> dict[str, float]:
    p = np.asarray(probs, dtype=np.float64)
    return {
        "min": round(float(np.min(p)), 6),
        "p05": round(float(np.percentile(p, 5)), 6),
        "p25": round(float(np.percentile(p, 25)), 6),
        "median": round(float(np.median(p)), 6),
        "mean": round(float(np.mean(p)), 6),
        "p75": round(float(np.percentile(p, 75)), 6),
        "p90": round(float(np.percentile(p, 90)), 6),
        "p95": round(float(np.percentile(p, 95)), 6),
        "p99": round(float(np.percentile(p, 99)), 6),
        "max": round(float(np.max(p)), 6),
    }


def _evaluate_calibration_candidate(y_true: np.ndarray, probs: np.ndarray) -> dict[str, Any]:
    y_t = np.asarray(y_true, dtype=np.int64)
    p = np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)
    ece, bins = compute_ece(y_t, p, n_bins=10)
    return {
        "brier_score": round(float(brier_score_loss(y_t, p)), 6),
        "ece": ece,
        "pr_auc": round(float(average_precision_score(y_t, p)), 6),
        "roc_auc": round(float(roc_auc_score(y_t, p)), 6),
        "probability_distribution": _probability_distribution_summary(p),
        "calibration_bins": bins,
    }


def _generate_oof_train_probabilities(
    *,
    model_name: str,
    best_params: dict[str, Any],
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    groups_train: np.ndarray,
    n_splits: int = CV_SPLITS,
) -> np.ndarray:
    """Compute patient-grouped out-of-fold probabilities strictly within train."""
    n_pos = int((y_train == 1).sum())
    n_neg = int((y_train == 0).sum())
    scale_pos_weight = float(n_neg / n_pos)

    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_SEED)
    oof = np.full(len(y_train), np.nan, dtype=np.float64)
    for fold_idx, (tr_idx, va_idx) in enumerate(cv.split(X_train, y_train, groups_train)):
        overlap = set(groups_train[tr_idx]) & set(groups_train[va_idx])
        if overlap:
            raise AssertionError(f"Patient overlap in calibration OOF fold {fold_idx}: {len(overlap)}")
        pipe = _make_estimator(model_name, best_params, scale_pos_weight=scale_pos_weight)
        pipe.fit(X_train.iloc[tr_idx], y_train[tr_idx])
        oof[va_idx] = pipe.predict_proba(X_train.iloc[va_idx])[:, 1]
    if np.isnan(oof).any():
        raise RuntimeError("Missing out-of-fold predictions detected")
    return oof


def _choose_calibration_method(candidates: dict[str, dict[str, Any]]) -> str:
    """Select best calibration method on validation Brier/ECE without collapsing PR-AUC."""
    raw_pr = candidates["raw"]["pr_auc"]
    eligible = [
        name
        for name, metrics in candidates.items()
        if (raw_pr - metrics["pr_auc"]) <= 0.020
    ]
    if not eligible:
        eligible = list(candidates.keys())
    return min(
        eligible,
        key=lambda m: (
            candidates[m]["brier_score"],
            candidates[m]["ece"],
            0 if m == "platt" else (1 if m == "raw" else 2),
        ),
    )


def _write_reliability_svg(
    out_path: Path,
    *,
    horizon_days: int,
    model_results: dict[str, Any],
) -> None:
    """Render clean 3-panel vector reliability diagram (Raw vs Platt vs Isotonic)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    panel_w, panel_h = 280, 260
    pad_l, pad_r, pad_t, pad_b = 52, 20, 48, 44
    total_w = 3 * panel_w + 40
    total_h = panel_h + 70
    colors = {"raw": "#64748b", "platt": "#2563eb", "isotonic": "#16a34a"}

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{total_w/2}" y="24" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">PredictMed {horizon_days}-Day Validation Reliability Curves (OOF-Fitted Calibrators)</text>',
    ]

    plot_w = panel_w - pad_l - pad_r
    plot_h = panel_h - pad_t - pad_b

    for idx, model_name in enumerate(("logistic_regression", "random_forest", "xgboost")):
        m_res = model_results[model_name]
        ox = 20 + idx * panel_w
        oy = 42
        parts.append(
            f'<text x="{ox + pad_l + plot_w/2}" y="{oy + 18}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{model_name.replace("_", " ").title()} (sel: {m_res["selected_calibration"]})</text>'
        )
        gx0, gy0 = ox + pad_l, oy + pad_t
        gx1, gy1 = gx0 + plot_w, gy0 + plot_h
        parts.append(f'<rect x="{gx0}" y="{gy0}" width="{plot_w}" height="{plot_h}" fill="#f8fafc" stroke="#cbd5e1"/>')
        parts.append(f'<line x1="{gx0}" y1="{gy1}" x2="{gx1}" y2="{gy0}" stroke="#94a3b8" stroke-dasharray="4,4"/>')

        for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
            tx = gx0 + tick * plot_w
            ty = gy1 - tick * plot_h
            parts.append(f'<text x="{tx}" y="{gy1 + 14}" text-anchor="middle" font-size="9" fill="#475569">{tick:.2f}</text>')
            parts.append(f'<text x="{gx0 - 6}" y="{ty + 3}" text-anchor="end" font-size="9" fill="#475569">{tick:.2f}</text>')

        parts.append(f'<text x="{gx0 + plot_w/2}" y="{gy1 + 30}" text-anchor="middle" font-size="10" fill="#334155">Mean Predicted Probability</text>')
        parts.append(f'<text x="{ox + 14}" y="{gy0 + plot_h/2}" text-anchor="middle" font-size="10" fill="#334155" transform="rotate(-90 {ox + 14} {gy0 + plot_h/2})">Observed Positive Rate</text>')

        for method_idx, method in enumerate(("raw", "platt", "isotonic")):
            bins = m_res["methods"][method]["calibration_bins"]
            pts = [
                (
                    gx0 + b["mean_prob"] * plot_w,
                    gy1 - b["empirical_rate"] * plot_h,
                )
                for b in bins
                if b["count"] > 0 and b["mean_prob"] is not None
            ]
            if len(pts) >= 2:
                pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
                parts.append(f'<polyline fill="none" stroke="{colors[method]}" stroke-width="2" points="{pts_str}"/>')
            for px, py in pts:
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{colors[method]}"/>')

    # Legend at bottom
    ly = total_h - 14
    lx = total_w / 2 - 140
    for idx, method in enumerate(("raw", "platt", "isotonic")):
        cx = lx + idx * 105
        parts.append(f'<line x1="{cx}" y1="{ly - 4}" x2="{cx + 18}" y2="{ly - 4}" stroke="{colors[method]}" stroke-width="2.5"/>')
        parts.append(f'<text x="{cx + 24}" y="{ly}" font-size="11" fill="#1e293b">{method.title()}</text>')

    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_prob_dist_svg(
    out_path: Path,
    *,
    horizon_days: int,
    probs_by_model: dict[str, dict[str, np.ndarray]],
    selected_methods: dict[str, str],
) -> None:
    """Render 3-panel histogram comparing raw vs selected calibrated validation probabilities."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    panel_w, panel_h = 280, 220
    pad_l, pad_r, pad_t, pad_b = 52, 20, 44, 42
    total_w = 3 * panel_w + 40
    total_h = panel_h + 62
    edges = np.linspace(0.0, 1.0, 11)

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{total_w/2}" y="22" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">PredictMed {horizon_days}-Day Validation Probability Distributions (Raw vs. Calibrated)</text>',
    ]
    plot_w = panel_w - pad_l - pad_r
    plot_h = panel_h - pad_t - pad_b

    for idx, model_name in enumerate(("logistic_regression", "random_forest", "xgboost")):
        sel = selected_methods[model_name]
        raw_h, _ = np.histogram(probs_by_model[model_name]["raw"], bins=edges)
        cal_h, _ = np.histogram(probs_by_model[model_name][sel], bins=edges)
        raw_pct = raw_h / max(1, raw_h.sum())
        cal_pct = cal_h / max(1, cal_h.sum())
        max_pct = max(0.05, float(max(raw_pct.max(), cal_pct.max())) * 1.1)

        ox = 20 + idx * panel_w
        oy = 36
        gx0, gy0 = ox + pad_l, oy + pad_t
        gx1, gy1 = gx0 + plot_w, gy0 + plot_h
        parts.append(
            f'<text x="{gx0 + plot_w/2}" y="{oy + 18}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{model_name.replace("_", " ").title()} ({sel})</text>'
        )
        parts.append(f'<rect x="{gx0}" y="{gy0}" width="{plot_w}" height="{plot_h}" fill="#f8fafc" stroke="#cbd5e1"/>')
        bin_w = plot_w / 10.0
        for b in range(10):
            bx = gx0 + b * bin_w
            rh = (raw_pct[b] / max_pct) * plot_h
            ch = (cal_pct[b] / max_pct) * plot_h
            parts.append(f'<rect x="{bx + 1:.1f}" y="{gy1 - rh:.1f}" width="{bin_w*0.42:.1f}" height="{rh:.1f}" fill="#94a3b8" opacity="0.75"/>')
            parts.append(f'<rect x="{bx + bin_w*0.46:.1f}" y="{gy1 - ch:.1f}" width="{bin_w*0.42:.1f}" height="{ch:.1f}" fill="#2563eb" opacity="0.85"/>')

        for tick in (0.0, 0.5, 1.0):
            parts.append(f'<text x="{gx0 + tick * plot_w}" y="{gy1 + 14}" text-anchor="middle" font-size="9" fill="#475569">{tick:.1f}</text>')
        parts.append(f'<text x="{gx0 - 5}" y="{gy0 + 8}" text-anchor="end" font-size="9" fill="#475569">{max_pct*100:.0f}%</text>')
        parts.append(f'<text x="{gx0 - 5}" y="{gy1}" text-anchor="end" font-size="9" fill="#475569">0%</text>')
        parts.append(f'<text x="{gx0 + plot_w/2}" y="{gy1 + 29}" text-anchor="middle" font-size="10" fill="#334155">Predicted Probability Bin</text>')

    ly = total_h - 12
    parts.append(f'<rect x="{total_w/2 - 120}" y="{ly - 10}" width="12" height="10" fill="#94a3b8" opacity="0.75"/>')
    parts.append(f'<text x="{total_w/2 - 104}" y="{ly}" font-size="11" fill="#1e293b">Raw</text>')
    parts.append(f'<rect x="{total_w/2 + 10}" y="{ly - 10}" width="12" height="10" fill="#2563eb" opacity="0.85"/>')
    parts.append(f'<text x="{total_w/2 + 26}" y="{ly}" font-size="11" fill="#1e293b">Selected Calibrated</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def calibrate_and_select_horizon(
    horizon_days: int,
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    step2_metrics_path: Path | str = DEFAULT_STEP2_METRICS_PATH,
    plots_dir: Path | str = DEFAULT_PLOTS_DIR,
    n_splits: int = CV_SPLITS,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Run leakage-safe OOF calibration and validation threshold selection for one horizon."""
    h_key = f"{horizon_days}d"
    h_data_dir = Path(ml_datasets_dir) / f"horizon_{horizon_days}d"
    h_models_dir = Path(models_dir) / f"horizon_{horizon_days}d"

    manifest = json.loads((h_data_dir / "dataset_manifest.json").read_text(encoding="utf-8"))
    test_path = h_data_dir / "test.parquet"
    test_sha_before = _sha256_file(test_path)
    if test_sha_before != manifest["splits"]["test"]["sha256"]:
        raise RuntimeError(f"Locked test.parquet SHA-256 mismatch before calibration ({h_key})")

    step2_metrics = json.loads(Path(step2_metrics_path).read_text(encoding="utf-8"))[h_key]
    train_df = pd.read_parquet(h_data_dir / "train.parquet")
    val_df = pd.read_parquet(h_data_dir / "validation.parquet")

    X_train = prepare_feature_frame(train_df)
    y_train = train_df["label"].to_numpy(dtype=np.int64)
    groups_train = train_df["patient_id"].to_numpy()
    X_val = prepare_feature_frame(val_df)
    y_val = val_df["label"].to_numpy(dtype=np.int64)

    model_results: dict[str, Any] = {}
    val_probs_store: dict[str, dict[str, np.ndarray]] = {}
    selected_methods: dict[str, str] = {}
    thresholds_payload: dict[str, Any] = {}

    for model_name in ("logistic_regression", "random_forest", "xgboost"):
        base_path = h_models_dir / f"{model_name}.joblib"
        base_pipe = joblib.load(base_path)
        best_params = step2_metrics["models"][model_name]["best_params"]

        oof_train_probs = _generate_oof_train_probabilities(
            model_name=model_name,
            best_params=best_params,
            X_train=X_train,
            y_train=y_train,
            groups_train=groups_train,
            n_splits=n_splits,
        )
        raw_val_probs = base_pipe.predict_proba(X_val)[:, 1]

        calibrators: dict[str, IdentityCalibrator | PlattSigmoidCalibrator | IsotonicCalibrator] = {
            "raw": IdentityCalibrator().fit(oof_train_probs, y_train),
            "platt": PlattSigmoidCalibrator().fit(oof_train_probs, y_train),
            "isotonic": IsotonicCalibrator().fit(oof_train_probs, y_train),
        }

        method_metrics: dict[str, Any] = {}
        val_probs_store[model_name] = {}
        for method_name, cal in calibrators.items():
            cal_val_probs = cal.predict(raw_val_probs)
            val_probs_store[model_name][method_name] = cal_val_probs
            method_metrics[method_name] = _evaluate_calibration_candidate(y_val, cal_val_probs)

        best_method = _choose_calibration_method(method_metrics)
        selected_methods[model_name] = best_method
        chosen_probs = val_probs_store[model_name][best_method]

        # Wrap frozen Step 11.2 model + train-OOF calibrator (base model preserved untouched!)
        calibrated_artifact = CalibratedModelPipeline(
            base_pipeline=base_pipe,
            calibrator=calibrators[best_method],
            horizon_days=horizon_days,
            model_name=model_name,
            calibration_method=best_method,
        )
        cal_art_path = h_models_dir / f"calibrated_{model_name}.joblib"
        joblib.dump(calibrated_artifact, cal_art_path)

        reloaded = joblib.load(cal_art_path)
        reloaded_probs = reloaded.predict_proba(X_val.iloc[:32])[:, 1]
        if not np.allclose(chosen_probs[:32], reloaded_probs, atol=1e-12):
            raise RuntimeError(f"Calibrated artifact reload mismatch for {cal_art_path}")

        thresh_info = select_operating_thresholds(y_val, chosen_probs, min_screening_recall=0.80)
        thresholds_payload[model_name] = {
            "calibration_method": best_method,
            **thresh_info,
        }

        model_results[model_name] = {
            "base_artifact_path": str(base_path),
            "calibrated_artifact_path": str(cal_art_path),
            "oof_calibration_source": f"5-fold StratifiedGroupKFold on train ({len(y_train)} rows, {int(y_train.sum())} positives)",
            "selected_calibration": best_method,
            "methods": method_metrics,
            "thresholds": thresh_info,
        }

    # Select final candidate champion per horizon balancing PR-AUC and calibrated Brier/ECE
    best_model = max(
        model_results,
        key=lambda m: (
            model_results[m]["methods"][selected_methods[m]]["pr_auc"],
            -model_results[m]["methods"][selected_methods[m]]["brier_score"],
        ),
    )

    p_dir = Path(plots_dir)
    rel_plot = p_dir / f"horizon_{horizon_days}d_reliability.svg"
    dist_plot = p_dir / f"horizon_{horizon_days}d_prob_dist.svg"
    _write_reliability_svg(rel_plot, horizon_days=horizon_days, model_results=model_results)
    _write_prob_dist_svg(
        dist_plot,
        horizon_days=horizon_days,
        probs_by_model=val_probs_store,
        selected_methods=selected_methods,
    )

    test_sha_after = _sha256_file(test_path)
    if test_sha_after != test_sha_before:
        raise RuntimeError(f"Locked test.parquet modified during {h_key} calibration")

    cal_config = {
        "horizon_days": horizon_days,
        "random_seed": RANDOM_SEED,
        "calibration_fit_strategy": f"{n_splits}-fold patient-grouped out-of-fold probabilities on train.parquet only",
        "calibration_selection_split": "validation.parquet",
        "selected_final_model": best_model,
        "selected_calibration_per_model": selected_methods,
        "reliability_plot": str(rel_plot),
        "probability_distribution_plot": str(dist_plot),
        "test_parquet_sha256_locked": test_sha_after,
    }
    (h_models_dir / "calibration_config.json").write_text(
        json.dumps(cal_config, indent=2), encoding="utf-8"
    )
    (h_models_dir / "thresholds.json").write_text(
        json.dumps(thresholds_payload, indent=2), encoding="utf-8"
    )

    from predictmed.mlops.pipeline_tracking import track_module11_calibration

    mlflow_summary = track_module11_calibration(
        horizon_days=horizon_days,
        cal_config=cal_config,
        model_results=model_results,
        selected_final_model=best_model,
        models_dir=h_models_dir,
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )

    return {
        "config": cal_config,
        "models": model_results,
        "selected_final_model": best_model,
        "mlflow_tracking": mlflow_summary,
    }


def run_step11_3_calibration_and_thresholds(
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    step2_metrics_path: Path | str = DEFAULT_STEP2_METRICS_PATH,
    metrics_out_path: Path | str = DEFAULT_STEP3_METRICS_PATH,
    plots_dir: Path | str = DEFAULT_PLOTS_DIR,
    horizons: tuple[int, ...] = (90, 180),
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Run Step 11.3 calibration and threshold selection across 90d and 180d horizons."""
    results: dict[str, Any] = {}
    for h in horizons:
        results[f"{h}d"] = calibrate_and_select_horizon(
            h,
            ml_datasets_dir=ml_datasets_dir,
            models_dir=models_dir,
            step2_metrics_path=step2_metrics_path,
            plots_dir=plots_dir,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )

    out_path = Path(metrics_out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    summary = run_step11_3_calibration_and_thresholds()
    for hk, hr in summary.items():
        print(f"=== Horizon {hk} (Selected: {hr['selected_final_model']}) ===")
        for mn, mr in hr["models"].items():
            sel = mr["selected_calibration"]
            raw_m = mr["methods"]["raw"]
            cal_m = mr["methods"][sel]
            th_f1 = mr["thresholds"]["max_f1"]
            th_80 = mr["thresholds"]["high_sensitivity_screening"]
            print(
                f"  {mn:20s} | cal={sel:8s} | Brier {raw_m['brier_score']:.4f}->{cal_m['brier_score']:.4f} "
                f"ECE {raw_m['ece']:.4f}->{cal_m['ece']:.4f} PR-AUC {cal_m['pr_auc']:.4f} | "
                f"F1*={th_f1['f1']:.4f}@{th_f1['threshold']:.3f} | Scr80 P={th_80['precision']:.4f} R={th_80['recall']:.4f}@{th_80['threshold']:.3f}"
            )

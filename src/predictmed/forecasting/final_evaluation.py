"""Module 13.5 one-time locked test evaluation, uncertainty calibration, and reliability audit."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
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
    compute_direction_agreement,
    compute_regression_metrics,
    evaluate_predictions_comprehensive,
    write_pred_vs_obs_svg,
)
from predictmed.forecasting.quality import (
    sha256_file,
    verify_module11_locked_checksums,
)
from predictmed.forecasting.train_advanced import (
    DEFAULT_M13_ADVANCED_MODELS_DIR,
    _baseline_checksum_snapshot,
)
from predictmed.forecasting.train_baselines import (
    DEFAULT_M13_DOCS_DIR,
    DEFAULT_M13_MODELS_DIR,
    DEFAULT_M13_PLOTS_DIR,
)
from predictmed.forecasting.uncertainty import (
    STAGE_BAND_NAMES,
    assign_stage_band,
    evaluate_prediction_intervals,
    fit_conformal_calibrator,
    generate_training_oof_predictions,
)
from predictmed.ml.patient_features import pseudonymize_patient_id


DEFAULT_M13_FINAL_EVAL_DIR = Path("models/module13/step5_final_evaluation")
PRIMARY_CONFORMAL_STRATEGY = "mondrian_patient_weighted_marginal"
SECONDARY_CONFORMAL_STRATEGY = "mondrian_patient_max_simultaneous"
EXPECTED_TEST_SHA256: dict[int, str] = {
    180: "d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340",
    90: "886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385",
}


def patient_cluster_bootstrap_metrics(
    *,
    df: pd.DataFrame,
    y_pred: np.ndarray,
    horizon_days: int,
    n_boot: int = 1000,
    seed: int = MODULE_13_SPLIT_SEED,
) -> dict[str, dict[str, float]]:
    """Compute 95% CIs by resampling unique patient clusters with replacement."""
    rng = np.random.default_rng(seed)
    y_true = df["target_egfr"].to_numpy(dtype=np.float64)
    latest = df["latest_egfr"].to_numpy(dtype=np.float64)
    band = DIRECTION_STABILITY_BANDS[horizon_days]

    abs_err = np.abs(y_pred - y_true)
    sq_err = (y_pred - y_true) ** 2
    true_cls = np.where(
        (y_true - latest) < -band,
        "w",
        np.where((y_true - latest) > band, "i", "s"),
    )
    pred_cls = np.where(
        (y_pred - latest) < -band,
        "w",
        np.where((y_pred - latest) > band, "i", "s"),
    )
    dir_match = (true_cls == pred_cls).astype(np.float64)

    # Pre-aggregate sufficient statistics per unique patient for fast exact bootstrap
    pats, pat_inv = np.unique(df["patient_id"].to_numpy(), return_inverse=True)
    n_pats = len(pats)
    pat_counts = np.bincount(pat_inv).astype(np.float64)
    pat_sum_abs = np.bincount(pat_inv, weights=abs_err)
    pat_sum_sq = np.bincount(pat_inv, weights=sq_err)
    pat_sum_y = np.bincount(pat_inv, weights=y_true)
    pat_sum_y2 = np.bincount(pat_inv, weights=y_true ** 2)
    pat_sum_dir = np.bincount(pat_inv, weights=dir_match)

    pat_mean_abs = pat_sum_abs / pat_counts
    pat_mean_sq = pat_sum_sq / pat_counts
    pat_mean_y = pat_sum_y / pat_counts
    pat_mean_y2 = pat_sum_y2 / pat_counts
    pat_mean_dir = pat_sum_dir / pat_counts

    boot_pat_mae = np.empty(n_boot, dtype=np.float64)
    boot_pat_rmse = np.empty(n_boot, dtype=np.float64)
    boot_pat_r2 = np.empty(n_boot, dtype=np.float64)
    boot_vis_mae = np.empty(n_boot, dtype=np.float64)
    boot_vis_rmse = np.empty(n_boot, dtype=np.float64)
    boot_pat_dir = np.empty(n_boot, dtype=np.float64)

    for b in range(n_boot):
        idx = rng.integers(0, n_pats, size=n_pats)
        boot_pat_mae[b] = float(np.mean(pat_mean_abs[idx]))
        boot_pat_rmse[b] = float(math.sqrt(float(np.mean(pat_mean_sq[idx]))))
        ey = float(np.mean(pat_mean_y[idx]))
        ey2 = float(np.mean(pat_mean_y2[idx]))
        var_y = max(1e-12, ey2 - ey ** 2)
        boot_pat_r2[b] = float(1.0 - float(np.mean(pat_mean_sq[idx])) / var_y)
        boot_pat_dir[b] = float(np.mean(pat_mean_dir[idx]))

        tot_vis = float(np.sum(pat_counts[idx]))
        boot_vis_mae[b] = float(np.sum(pat_sum_abs[idx]) / tot_vis)
        boot_vis_rmse[b] = float(math.sqrt(float(np.sum(pat_sum_sq[idx]) / tot_vis)))

    def summarize(arr: np.ndarray, point_est: float) -> dict[str, float]:
        return {
            "point_estimate": round(float(point_est), 4),
            "ci_95_lower": round(float(np.percentile(arr, 2.5)), 4),
            "ci_95_upper": round(float(np.percentile(arr, 97.5)), 4),
            "bootstrap_std": round(float(np.std(arr)), 4),
        }

    pt = compute_regression_metrics(
        y_true, y_pred, df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    )
    da = compute_direction_agreement(
        latest_egfr=latest,
        y_true=y_true,
        y_pred=y_pred,
        horizon_days=horizon_days,
        weights=df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64),
    )

    return {
        "n_bootstrap_replicates": int(n_boot),
        "n_unique_patients_resampled": int(n_pats),
        "mae_patient_balanced": summarize(boot_pat_mae, pt["mae_patient_balanced"]),
        "rmse_patient_balanced": summarize(boot_pat_rmse, pt["rmse_patient_balanced"]),
        "r2_patient_balanced": summarize(boot_pat_r2, pt["r2_patient_balanced"]),
        "mae_visit_weighted": summarize(boot_vis_mae, pt["mae_visit_weighted"]),
        "rmse_visit_weighted": summarize(boot_vis_rmse, pt["rmse_visit_weighted"]),
        "direction_accuracy_patient_balanced": summarize(
            boot_pat_dir, da["accuracy_patient_balanced"]
        ),
    }


def analyze_test_reliability_and_errors(
    *,
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    y_pred: np.ndarray,
    y_raw_unclipped: np.ndarray,
) -> dict[str, Any]:
    """Perform systematic reliability, subgroup-risk, and distribution shift diagnostics."""
    y_true = test_df["target_egfr"].to_numpy(dtype=np.float64)
    w_pat = test_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    err = y_pred - y_true
    abs_err = np.abs(err)

    # 1. Distribution consistency across train / validation / test
    dist_check: dict[str, Any] = {}
    for sp_name, sp_df in (("train", train_df), ("validation", val_df), ("test", test_df)):
        dist_check[sp_name] = {
            "examples": int(len(sp_df)),
            "patients": int(sp_df["patient_id"].nunique()),
            "latest_egfr_mean": round(float(sp_df["latest_egfr"].mean()), 3),
            "latest_egfr_std": round(float(sp_df["latest_egfr"].std()), 3),
            "target_egfr_mean": round(float(sp_df["target_egfr"].mean()), 3),
            "target_egfr_std": round(float(sp_df["target_egfr"].std()), 3),
            "prior_aki_pct": round(100.0 * float(sp_df["prior_aki_history"].mean()), 3),
            "prior_dip_recovery_pct": round(
                100.0 * float(sp_df["prior_dip_recovery_pattern"].mean()), 3
            ),
            "extreme_change_gt30_pct": round(
                100.0 * float(sp_df["is_extreme_change_gt30"].mean()), 3
            ),
        }

    # 2. Clinical challenge strata on test set
    strata_defs = {
        "index_in_aki_window": test_df["index_in_aki_window"].to_numpy(dtype=bool),
        "target_in_aki_window": test_df["target_in_aki_window"].to_numpy(dtype=bool),
        "prior_aki_history": test_df["prior_aki_history"].to_numpy(dtype=bool),
        "prior_dip_recovery_pattern": test_df["prior_dip_recovery_pattern"].to_numpy(dtype=bool),
        "extreme_change_gt30": test_df["is_extreme_change_gt30"].to_numpy(dtype=bool),
        "non_extreme_steady": (~test_df["is_extreme_change_gt30"].to_numpy(dtype=bool))
        & (~test_df["target_in_aki_window"].to_numpy(dtype=bool)),
    }
    clinical_subgroups: dict[str, Any] = {}
    for s_name, mask in strata_defs.items():
        if not np.any(mask):
            clinical_subgroups[s_name] = {"examples": 0, "patients": 0}
            continue
        sub_df = test_df.loc[mask]
        sub_w = (
            1.0
            / sub_df.groupby("patient_id")["patient_id"]
            .transform("count")
            .to_numpy(dtype=np.float64)
        )
        m = compute_regression_metrics(y_true[mask], y_pred[mask], sub_w)
        m["examples"] = m.pop("count")
        m["patients"] = int(sub_df["patient_id"].nunique())
        clinical_subgroups[s_name] = m

    # 3. Signed bias quantiles and large error buckets
    error_percentiles = {
        "p01": round(float(np.percentile(err, 1)), 4),
        "p05": round(float(np.percentile(err, 5)), 4),
        "p25": round(float(np.percentile(err, 25)), 4),
        "p50": round(float(np.percentile(err, 50)), 4),
        "p75": round(float(np.percentile(err, 75)), 4),
        "p95": round(float(np.percentile(err, 95)), 4),
        "p99": round(float(np.percentile(err, 99)), 4),
    }
    outlier_counts = {
        "abs_err_gt_5": int((abs_err > 5.0).sum()),
        "abs_err_gt_10": int((abs_err > 10.0).sum()),
        "abs_err_gt_15": int((abs_err > 15.0).sum()),
        "abs_err_gt_20": int((abs_err > 20.0).sum()),
        "overprediction_gt_10": int((err > 10.0).sum()),
        "underprediction_gt_10": int((err < -10.0).sum()),
    }

    # Top 10 largest test errors (strictly pseudonymized via patient_ref)
    top_idx = np.argsort(abs_err)[::-1][:10]
    top_outliers = []
    for idx in top_idx:
        r = test_df.iloc[int(idx)]
        top_outliers.append(
            {
                "example_id": str(r["example_id"]),
                "patient_ref": pseudonymize_patient_id(str(r["patient_id"])),
                "latest_egfr": round(float(r["latest_egfr"]), 2),
                "target_egfr": round(float(r["target_egfr"]), 2),
                "pred_egfr": round(float(y_pred[int(idx)]), 2),
                "signed_error": round(float(err[int(idx)]), 2),
                "abs_error": round(float(abs_err[int(idx)]), 2),
                "latest_egfr_category": str(r["latest_egfr_category"]),
                "target_in_aki_window": bool(r["target_in_aki_window"]),
                "index_in_aki_window": bool(r["index_in_aki_window"]),
                "prior_dip_recovery_pattern": bool(r["prior_dip_recovery_pattern"]),
                "is_extreme_change_gt30": bool(r["is_extreme_change_gt30"]),
            }
        )

    clipping_stats = {
        "raw_below_min_1": int((y_raw_unclipped < EGFR_MIN_PLAUSIBLE).sum()),
        "raw_above_max_150": int((y_raw_unclipped > EGFR_MAX_PLAUSIBLE).sum()),
        "pred_at_floor_1": int((y_pred <= EGFR_MIN_PLAUSIBLE + 1e-6).sum()),
        "pred_at_ceiling_150": int((y_pred >= EGFR_MAX_PLAUSIBLE - 1e-6).sum()),
    }

    return {
        "split_distribution_comparison": dist_check,
        "clinical_subgroup_reliability": clinical_subgroups,
        "signed_error_percentiles": error_percentiles,
        "outlier_counts": outlier_counts,
        "clipping_boundary_stats": clipping_stats,
        "top_10_largest_errors_pseudonymized": top_outliers,
        "overall_patient_balanced_bias": round(float(np.sum(w_pat * err) / np.sum(w_pat)), 4),
    }


def _write_error_distribution_svg(
    *,
    test_df: pd.DataFrame,
    y_pred: np.ndarray,
    horizon_days: int,
    out_path: Path,
) -> None:
    """Render clean SVG signed-error histogram and stage-band boxplot summary."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    y_true = test_df["target_egfr"].to_numpy(dtype=np.float64)
    err = y_pred - y_true
    clipped_err = np.clip(err, -25.0, 25.0)
    bins = np.linspace(-25.0, 25.0, 26)
    counts, _ = np.histogram(clipped_err, bins=bins)
    max_c = max(1, int(np.max(counts)))

    width, height = 880, 400
    x0, y0, pw, ph = 80, 60, 740, 260
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="440" y="28" text-anchor="middle" font-family="Arial,sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Locked Test Signed Forecast Error Distribution ({horizon_days}-Day HistGradientBoosting, Synthetic v1.1)</text>',
        f'<rect x="{x0}" y="{y0}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>',
    ]

    bar_w = pw / len(counts)
    for i, c in enumerate(counts):
        bh = (float(c) / max_c) * (ph - 10)
        bx = x0 + i * bar_w
        by = y0 + ph - bh
        lines.append(
            f'<rect x="{bx + 1:.1f}" y="{by:.1f}" width="{bar_w - 2:.1f}" height="{bh:.1f}" fill="#2563eb" fill-opacity="0.82"/>'
        )
    zero_x = x0 + 0.5 * pw
    lines.append(
        f'<line x1="{zero_x:.1f}" y1="{y0}" x2="{zero_x:.1f}" y2="{y0 + ph}" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="4,3"/>'
    )
    for tick in (-25, -15, -10, -5, 0, 5, 10, 15, 25):
        tx = x0 + ((tick + 25.0) / 50.0) * pw
        lines.append(
            f'<text x="{tx:.1f}" y="{y0 + ph + 16}" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" fill="#475569">{tick}</text>'
        )
    lines.append(
        f'<text x="{x0 + pw / 2:.1f}" y="{y0 + ph + 38}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" fill="#334155">Signed Error (Predicted - Observed eGFR, clipped to [-25, +25] for display)</text>'
    )
    lines.append(
        f'<text x="26" y="{y0 + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 26,{y0 + ph / 2:.1f})" font-family="Arial,sans-serif" font-size="12" fill="#334155">Observation Count</text>'
    )
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def _write_interval_coverage_width_svg(
    *,
    uncertainty_eval: dict[str, Any],
    horizon_days: int,
    out_path: Path,
) -> None:
    """Render side-by-side empirical coverage vs nominal and mean interval widths by stage."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    levels = ("80%", "90%", "95%")
    bands = STAGE_BAND_NAMES
    colors = {
        "G1-G2 (>=60)": "#2563eb",
        "G3a-G3b (30-59)": "#0d9488",
        "G4-G5 (<30)": "#7c3aed",
    }

    width, height = 920, 420
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="460" y="28" text-anchor="middle" font-family="Arial,sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Locked Test Conformal Prediction Interval Coverage &amp; Width ({horizon_days}-Day Horizon)</text>',
    ]

    # Left panel: Patient-Balanced Coverage vs Nominal (80/90/95%)
    lx0, ly0, lpw, lph = 70, 60, 360, 260
    lines.append(f'<rect x="{lx0}" y="{ly0}" width="{lpw}" height="{lph}" fill="#f8fafc" stroke="#cbd5e1"/>')
    lines.append(f'<text x="{lx0 + lpw/2:.1f}" y="{ly0 - 8}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#1e293b">Patient-Balanced Coverage vs Nominal</text>')

    gw = lpw / len(levels)
    bw = (gw * 0.72) / len(bands)
    for g_i, lvl in enumerate(levels):
        nom = uncertainty_eval[lvl]["nominal_coverage"]
        nom_y = ly0 + lph - nom * lph
        lines.append(
            f'<line x1="{lx0 + g_i*gw + 6:.1f}" y1="{nom_y:.1f}" x2="{lx0 + (g_i+1)*gw - 6:.1f}" y2="{nom_y:.1f}" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="4,3"/>'
        )
        gx = lx0 + g_i * gw + gw * 0.14
        for b_i, b_name in enumerate(bands):
            cov = float(uncertainty_eval[lvl]["by_stage_band"][b_name]["coverage_patient_balanced"])
            bh = cov * lph
            bx = gx + b_i * bw
            by = ly0 + lph - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw - 2:.1f}" height="{bh:.1f}" fill="{colors[b_name]}"/>')
            lines.append(f'<text x="{bx + (bw-2)/2:.1f}" y="{by - 4:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="8.5" fill="#1e293b">{cov*100:.0f}%</text>')
        lines.append(f'<text x="{lx0 + (g_i+0.5)*gw:.1f}" y="{ly0 + lph + 18}" text-anchor="middle" font-family="Arial,sans-serif" font-size="11" fill="#334155">{lvl}</text>')

    # Right panel: Mean Interval Width by Stage Band
    rx0, ry0, rpw, rph = 500, 60, 360, 260
    max_w = max(
        float(uncertainty_eval[lvl]["by_stage_band"][b]["mean_width"])
        for lvl in levels
        for b in bands
    )
    y_top = max(5.0, math.ceil(max_w * 1.15))
    lines.append(f'<rect x="{rx0}" y="{ry0}" width="{rpw}" height="{rph}" fill="#f8fafc" stroke="#cbd5e1"/>')
    lines.append(f'<text x="{rx0 + rpw/2:.1f}" y="{ry0 - 8}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#1e293b">Mean Interval Width (eGFR units)</text>')
    for g_i, lvl in enumerate(levels):
        gx = rx0 + g_i * gw + gw * 0.14
        for b_i, b_name in enumerate(bands):
            mw = float(uncertainty_eval[lvl]["by_stage_band"][b_name]["mean_width"])
            bh = (mw / y_top) * rph
            bx = gx + b_i * bw
            by = ry0 + rph - bh
            lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw - 2:.1f}" height="{bh:.1f}" fill="{colors[b_name]}"/>')
            lines.append(f'<text x="{bx + (bw-2)/2:.1f}" y="{by - 4:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="8.5" fill="#1e293b">{mw:.1f}</text>')
        lines.append(f'<text x="{rx0 + (g_i+0.5)*gw:.1f}" y="{ry0 + rph + 18}" text-anchor="middle" font-family="Arial,sans-serif" font-size="11" fill="#334155">{lvl}</text>')

    # Legend
    lx = 220
    for b_name in bands:
        lines.append(f'<rect x="{lx}" y="382" width="12" height="12" fill="{colors[b_name]}"/>')
        lines.append(f'<text x="{lx + 18}" y="392" font-family="Arial,sans-serif" font-size="11" fill="#1e293b">{b_name}</text>')
        lx += 165

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def run_locked_test_evaluation_horizon(
    horizon_days: int,
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    baseline_models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
    advanced_models_dir: Path | str = DEFAULT_M13_ADVANCED_MODELS_DIR,
    final_eval_dir: Path | str = DEFAULT_M13_FINAL_EVAL_DIR,
    plots_dir: Path | str = DEFAULT_M13_PLOTS_DIR,
    project_root: Path | str = Path("."),
    n_bootstrap: int = 1000,
    generate_plots: bool = True,
    check_module11_locks: bool = True,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Perform single-shot locked test evaluation + training-only OOF conformal intervals."""
    proj = Path(project_root)
    f_dir = Path(forecasting_dir)
    h_data_dir = f_dir / f"horizon_{horizon_days}d"
    h_base_dir = Path(baseline_models_dir) / f"horizon_{horizon_days}d"
    h_adv_dir = Path(advanced_models_dir) / f"horizon_{horizon_days}d"
    h_out_dir = Path(final_eval_dir) / f"horizon_{horizon_days}d"
    h_out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Pre-evaluation audit BEFORE opening test target values
    split_manifest = json.loads(
        (f_dir / "patient_split_manifest.json").read_text(encoding="utf-8")
    )
    test_path = h_data_dir / "test.parquet"
    actual_test_sha = sha256_file(test_path)
    expected_manifest_sha = split_manifest["artifact_sha256"][f"horizon_{horizon_days}d/test.parquet"]
    if actual_test_sha != expected_manifest_sha:
        raise RuntimeError(f"Test SHA mismatch vs split manifest for {horizon_days}d")
    if horizon_days in EXPECTED_TEST_SHA256 and actual_test_sha != EXPECTED_TEST_SHA256[horizon_days]:
        raise RuntimeError(
            f"Locked test SHA mismatch for {horizon_days}d: {actual_test_sha} != {EXPECTED_TEST_SHA256[horizon_days]}"
        )

    adv_meta = json.loads((h_adv_dir / "model_metadata.json").read_text(encoding="utf-8"))
    adv_rep = json.loads((h_adv_dir / "validation_evaluation_report.json").read_text(encoding="utf-8"))
    feat_man = json.loads((h_adv_dir / "feature_manifest.json").read_text(encoding="utf-8"))
    if adv_meta["selected_model"] != "hist_gradient_boosting":
        raise RuntimeError(f"Expected selected_model=hist_gradient_boosting, got {adv_meta['selected_model']}")
    if feat_man["feature_count"] != 67 or tuple(feat_man["features"]) != FORECASTING_MODEL_FEATURES:
        raise ValueError(f"Feature manifest contract mismatch in {horizon_days}d")

    hgbr_info = adv_rep["advanced_models"]["hist_gradient_boosting"]
    hgbr_art_path = proj / hgbr_info["artifact_path"]
    hgbr_sha = sha256_file(hgbr_art_path)
    if hgbr_sha != hgbr_info["artifact_sha256"]:
        raise RuntimeError(f"HGBR artifact SHA mismatch for {horizon_days}d")

    base_hashes_before = _baseline_checksum_snapshot(h_base_dir)
    m11_locks = verify_module11_locked_checksums(proj) if check_module11_locks else {}

    # 2. Training-only OOF conformal calibration BEFORE inspecting test targets
    train_df = pd.read_parquet(h_data_dir / "train.parquet")
    val_df = pd.read_parquet(h_data_dir / "validation.parquet")

    frozen_params = dict(hgbr_info["best_hyperparameters"])
    oof_df = generate_training_oof_predictions(
        train_df=train_df,
        hyperparameters=frozen_params,
        model_name="hist_gradient_boosting",
        n_splits=5,
        random_state=MODULE_13_SPLIT_SEED,
    )
    oof_save_df = oof_df.copy()
    oof_save_df["patient_ref"] = oof_save_df["patient_id"].map(pseudonymize_patient_id)
    oof_save_df = oof_save_df.drop(columns=["patient_id"])
    oof_parquet_path = h_out_dir / "oof_calibration_residuals.parquet"
    oof_save_df.to_parquet(oof_parquet_path, index=False)

    primary_cal = fit_conformal_calibrator(
        oof_df=oof_df, horizon_days=horizon_days, strategy=PRIMARY_CONFORMAL_STRATEGY
    )
    simultaneous_cal = fit_conformal_calibrator(
        oof_df=oof_df, horizon_days=horizon_days, strategy=SECONDARY_CONFORMAL_STRATEGY
    )

    # Record validation interval benchmark strictly pre-test for transparency
    hgbr_model = joblib.load(hgbr_art_path)
    ridge_model = joblib.load(h_base_dir / "ridge.joblib")
    persist_model = joblib.load(h_base_dir / "persistence.joblib")

    X_val = prepare_forecast_feature_frame(val_df)
    val_pred_hgbr = hgbr_model.predict(X_val)
    val_pi_primary = primary_cal.predict_intervals_df(
        latest_egfr=val_df["latest_egfr"].to_numpy(), y_pred=val_pred_hgbr
    )
    val_interval_eval_primary = evaluate_prediction_intervals(
        df=val_df, y_pred=val_pred_hgbr, intervals_df=val_pi_primary
    )

    # 3. Open locked test.parquet ONCE for single-shot evaluation
    test_df = pd.read_parquet(test_path)
    train_pids = set(train_df["patient_id"].unique())
    val_pids = set(val_df["patient_id"].unique())
    test_pids = set(test_df["patient_id"].unique())
    if (test_pids & train_pids) or (test_pids & val_pids):
        raise AssertionError(f"Patient leakage into locked test partition in {horizon_days}d")

    X_test = prepare_forecast_feature_frame(test_df)
    y_test = test_df["target_egfr"].to_numpy(dtype=np.float64)

    pred_hgbr = hgbr_model.predict(X_test)
    pred_hgbr_raw = hgbr_model.predict_unclipped(X_test)
    pred_ridge = ridge_model.predict(X_test)
    pred_persist = persist_model.predict(X_test)

    eval_hgbr = evaluate_predictions_comprehensive(
        df=test_df, y_pred=pred_hgbr, horizon_days=horizon_days
    )
    eval_ridge = evaluate_predictions_comprehensive(
        df=test_df, y_pred=pred_ridge, horizon_days=horizon_days
    )
    eval_persist = evaluate_predictions_comprehensive(
        df=test_df, y_pred=pred_persist, horizon_days=horizon_days
    )

    boot_hgbr = patient_cluster_bootstrap_metrics(
        df=test_df, y_pred=pred_hgbr, horizon_days=horizon_days, n_boot=n_bootstrap
    )
    boot_ridge = patient_cluster_bootstrap_metrics(
        df=test_df, y_pred=pred_ridge, horizon_days=horizon_days, n_boot=n_bootstrap
    )
    boot_persist = patient_cluster_bootstrap_metrics(
        df=test_df, y_pred=pred_persist, horizon_days=horizon_days, n_boot=n_bootstrap
    )

    # 4. Evaluate primary & simultaneous prediction intervals on locked test
    test_pi_primary = primary_cal.predict_intervals_df(
        latest_egfr=test_df["latest_egfr"].to_numpy(), y_pred=pred_hgbr
    )
    test_interval_eval_primary = evaluate_prediction_intervals(
        df=test_df, y_pred=pred_hgbr, intervals_df=test_pi_primary
    )

    test_pi_simultaneous = simultaneous_cal.predict_intervals_df(
        latest_egfr=test_df["latest_egfr"].to_numpy(), y_pred=pred_hgbr
    )
    test_interval_eval_simultaneous = evaluate_prediction_intervals(
        df=test_df, y_pred=pred_hgbr, intervals_df=test_pi_simultaneous
    )

    # 5. Forecast reliability & error analysis on locked test
    reliability = analyze_test_reliability_and_errors(
        train_df=train_df,
        val_df=val_df,
        test_df=test_df,
        y_pred=pred_hgbr,
        y_raw_unclipped=pred_hgbr_raw,
    )

    # 6. Save pseudonymized prediction-level test outputs (privacy-safe: patient_ref ONLY)
    preds_out_df = pd.DataFrame(
        {
            "example_id": test_df["example_id"],
            "patient_ref": test_df["patient_id"].map(pseudonymize_patient_id),
            "horizon_days": test_df["horizon_days"],
            "index_datetime": test_df["index_datetime"],
            "target_collection_datetime": test_df["target_collection_datetime"],
            "latest_egfr": np.round(test_df["latest_egfr"].to_numpy(dtype=np.float64), 4),
            "latest_egfr_category": test_df["latest_egfr_category"],
            "confirmed_ckd_stage": test_df["confirmed_ckd_stage"],
            "stage_band": assign_stage_band(test_df["latest_egfr"].to_numpy()),
            "target_egfr": np.round(y_test, 4),
            "pred_hist_gradient_boosting": np.round(pred_hgbr, 4),
            "pred_ridge": np.round(pred_ridge, 4),
            "pred_persistence": np.round(pred_persist, 4),
            "error_hgbr": np.round(pred_hgbr - y_test, 4),
            "abs_error_hgbr": np.round(np.abs(pred_hgbr - y_test), 4),
            "sample_weight_patient_balanced": test_df["sample_weight_patient_balanced"],
            "index_in_aki_window": test_df["index_in_aki_window"],
            "target_in_aki_window": test_df["target_in_aki_window"],
            "prior_aki_history": test_df["prior_aki_history"],
            "prior_dip_recovery_pattern": test_df["prior_dip_recovery_pattern"],
            "is_extreme_change_gt30": test_df["is_extreme_change_gt30"],
        }
    )
    preds_out_df = pd.concat([preds_out_df, test_pi_primary], axis=1)
    test_preds_parquet = h_out_dir / "test_predictions.parquet"
    preds_out_df.to_parquet(test_preds_parquet, index=False)

    # 7. Generate plots
    if generate_plots:
        p_dir = Path(plots_dir)
        write_pred_vs_obs_svg(
            y_true=y_test,
            preds_by_model={
                "hist_gradient_boosting": pred_hgbr,
                "ridge": pred_ridge,
                "persistence": pred_persist,
            },
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_test_pred_vs_obs.svg",
        )
        _write_error_distribution_svg(
            test_df=test_df,
            y_pred=pred_hgbr,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_test_error_distribution.svg",
        )
        _write_interval_coverage_width_svg(
            uncertainty_eval=test_interval_eval_primary,
            horizon_days=horizon_days,
            out_path=p_dir / f"horizon_{horizon_days}d_test_interval_coverage_width.svg",
        )

    # 8. Confirm zero tampering with any frozen/sealed artifacts
    if sha256_file(test_path) != actual_test_sha:
        raise RuntimeError(f"Locked test.parquet altered during {horizon_days}d evaluation")
    if sha256_file(hgbr_art_path) != hgbr_sha:
        raise RuntimeError(f"Selected HGBR model altered during {horizon_days}d evaluation")
    if _baseline_checksum_snapshot(h_base_dir) != base_hashes_before:
        raise RuntimeError(f"Module 13.3 baselines modified during {horizon_days}d evaluation")
    if check_module11_locks:
        verify_module11_locked_checksums(proj)

    cal_payload = {
        "horizon_days": horizon_days,
        "calibration_source": "training_only_5fold_groupkfold_oof_residuals",
        "oof_examples": int(len(oof_df)),
        "oof_patients": int(oof_df["patient_id"].nunique()),
        "oof_residuals_sha256": sha256_file(oof_parquet_path),
        "primary_strategy": primary_cal.to_dict(),
        "simultaneous_strategy": simultaneous_cal.to_dict(),
        "validation_benchmark_primary": val_interval_eval_primary,
    }
    (h_out_dir / "conformal_calibrator.json").write_text(
        json.dumps(cal_payload, indent=2), encoding="utf-8"
    )

    eval_meta = {
        "module": "Module 13.5 — Final Locked Test Evaluation & Forecast Uncertainty",
        "dataset_version": DATASET_VERSION,
        "horizon_days": horizon_days,
        "horizon_role": "PRIMARY" if horizon_days == 180 else "SECONDARY",
        "evaluated_at_utc": datetime.now(UTC).isoformat(),
        "frozen_selected_model": "hist_gradient_boosting",
        "frozen_model_artifact_path": hgbr_info["artifact_path"],
        "frozen_model_artifact_sha256": hgbr_sha,
        "frozen_hyperparameters": frozen_params,
        "ridge_benchmark_sha256": base_hashes_before["ridge.joblib"],
        "persistence_benchmark_sha256": base_hashes_before["persistence.joblib"],
        "split_manifest_reference": str(f_dir / "patient_split_manifest.json").replace("\\", "/"),
        "sealed_test_parquet_sha256": actual_test_sha,
        "test_predictions_parquet_sha256": sha256_file(test_preds_parquet),
        "module11_locks_verified": m11_locks,
        "feature_count": len(FORECASTING_MODEL_FEATURES),
        "feature_names": list(FORECASTING_MODEL_FEATURES),
        "direction_stability_band_egfr": DIRECTION_STABILITY_BANDS[horizon_days],
        "test_examples": int(len(test_df)),
        "test_patients": int(len(test_pids)),
        "status": "SYNTHETIC_DATA_VALIDATION_ONLY",
        "clinical_validation_status": "NOT_CLINICALLY_VALIDATED",
        "deployment_status": "NOT_APPROVED_FOR_CLINICAL_USE",
    }
    (h_out_dir / "evaluation_metadata.json").write_text(
        json.dumps(eval_meta, indent=2), encoding="utf-8"
    )

    full_report = {
        "metadata": eval_meta,
        "models_test_evaluation": {
            "hist_gradient_boosting": eval_hgbr,
            "ridge": eval_ridge,
            "persistence": eval_persist,
        },
        "bootstrap_95_ci": {
            "hist_gradient_boosting": boot_hgbr,
            "ridge": boot_ridge,
            "persistence": boot_persist,
        },
        "conformal_calibration": cal_payload,
        "prediction_intervals_test_primary": test_interval_eval_primary,
        "prediction_intervals_test_simultaneous": test_interval_eval_simultaneous,
        "reliability_and_error_analysis": reliability,
    }
    (h_out_dir / "locked_test_evaluation_report.json").write_text(
        json.dumps(full_report, indent=2), encoding="utf-8"
    )

    from predictmed.mlops.pipeline_tracking import track_module13_evaluation

    full_report["mlflow_tracking"] = track_module13_evaluation(
        horizon_days=horizon_days,
        full_report=full_report,
        final_eval_dir=h_out_dir,
        plots_dir=Path(plots_dir) if generate_plots else None,
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )
    return full_report


def write_module13_5_summary_reports(
    results: dict[str, Any],
    *,
    docs_dir: Path | str = DEFAULT_M13_DOCS_DIR,
) -> dict[str, Any]:
    """Write consolidated JSON metrics and CSV summary tables for Module 13.5."""
    out_docs = Path(docs_dir)
    out_docs.mkdir(parents=True, exist_ok=True)
    (out_docs / "module13_5_locked_test_metrics.json").write_text(
        json.dumps(results, indent=2), encoding="utf-8"
    )

    comp_rows: list[dict[str, Any]] = []
    boot_rows: list[dict[str, Any]] = []
    pi_rows: list[dict[str, Any]] = []

    for _, h_res in results.items():
        h_days = h_res["metadata"]["horizon_days"]
        h_role = h_res["metadata"]["horizon_role"]
        for m_name in ("hist_gradient_boosting", "ridge", "persistence"):
            ev = h_res["models_test_evaluation"][m_name]
            ov = ev["overall"]
            da = ev["direction_agreement"]
            rng = ev["by_egfr_range"]
            comp_rows.append(
                {
                    "horizon_days": h_days,
                    "horizon_role": h_role,
                    "model": m_name,
                    "is_selected": m_name == "hist_gradient_boosting",
                    "test_examples": ov["count"],
                    "test_patients": ov["unique_patients"],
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
                    "mae_pat_g1_g2": rng["G1-G2 (>=60)"].get("mae_patient_balanced"),
                    "mae_pat_g3a_g3b": rng["G3a-G3b (30-59)"].get("mae_patient_balanced"),
                    "mae_pat_g4_g5": rng["G4-G5 (<30)"].get("mae_patient_balanced"),
                    "dir_acc_pat_balanced": da["accuracy_patient_balanced"],
                    "dir_macro_f1": da["macro_f1"],
                    "worsen_recall": da["per_class"]["worsening"]["recall"],
                }
            )
            bt = h_res["bootstrap_95_ci"][m_name]
            for metric_k in (
                "mae_patient_balanced",
                "rmse_patient_balanced",
                "r2_patient_balanced",
                "mae_visit_weighted",
                "rmse_visit_weighted",
                "direction_accuracy_patient_balanced",
            ):
                boot_rows.append(
                    {
                        "horizon_days": h_days,
                        "model": m_name,
                        "metric": metric_k,
                        **bt[metric_k],
                    }
                )

        for strat_label, pi_dict in (
            ("primary_patient_weighted_marginal", h_res["prediction_intervals_test_primary"]),
            ("secondary_patient_max_simultaneous", h_res["prediction_intervals_test_simultaneous"]),
        ):
            for lvl in ("80%", "90%", "95%"):
                info = pi_dict[lvl]
                pi_rows.append(
                    {
                        "horizon_days": h_days,
                        "strategy": strat_label,
                        "nominal_level": lvl,
                        "test_examples": info["examples"],
                        "test_patients": info["patients"],
                        "empirical_coverage_visit_weighted": info["empirical_coverage_visit_weighted"],
                        "empirical_coverage_patient_balanced": info["empirical_coverage_patient_balanced"],
                        "empirical_coverage_patient_simultaneous": info["empirical_coverage_patient_simultaneous"],
                        "outside_interval_count": info["outside_interval_count"],
                        "mean_interval_width": info["mean_interval_width"],
                        "median_interval_width": info["median_interval_width"],
                        "cov_pat_g1_g2": info["by_stage_band"]["G1-G2 (>=60)"]["coverage_patient_balanced"],
                        "width_mean_g1_g2": info["by_stage_band"]["G1-G2 (>=60)"]["mean_width"],
                        "cov_pat_g3a_g3b": info["by_stage_band"]["G3a-G3b (30-59)"]["coverage_patient_balanced"],
                        "width_mean_g3a_g3b": info["by_stage_band"]["G3a-G3b (30-59)"]["mean_width"],
                        "cov_pat_g4_g5": info["by_stage_band"]["G4-G5 (<30)"]["coverage_patient_balanced"],
                        "width_mean_g4_g5": info["by_stage_band"]["G4-G5 (<30)"]["mean_width"],
                    }
                )

    pd.DataFrame(comp_rows).to_csv(
        out_docs / "module13_5_locked_test_comparison.csv", index=False
    )
    pd.DataFrame(boot_rows).to_csv(
        out_docs / "module13_5_bootstrap_confidence_intervals.csv", index=False
    )
    pd.DataFrame(pi_rows).to_csv(
        out_docs / "module13_5_uncertainty_intervals.csv", index=False
    )
    return results


def run_step13_5_final_evaluation(
    *,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    baseline_models_dir: Path | str = DEFAULT_M13_MODELS_DIR,
    advanced_models_dir: Path | str = DEFAULT_M13_ADVANCED_MODELS_DIR,
    final_eval_dir: Path | str = DEFAULT_M13_FINAL_EVAL_DIR,
    docs_dir: Path | str = DEFAULT_M13_DOCS_DIR,
    plots_dir: Path | str = DEFAULT_M13_PLOTS_DIR,
    project_root: Path | str = Path("."),
    horizons: tuple[int, ...] = SUPPORTED_HORIZONS,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Execute one-time locked test evaluation + conformal uncertainty across 180d & 90d."""
    results: dict[str, Any] = {}
    for h in horizons:
        results[f"horizon_{h}d"] = run_locked_test_evaluation_horizon(
            h,
            forecasting_dir=forecasting_dir,
            baseline_models_dir=baseline_models_dir,
            advanced_models_dir=advanced_models_dir,
            final_eval_dir=final_eval_dir,
            plots_dir=plots_dir,
            project_root=project_root,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )
    return write_module13_5_summary_reports(results, docs_dir=docs_dir)


if __name__ == "__main__":
    summary = run_step13_5_final_evaluation()
    for h_key, h_res in summary.items():
        meta = h_res["metadata"]
        print(f"=== {h_key} ({meta['horizon_role']}) LOCKED TEST RESULTS ===")
        for m_name in ("hist_gradient_boosting", "ridge", "persistence"):
            ov = h_res["models_test_evaluation"][m_name]["overall"]
            da = h_res["models_test_evaluation"][m_name]["direction_agreement"]
            bt = h_res["bootstrap_95_ci"][m_name]["mae_patient_balanced"]
            print(
                f"  {m_name:23s} | Pat-MAE={ov['mae_patient_balanced']:.4f} [{bt['ci_95_lower']:.4f}, {bt['ci_95_upper']:.4f}] "
                f"| Pat-RMSE={ov['rmse_patient_balanced']:.4f} | Visit-MAE={ov['mae_visit_weighted']:.4f} "
                f"| R2={ov['r2_patient_balanced']:.4f} | Bias={ov['bias_patient_balanced']:+.3f} | DirAcc={da['accuracy_patient_balanced']:.4f}"
            )
        print("  Primary Conformal PIs (patient-weighted marginal):")
        for lvl in ("80%", "90%", "95%"):
            p = h_res["prediction_intervals_test_primary"][lvl]
            print(
                f"    {lvl}: pat_bal_cov={p['empirical_coverage_patient_balanced']:.4f}, "
                f"visit_cov={p['empirical_coverage_visit_weighted']:.4f}, "
                f"mean_w={p['mean_interval_width']:.2f}, med_w={p['median_interval_width']:.2f}, out={p['outside_interval_count']}"
            )

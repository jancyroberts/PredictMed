"""Step 11.4: Single-shot integrity-gated final evaluation on locked test datasets."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)

from predictmed.ml.calibration import DEFAULT_PLOTS_DIR, DEFAULT_STEP3_METRICS_PATH
from predictmed.ml.dataset_prep import (
    DEFAULT_ML_DATASETS_DIR,
    DEFAULT_V1_1_ROOT,
    MODEL_FEATURES,
)
from predictmed.ml.metrics import compute_ece, evaluate_at_threshold
from predictmed.ml.training import DEFAULT_MODELS_DIR, prepare_feature_frame

EXPECTED_TEST_SHA256: dict[int, str] = {
    90: "30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f",
    180: "b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4",
}

DEFAULT_STEP4_METRICS_PATH = Path("docs/MODULE_11_STEP_4_FINAL_TEST_METRICS.json")
DEFAULT_STEP4_CSV_PATH = Path("docs/MODULE_11_STEP_4_MODEL_COMPARISON.csv")
MODELS_ORDER: tuple[str, ...] = ("logistic_regression", "random_forest", "xgboost")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_horizon_integrity(
    horizon_days: int,
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    expected_test_sha256: str | None = None,
) -> dict[str, Any]:
    """Verify locked test SHA-256 and presence/validity of all frozen artifacts before evaluation."""
    h_data_dir = Path(ml_datasets_dir) / f"horizon_{horizon_days}d"
    h_models_dir = Path(models_dir) / f"horizon_{horizon_days}d"

    test_path = h_data_dir / "test.parquet"
    manifest_path = h_data_dir / "dataset_manifest.json"
    if not test_path.exists() or not manifest_path.exists():
        raise FileNotFoundError(f"Missing locked test.parquet or dataset_manifest.json in {h_data_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_sha = sha256_file(test_path)
    manifest_sha = manifest["splits"]["test"]["sha256"]
    ref_sha = expected_test_sha256 if expected_test_sha256 is not None else EXPECTED_TEST_SHA256.get(horizon_days)
    if actual_sha != manifest_sha or (ref_sha is not None and actual_sha != ref_sha):
        raise RuntimeError(
            f"Integrity check failed for horizon_{horizon_days}d/test.parquet: "
            f"actual={actual_sha}, manifest={manifest_sha}, reference={ref_sha}"
        )

    required_jsons = ("training_config.json", "calibration_config.json", "thresholds.json")
    for fname in required_jsons:
        if not (h_models_dir / fname).exists():
            raise FileNotFoundError(f"Missing required config {h_models_dir / fname}")

    train_cfg = json.loads((h_models_dir / "training_config.json").read_text(encoding="utf-8"))
    if train_cfg.get("test_parquet_sha256_locked") != actual_sha:
        raise RuntimeError(f"training_config.json lock mismatch for {horizon_days}d")

    cal_cfg = json.loads((h_models_dir / "calibration_config.json").read_text(encoding="utf-8"))
    if cal_cfg.get("test_parquet_sha256_locked") != actual_sha:
        raise RuntimeError(f"calibration_config.json lock mismatch for {horizon_days}d")

    artifact_hashes: dict[str, str] = {}
    for m_name in MODELS_ORDER:
        base_p = h_models_dir / f"{m_name}.joblib"
        cal_p = h_models_dir / f"calibrated_{m_name}.joblib"
        if not base_p.exists() or not cal_p.exists():
            raise FileNotFoundError(f"Missing frozen model artifact {base_p} or {cal_p}")
        artifact_hashes[base_p.name] = sha256_file(base_p)
        artifact_hashes[cal_p.name] = sha256_file(cal_p)

    return {
        "horizon_days": horizon_days,
        "test_parquet_path": str(test_path),
        "test_parquet_sha256": actual_sha,
        "manifest_sha256_match": True,
        "config_locks_match": True,
        "artifact_sha256": artifact_hashes,
    }


def _evaluate_frozen_threshold(y_true: np.ndarray, y_prob: np.ndarray, threshold: float) -> dict[str, Any]:
    base = evaluate_at_threshold(y_true, y_prob, threshold)
    y_t = np.asarray(y_true, dtype=np.int64)
    y_pred = (np.asarray(y_prob, dtype=np.float64) >= threshold).astype(np.int64)
    cm = base["confusion_matrix"]
    tn, fp, fn, tp = cm["tn"], cm["fp"], cm["fn"], cm["tp"]
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0
    acc = float(accuracy_score(y_t, y_pred))
    return {
        **base,
        "accuracy": round(acc, 6),
        "false_positive_rate": round(fpr, 6),
        "false_negative_rate": round(fnr, 6),
    }


def _evaluate_subgroups(
    test_df: pd.DataFrame,
    y_true: np.ndarray,
    y_prob: np.ndarray,
    thresholds_dict: dict[str, Any],
    *,
    outcome_subtypes: pd.Series | None,
    min_positives_for_auc: int = 10,
) -> dict[str, Any]:
    """Compute subgroup performance across CKD stage, diabetes, hypertension, and outcome subtype."""
    subgroups: dict[str, Any] = {}
    th_f1 = float(thresholds_dict["max_f1"]["threshold"])
    th_scr = float(thresholds_dict["high_sensitivity_screening"]["threshold"])

    def _slice_metrics(mask: np.ndarray) -> dict[str, Any]:
        n = int(mask.sum())
        if n == 0:
            return {"count": 0, "positives": 0, "sufficient_sample": False}
        yt = y_true[mask]
        yp = y_prob[mask]
        n_pos = int((yt == 1).sum())
        n_neg = int((yt == 0).sum())
        sufficient = bool(n >= 50 and n_pos >= min_positives_for_auc and n_neg >= min_positives_for_auc)
        rec: dict[str, Any] = {
            "count": n,
            "positives": n_pos,
            "negatives": n_neg,
            "positive_rate_pct": round(100.0 * n_pos / n, 3),
            "sufficient_sample": sufficient,
        }
        if n_pos > 0 and n_neg > 0:
            rec["pr_auc"] = round(float(average_precision_score(yt, yp)), 6)
            rec["roc_auc"] = round(float(roc_auc_score(yt, yp)), 6)
        else:
            rec["pr_auc"] = None
            rec["roc_auc"] = None
        if n_pos > 0:
            rec["brier_score"] = round(float(brier_score_loss(yt, yp)), 6)
            rec["at_max_f1"] = _evaluate_frozen_threshold(yt, yp, th_f1)
            rec["at_screening_80"] = _evaluate_frozen_threshold(yt, yp, th_scr)
        return rec

    # 1. CKD Stage at t0
    stages = test_df["confirmed_ckd_stage"].fillna("UNCONFIRMED").astype(str).to_numpy()
    subgroups["confirmed_ckd_stage"] = {
        stg: _slice_metrics(stages == stg)
        for stg in ("G1", "G2", "G3a", "G3b", "G4", "G5", "UNCONFIRMED")
        if (stages == stg).any()
    }

    # 2. Diabetes status
    dm = test_df["has_diabetes"].to_numpy(dtype=np.int64)
    subgroups["diabetes_status"] = {
        "non_diabetic": _slice_metrics(dm == 0),
        "diabetic": _slice_metrics(dm == 1),
    }

    # 3. Hypertension status
    htn = test_df["has_hypertension"].to_numpy(dtype=np.int64)
    subgroups["hypertension_status"] = {
        "normotensive": _slice_metrics(htn == 0),
        "hypertensive": _slice_metrics(htn == 1),
    }

    # 4. Outcome subtypes (comparing subtype positives against all test negatives for PR/ROC, plus recall)
    if outcome_subtypes is not None:
        st_arr = outcome_subtypes.to_numpy()
        neg_mask = y_true == 0
        sub_out: dict[str, Any] = {}
        for subtype in ("dialysis_initiation", "kidney_failure", "ckd_category_worsening_25", "sustained_egfr_decline_30"):
            pos_mask = st_arr == subtype
            n_pos = int(pos_mask.sum())
            if n_pos == 0:
                sub_out[subtype] = {"positives": 0, "sufficient_sample": False}
                continue
            yp_pos = y_prob[pos_mask]
            comb_mask = pos_mask | neg_mask
            yt_comb = (st_arr[comb_mask] == subtype).astype(np.int64)
            yp_comb = y_prob[comb_mask]
            sub_out[subtype] = {
                "positives": n_pos,
                "sufficient_sample": bool(n_pos >= min_positives_for_auc),
                "mean_predicted_prob": round(float(np.mean(yp_pos)), 6),
                "median_predicted_prob": round(float(np.median(yp_pos)), 6),
                "sensitivity_at_max_f1": round(float((yp_pos >= th_f1).mean()), 6),
                "sensitivity_at_screening_80": round(float((yp_pos >= th_scr).mean()), 6),
                "sensitivity_at_0_50": round(float((yp_pos >= 0.50).mean()), 6),
                "vs_all_negatives_pr_auc": round(float(average_precision_score(yt_comb, yp_comb)), 6),
                "vs_all_negatives_roc_auc": round(float(roc_auc_score(yt_comb, yp_comb)), 6),
            }
        subgroups["outcome_subtype"] = sub_out

    return subgroups


def _write_confusion_matrices_svg(
    out_path: Path,
    *,
    horizon_days: int,
    selected_model: str,
    threshold_results: dict[str, dict[str, Any]],
) -> None:
    """Render 3 confusion matrices (Default 0.50, Max-F1, Screening >=80%) for selected model."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    panel_w, panel_h = 260, 220
    total_w = 3 * panel_w + 40
    total_h = panel_h + 60
    panels = (
        ("Default (0.50)", threshold_results["default_0_50"]),
        (f"Max-F1 ({threshold_results['max_f1']['threshold']:.4f})", threshold_results["max_f1"]),
        (f"Screening 80% ({threshold_results['high_sensitivity_screening']['threshold']:.4f})", threshold_results["high_sensitivity_screening"]),
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{total_w/2}" y="24" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">Test Confusion Matrices — {horizon_days}-Day {selected_model.replace("_", " ").title()}</text>',
    ]
    for idx, (title, m) in enumerate(panels):
        cm = m["confusion_matrix"]
        ox = 20 + idx * panel_w
        oy = 46
        parts.append(f'<text x="{ox + 125}" y="{oy + 14}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>')
        cells = [
            (0, 0, "TN", cm["tn"], "#dbeafe", "#1e3a8a"),
            (1, 0, "FP", cm["fp"], "#fee2e2", "#991b1b"),
            (0, 1, "FN", cm["fn"], "#fef3c7", "#92400e"),
            (1, 1, "TP", cm["tp"], "#dcfce7", "#166534"),
        ]
        gx0, gy0, cw, ch = ox + 45, oy + 36, 85, 65
        parts.append(f'<text x="{gx0 + cw/2}" y="{gy0 - 6}" text-anchor="middle" font-size="10" fill="#475569">Pred 0</text>')
        parts.append(f'<text x="{gx0 + cw*1.5}" y="{gy0 - 6}" text-anchor="middle" font-size="10" fill="#475569">Pred 1</text>')
        parts.append(f'<text x="{gx0 - 8}" y="{gy0 + ch/2 + 3}" text-anchor="end" font-size="10" fill="#475569">True 0</text>')
        parts.append(f'<text x="{gx0 - 8}" y="{gy0 + ch*1.5 + 3}" text-anchor="end" font-size="10" fill="#475569">True 1</text>')
        for col_i, row_i, lbl, val, bg, fg in cells:
            cx, cy = gx0 + col_i * cw, gy0 + row_i * ch
            parts.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" fill="{bg}" stroke="#94a3b8"/>')
            parts.append(f'<text x="{cx + cw/2}" y="{cy + 26}" text-anchor="middle" font-size="11" font-weight="bold" fill="{fg}">{lbl}</text>')
            parts.append(f'<text x="{cx + cw/2}" y="{cy + 46}" text-anchor="middle" font-size="14" font-weight="bold" fill="{fg}">{val:,}</text>')
        parts.append(f'<text x="{gx0 + cw}" y="{gy0 + 2*ch + 20}" text-anchor="middle" font-size="10" fill="#334155">P={m["precision"]:.3f}  R={m["recall"]:.3f}  F1={m["f1"]:.3f}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_pr_roc_svg(
    out_path: Path,
    *,
    horizon_days: int,
    y_true: np.ndarray,
    probs_by_model: dict[str, np.ndarray],
    metrics_by_model: dict[str, Any],
) -> None:
    """Render side-by-side Precision-Recall and ROC curves across all 3 models on test."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 760, 360
    pad_l, pad_t, pw, ph = 58, 56, 280, 230
    colors = {"logistic_regression": "#64748b", "random_forest": "#16a34a", "xgboost": "#2563eb"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{w/2}" y="24" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">Test Set Precision-Recall &amp; ROC Curves — {horizon_days}-Day Horizon</text>',
    ]
    panels = [("pr", 40, "Precision-Recall Curve", "Recall", "Precision"), ("roc", 410, "ROC Curve", "False Positive Rate", "True Positive Rate")]
    for kind, ox, title, xlab, ylab in panels:
        gx0, gy0 = ox + pad_l, pad_t
        gx1, gy1 = gx0 + pw, gy0 + ph
        parts.append(f'<text x="{gx0 + pw/2}" y="{gy0 - 12}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<rect x="{gx0}" y="{gy0}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        if kind == "roc":
            parts.append(f'<line x1="{gx0}" y1="{gy1}" x2="{gx1}" y2="{gy0}" stroke="#94a3b8" stroke-dasharray="4,4"/>')
        else:
            prev_y = gy1 - float(y_true.mean()) * ph
            parts.append(f'<line x1="{gx0}" y1="{prev_y:.1f}" x2="{gx1}" y2="{prev_y:.1f}" stroke="#94a3b8" stroke-dasharray="4,4"/>')
        for tk in (0.0, 0.25, 0.5, 0.75, 1.0):
            parts.append(f'<text x="{gx0 + tk * pw}" y="{gy1 + 14}" text-anchor="middle" font-size="9" fill="#475569">{tk:.2f}</text>')
            parts.append(f'<text x="{gx0 - 6}" y="{gy1 - tk * ph + 3}" text-anchor="end" font-size="9" fill="#475569">{tk:.2f}</text>')
        parts.append(f'<text x="{gx0 + pw/2}" y="{gy1 + 30}" text-anchor="middle" font-size="10" fill="#334155">{xlab}</text>')
        parts.append(f'<text x="{ox + 14}" y="{gy0 + ph/2}" text-anchor="middle" font-size="10" fill="#334155" transform="rotate(-90 {ox + 14} {gy0 + ph/2})">{ylab}</text>')

        for m_name in MODELS_ORDER:
            yp = probs_by_model[m_name]
            if kind == "pr":
                p_arr, r_arr, _ = precision_recall_curve(y_true, yp)
                xs, ys = r_arr[::-1], p_arr[::-1]
            else:
                fpr_arr, tpr_arr, _ = roc_curve(y_true, yp)
                xs, ys = fpr_arr, tpr_arr
            # Subsample smoothly to <=120 SVG polyline vertices
            step = max(1, len(xs) // 120)
            idx_list = list(range(0, len(xs), step))
            if idx_list[-1] != len(xs) - 1:
                idx_list.append(len(xs) - 1)
            pts = " ".join(f"{gx0 + xs[i]*pw:.1f},{gy1 - ys[i]*ph:.1f}" for i in idx_list)
            parts.append(f'<polyline fill="none" stroke="{colors[m_name]}" stroke-width="2" points="{pts}"/>')

    ly = h - 16
    for idx, m_name in enumerate(MODELS_ORDER):
        cx = 70 + idx * 230
        pr_v = metrics_by_model[m_name]["pr_auc"]
        roc_v = metrics_by_model[m_name]["roc_auc"]
        parts.append(f'<line x1="{cx}" y1="{ly - 4}" x2="{cx + 16}" y2="{ly - 4}" stroke="{colors[m_name]}" stroke-width="2.5"/>')
        parts.append(f'<text x="{cx + 22}" y="{ly}" font-size="10.5" fill="#1e293b">{m_name.replace("_", " ").title()} (PR={pr_v:.3f}, ROC={roc_v:.3f})</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_test_reliability_svg(
    out_path: Path,
    *,
    horizon_days: int,
    metrics_by_model: dict[str, Any],
) -> None:
    """Render test-set 3-panel reliability diagram for calibrated models."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    panel_w, panel_h = 260, 240
    total_w = 3 * panel_w + 40
    total_h = panel_h + 60
    colors = {"logistic_regression": "#64748b", "random_forest": "#16a34a", "xgboost": "#2563eb"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{total_w/2}" y="24" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">Test Set Calibration Reliability Curves — {horizon_days}-Day Horizon</text>',
    ]
    pad_l, pad_t, pw, ph = 50, 44, 185, 155
    for idx, m_name in enumerate(MODELS_ORDER):
        m = metrics_by_model[m_name]
        ox = 20 + idx * panel_w
        oy = 38
        gx0, gy0 = ox + pad_l, oy + pad_t
        gx1, gy1 = gx0 + pw, gy0 + ph
        parts.append(f'<text x="{gx0 + pw/2}" y="{oy + 18}" text-anchor="middle" font-size="11.5" font-weight="bold" fill="#1e293b">{m_name.replace("_", " ").title()} ({m["calibration_method"]})</text>')
        parts.append(f'<text x="{gx0 + pw/2}" y="{oy + 32}" text-anchor="middle" font-size="9.5" fill="#475569">Brier={m["brier_score"]:.4f}  ECE={m["ece"]:.4f}</text>')
        parts.append(f'<rect x="{gx0}" y="{gy0}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        parts.append(f'<line x1="{gx0}" y1="{gy1}" x2="{gx1}" y2="{gy0}" stroke="#94a3b8" stroke-dasharray="4,4"/>')
        for tk in (0.0, 0.5, 1.0):
            parts.append(f'<text x="{gx0 + tk * pw}" y="{gy1 + 13}" text-anchor="middle" font-size="9" fill="#475569">{tk:.1f}</text>')
            parts.append(f'<text x="{gx0 - 5}" y="{gy1 - tk * ph + 3}" text-anchor="end" font-size="9" fill="#475569">{tk:.1f}</text>')
        pts = [
            (gx0 + b["mean_prob"] * pw, gy1 - b["empirical_rate"] * ph)
            for b in m["calibration_bins"]
            if b["count"] > 0 and b["mean_prob"] is not None
        ]
        if len(pts) >= 2:
            parts.append(f'<polyline fill="none" stroke="{colors[m_name]}" stroke-width="2" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>')
        for px, py in pts:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{colors[m_name]}"/>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_model_comparison_svg(
    out_path: Path,
    *,
    all_metrics: dict[str, Any],
) -> None:
    """Render Validation vs Test PR-AUC comparison bars for both 90d and 180d horizons."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 760, 340
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{w/2}" y="24" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">Validation vs. Locked Test PR-AUC Across Models &amp; Horizons</text>',
    ]
    for h_idx, h_key in enumerate(("90d", "180d")):
        ox = 55 + h_idx * 365
        oy, pw, ph = 55, 290, 210
        gx0, gy0, gy1 = ox, oy, oy + ph
        parts.append(f'<text x="{gx0 + pw/2}" y="{oy - 12}" text-anchor="middle" font-size="12.5" font-weight="bold" fill="#1e293b">{h_key.upper()} Horizon PR-AUC</text>')
        parts.append(f'<rect x="{gx0}" y="{gy0}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        for tk in (0.0, 0.25, 0.50, 0.75, 1.0):
            ty = gy1 - tk * ph
            parts.append(f'<line x1="{gx0}" y1="{ty:.1f}" x2="{gx0 + pw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
            parts.append(f'<text x="{gx0 - 6}" y="{ty + 3:.1f}" text-anchor="end" font-size="9" fill="#475569">{tk:.2f}</text>')
        models_dict = all_metrics[h_key]["models"]
        grp_w = pw / 3.0
        for m_idx, m_name in enumerate(MODELS_ORDER):
            val_pr = models_dict[m_name]["validation_vs_test"]["validation_pr_auc"]
            tst_pr = models_dict[m_name]["pr_auc"]
            cx = gx0 + m_idx * grp_w + 18
            bw = 26
            vh = val_pr * ph
            th = tst_pr * ph
            parts.append(f'<rect x="{cx:.1f}" y="{gy1 - vh:.1f}" width="{bw}" height="{vh:.1f}" fill="#94a3b8"/>')
            parts.append(f'<rect x="{cx + bw + 4:.1f}" y="{gy1 - th:.1f}" width="{bw}" height="{th:.1f}" fill="#2563eb"/>')
            parts.append(f'<text x="{cx + bw/2:.1f}" y="{gy1 - vh - 4:.1f}" text-anchor="middle" font-size="8.5" fill="#334155">{val_pr:.3f}</text>')
            parts.append(f'<text x="{cx + bw*1.5 + 4:.1f}" y="{gy1 - th - 4:.1f}" text-anchor="middle" font-size="8.5" fill="#1e3a8a">{tst_pr:.3f}</text>')
            short_lbl = "LR" if m_name == "logistic_regression" else ("RF" if m_name == "random_forest" else "XGB")
            parts.append(f'<text x="{cx + bw + 2:.1f}" y="{gy1 + 15}" text-anchor="middle" font-size="10.5" fill="#1e293b">{short_lbl}</text>')
    ly = h - 16
    parts.append(f'<rect x="{w/2 - 110}" y="{ly - 10}" width="12" height="10" fill="#94a3b8"/>')
    parts.append(f'<text x="{w/2 - 94}" y="{ly}" font-size="11" fill="#1e293b">Validation PR-AUC</text>')
    parts.append(f'<rect x="{w/2 + 25}" y="{ly - 10}" width="12" height="10" fill="#2563eb"/>')
    parts.append(f'<text x="{w/2 + 41}" y="{ly}" font-size="11" fill="#1e293b">Locked Test PR-AUC</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def evaluate_locked_test_horizon(
    horizon_days: int,
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
    step3_metrics_path: Path | str = DEFAULT_STEP3_METRICS_PATH,
    plots_dir: Path | str = DEFAULT_PLOTS_DIR,
    expected_test_sha256: str | None = None,
    generate_plots: bool = True,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Run single-shot evaluation on locked test.parquet using frozen Step 11.3 artifacts."""
    h_key = f"{horizon_days}d"
    integrity_before = verify_horizon_integrity(
        horizon_days,
        ml_datasets_dir=ml_datasets_dir,
        models_dir=models_dir,
        expected_test_sha256=expected_test_sha256,
    )

    h_data_dir = Path(ml_datasets_dir) / f"horizon_{horizon_days}d"
    h_models_dir = Path(models_dir) / f"horizon_{horizon_days}d"
    cal_cfg = json.loads((h_models_dir / "calibration_config.json").read_text(encoding="utf-8"))
    thresholds_cfg = json.loads((h_models_dir / "thresholds.json").read_text(encoding="utf-8"))
    step3_all = json.loads(Path(step3_metrics_path).read_text(encoding="utf-8"))[h_key]

    test_df = pd.read_parquet(h_data_dir / "test.parquet")
    expected_cols = ["example_id", "patient_id", "index_datetime", *MODEL_FEATURES, "label"]
    if list(test_df.columns) != expected_cols:
        raise ValueError(f"Test dataset schema mismatch for {h_key}")

    X_test = prepare_feature_frame(test_df)
    y_test = test_df["label"].to_numpy(dtype=np.int64)

    # Map outcome_type strictly for post-prediction subgroup evaluation (never a feature!)
    outcome_subtypes: pd.Series | None = None
    lbl_csv = Path(v1_1_root) / "ML_Dataset" / "synthetic_outcome_labels.csv"
    if lbl_csv.exists():
        lbl_df = pd.read_csv(
            lbl_csv,
            usecols=["example_id", "prediction_horizon_days", "outcome_type"],
            keep_default_na=False,
            na_values=[""],
        )
        sub_l = lbl_df[lbl_df["prediction_horizon_days"] == horizon_days].set_index("example_id")
        if set(test_df["example_id"]).issubset(set(sub_l.index)):
            outcome_subtypes = sub_l.loc[test_df["example_id"], "outcome_type"].reset_index(drop=True)

    probs_by_model: dict[str, np.ndarray] = {}
    model_results: dict[str, Any] = {}

    for m_name in MODELS_ORDER:
        cal_art_path = h_models_dir / f"calibrated_{m_name}.joblib"
        cal_pipe = joblib.load(cal_art_path)
        probs = cal_pipe.predict_proba(X_test)[:, 1]
        probs_by_model[m_name] = probs

        pr_auc = float(average_precision_score(y_test, probs))
        roc_auc = float(roc_auc_score(y_test, probs))
        brier = float(brier_score_loss(y_test, probs))
        ece, rel_bins = compute_ece(y_test, probs, n_bins=10)

        frozen_th = thresholds_cfg[m_name]
        th_evals = {
            "default_0_50": _evaluate_frozen_threshold(y_test, probs, 0.50),
            "max_f1": _evaluate_frozen_threshold(y_test, probs, float(frozen_th["max_f1"]["threshold"])),
            "high_sensitivity_screening": _evaluate_frozen_threshold(
                y_test, probs, float(frozen_th["high_sensitivity_screening"]["threshold"])
            ),
        }

        val_sel_method = step3_all["models"][m_name]["selected_calibration"]
        val_m = step3_all["models"][m_name]["methods"][val_sel_method]
        val_th_f1 = step3_all["models"][m_name]["thresholds"]["max_f1"]
        val_th_scr = step3_all["models"][m_name]["thresholds"]["high_sensitivity_screening"]

        val_vs_test = {
            "validation_pr_auc": val_m["pr_auc"],
            "test_pr_auc": round(pr_auc, 6),
            "pr_auc_delta": round(pr_auc - val_m["pr_auc"], 6),
            "validation_roc_auc": val_m["roc_auc"],
            "test_roc_auc": round(roc_auc, 6),
            "roc_auc_delta": round(roc_auc - val_m["roc_auc"], 6),
            "validation_brier": val_m["brier_score"],
            "test_brier": round(brier, 6),
            "brier_delta": round(brier - val_m["brier_score"], 6),
            "validation_ece": val_m["ece"],
            "test_ece": round(ece, 6),
            "ece_delta": round(ece - val_m["ece"], 6),
            "validation_f1_at_max_f1": val_th_f1["f1"],
            "test_f1_at_frozen_max_f1": th_evals["max_f1"]["f1"],
            "validation_recall_at_screening": val_th_scr["recall"],
            "test_recall_at_frozen_screening": th_evals["high_sensitivity_screening"]["recall"],
        }

        subgroups = _evaluate_subgroups(
            test_df,
            y_test,
            probs,
            frozen_th,
            outcome_subtypes=outcome_subtypes,
        )

        model_results[m_name] = {
            "calibration_method": val_sel_method,
            "calibrated_artifact_path": str(cal_art_path),
            "pr_auc": round(pr_auc, 6),
            "roc_auc": round(roc_auc, 6),
            "brier_score": round(brier, 6),
            "ece": round(ece, 6),
            "calibration_bins": rel_bins,
            "thresholds": th_evals,
            "validation_vs_test": val_vs_test,
            "subgroups": subgroups,
        }

    selected_prior = cal_cfg["selected_final_model"]
    best_test_pr = max(MODELS_ORDER, key=lambda m: model_results[m]["pr_auc"])
    best_test_brier = min(MODELS_ORDER, key=lambda m: (model_results[m]["brier_score"], model_results[m]["ece"]))
    best_test_screening_f1 = max(
        MODELS_ORDER,
        key=lambda m: (
            model_results[m]["thresholds"]["high_sensitivity_screening"]["recall"] >= 0.75,
            model_results[m]["thresholds"]["high_sensitivity_screening"]["precision"],
        ),
    )

    p_dir = Path(plots_dir)
    plot_paths: dict[str, str] = {}
    if generate_plots:
        cm_path = p_dir / f"horizon_{horizon_days}d_test_confusion_matrices.svg"
        rel_path = p_dir / f"horizon_{horizon_days}d_test_reliability.svg"
        pr_roc_path = p_dir / f"horizon_{horizon_days}d_test_pr_roc_curves.svg"
        _write_confusion_matrices_svg(
            cm_path,
            horizon_days=horizon_days,
            selected_model=selected_prior,
            threshold_results=model_results[selected_prior]["thresholds"],
        )
        _write_test_reliability_svg(rel_path, horizon_days=horizon_days, metrics_by_model=model_results)
        _write_pr_roc_svg(
            pr_roc_path,
            horizon_days=horizon_days,
            y_true=y_test,
            probs_by_model=probs_by_model,
            metrics_by_model=model_results,
        )
        plot_paths = {
            "confusion_matrices": str(cm_path),
            "reliability_diagram": str(rel_path),
            "pr_roc_curves": str(pr_roc_path),
        }

    # Verify zero mutations occurred during evaluation
    integrity_after = verify_horizon_integrity(
        horizon_days,
        ml_datasets_dir=ml_datasets_dir,
        models_dir=models_dir,
        expected_test_sha256=expected_test_sha256,
    )
    if integrity_after["artifact_sha256"] != integrity_before["artifact_sha256"]:
        raise RuntimeError(f"Model artifact mutated during evaluation for {h_key}")

    eval_payload = {
        "horizon_days": horizon_days,
        "test_examples": int(len(test_df)),
        "test_patients": int(test_df["patient_id"].nunique()),
        "test_positives": int((y_test == 1).sum()),
        "test_negatives": int((y_test == 0).sum()),
        "test_prevalence_pct": round(100.0 * float(y_test.mean()), 4),
        "integrity_verified": integrity_after,
        "selected_model_prior": selected_prior,
        "test_rankings": {
            "best_pr_auc_model": best_test_pr,
            "best_calibrated_brier_model": best_test_brier,
            "best_screening_precision_model": best_test_screening_f1,
        },
        "models": model_results,
        "plots": plot_paths,
    }

    from predictmed.mlops.pipeline_tracking import track_module11_evaluation

    eval_payload["mlflow_tracking"] = track_module11_evaluation(
        horizon_days=horizon_days,
        eval_result=eval_payload,
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )
    return eval_payload


def run_step11_4_final_test_evaluation(
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
    step3_metrics_path: Path | str = DEFAULT_STEP3_METRICS_PATH,
    metrics_out_path: Path | str = DEFAULT_STEP4_METRICS_PATH,
    csv_out_path: Path | str = DEFAULT_STEP4_CSV_PATH,
    plots_dir: Path | str = DEFAULT_PLOTS_DIR,
    horizons: tuple[int, ...] = (90, 180),
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Run final single-shot evaluation across locked 90d and 180d test datasets."""
    results: dict[str, Any] = {}
    csv_rows: list[dict[str, Any]] = []

    for h in horizons:
        h_key = f"{h}d"
        res = evaluate_locked_test_horizon(
            h,
            ml_datasets_dir=ml_datasets_dir,
            models_dir=models_dir,
            v1_1_root=v1_1_root,
            step3_metrics_path=step3_metrics_path,
            plots_dir=plots_dir,
            generate_plots=True,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )
        results[h_key] = res

        for m_name, m_res in res["models"].items():
            for op_name, th_res in m_res["thresholds"].items():
                cm = th_res["confusion_matrix"]
                csv_rows.append(
                    {
                        "horizon": h_key,
                        "model": m_name,
                        "calibration": m_res["calibration_method"],
                        "selected_prior": m_name == res["selected_model_prior"],
                        "operating_point": op_name,
                        "threshold": th_res["threshold"],
                        "test_pr_auc": m_res["pr_auc"],
                        "validation_pr_auc": m_res["validation_vs_test"]["validation_pr_auc"],
                        "test_roc_auc": m_res["roc_auc"],
                        "test_brier": m_res["brier_score"],
                        "test_ece": m_res["ece"],
                        "precision": th_res["precision"],
                        "recall_sensitivity": th_res["sensitivity"],
                        "specificity": th_res["specificity"],
                        "f1": th_res["f1"],
                        "accuracy": th_res["accuracy"],
                        "alert_rate": th_res["positive_predicted_rate"],
                        "fpr": th_res["false_positive_rate"],
                        "fnr": th_res["false_negative_rate"],
                        "tn": cm["tn"],
                        "fp": cm["fp"],
                        "fn": cm["fn"],
                        "tp": cm["tp"],
                    }
                )

    comp_plot = Path(plots_dir) / "module11_step4_model_comparison.svg"
    _write_model_comparison_svg(comp_plot, all_metrics=results)
    results["comparison_plot"] = str(comp_plot)

    out_json = Path(metrics_out_path)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")

    out_csv = Path(csv_out_path)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(csv_rows).to_csv(out_csv, index=False)

    return results


if __name__ == "__main__":
    summary = run_step11_4_final_test_evaluation()
    for hk in ("90d", "180d"):
        hr = summary[hk]
        print(
            f"=== Locked Test {hk} (n={hr['test_examples']}, pos={hr['test_positives']} [{hr['test_prevalence_pct']:.2f}%], "
            f"best_PR={hr['test_rankings']['best_pr_auc_model']}) ==="
        )
        for mn, mr in hr["models"].items():
            f1_m = mr["thresholds"]["max_f1"]
            scr_m = mr["thresholds"]["high_sensitivity_screening"]
            print(
                f"  {mn:20s} ({mr['calibration_method']:8s}) | PR-AUC={mr['pr_auc']:.4f} ROC={mr['roc_auc']:.4f} "
                f"Brier={mr['brier_score']:.4f} ECE={mr['ece']:.4f} | "
                f"@MaxF1({f1_m['threshold']:.3f}) P={f1_m['precision']:.3f} R={f1_m['recall']:.3f} F1={f1_m['f1']:.3f} | "
                f"@Scr80({scr_m['threshold']:.3f}) P={scr_m['precision']:.3f} R={scr_m['recall']:.3f} Spec={scr_m['specificity']:.3f}"
            )

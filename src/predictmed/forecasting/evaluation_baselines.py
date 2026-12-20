"""Evaluation metrics, stage/direction breakdowns, and SVG plotting for Module 13.3."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


# Provisional analytical direction bands derived from Dataset v1.1 biological/analytic
# noise (~3% Scr -> ~3.6% eGFR noise) and KDIGO 2012 rapid-progression scale (5/yr):
#   180d -> +/- 2.5 mL/min/1.73m2  |  90d -> +/- 1.5 mL/min/1.73m2
# Explicitly documented as provisional evaluation thresholds, NOT clinical rules.
DIRECTION_STABILITY_BANDS: dict[int, float] = {
    180: 2.5,
    90: 1.5,
}


def compute_regression_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    weights: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute visit-weighted and patient-balanced regression & error distribution metrics."""
    y_t = np.asarray(y_true, dtype=np.float64)
    y_p = np.asarray(y_pred, dtype=np.float64)
    if len(y_t) == 0:
        return {"count": 0}

    err = y_p - y_t
    abs_err = np.abs(err)
    sq_err = err ** 2

    mae_v = float(np.mean(abs_err))
    rmse_v = float(math.sqrt(float(np.mean(sq_err))))
    ss_tot_v = float(np.sum((y_t - float(np.mean(y_t))) ** 2))
    r2_v = float(1.0 - float(np.sum(sq_err)) / ss_tot_v) if ss_tot_v > 0.0 else None

    out: dict[str, Any] = {
        "count": int(len(y_t)),
        "mae_visit_weighted": round(mae_v, 4),
        "rmse_visit_weighted": round(rmse_v, 4),
        "r2_visit_weighted": round(r2_v, 4) if r2_v is not None else None,
        "bias_visit_weighted": round(float(np.mean(err)), 4),
        "median_abs_error": round(float(np.median(abs_err)), 4),
        "p90_abs_error": round(float(np.percentile(abs_err, 90)), 4),
        "p95_abs_error": round(float(np.percentile(abs_err, 95)), 4),
        "max_abs_error": round(float(np.max(abs_err)), 4),
        "abs_error_gt_10_count": int((abs_err > 10.0).sum()),
        "abs_error_gt_10_pct": round(100.0 * float((abs_err > 10.0).mean()), 3),
        "abs_error_gt_20_count": int((abs_err > 20.0).sum()),
        "abs_error_gt_20_pct": round(100.0 * float((abs_err > 20.0).mean()), 3),
        "pred_min": round(float(np.min(y_p)), 4),
        "pred_max": round(float(np.max(y_p)), 4),
        "pred_mean": round(float(np.mean(y_p)), 4),
    }

    if weights is not None:
        w = np.asarray(weights, dtype=np.float64)
        w_sum = float(np.sum(w))
        if w_sum > 0.0:
            mae_p = float(np.sum(w * abs_err) / w_sum)
            rmse_p = float(math.sqrt(float(np.sum(w * sq_err) / w_sum)))
            y_mean_w = float(np.sum(w * y_t) / w_sum)
            ss_tot_p = float(np.sum(w * ((y_t - y_mean_w) ** 2)))
            r2_p = float(1.0 - float(np.sum(w * sq_err)) / ss_tot_p) if ss_tot_p > 0.0 else None
            bias_p = float(np.sum(w * err) / w_sum)
            out["mae_patient_balanced"] = round(mae_p, 4)
            out["rmse_patient_balanced"] = round(rmse_p, 4)
            out["r2_patient_balanced"] = round(r2_p, 4) if r2_p is not None else None
            out["bias_patient_balanced"] = round(bias_p, 4)
    return out


def _classify_direction(delta: np.ndarray, stable_band: float) -> np.ndarray:
    """Classify continuous ΔeGFR into worsening / stable / improving using stable_band."""
    labels = np.full(len(delta), "stable", dtype=object)
    labels[delta < -stable_band] = "worsening"
    labels[delta > stable_band] = "improving"
    return labels


def compute_direction_agreement(
    *,
    latest_egfr: np.ndarray,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    horizon_days: int,
    weights: np.ndarray | None = None,
) -> dict[str, Any]:
    """Evaluate worsening / stable / improving directional concordance."""
    band = DIRECTION_STABILITY_BANDS.get(horizon_days, 2.5)
    true_delta = y_true - latest_egfr
    pred_delta = y_pred - latest_egfr
    t_cls = _classify_direction(true_delta, band)
    p_cls = _classify_direction(pred_delta, band)

    match = (t_cls == p_cls)
    acc_visit = float(np.mean(match))
    acc_pat = (
        float(np.sum(weights * match) / np.sum(weights))
        if weights is not None and float(np.sum(weights)) > 0.0
        else None
    )

    class_names = ("worsening", "stable", "improving")
    per_class: dict[str, dict[str, Any]] = {}
    f1s: list[float] = []
    confusion: dict[str, dict[str, int]] = {}
    for tc in class_names:
        confusion[tc] = {pc: int(((t_cls == tc) & (p_cls == pc)).sum()) for pc in class_names}

    for cls in class_names:
        tp = int(((t_cls == cls) & (p_cls == cls)).sum())
        fp = int(((t_cls != cls) & (p_cls == cls)).sum())
        fn = int(((t_cls == cls) & (p_cls != cls)).sum())
        prec = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
        rec = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
        f1 = float(2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1s.append(f1)
        per_class[cls] = {
            "true_count": int((t_cls == cls).sum()),
            "pred_count": int((p_cls == cls).sum()),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }

    return {
        "stability_band_egfr": band,
        "accuracy_visit_weighted": round(acc_visit, 4),
        "accuracy_patient_balanced": round(acc_pat, 4) if acc_pat is not None else None,
        "macro_f1": round(float(np.mean(f1s)), 4),
        "per_class": per_class,
        "confusion_matrix": confusion,
    }


def evaluate_predictions_comprehensive(
    *,
    df: pd.DataFrame,
    y_pred: np.ndarray,
    horizon_days: int,
) -> dict[str, Any]:
    """Run complete Module 13.3 evaluation across overall, stages, ranges, and direction."""
    y_true = df["target_egfr"].to_numpy(dtype=np.float64)
    w = df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    latest = df["latest_egfr"].to_numpy(dtype=np.float64)

    overall = compute_regression_metrics(y_true, y_pred, w)
    overall["unique_patients"] = int(df["patient_id"].nunique())

    direction = compute_direction_agreement(
        latest_egfr=latest, y_true=y_true, y_pred=y_pred, horizon_days=horizon_days, weights=w
    )

    # Grouped eGFR range: G1-G2 (>=60), G3a-G3b (30-59.999), G4-G5 (<30)
    band_series = pd.Series("G4-G5 (<30)", index=df.index)
    band_series[df["latest_egfr"] >= 30.0] = "G3a-G3b (30-59)"
    band_series[df["latest_egfr"] >= 60.0] = "G1-G2 (>=60)"
    by_egfr_range: dict[str, Any] = {}
    for band_name in ("G1-G2 (>=60)", "G3a-G3b (30-59)", "G4-G5 (<30)"):
        mask = (band_series == band_name).to_numpy()
        if int(mask.sum()) == 0:
            by_egfr_range[band_name] = {"count": 0, "unique_patients": 0}
            continue
        sub_df = df.loc[mask]
        sub_w = 1.0 / sub_df.groupby("patient_id")["patient_id"].transform("count").to_numpy(
            dtype=np.float64
        )
        m = compute_regression_metrics(y_true[mask], y_pred[mask], sub_w)
        m["unique_patients"] = int(sub_df["patient_id"].nunique())
        by_egfr_range[band_name] = m

    by_latest_cat: dict[str, Any] = {}
    for cat in ("G1", "G2", "G3a", "G3b", "G4", "G5"):
        mask = (df["latest_egfr_category"].fillna("MISSING") == cat).to_numpy()
        if int(mask.sum()) == 0:
            continue
        sub_df = df.loc[mask]
        sub_w = 1.0 / sub_df.groupby("patient_id")["patient_id"].transform("count").to_numpy(
            dtype=np.float64
        )
        m = compute_regression_metrics(y_true[mask], y_pred[mask], sub_w)
        m["unique_patients"] = int(sub_df["patient_id"].nunique())
        by_latest_cat[cat] = m

    by_confirmed_stage: dict[str, Any] = {}
    conf_col = df["confirmed_ckd_stage"].fillna("Unconfirmed/Missing")
    for stg in sorted(conf_col.unique()):
        mask = (conf_col == stg).to_numpy()
        sub_df = df.loc[mask]
        sub_w = 1.0 / sub_df.groupby("patient_id")["patient_id"].transform("count").to_numpy(
            dtype=np.float64
        )
        m = compute_regression_metrics(y_true[mask], y_pred[mask], sub_w)
        m["unique_patients"] = int(sub_df["patient_id"].nunique())
        by_confirmed_stage[str(stg)] = m

    return {
        "overall": overall,
        "direction_agreement": direction,
        "by_egfr_range": by_egfr_range,
        "by_latest_egfr_category": by_latest_cat,
        "by_confirmed_ckd_stage": by_confirmed_stage,
    }


def write_pred_vs_obs_svg(
    *,
    y_true: np.ndarray,
    preds_by_model: dict[str, np.ndarray],
    horizon_days: int,
    out_path: Path,
) -> None:
    """Render clean pure-Python 2x2 SVG scatter + calibration plot for validation set."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    models = list(preds_by_model.keys())[:4]
    colors = {
        "persistence": "#64748b",
        "linear_trend": "#f59e0b",
        "ridge": "#2563eb",
        "elastic_net": "#0d9488",
    }

    rng = np.random.default_rng(20261217)
    n = len(y_true)
    sub_idx = (
        np.sort(rng.choice(n, size=min(800, n), replace=False)) if n > 800 else np.arange(n)
    )

    width, height = 920, 760
    panel_w, panel_h = 380, 300
    coords = [(70, 60), (490, 60), (70, 410), (490, 410)]
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="460" y="28" text-anchor="middle" font-family="Arial,sans-serif" font-size="16" font-weight="bold" fill="#0f172a">Module 13.3 Validation Predicted vs Observed eGFR ({horizon_days}-Day Horizon, Synthetic v1.1)</text>',
    ]

    v_min, v_max = 0.0, 125.0

    def map_x(val: float, x0: int) -> float:
        return x0 + (max(v_min, min(v_max, val)) - v_min) / (v_max - v_min) * panel_w

    def map_y(val: float, y0: int) -> float:
        return y0 + panel_h - (max(v_min, min(v_max, val)) - v_min) / (v_max - v_min) * panel_h

    for idx_m, m_name in enumerate(models):
        x0, y0 = coords[idx_m]
        yp = preds_by_model[m_name]
        mae = float(np.mean(np.abs(y_true - yp)))
        rmse = float(math.sqrt(float(np.mean((y_true - yp) ** 2))))
        col = colors.get(m_name, "#1d4ed8")

        lines.append(
            f'<rect x="{x0}" y="{y0}" width="{panel_w}" height="{panel_h}" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>'
        )
        # Identity y=x line
        lines.append(
            f'<line x1="{map_x(0, x0):.1f}" y1="{map_y(0, y0):.1f}" x2="{map_x(125, x0):.1f}" y2="{map_y(125, y0):.1f}" stroke="#ef4444" stroke-width="1.5" stroke-dasharray="5,4"/>'
        )
        for i in sub_idx:
            cx = map_x(float(y_true[i]), x0)
            cy = map_y(float(yp[i]), y0)
            lines.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.1" fill="{col}" fill-opacity="0.35"/>'
            )

        lines.append(
            f'<text x="{x0 + panel_w / 2:.1f}" y="{y0 - 8}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" font-weight="bold" fill="#1e293b">{m_name} (Visit MAE={mae:.2f}, RMSE={rmse:.2f})</text>'
        )
        lines.append(
            f'<text x="{x0 + panel_w / 2:.1f}" y="{y0 + panel_h + 22}" text-anchor="middle" font-family="Arial,sans-serif" font-size="11" fill="#475569">Observed eGFR (mL/min/1.73m²)</text>'
        )
        lines.append(
            f'<text x="{x0 - 36}" y="{y0 + panel_h / 2:.1f}" text-anchor="middle" transform="rotate(-90 {x0 - 36},{y0 + panel_h / 2:.1f})" font-family="Arial,sans-serif" font-size="11" fill="#475569">Predicted eGFR</text>'
        )
        for tick in (0, 30, 60, 90, 120):
            tx = map_x(float(tick), x0)
            ty = map_y(float(tick), y0)
            lines.append(
                f'<text x="{tx:.1f}" y="{y0 + panel_h + 12}" text-anchor="middle" font-family="Arial,sans-serif" font-size="9" fill="#64748b">{tick}</text>'
            )
            lines.append(
                f'<text x="{x0 - 6}" y="{ty + 3:.1f}" text-anchor="end" font-family="Arial,sans-serif" font-size="9" fill="#64748b">{tick}</text>'
            )

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def write_stage_mae_comparison_svg(
    *,
    eval_by_model: dict[str, dict[str, Any]],
    horizon_days: int,
    out_path: Path,
) -> None:
    """Render clean pure-Python grouped bar chart for Overall & Stage MAE on validation."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    groups = [
        ("Overall (Pat-Bal)", lambda e: e["overall"]["mae_patient_balanced"]),
        ("Overall (Visit)", lambda e: e["overall"]["mae_visit_weighted"]),
        ("G1-G2", lambda e: e["by_egfr_range"]["G1-G2 (>=60)"]["mae_patient_balanced"]),
        ("G3a-G3b", lambda e: e["by_egfr_range"]["G3a-G3b (30-59)"]["mae_patient_balanced"]),
        ("G4-G5", lambda e: e["by_egfr_range"]["G4-G5 (<30)"]["mae_patient_balanced"]),
    ]
    models = list(eval_by_model.keys())
    colors = {
        "persistence": "#64748b",
        "linear_trend": "#f59e0b",
        "ridge": "#2563eb",
        "elastic_net": "#0d9488",
    }

    max_mae = max(
        float(fn(eval_by_model[m]))
        for m in models
        for _, fn in groups
    )
    y_top_val = max(2.0, math.ceil(max_mae * 1.15))

    width, height = 880, 420
    x0, y0, pw, ph = 80, 60, 750, 270
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="440" y="28" text-anchor="middle" font-family="Arial,sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Module 13.3 Validation MAE by Weighting &amp; eGFR Band ({horizon_days}-Day Horizon)</text>',
        f'<rect x="{x0}" y="{y0}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>',
    ]

    group_w = pw / len(groups)
    bar_w = (group_w * 0.72) / max(1, len(models))

    for g_idx, (g_label, fn) in enumerate(groups):
        gx = x0 + g_idx * group_w + group_w * 0.14
        for m_idx, m_name in enumerate(models):
            val = float(fn(eval_by_model[m_name]))
            bh = (val / y_top_val) * ph
            bx = gx + m_idx * bar_w
            by = y0 + ph - bh
            col = colors.get(m_name, "#1d4ed8")
            lines.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w - 2:.1f}" height="{bh:.1f}" fill="{col}"/>'
            )
            lines.append(
                f'<text x="{bx + (bar_w - 2)/2:.1f}" y="{by - 4:.1f}" text-anchor="middle" font-family="Arial,sans-serif" font-size="9" fill="#1e293b">{val:.2f}</text>'
            )
        lines.append(
            f'<text x="{x0 + (g_idx + 0.5) * group_w:.1f}" y="{y0 + ph + 18}" text-anchor="middle" font-family="Arial,sans-serif" font-size="11" fill="#334155">{g_label}</text>'
        )

    # Legend
    lx = 180
    for m_name in models:
        col = colors.get(m_name, "#1d4ed8")
        lines.append(f'<rect x="{lx}" y="380" width="12" height="12" fill="{col}"/>')
        lines.append(
            f'<text x="{lx + 18}" y="390" font-family="Arial,sans-serif" font-size="11" fill="#1e293b">{m_name}</text>'
        )
        lx += 140

    lines.append(
        f'<text x="26" y="{y0 + ph/2:.1f}" text-anchor="middle" transform="rotate(-90 26,{y0 + ph/2:.1f})" font-family="Arial,sans-serif" font-size="11" fill="#475569">MAE (mL/min/1.73m²)</text>'
    )
    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")

"""Step 11.5: Consolidate Steps 11.1–11.4 into reproducible reports, JSON/CSV, and charts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from predictmed.ml.calibration import DEFAULT_STEP3_METRICS_PATH
from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR, DEFAULT_PREP_REPORT_PATH
from predictmed.ml.evaluation import (
    DEFAULT_STEP4_CSV_PATH,
    DEFAULT_STEP4_METRICS_PATH,
    MODELS_ORDER,
    verify_horizon_integrity,
)
from predictmed.ml.training import DEFAULT_MODELS_DIR, DEFAULT_STEP2_METRICS_PATH

DEFAULT_DOCS_M11_DIR = Path("docs/module11")
DEFAULT_PLOTS_M11_DIR = Path("docs/plots/module11")

FEATURE_GROUP_ORDER: tuple[str, ...] = (
    "eGFR & Creatinine",
    "eGFR Trends & Rates",
    "UACR & Proteinuria",
    "Obs Frequency & Missingness",
    "CKD Stage & AKI History",
    "Diabetes & Hypertension",
    "Medication Indicators",
    "Electrolytes & Chemistry",
    "Hemoglobin",
    "Demographics & Vitals",
)


def _classify_feature_group(transformed_name: str) -> str:
    raw = transformed_name.split("__", 1)[-1]
    if raw.startswith("missingindicator_"):
        return "Obs Frequency & Missingness"
    if raw in ("latest_egfr", "latest_creatinine", "baseline_egfr", "egfr_min_365d", "egfr_max_365d") or raw.startswith("latest_egfr_category"):
        return "eGFR & Creatinine"
    if raw in (
        "egfr_slope_per_year_365d",
        "egfr_ols_slope_per_year_90d_3obs",
        "egfr_pairwise_annualized_rate",
        "egfr_abs_change_last",
        "egfr_pct_change_last",
    ):
        return "eGFR Trends & Rates"
    if raw.startswith("uacr") or raw in ("latest_uacr",) or raw.startswith("latest_uacr_category"):
        return "UACR & Proteinuria"
    if raw in ("egfr_count_365d", "egfr_obs_per_year_365d", "uacr_count_365d", "days_since_previous_egfr", "days_since_latest_egfr") or raw.startswith("missing_"):
        return "Obs Frequency & Missingness"
    if raw.startswith("confirmed_ckd_stage") or raw in ("aki_history", "aki_episodes_365d"):
        return "CKD Stage & AKI History"
    if raw in ("has_diabetes", "has_hypertension", "latest_hba1c", "latest_systolic_bp", "latest_diastolic_bp"):
        return "Diabetes & Hypertension"
    if raw.startswith("on_") or raw.startswith("ever_"):
        return "Medication Indicators"
    if raw in ("latest_potassium", "latest_sodium", "latest_bicarbonate", "latest_phosphorus", "latest_calcium", "latest_serum_albumin"):
        return "Electrolytes & Chemistry"
    if raw == "latest_hemoglobin":
        return "Hemoglobin"
    return "Demographics & Vitals"


def _extract_group_importances_readonly(models_dir: Path, horizon_days: int) -> dict[str, dict[str, float]]:
    """Read frozen Step 11.2 feature weights strictly read-only (no data/fit calls)."""
    h_dir = models_dir / f"horizon_{horizon_days}d"
    out: dict[str, dict[str, float]] = {}
    for m_name in MODELS_ORDER:
        pipe = joblib.load(h_dir / f"{m_name}.joblib")
        names = list(pipe.named_steps["preprocessor"].get_feature_names_out())
        clf = pipe.named_steps["classifier"]
        if m_name == "logistic_regression":
            weights = np.abs(clf.coef_[0])
        else:
            weights = np.asarray(clf.feature_importances_, dtype=np.float64)
        total = float(np.sum(weights)) or 1.0
        grp_sums: dict[str, float] = {g: 0.0 for g in FEATURE_GROUP_ORDER}
        for name, w in zip(names, weights):
            grp = _classify_feature_group(name)
            grp_sums[grp] = grp_sums.get(grp, 0.0) + float(w) / total
        out[m_name] = {g: round(100.0 * grp_sums[g], 2) for g in FEATURE_GROUP_ORDER}
    return out


def _svg_header(w: int, h: int, title: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="font-family:Arial,sans-serif;background:#ffffff;">',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-size="15" font-weight="bold" fill="#0f172a">{title}</text>',
    ]


def _write_horizon_comparison_svg(out_path: Path, *, horizon_days: int, step2: dict[str, Any], step4: dict[str, Any]) -> None:
    w, h = 760, 360
    parts = _svg_header(w, h, f"{horizon_days}-Day Model Comparison: CV vs. Validation vs. Locked Test")
    gx0, gy0, gw, gh = 70, 56, 650, 235
    gy1 = gy0 + gh
    parts.append(f'<rect x="{gx0}" y="{gy0}" width="{gw}" height="{gh}" fill="#f8fafc" stroke="#cbd5e1"/>')
    for tk in (0.0, 0.25, 0.50, 0.75, 1.0):
        ty = gy1 - tk * gh
        parts.append(f'<line x1="{gx0}" y1="{ty:.1f}" x2="{gx0 + gw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
        parts.append(f'<text x="{gx0 - 8}" y="{ty + 3:.1f}" text-anchor="end" font-size="10" fill="#475569">{tk:.2f}</text>')

    metric_specs = (
        ("CV PR-AUC", "#94a3b8", lambda m: step2["models"][m]["cv_pr_auc_mean"]),
        ("Val PR-AUC", "#60a5fa", lambda m: step4["models"][m]["validation_vs_test"]["validation_pr_auc"]),
        ("Test PR-AUC", "#2563eb", lambda m: step4["models"][m]["pr_auc"]),
        ("Test ROC-AUC", "#16a34a", lambda m: step4["models"][m]["roc_auc"]),
        ("Test F1@MaxF1", "#f59e0b", lambda m: step4["models"][m]["thresholds"]["max_f1"]["f1"]),
    )
    grp_w = gw / 3.0
    bw = 26
    for m_idx, m_name in enumerate(MODELS_ORDER):
        base_x = gx0 + m_idx * grp_w + 34
        for s_idx, (_lbl, color, fn) in enumerate(metric_specs):
            val = float(fn(m_name))
            bh = val * gh
            bx = base_x + s_idx * (bw + 4)
            parts.append(f'<rect x="{bx:.1f}" y="{gy1 - bh:.1f}" width="{bw}" height="{bh:.1f}" fill="{color}"/>')
            parts.append(f'<text x="{bx + bw/2:.1f}" y="{gy1 - bh - 4:.1f}" text-anchor="middle" font-size="8.5" fill="#1e293b">{val:.3f}</text>')
        parts.append(f'<text x="{base_x + 2.5*(bw+4) - 2:.1f}" y="{gy1 + 18}" text-anchor="middle" font-size="11.5" font-weight="bold" fill="#1e293b">{m_name.replace("_", " ").title()}</text>')

    ly = h - 16
    for s_idx, (lbl, color, _) in enumerate(metric_specs):
        lx = 95 + s_idx * 125
        parts.append(f'<rect x="{lx}" y="{ly - 10}" width="11" height="10" fill="{color}"/>')
        parts.append(f'<text x="{lx + 15}" y="{ly}" font-size="10.5" fill="#1e293b">{lbl}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_val_vs_test_svg(out_path: Path, *, s4: dict[str, Any]) -> None:
    w, h = 760, 350
    parts = _svg_header(w, h, "Generalization Check: Validation vs. Locked Test (PR-AUC & Brier Score)")
    panels = (
        ("PR-AUC (Higher Better)", 65, 1.0, lambda m_res: (m_res["validation_vs_test"]["validation_pr_auc"], m_res["pr_auc"])),
        ("Brier Score (Lower Better)", 420, 0.08, lambda m_res: (m_res["validation_vs_test"]["validation_brier"], m_res["brier_score"])),
    )
    for title, ox, ymax, fn in panels:
        oy, pw, ph = 58, 290, 215
        gy1 = oy + ph
        parts.append(f'<text x="{ox + pw/2}" y="{oy - 10}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            ty = gy1 - frac * ph
            parts.append(f'<line x1="{ox}" y1="{ty:.1f}" x2="{ox + pw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
            parts.append(f'<text x="{ox - 6}" y="{ty + 3:.1f}" text-anchor="end" font-size="9" fill="#475569">{frac*ymax:.3f}</text>')
        items = [(f"{hk[:-1]}d {mn[:3].upper()}", s4[hk]["models"][mn]) for hk in ("90d", "180d") for mn in MODELS_ORDER]
        gw = pw / len(items)
        bw = 15
        for idx, (lbl, m_res) in enumerate(items):
            v_val, t_val = fn(m_res)
            cx = ox + idx * gw + 8
            vh = min(1.0, v_val / ymax) * ph
            th = min(1.0, t_val / ymax) * ph
            parts.append(f'<rect x="{cx:.1f}" y="{gy1 - vh:.1f}" width="{bw}" height="{vh:.1f}" fill="#94a3b8"/>')
            parts.append(f'<rect x="{cx + bw + 2:.1f}" y="{gy1 - th:.1f}" width="{bw}" height="{th:.1f}" fill="#2563eb"/>')
            parts.append(f'<text x="{cx + bw:.1f}" y="{gy1 + 14}" text-anchor="middle" font-size="8.5" fill="#1e293b">{lbl}</text>')
    ly = h - 14
    parts.append(f'<rect x="{w/2 - 110}" y="{ly - 10}" width="12" height="10" fill="#94a3b8"/>')
    parts.append(f'<text x="{w/2 - 94}" y="{ly}" font-size="11" fill="#1e293b">Validation</text>')
    parts.append(f'<rect x="{w/2 + 20}" y="{ly - 10}" width="12" height="10" fill="#2563eb"/>')
    parts.append(f'<text x="{w/2 + 36}" y="{ly}" font-size="11" fill="#1e293b">Locked Test</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_calibration_comparison_svg(out_path: Path, *, s3: dict[str, Any], s4: dict[str, Any]) -> None:
    w, h = 760, 350
    parts = _svg_header(w, h, "Calibration Impact: Raw Val ECE vs. Selected Calibrated Val/Test ECE")
    for h_idx, hk in enumerate(("90d", "180d")):
        ox = 70 + h_idx * 355
        oy, pw, ph = 58, 290, 215
        gy1 = oy + ph
        ymax = 0.16
        parts.append(f'<text x="{ox + pw/2}" y="{oy - 10}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{hk.upper()} Expected Calibration Error (ECE)</text>')
        parts.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        for tk in (0.0, 0.04, 0.08, 0.12, 0.16):
            ty = gy1 - (tk / ymax) * ph
            parts.append(f'<line x1="{ox}" y1="{ty:.1f}" x2="{ox + pw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
            parts.append(f'<text x="{ox - 6}" y="{ty + 3:.1f}" text-anchor="end" font-size="9" fill="#475569">{tk:.2f}</text>')
        gw = pw / 3.0
        bw = 20
        for m_idx, mn in enumerate(MODELS_ORDER):
            raw_ece = s3[hk]["models"][mn]["methods"]["raw"]["ece"]
            sel_m = s3[hk]["models"][mn]["selected_calibration"]
            cal_val_ece = s3[hk]["models"][mn]["methods"][sel_m]["ece"]
            tst_ece = s4[hk]["models"][mn]["ece"]
            cx = ox + m_idx * gw + 14
            for b_i, (val, col) in enumerate(((raw_ece, "#ef4444"), (cal_val_ece, "#3b82f6"), (tst_ece, "#16a34a"))):
                bh = min(1.0, val / ymax) * ph
                bx = cx + b_i * (bw + 3)
                parts.append(f'<rect x="{bx:.1f}" y="{gy1 - bh:.1f}" width="{bw}" height="{bh:.1f}" fill="{col}"/>')
                parts.append(f'<text x="{bx + bw/2:.1f}" y="{gy1 - bh - 3:.1f}" text-anchor="middle" font-size="8" fill="#1e293b">{val:.3f}</text>')
            parts.append(f'<text x="{cx + 32:.1f}" y="{gy1 + 15}" text-anchor="middle" font-size="10" fill="#1e293b">{mn[:3].upper()} ({sel_m})</text>')
    ly = h - 14
    for i, (lbl, col) in enumerate((("Raw Val ECE", "#ef4444"), ("Calibrated Val ECE", "#3b82f6"), ("Calibrated Test ECE", "#16a34a"))):
        lx = 150 + i * 165
        parts.append(f'<rect x="{lx}" y="{ly - 10}" width="11" height="10" fill="{col}"/>')
        parts.append(f'<text x="{lx + 15}" y="{ly}" font-size="10.5" fill="#1e293b">{lbl}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_threshold_comparison_svg(out_path: Path, *, s4: dict[str, Any]) -> None:
    w, h = 760, 350
    parts = _svg_header(w, h, "Operating Threshold Trade-Offs (Selected XGBoost + Platt on Locked Test)")
    ops = (("default_0_50", "Default 0.50"), ("max_f1", "Frozen Max-F1"), ("high_sensitivity_screening", "Screening 80%"))
    specs = (("Recall/Sens.", "#2563eb", "sensitivity"), ("Precision", "#16a34a", "precision"), ("Specificity", "#8b5cf6", "specificity"), ("Alert Rate", "#f59e0b", "positive_predicted_rate"))
    for h_idx, hk in enumerate(("90d", "180d")):
        ox = 65 + h_idx * 360
        oy, pw, ph = 58, 300, 215
        gy1 = oy + ph
        parts.append(f'<text x="{ox + pw/2}" y="{oy - 10}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{hk.upper()} XGBoost + Platt</text>')
        parts.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        for tk in (0.0, 0.25, 0.5, 0.75, 1.0):
            ty = gy1 - tk * ph
            parts.append(f'<line x1="{ox}" y1="{ty:.1f}" x2="{ox + pw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
            parts.append(f'<text x="{ox - 6}" y="{ty + 3:.1f}" text-anchor="end" font-size="9" fill="#475569">{tk:.2f}</text>')
        th_dict = s4[hk]["models"]["xgboost"]["thresholds"]
        gw = pw / 3.0
        bw = 17
        for o_i, (op_k, op_lbl) in enumerate(ops):
            cx = ox + o_i * gw + 14
            for s_i, (_, col, key) in enumerate(specs):
                val = float(th_dict[op_k][key])
                bh = val * ph
                bx = cx + s_i * (bw + 2)
                parts.append(f'<rect x="{bx:.1f}" y="{gy1 - bh:.1f}" width="{bw}" height="{bh:.1f}" fill="{col}"/>')
            parts.append(f'<text x="{cx + 36:.1f}" y="{gy1 + 15}" text-anchor="middle" font-size="9.5" fill="#1e293b">{op_lbl}</text>')
    ly = h - 14
    for i, (lbl, col, _) in enumerate(specs):
        lx = 120 + i * 145
        parts.append(f'<rect x="{lx}" y="{ly - 10}" width="11" height="10" fill="{col}"/>')
        parts.append(f'<text x="{lx + 15}" y="{ly}" font-size="10.5" fill="#1e293b">{lbl}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_feature_importance_svg(out_path: Path, *, group_imps: dict[str, dict[str, dict[str, float]]]) -> None:
    w, h = 760, 410
    parts = _svg_header(w, h, "Predictor Domain Share (%) Across Models & Horizons (Read-Only From Frozen Weights)")
    ox, oy, pw, ph = 205, 52, 510, 295
    gy1 = oy + ph
    parts.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
    xmax = 60.0
    for tk in (0, 15, 30, 45, 60):
        tx = ox + (tk / xmax) * pw
        parts.append(f'<line x1="{tx:.1f}" y1="{oy}" x2="{tx:.1f}" y2="{gy1}" stroke="#e2e8f0"/>')
        parts.append(f'<text x="{tx:.1f}" y="{gy1 + 15}" text-anchor="middle" font-size="9.5" fill="#475569">{tk}%</text>')
    row_h = ph / len(FEATURE_GROUP_ORDER)
    series = (
        ("90d XGB", group_imps["90d"]["xgboost"], "#2563eb"),
        ("90d RF", group_imps["90d"]["random_forest"], "#60a5fa"),
        ("180d XGB", group_imps["180d"]["xgboost"], "#16a34a"),
        ("180d RF", group_imps["180d"]["random_forest"], "#86efac"),
    )
    for g_idx, grp in enumerate(FEATURE_GROUP_ORDER):
        y_top = oy + g_idx * row_h + 4
        parts.append(f'<text x="{ox - 8}" y="{y_top + 14:.1f}" text-anchor="end" font-size="10" fill="#1e293b">{grp}</text>')
        for s_idx, (_, gmap, col) in enumerate(series):
            val = gmap.get(grp, 0.0)
            bw = min(1.0, val / xmax) * pw
            by = y_top + s_idx * 5.2
            parts.append(f'<rect x="{ox}" y="{by:.1f}" width="{bw:.1f}" height="4.4" fill="{col}"/>')
    ly = h - 14
    for i, (lbl, _, col) in enumerate(series):
        lx = 185 + i * 130
        parts.append(f'<rect x="{lx}" y="{ly - 10}" width="11" height="10" fill="{col}"/>')
        parts.append(f'<text x="{lx + 15}" y="{ly}" font-size="10.5" fill="#1e293b">{lbl}</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def _write_subgroup_comparison_svg(out_path: Path, *, s4: dict[str, Any]) -> None:
    w, h = 760, 360
    parts = _svg_header(w, h, "Locked Test Subgroup Screening Sensitivity (XGBoost + Platt, Sufficient Subgroups)")
    stages = ("G2", "G3a", "G3b", "G4", "G5")
    subtypes = ("kidney_failure", "dialysis_initiation", "ckd_category_worsening_25", "sustained_egfr_decline_30")

    # Left: CKD stage; Right: Outcome subtype
    panels = [("By Confirmed CKD Stage", 65, stages, "stage"), ("By Outcome Subtype", 425, subtypes, "subtype")]
    for title, ox, cats, kind in panels:
        oy, pw, ph = 58, 285, 220
        gy1 = oy + ph
        parts.append(f'<text x="{ox + pw/2}" y="{oy - 10}" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1"/>')
        for tk in (0.0, 0.25, 0.5, 0.75, 1.0):
            ty = gy1 - tk * ph
            parts.append(f'<line x1="{ox}" y1="{ty:.1f}" x2="{ox + pw}" y2="{ty:.1f}" stroke="#e2e8f0"/>')
            parts.append(f'<text x="{ox - 6}" y="{ty + 3:.1f}" text-anchor="end" font-size="9" fill="#475569">{tk*100:.0f}%</text>')
        gw = pw / len(cats)
        bw = 18
        for c_i, cat in enumerate(cats):
            cx = ox + c_i * gw + 10
            for h_i, (hk, col) in enumerate((("90d", "#2563eb"), ("180d", "#16a34a"))):
                sg = s4[hk]["models"]["xgboost"]["subgroups"]
                if kind == "stage":
                    entry = sg["confirmed_ckd_stage"].get(cat, {})
                    val = (entry.get("at_screening_80") or {}).get("sensitivity") if entry.get("sufficient_sample") else None
                else:
                    entry = sg["outcome_subtype"].get(cat, {})
                    val = entry.get("sensitivity_at_screening_80") if entry.get("sufficient_sample") else None
                bx = cx + h_i * (bw + 3)
                if val is not None:
                    bh = float(val) * ph
                    parts.append(f'<rect x="{bx:.1f}" y="{gy1 - bh:.1f}" width="{bw}" height="{bh:.1f}" fill="{col}"/>')
                    parts.append(f'<text x="{bx + bw/2:.1f}" y="{gy1 - bh - 3:.1f}" text-anchor="middle" font-size="8" fill="#1e293b">{val*100:.0f}</text>')
                else:
                    parts.append(f'<text x="{bx + bw/2:.1f}" y="{gy1 - 6:.1f}" text-anchor="middle" font-size="7.5" fill="#94a3b8">N/A</text>')
            short = cat.replace("ckd_category_worsening_25", "CatWorse").replace("sustained_egfr_decline_30", "eGFR>=30%").replace("dialysis_initiation", "Dialysis").replace("kidney_failure", "KidFail")
            parts.append(f'<text x="{cx + bw:.1f}" y="{gy1 + 15}" text-anchor="middle" font-size="9" fill="#1e293b">{short}</text>')
    ly = h - 14
    parts.append(f'<rect x="{w/2 - 125}" y="{ly - 10}" width="11" height="10" fill="#2563eb"/>')
    parts.append(f'<text x="{w/2 - 110}" y="{ly}" font-size="10.5" fill="#1e293b">90d Screening Sens.</text>')
    parts.append(f'<rect x="{w/2 + 25}" y="{ly - 10}" width="11" height="10" fill="#16a34a"/>')
    parts.append(f'<text x="{w/2 + 40}" y="{ly}" font-size="10.5" fill="#1e293b">180d Screening Sens. (N/A = &lt;10 pos)</text>')
    parts.append("</svg>")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def generate_step11_5_reports(
    *,
    docs_m11_dir: Path | str = DEFAULT_DOCS_M11_DIR,
    plots_m11_dir: Path | str = DEFAULT_PLOTS_M11_DIR,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    step1_path: Path | str = DEFAULT_PREP_REPORT_PATH,
    step2_path: Path | str = DEFAULT_STEP2_METRICS_PATH,
    step3_path: Path | str = DEFAULT_STEP3_METRICS_PATH,
    step4_path: Path | str = DEFAULT_STEP4_METRICS_PATH,
    step4_csv_path: Path | str = DEFAULT_STEP4_CSV_PATH,
) -> dict[str, Any]:
    """Consolidate Steps 11.1–11.4 strictly read-only into Step 11.5 deliverables."""
    # Verify Step 11.1–11.4 test sets & frozen model hashes remain untouched before & after
    integrity_before = {
        h: verify_horizon_integrity(h, ml_datasets_dir=ml_datasets_dir, models_dir=models_dir)
        for h in (90, 180)
    }

    s1 = json.loads(Path(step1_path).read_text(encoding="utf-8"))
    s2 = json.loads(Path(step2_path).read_text(encoding="utf-8"))
    s3 = json.loads(Path(step3_path).read_text(encoding="utf-8"))
    s4 = json.loads(Path(step4_path).read_text(encoding="utf-8"))
    s4_df = pd.read_csv(step4_csv_path)

    m_dir = Path(models_dir)
    group_imps = {
        "90d": _extract_group_importances_readonly(m_dir, 90),
        "180d": _extract_group_importances_readonly(m_dir, 180),
    }

    d_dir = Path(docs_m11_dir)
    p_dir = Path(plots_m11_dir)
    d_dir.mkdir(parents=True, exist_ok=True)
    p_dir.mkdir(parents=True, exist_ok=True)

    # 1. Generate 7 consolidated SVG charts
    chart_paths = {
        "horizon_90d_model_comparison": str(p_dir / "horizon_90d_model_comparison.svg"),
        "horizon_180d_model_comparison": str(p_dir / "horizon_180d_model_comparison.svg"),
        "validation_vs_test_performance": str(p_dir / "validation_vs_test_performance.svg"),
        "calibration_comparison": str(p_dir / "calibration_comparison.svg"),
        "threshold_performance_comparison": str(p_dir / "threshold_performance_comparison.svg"),
        "feature_importance_comparison": str(p_dir / "feature_importance_comparison.svg"),
        "subgroup_performance_comparison": str(p_dir / "subgroup_performance_comparison.svg"),
    }
    _write_horizon_comparison_svg(Path(chart_paths["horizon_90d_model_comparison"]), horizon_days=90, step2=s2["90d"], step4=s4["90d"])
    _write_horizon_comparison_svg(Path(chart_paths["horizon_180d_model_comparison"]), horizon_days=180, step2=s2["180d"], step4=s4["180d"])
    _write_val_vs_test_svg(Path(chart_paths["validation_vs_test_performance"]), s4=s4)
    _write_calibration_comparison_svg(Path(chart_paths["calibration_comparison"]), s3=s3, s4=s4)
    _write_threshold_comparison_svg(Path(chart_paths["threshold_performance_comparison"]), s4=s4)
    _write_feature_importance_svg(Path(chart_paths["feature_importance_comparison"]), group_imps=group_imps)
    _write_subgroup_comparison_svg(Path(chart_paths["subgroup_performance_comparison"]), s4=s4)

    # 2. Build Complete Consolidated CSV (merging CV + Val + Cal + Locked Test)
    complete_rows: list[dict[str, Any]] = []
    for row in s4_df.to_dict(orient="records"):
        hk = row["horizon"]
        mn = row["model"]
        op = row["operating_point"]
        s2_m = s2[hk]["models"][mn]
        s3_m = s3[hk]["models"][mn]
        sel_cal = s3_m["selected_calibration"]
        val_cal = s3_m["methods"][sel_cal]
        val_raw = s3_m["methods"]["raw"]
        val_th = s3_m["thresholds"][op]
        complete_rows.append(
            {
                **row,
                "cv_pr_auc": s2_m["cv_pr_auc_mean"],
                "val_raw_brier": val_raw["brier_score"],
                "val_raw_ece": val_raw["ece"],
                "val_cal_brier": val_cal["brier_score"],
                "val_cal_ece": val_cal["ece"],
                "val_roc_auc": val_cal["roc_auc"],
                "val_precision": val_th["precision"],
                "val_recall_sensitivity": val_th["sensitivity"],
                "val_specificity": val_th["specificity"],
                "val_f1": val_th["f1"],
                "pr_auc_delta_test_minus_val": round(float(row["test_pr_auc"]) - float(val_cal["pr_auc"]), 6),
                "roc_auc_delta_test_minus_val": round(float(row["test_roc_auc"]) - float(val_cal["roc_auc"]), 6),
                "brier_delta_test_minus_val": round(float(row["test_brier"]) - float(val_cal["brier_score"]), 6),
                "ece_delta_test_minus_val": round(float(row["test_ece"]) - float(val_cal["ece"]), 6),
            }
        )
    complete_csv_path = d_dir / "MODULE_11_STEP_5_COMPLETE_METRICS.csv"
    pd.DataFrame(complete_rows).to_csv(complete_csv_path, index=False)

    # 3. Build Final Model Selection JSON
    selection_payload: dict[str, Any] = {
        "dataset_version": "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1",
        "is_synthetic": True,
        "clinical_validation_status": "NOT_CLINICALLY_VALIDATED",
        "deployment_status": "NOT_DEPLOYED",
        "source_artifacts": {
            "step1_verification": str(step1_path),
            "step2_training": str(step2_path),
            "step3_calibration": str(step3_path),
            "step4_test_evaluation": str(step4_path),
            "step4_comparison_csv": str(step4_csv_path),
        },
        "test_dataset_sha256": {
            "90d": integrity_before[90]["test_parquet_sha256"],
            "180d": integrity_before[180]["test_parquet_sha256"],
        },
        "recommendations": {
            "90d": {
                "recommended_model": "xgboost",
                "calibration_method": "platt",
                "calibrated_artifact": s4["90d"]["models"]["xgboost"]["calibrated_artifact_path"],
                "runner_up_model": "random_forest",
                "runner_up_calibration": "isotonic",
                "locked_test_metrics": {
                    "pr_auc": s4["90d"]["models"]["xgboost"]["pr_auc"],
                    "roc_auc": s4["90d"]["models"]["xgboost"]["roc_auc"],
                    "brier_score": s4["90d"]["models"]["xgboost"]["brier_score"],
                    "ece": s4["90d"]["models"]["xgboost"]["ece"],
                    "max_f1_threshold": s4["90d"]["models"]["xgboost"]["thresholds"]["max_f1"],
                    "screening_80_threshold": s4["90d"]["models"]["xgboost"]["thresholds"]["high_sensitivity_screening"],
                },
                "selection_rationale": (
                    "XGBoost + Platt achieved the highest 90-day CV (0.5474), validation (0.5738), "
                    "and locked-test PR-AUC (0.5503) and ROC-AUC (0.9710), alongside lowest test Brier "
                    "Score (0.0176) and Platt probability preservation without isotonic step-tie ranking "
                    "degradation. Random Forest + Isotonic achieved slightly lower test ECE (0.0033 vs "
                    "0.0043) and marginal +0.0026 F1/+0.0020 screening precision on test at its single "
                    "cutoff, making RF a strong lightweight runner-up."
                ),
            },
            "180d": {
                "recommended_model": "xgboost",
                "calibration_method": "platt",
                "calibrated_artifact": s4["180d"]["models"]["xgboost"]["calibrated_artifact_path"],
                "runner_up_model": "random_forest",
                "runner_up_calibration": "isotonic",
                "locked_test_metrics": {
                    "pr_auc": s4["180d"]["models"]["xgboost"]["pr_auc"],
                    "roc_auc": s4["180d"]["models"]["xgboost"]["roc_auc"],
                    "brier_score": s4["180d"]["models"]["xgboost"]["brier_score"],
                    "ece": s4["180d"]["models"]["xgboost"]["ece"],
                    "max_f1_threshold": s4["180d"]["models"]["xgboost"]["thresholds"]["max_f1"],
                    "screening_80_threshold": s4["180d"]["models"]["xgboost"]["thresholds"]["high_sensitivity_screening"],
                },
                "selection_rationale": (
                    "XGBoost + Platt delivered the top 180-day validation (0.8163) and locked-test "
                    "PR-AUC (0.7930), highest ROC-AUC (0.9676), lowest Brier Score (0.0404), and higher "
                    "screening sensitivity (0.7835 vs 0.7780 for RF) while remaining well-calibrated "
                    "(ECE 0.0103). Random Forest + Isotonic achieved lower ECE (0.0062) and slightly "
                    "higher F1 (0.7352 vs 0.7266) at Max-F1, remaining the secondary baseline."
                ),
            },
        },
        "feature_group_importance_pct": group_imps,
        "charts": chart_paths,
    }
    selection_json_path = d_dir / "MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json"
    selection_json_path.write_text(json.dumps(selection_payload, indent=2), encoding="utf-8")

    # 4. Write Comprehensive Model Comparison Markdown & Executive Summary Markdown
    comp_md = _render_comprehensive_markdown(s1, s2, s3, s4, group_imps, chart_paths, selection_payload)
    comp_md_path = d_dir / "MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md"
    comp_md_path.write_text(comp_md, encoding="utf-8")

    exec_md = _render_executive_markdown(s1, s4, chart_paths, selection_payload)
    exec_md_path = d_dir / "MODULE_11_STEP_5_EXECUTIVE_SUMMARY.md"
    exec_md_path.write_text(exec_md, encoding="utf-8")

    integrity_after = {
        h: verify_horizon_integrity(h, ml_datasets_dir=ml_datasets_dir, models_dir=models_dir)
        for h in (90, 180)
    }
    if integrity_after != integrity_before:
        raise RuntimeError("Integrity check altered during Step 11.5 reporting!")

    return {
        "comprehensive_report": str(comp_md_path),
        "executive_summary": str(exec_md_path),
        "final_selection_json": str(selection_json_path),
        "complete_metrics_csv": str(complete_csv_path),
        "charts": chart_paths,
        "integrity_verified": True,
    }


def _render_comprehensive_markdown(
    s1: dict[str, Any],
    s2: dict[str, Any],
    s3: dict[str, Any],
    s4: dict[str, Any],
    group_imps: dict[str, dict[str, dict[str, float]]],
    chart_paths: dict[str, str],
    selection: dict[str, Any],
) -> str:
    lines: list[str] = [
        "# PredictMed — Module 11, Step 11.5: Comprehensive Model Comparison",
        "",
        "**Dataset:** `PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1` (Synthetic Longitudinal Cohort, 10,000 patients / 49,843 prediction examples, 55 leakage-free input features)  ",
        "**Source Artifacts Consolidated:** Steps 11.1–11.4 immutable JSON/CSV outputs  ",
        "**Evaluation Scope:** Single-shot locked test sets (`90d` SHA-256 `30ed86a7...`, `180d` SHA-256 `b7eea1ef...`)",
        "",
        "> **Critical Notice:** All models were trained and evaluated strictly on **synthetic data**. Results measure pipeline performance under synthetic generative dynamics and **must not** be interpreted as external clinical validation or used for live medical deployment.",
        "",
        "---",
        "",
        "## 1. Dataset Lineage & Split Overview (Step 11.1)",
        "",
        "| Horizon | Eligible Examples | Ineligible Excluded | Train Examples / Positives (%) | Validation Examples / Positives (%) | Locked Test Examples / Positives (%) |",
        "|---|---:|---:|---|---|---|",
    ]
    for hk in ("90d", "180d"):
        h1 = s1["horizons"][hk]
        sp = h1["splits"]
        lines.append(
            f"| **{hk}** | {h1['eligible_examples']:,} | {h1['ineligible_excluded']:,} | "
            f"{sp['train']['examples']:,} / {sp['train']['positives']:,} ({sp['train']['positive_rate_pct']:.2f}%) | "
            f"{sp['validation']['examples']:,} / {sp['validation']['positives']:,} ({sp['validation']['positive_rate_pct']:.2f}%) | "
            f"{sp['test']['examples']:,} / {sp['test']['positives']:,} ({sp['test']['positive_rate_pct']:.2f}%) |"
        )

    lines.extend(["", "---", "", "## 2. Model Performance Comparison Across Train CV, Validation & Locked Test", ""])
    for hk in ("90d", "180d"):
        lines.append(f"### {hk.upper()} Prediction Horizon")
        lines.append("")
        lines.append("| Model | Calibration | CV PR-AUC | Val PR-AUC | **Test PR-AUC** | Val ROC-AUC | **Test ROC-AUC** | **Test Brier** | **Test ECE** | Test F1 (`@MaxF1`) | Test Prec / Rec / Spec (`@MaxF1`) | Test Prec / Rec / Spec (`@Scr80`) |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
        for mn in MODELS_ORDER:
            s2_m = s2[hk]["models"][mn]
            s3_m = s3[hk]["models"][mn]
            s4_m = s4[hk]["models"][mn]
            cal = s4_m["calibration_method"]
            val_cal = s3_m["methods"][cal]
            tf1 = s4_m["thresholds"]["max_f1"]
            t80 = s4_m["thresholds"]["high_sensitivity_screening"]
            lines.append(
                f"| **{mn.replace('_', ' ').title()}** | {cal.title()} | {s2_m['cv_pr_auc_mean']:.4f} | {val_cal['pr_auc']:.4f} | **{s4_m['pr_auc']:.4f}** | "
                f"{val_cal['roc_auc']:.4f} | **{s4_m['roc_auc']:.4f}** | {s4_m['brier_score']:.4f} | {s4_m['ece']:.4f} | {tf1['f1']:.4f} | "
                f"{tf1['precision']:.3f} / {tf1['recall']:.3f} / {tf1['specificity']:.3f} | "
                f"{t80['precision']:.3f} / {t80['recall']:.3f} / {t80['specificity']:.3f} |"
            )
        lines.append("")
        lines.append(f"Chart: `{chart_paths[f'horizon_{hk}_model_comparison']}`")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 3. Calibration & Threshold Trade-Off Analysis (Steps 11.3 & 11.4)",
        "",
        f"Chart: `{chart_paths['calibration_comparison']}` | `{chart_paths['threshold_performance_comparison']}`",
        "",
        "### A. Raw vs. Platt vs. Isotonic Validation Calibration Summary",
        "",
        "| Horizon | Model | Raw Val Brier / ECE | Platt Val Brier / ECE | Isotonic Val Brier / ECE | Selected | Locked Test Brier / ECE |",
        "|---|---|---:|---:|---:|---|---:|",
    ])
    for hk in ("90d", "180d"):
        for mn in MODELS_ORDER:
            ms = s3[hk]["models"][mn]["methods"]
            sel = s3[hk]["models"][mn]["selected_calibration"]
            t_m = s4[hk]["models"][mn]
            lines.append(
                f"| {hk} | {mn.replace('_', ' ').title()} | {ms['raw']['brier_score']:.4f} / {ms['raw']['ece']:.4f} | "
                f"{ms['platt']['brier_score']:.4f} / {ms['platt']['ece']:.4f} | {ms['isotonic']['brier_score']:.4f} / {ms['isotonic']['ece']:.4f} | "
                f"**{sel.title()}** | {t_m['brier_score']:.4f} / {t_m['ece']:.4f} |"
            )

    lines.extend([
        "",
        "### B. Operating Threshold Trade-Offs on Locked Test (XGBoost + Platt)",
        "",
        "| Horizon | Operating Point | Threshold | Precision (PPV) | Sensitivity (Recall) | Specificity | Alert Rate | `TN / FP / FN / TP` | Payer / Care-Management Operational Interpretation |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ])
    interp = {
        "default_0_50": "High PPV but misses most positives at 3% 90d incidence",
        "max_f1": "Balanced alert precision and case capture for constrained care-manager capacity",
        "high_sensitivity_screening": "High-recall triage screen (~10x enrichment at 90d) for human review queues",
    }
    for hk in ("90d", "180d"):
        th_d = s4[hk]["models"]["xgboost"]["thresholds"]
        for op in ("default_0_50", "max_f1", "high_sensitivity_screening"):
            r = th_d[op]
            cm = r["confusion_matrix"]
            lines.append(
                f"| {hk} | `{op}` | {r['threshold']:.4f} | {r['precision']:.4f} | {r['sensitivity']:.4f} | {r['specificity']:.4f} | "
                f"{r['positive_predicted_rate']*100:.2f}% | `{cm['tn']} / {cm['fp']} / {cm['fn']} / {cm['tp']}` | {interp[op]} |"
            )

    lines.extend([
        "",
        "---",
        "",
        "## 4. Feature Importance & Predictive Domain Analysis",
        "",
        f"Chart: `{chart_paths['feature_importance_comparison']}`",
        "",
        "*(Weights extracted purely read-only from frozen Step 11.2 `.joblib` artifacts; associations reflect synthetic predictor relationships, not causal or clinical proof.)*",
        "",
        "| Feature Group | 90d LR (% `|coef|`) | 90d RF (%) | 90d XGB (%) | 180d LR (% `|coef|`) | 180d RF (%) | 180d XGB (%) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for grp in FEATURE_GROUP_ORDER:
        lines.append(
            f"| {grp} | {group_imps['90d']['logistic_regression'][grp]:.2f}% | {group_imps['90d']['random_forest'][grp]:.2f}% | "
            f"**{group_imps['90d']['xgboost'][grp]:.2f}%** | {group_imps['180d']['logistic_regression'][grp]:.2f}% | "
            f"{group_imps['180d']['random_forest'][grp]:.2f}% | **{group_imps['180d']['xgboost'][grp]:.2f}%** |"
        )

    lines.extend([
        "",
        "- **90d vs. 180d Pattern Shift:** Short-term 90-day XGBoost concentrates heavily on point-in-time renal severity (`latest_egfr` `15.31%`, `latest_creatinine` `14.18%`, `eGFR & Creatinine` "
        f"`{group_imps['90d']['xgboost']['eGFR & Creatinine']:.2f}%` total), while 180-day XGBoost shifts weight toward longitudinal trajectory & cadence (`egfr_ols_slope_per_year_90d_3obs` `14.59%`, `egfr_count_365d` `10.56%`, `eGFR Trends & Rates` + `Obs Frequency & Missingness` "
        f"`{group_imps['180d']['xgboost']['eGFR Trends & Rates'] + group_imps['180d']['xgboost']['Obs Frequency & Missingness']:.2f}%` combined).",
        f"- **Supporting Panels & Context:** `UACR & Proteinuria` (`{group_imps['90d']['xgboost']['UACR & Proteinuria']:.2f}%` at 90d, `{group_imps['180d']['xgboost']['UACR & Proteinuria']:.2f}%` at 180d in XGBoost), `CKD Stage & AKI History` (`{group_imps['90d']['xgboost']['CKD Stage & AKI History']:.2f}%` / `{group_imps['180d']['xgboost']['CKD Stage & AKI History']:.2f}%`), `Medication Indicators` (`{group_imps['90d']['xgboost']['Medication Indicators']:.2f}%` / `{group_imps['180d']['xgboost']['Medication Indicators']:.2f}%`), `Electrolytes & Chemistry` (`{group_imps['90d']['xgboost']['Electrolytes & Chemistry']:.2f}%` / `{group_imps['180d']['xgboost']['Electrolytes & Chemistry']:.2f}%`), `Diabetes & Hypertension`, and `Hemoglobin` contribute secondary stratification.",
        "",
        "---",
        "",
        "## 5. Consolidated Subgroup Performance (Locked Test XGBoost + Platt)",
        "",
        f"Chart: `{chart_paths['subgroup_performance_comparison']}`",
        "",
        "| Horizon | Group Dimension | Subgroup | `n` | Positives | Sufficient? | PR-AUC | ROC-AUC | Screening Sensitivity |",
        "|---|---|---|---:|---:|---|---:|---:|---:|",
    ])
    for hk in ("90d", "180d"):
        sg = s4[hk]["models"]["xgboost"]["subgroups"]
        for dim, key_name in (("CKD Stage", "confirmed_ckd_stage"), ("Diabetes", "diabetes_status"), ("Hypertension", "hypertension_status")):
            for k, v in sg[key_name].items():
                suff = "Yes" if v.get("sufficient_sample") else "Insufficient Sample"
                pr_s = f"{v['pr_auc']:.4f}" if v.get("pr_auc") is not None else "—"
                roc_s = f"{v['roc_auc']:.4f}" if v.get("roc_auc") is not None else "—"
                sens = (v.get("at_screening_80") or {}).get("sensitivity")
                sens_s = f"{sens:.4f}" if sens is not None else "—"
                lines.append(f"| {hk} | {dim} | `{k}` | {v['count']:,} | {v['positives']:,} | {suff} | {pr_s} | {roc_s} | {sens_s} |")
        for k, v in sg["outcome_subtype"].items():
            suff = "Yes" if v.get("sufficient_sample") else "Insufficient Sample"
            lines.append(
                f"| {hk} | Outcome Subtype (`vs all neg`) | `{k}` | — | {v['positives']:,} | {suff} | "
                f"{v['vs_all_negatives_pr_auc']:.4f} | {v['vs_all_negatives_roc_auc']:.4f} | {v['sensitivity_at_screening_80']:.4f} |"
            )

    lines.extend([
        "",
        "---",
        "",
        "## 6. Generalization & Limitations",
        "",
        f"Chart: `{chart_paths['validation_vs_test_performance']}`",
        "",
        "- **Prevalence Shift & PR-AUC Delta:** Test positive prevalence is slightly lower than validation (`2.79%` vs `3.28%` at 90d; `10.63%` vs `12.70%` at 180d), explaining the `-0.0235` (90d) and `-0.0233` (180d) PR-AUC shifts on XGBoost, while rank discrimination (`ROC-AUC` `+0.0022` / `+0.0015`) and Brier Score (`-0.0025` / `-0.0045`) improved on test.",
        "- **Screening Recall Drift:** Frozen validation screening thresholds yielded `78.98%` (90d) and `78.35%` (180d) recall on test — within normal binomial sampling variance on `157` and `545` test positives (`no` post-hoc retuning performed).",
        "- **Synthetic Scope & External Validity:** Synthetic patient trajectories cannot substitute for prospective EHR validation across multi-site populations, uncoded comorbidities, and real-world care disparities.",
        "",
        "---",
        "",
        "## 7. Final Horizon-Specific Recommendations",
        "",
    ])
    for hk in ("90d", "180d"):
        rec = selection["recommendations"][hk]
        tm = rec["locked_test_metrics"]
        lines.append(f"### {hk.upper()} Recommendation: **{rec['recommended_model'].upper()} + {rec['calibration_method'].title()} Calibration**")
        lines.append(f"- **Test PR-AUC:** `{tm['pr_auc']:.4f}` | **Test ROC-AUC:** `{tm['roc_auc']:.4f}` | **Test Brier:** `{tm['brier_score']:.4f}` | **Test ECE:** `{tm['ece']:.4f}`")
        lines.append(f"- **Artifact:** `{rec['calibrated_artifact']}`")
        lines.append(f"- **Rationale:** {rec['selection_rationale']}")
        lines.append("")

    return "\n".join(lines)


def _render_executive_markdown(
    s1: dict[str, Any],
    s4: dict[str, Any],
    chart_paths: dict[str, str],
    selection: dict[str, Any],
) -> str:
    r90 = selection["recommendations"]["90d"]["locked_test_metrics"]
    r180 = selection["recommendations"]["180d"]["locked_test_metrics"]
    return "\n".join([
        "# PredictMed — Module 11 Executive Summary (Synthetic Dataset v1.1)",
        "",
        "> **Disclaimer:** Synthetic data evaluation only. Models are **not** clinically validated and **not** approved for clinical deployment.",
        "",
        "## Key Outcomes",
        "",
        f"- **Cohort & Governance:** `10,000` synthetic patients (`49,843` prediction index timestamps) partitioned cleanly at the patient level (`7,000` train / `1,500` validation / `1,500` locked test, zero overlap, strict `report_datetime <= t0` leakage prevention).",
        "- **Algorithms Evaluated:** Class-weighted Logistic Regression (baseline), Random Forest (`balanced_subsample`), and XGBoost (`scale_pos_weight`, `aucpr`), each paired with train-OOF probability calibration (Platt sigmoid vs. Isotonic) and frozen validation thresholds.",
        "",
        "## Final Recommended Models & Locked Test Performance",
        "",
        "| Horizon | Selected Model & Calibration | Locked Test N / Pos (%) | Test PR-AUC | Test ROC-AUC | Test Brier / ECE | Frozen Screening Threshold (`@Scr80`) | Test Recall / Precision / Specificity (`@Scr80`) | Test Alert Rate |",
        "|---|---|---|---:|---:|---:|---:|---|---:|",
        f"| **90-Day** | **XGBoost + Platt** | {s4['90d']['test_examples']:,} / {s4['90d']['test_positives']:,} ({s4['90d']['test_prevalence_pct']:.2f}%) | **{r90['pr_auc']:.4f}** | **{r90['roc_auc']:.4f}** | {r90['brier_score']:.4f} / {r90['ece']:.4f} | `{r90['screening_80_threshold']['threshold']:.4f}` | {r90['screening_80_threshold']['recall']*100:.1f}% / {r90['screening_80_threshold']['precision']*100:.1f}% / {r90['screening_80_threshold']['specificity']*100:.1f}% | {r90['screening_80_threshold']['positive_predicted_rate']*100:.2f}% |",
        f"| **180-Day** | **XGBoost + Platt** | {s4['180d']['test_examples']:,} / {s4['180d']['test_positives']:,} ({s4['180d']['test_prevalence_pct']:.2f}%) | **{r180['pr_auc']:.4f}** | **{r180['roc_auc']:.4f}** | {r180['brier_score']:.4f} / {r180['ece']:.4f} | `{r180['screening_80_threshold']['threshold']:.4f}` | {r180['screening_80_threshold']['recall']*100:.1f}% / {r180['screening_80_threshold']['precision']*100:.1f}% / {r180['screening_80_threshold']['specificity']*100:.1f}% | {r180['screening_80_threshold']['positive_predicted_rate']*100:.2f}% |",
        "",
        "## Operational Summary for Payer Care-Management Triage",
        "",
        "- At **90 days**, Platt-calibrated XGBoost identifies **`79.0%`** of all verified deterioration episodes (`124/157`) by flagging just **`6.21%`** of member-episodes (`349/5,624` alerts, **`35.5%` precision**, ~12.7× enrichment over the `2.79%` base rate).",
        "- At **180 days**, Platt-calibrated XGBoost achieves **`0.7930` PR-AUC** and **`0.9676` ROC-AUC**, capturing **`78.3%`** of deterioration events (`427/545`) at **`68.4%` precision** (`12.17%` alert rate).",
        "- **Top Predictors:** Longitudinal eGFR trajectories (`egfr_ols_slope_per_year_90d_3obs`), current renal level (`latest_egfr`, `latest_creatinine`), observation cadence, and albuminuria (`UACR` & change/missingness indicators).",
        "",
        "## Detailed Reports & Charts",
        "",
        "- Full Comparison: [MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md)",
        "- Structured Selection JSON: [MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json)",
        "- Complete Metrics Table: [MODULE_11_STEP_5_COMPLETE_METRICS.csv](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_COMPLETE_METRICS.csv)",
        f"- Charts Directory: `{Path(chart_paths['horizon_90d_model_comparison']).parent}` (`7` SVG figures)",
        "",
    ])


if __name__ == "__main__":
    res = generate_step11_5_reports()
    print(json.dumps(res, indent=2))

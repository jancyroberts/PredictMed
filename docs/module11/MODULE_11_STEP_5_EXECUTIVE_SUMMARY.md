# PredictMed — Module 11 Executive Summary (Synthetic Dataset v1.1)

> **Disclaimer:** Synthetic data evaluation only. Models are **not** clinically validated and **not** approved for clinical deployment.

## Key Outcomes

- **Cohort & Governance:** `10,000` synthetic patients (`49,843` prediction index timestamps) partitioned cleanly at the patient level (`7,000` train / `1,500` validation / `1,500` locked test, zero overlap, strict `report_datetime <= t0` leakage prevention).
- **Algorithms Evaluated:** Class-weighted Logistic Regression (baseline), Random Forest (`balanced_subsample`), and XGBoost (`scale_pos_weight`, `aucpr`), each paired with train-OOF probability calibration (Platt sigmoid vs. Isotonic) and frozen validation thresholds.

## Final Recommended Models & Locked Test Performance

| Horizon | Selected Model & Calibration | Locked Test N / Pos (%) | Test PR-AUC | Test ROC-AUC | Test Brier / ECE | Frozen Screening Threshold (`@Scr80`) | Test Recall / Precision / Specificity (`@Scr80`) | Test Alert Rate |
|---|---|---|---:|---:|---:|---:|---|---:|
| **90-Day** | **XGBoost + Platt** | 5,624 / 157 (2.79%) | **0.5503** | **0.9710** | 0.0176 / 0.0043 | `0.1233` | 79.0% / 35.5% / 95.9% | 6.21% |
| **180-Day** | **XGBoost + Platt** | 5,126 / 545 (10.63%) | **0.7930** | **0.9676** | 0.0404 / 0.0103 | `0.3919` | 78.3% / 68.4% / 95.7% | 12.17% |

## Operational Summary for Payer Care-Management Triage

- At **90 days**, Platt-calibrated XGBoost identifies **`79.0%`** of all verified deterioration episodes (`124/157`) by flagging just **`6.21%`** of member-episodes (`349/5,624` alerts, **`35.5%` precision**, ~12.7× enrichment over the `2.79%` base rate).
- At **180 days**, Platt-calibrated XGBoost achieves **`0.7930` PR-AUC** and **`0.9676` ROC-AUC**, capturing **`78.3%`** of deterioration events (`427/545`) at **`68.4%` precision** (`12.17%` alert rate).
- **Top Predictors:** Longitudinal eGFR trajectories (`egfr_ols_slope_per_year_90d_3obs`), current renal level (`latest_egfr`, `latest_creatinine`), observation cadence, and albuminuria (`UACR` & change/missingness indicators).

## Detailed Reports & Charts

- Full Comparison: [MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md)
- Structured Selection JSON: [MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json)
- Complete Metrics Table: [MODULE_11_STEP_5_COMPLETE_METRICS.csv](file:///d:/PredictMed/docs/module11/MODULE_11_STEP_5_COMPLETE_METRICS.csv)
- Charts Directory: `docs/plots/module11` (`7` SVG figures)

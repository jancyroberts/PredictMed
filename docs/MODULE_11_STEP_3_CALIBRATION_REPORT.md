# PredictMed — Module 11, Step 11.3: Probability Calibration & Decision Threshold Report

**Date:** 2026-12-16  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Modules:** [calibration.py](file:///d:/PredictMed/src/predictmed/ml/calibration.py), [thresholds.py](file:///d:/PredictMed/src/predictmed/ml/thresholds.py)  
**Metrics Artifact:** [MODULE_11_STEP_3_CALIBRATION_METRICS.json](file:///d:/PredictMed/docs/MODULE_11_STEP_3_CALIBRATION_METRICS.json)  
**Plots:** [horizon_90d_reliability.svg](file:///d:/PredictMed/docs/plots/horizon_90d_reliability.svg), [horizon_90d_prob_dist.svg](file:///d:/PredictMed/docs/plots/horizon_90d_prob_dist.svg), [horizon_180d_reliability.svg](file:///d:/PredictMed/docs/plots/horizon_180d_reliability.svg), [horizon_180d_prob_dist.svg](file:///d:/PredictMed/docs/plots/horizon_180d_prob_dist.svg)

---

## 1. Leakage-Safe Calibration Methodology

1. **Zero Test Partition Access:** `test.parquet` was never loaded, inspected, calibrated on, or used for threshold selection. Checksums remained bit-identical before and after Step 11.3 (`90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`; `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`).
2. **Step 11.2 Base Models Preserved:** Existing Step 11.2 `.joblib` artifacts were never overwritten or retrained on validation/test data.
3. **Out-of-Fold Calibration Fit on `train.parquet` Only:** Using 5-fold `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` grouped by `patient_id`, out-of-fold raw probabilities were generated strictly within `train.parquet` (`27,133` rows / `885` positives at 90d; `24,785` rows / `3,273` positives at 180d). Fitting Platt sigmoid (`log-odds`) and Isotonic regression on train OOF rather than fitting directly on validation (`181` 90d positives) eliminates calibration overfitting on validation and preserves `validation.parquet` as a clean, unbiased evaluation split for method and threshold selection.
4. **Selection Rule:** Select the candidate among `{raw, platt, isotonic}` minimizing validation **Brier Score** (tie-broken by **ECE**), provided ranking `PR-AUC` does not drop by more than `0.020` due to isotonic monotonic ties.

---

## 2. Calibration Comparison Results (Validation Set)

### A. 90-Day Horizon (`val=5,510`, `positives=181` [3.285%])

| Model | Method | Brier Score | ECE (10-bin) | PR-AUC | ROC-AUC | Mean Prob | Median Prob | p95 Prob | Selected? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Logistic Regression** | Raw | 0.095380 | 0.137083 | 0.449667 | 0.955427 | 0.1699 | 0.0011 | 0.8739 | |
| **Logistic Regression** | **Platt** | **0.022895** | 0.004649 | **0.449667** | **0.955427** | **0.0326** | 0.0001 | 0.1876 | **Yes** |
| **Logistic Regression** | Isotonic | 0.022992 | **0.004571** | 0.428999 | 0.955017 | 0.0325 | 0.0004 | 0.2511 | |
| **Random Forest** | Raw | 0.033219 | 0.052155 | 0.532568 | 0.967734 | 0.0850 | 0.0027 | 0.5656 | |
| **Random Forest** | Platt | 0.020876 | **0.004559** | **0.532568** | **0.967734** | 0.0315 | 0.0002 | 0.1983 | |
| **Random Forest** | **Isotonic** | **0.020761** | 0.004991 | 0.517247 | 0.967235 | 0.0317 | 0.0003 | 0.2092 | **Yes** |
| **XGBoost** | Raw | 0.051328 | 0.075585 | 0.573782 | 0.968875 | 0.1084 | 0.0033 | 0.7955 | |
| **XGBoost** | **Platt** | **0.020090** | 0.003602 | **0.573782** | **0.968875** | **0.0329** | 0.0004 | 0.2290 | **Yes (Best 90d)** |
| **XGBoost** | Isotonic | 0.020230 | **0.001897** | 0.550392 | 0.967566 | 0.0327 | 0.0004 | 0.1927 | |

### B. 180-Day Horizon (`val=5,062`, `positives=643` [12.703%])

| Model | Method | Brier Score | ECE (10-bin) | PR-AUC | ROC-AUC | Mean Prob | Median Prob | p95 Prob | Selected? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **Logistic Regression** | Raw | 0.090853 | 0.120143 | 0.696743 | 0.946544 | 0.2472 | 0.0657 | 0.9308 | |
| **Logistic Regression** | Platt | 0.058547 | 0.016131 | **0.696743** | **0.946544** | 0.1213 | 0.0129 | 0.6627 | |
| **Logistic Regression** | **Isotonic** | **0.057390** | **0.009096** | 0.690353 | 0.946502 | 0.1217 | 0.0172 | 0.7678 | **Yes** |
| **Random Forest** | Raw | 0.050646 | 0.047460 | 0.811135 | 0.965531 | 0.1745 | 0.0335 | 0.9290 | |
| **Random Forest** | Platt | 0.045547 | 0.009078 | **0.811135** | **0.965531** | 0.1251 | 0.0105 | 0.8477 | |
| **Random Forest** | **Isotonic** | **0.045277** | **0.005033** | 0.800624 | 0.965314 | 0.1248 | 0.0091 | 0.8387 | **Yes** |
| **XGBoost** | Raw | 0.062552 | 0.079612 | 0.816260 | 0.966129 | 0.2066 | 0.0415 | 0.9511 | |
| **XGBoost** | **Platt** | **0.044958** | 0.008096 | **0.816260** | **0.966129** | **0.1242** | 0.0071 | 0.8116 | **Yes (Best 180d)** |
| **XGBoost** | Isotonic | 0.045114 | **0.005660** | 0.802621 | 0.965971 | 0.1242 | 0.0079 | 0.8400 | |

**Key Calibration Finding:**  
Post-hoc OOF calibration corrects the upward probability shift introduced by `class_weight="balanced"` and `scale_pos_weight`: for `XGBoost`, mean validation probability moves from `0.1084 -> 0.0329` at 90d (matching true `0.03285` prevalence) and `0.2066 -> 0.1242` at 180d (matching `0.1270` prevalence), while **Platt sigmoid** retains exact `PR-AUC` (`0.5738` / `0.8163`) without isotonic step-tie degradation.

---

## 3. Decision Threshold Selection & Payer Triage Trade-Offs

### A. 90-Day Horizon Thresholds (Calibrated Validation Set, `n=5,510`, `pos=181`)

| Model (Calibration) | Operating Point | Threshold | Precision | Recall / Sens. | Specificity | F1 | Alert Rate | `TN / FP / FN / TP` |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **XGBoost (Platt)** | Default `0.50` | 0.5000 | 0.6593 | 0.3315 | 0.9942 | 0.4412 | 1.65% | `5298 / 31 / 121 / 60` |
| **XGBoost (Platt)** | **Max-F1** | **0.2402** | 0.4809 | 0.6961 | 0.9745 | **0.5688** | 4.76% | `5193 / 136 / 55 / 126` |
| **XGBoost (Platt)** | **Screening `>=80%` Recall** | **0.1233** | 0.3388 | **0.8011** | 0.9469 | 0.4762 | 7.77% | `5046 / 283 / 36 / 145` |
| Random Forest (Isotonic) | Max-F1 | 0.3284 | 0.4788 | 0.6243 | 0.9769 | 0.5420 | 4.28% | `5206 / 123 / 68 / 113` |
| Random Forest (Isotonic) | Screening `>=80%` Recall | 0.1130 | 0.3135 | 0.8453 | 0.9371 | 0.4574 | 8.86% | `4994 / 335 / 28 / 153` |
| Logistic Regression (Platt) | Max-F1 | 0.2404 | 0.4798 | 0.5249 | 0.9807 | 0.5013 | 3.59% | `5226 / 103 / 86 / 95` |
| Logistic Regression (Platt) | Screening `>=80%` Recall | 0.1073 | 0.2824 | 0.8066 | 0.9304 | 0.4183 | 9.38% | `4958 / 371 / 35 / 146` |

### B. 180-Day Horizon Thresholds (Calibrated Validation Set, `n=5,062`, `pos=643`)

| Model (Calibration) | Operating Point | Threshold | Precision | Recall / Sens. | Specificity | F1 | Alert Rate | `TN / FP / FN / TP` |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **XGBoost (Platt)** | Default `0.50` | 0.5000 | 0.7595 | 0.7465 | 0.9656 | 0.7529 | 12.49% | `4267 / 152 / 163 / 480` |
| **XGBoost (Platt)** | **Max-F1** | **0.4328** | 0.7268 | 0.7900 | 0.9568 | **0.7571** | 13.81% | `4228 / 191 / 135 / 508` |
| **XGBoost (Platt)** | **Screening `>=80%` Recall** | **0.3919** | 0.7143 | **0.8009** | 0.9534 | 0.7551 | 14.24% | `4213 / 206 / 128 / 515` |
| Random Forest (Isotonic) | Max-F1 | 0.4706 | 0.7411 | 0.7745 | 0.9606 | 0.7574 | 13.28% | `4245 / 174 / 145 / 498` |
| Random Forest (Isotonic) | Screening `>=80%` Recall | 0.3613 | 0.6942 | 0.8227 | 0.9473 | 0.7530 | 15.05% | `4186 / 233 / 114 / 529` |
| Logistic Regression (Isotonic) | Max-F1 | 0.4277 | 0.6599 | 0.7123 | 0.9466 | 0.6851 | 13.71% | `4183 / 236 / 185 / 458` |
| Logistic Regression (Isotonic) | Screening `>=80%` Recall | 0.2697 | 0.5875 | 0.8040 | 0.9179 | 0.6789 | 17.38% | `4056 / 363 / 126 / 517` |

**Payer / Care-Management Triage Interpretation (Not a Clinical Treatment Rule):**  
At a calibrated 90-day risk score, the default `0.50` threshold misses two-thirds of deteriorating cases (`33.15%` sensitivity, `FN=121`) because true 90-day deterioration prevalence is only `3.28%`. Lowering the outreach flag to `0.1233` raises sensitivity to **`80.11%`** while flagging only **`7.77%`** of member-episodes (`33.88%` PPV — roughly 1 in 3 outreach reviews reflects sustained decline, vs. 1 in 30 unscreened). By contrast, `0.2402` (`max_f1`) halves outreach volume (`4.76%` flagged, `48.09%` PPV) when care-manager bandwidth is constrained. At `180` days, `0.3919` achieves `80.09%` sensitivity with `71.43%` PPV (`14.24%` outreach queue). These thresholds prioritize **care-management outreach and human-in-the-loop review queues**, not clinical treatment or diagnosis.

---

## 4. Saved Artifacts

- **90d (`models/module11/horizon_90d/`):** `calibrated_logistic_regression.joblib`, `calibrated_random_forest.joblib`, `calibrated_xgboost.joblib`, `calibration_config.json`, `thresholds.json`
- **180d (`models/module11/horizon_180d/`):** `calibrated_logistic_regression.joblib`, `calibrated_random_forest.joblib`, `calibrated_xgboost.joblib`, `calibration_config.json`, `thresholds.json`
- **Reports & Plots (`docs/`):** `MODULE_11_STEP_3_CALIBRATION_METRICS.json`, `MODULE_11_STEP_3_CALIBRATION_REPORT.md`, `plots/horizon_{90,180}d_{reliability,prob_dist}.svg`

---

## 5. Limitations

1. Synthetic patient generation mechanics govern base calibration alignment; external clinical validation is required before any clinical use.
2. Isotonic regression introduces minor PR-AUC step-tie losses (~`0.011`–`0.021`) due to piecewise-constant quantization; parametric Platt scaling avoids this cleanly on XGBoost.
3. With `181` validation positives at `90` days, threshold selection retains sampling uncertainty (`~±0.02–0.04` F1); Step 11.4 single-shot locked evaluation will quantify out-of-sample generalization once authorized.

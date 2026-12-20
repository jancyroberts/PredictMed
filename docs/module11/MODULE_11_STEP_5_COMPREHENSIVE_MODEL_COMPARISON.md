# PredictMed — Module 11, Step 11.5: Comprehensive Model Comparison

**Dataset:** `PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1` (Synthetic Longitudinal Cohort, 10,000 patients / 49,843 prediction examples, 55 leakage-free input features)  
**Source Artifacts Consolidated:** Steps 11.1–11.4 immutable JSON/CSV outputs  
**Evaluation Scope:** Single-shot locked test sets (`90d` SHA-256 `30ed86a7...`, `180d` SHA-256 `b7eea1ef...`)

> **Critical Notice:** All models were trained and evaluated strictly on **synthetic data**. Results measure pipeline performance under synthetic generative dynamics and **must not** be interpreted as external clinical validation or used for live medical deployment.

---

## 1. Dataset Lineage & Split Overview (Step 11.1)

| Horizon | Eligible Examples | Ineligible Excluded | Train Examples / Positives (%) | Validation Examples / Positives (%) | Locked Test Examples / Positives (%) |
|---|---:|---:|---|---|---|
| **90d** | 38,267 | 11,576 | 27,133 / 885 (3.26%) | 5,510 / 181 (3.28%) | 5,624 / 157 (2.79%) |
| **180d** | 34,973 | 14,870 | 24,785 / 3,273 (13.21%) | 5,062 / 643 (12.70%) | 5,126 / 545 (10.63%) |

---

## 2. Model Performance Comparison Across Train CV, Validation & Locked Test

### 90D Prediction Horizon

| Model | Calibration | CV PR-AUC | Val PR-AUC | **Test PR-AUC** | Val ROC-AUC | **Test ROC-AUC** | **Test Brier** | **Test ECE** | Test F1 (`@MaxF1`) | Test Prec / Rec / Spec (`@MaxF1`) | Test Prec / Rec / Spec (`@Scr80`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| **Logistic Regression** | Platt | 0.4005 | 0.4497 | **0.4037** | 0.9554 | **0.9605** | 0.0205 | 0.0070 | 0.4459 | 0.475 / 0.420 / 0.987 | 0.294 / 0.790 / 0.945 |
| **Random Forest** | Isotonic | 0.5326 | 0.5172 | **0.5201** | 0.9672 | **0.9702** | 0.0176 | 0.0033 | 0.5455 | 0.492 / 0.611 / 0.982 | 0.357 / 0.790 / 0.959 |
| **Xgboost** | Platt | 0.5474 | 0.5738 | **0.5503** | 0.9689 | **0.9710** | 0.0176 | 0.0043 | 0.5429 | 0.480 / 0.624 / 0.981 | 0.355 / 0.790 / 0.959 |

Chart: `docs/plots/module11/horizon_90d_model_comparison.svg`

### 180D Prediction Horizon

| Model | Calibration | CV PR-AUC | Val PR-AUC | **Test PR-AUC** | Val ROC-AUC | **Test ROC-AUC** | **Test Brier** | **Test ECE** | Test F1 (`@MaxF1`) | Test Prec / Rec / Spec (`@MaxF1`) | Test Prec / Rec / Spec (`@Scr80`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| **Logistic Regression** | Isotonic | 0.6776 | 0.6904 | **0.6618** | 0.9465 | **0.9488** | 0.0495 | 0.0069 | 0.6764 | 0.672 / 0.681 / 0.960 | 0.601 / 0.809 / 0.936 |
| **Random Forest** | Isotonic | 0.8032 | 0.8006 | **0.7794** | 0.9653 | **0.9652** | 0.0406 | 0.0062 | 0.7352 | 0.711 / 0.761 / 0.963 | 0.691 / 0.778 / 0.959 |
| **Xgboost** | Platt | 0.8030 | 0.8163 | **0.7930** | 0.9661 | **0.9676** | 0.0404 | 0.0103 | 0.7266 | 0.699 / 0.756 / 0.961 | 0.684 / 0.783 / 0.957 |

Chart: `docs/plots/module11/horizon_180d_model_comparison.svg`

---

## 3. Calibration & Threshold Trade-Off Analysis (Steps 11.3 & 11.4)

Chart: `docs/plots/module11/calibration_comparison.svg` | `docs/plots/module11/threshold_performance_comparison.svg`

### A. Raw vs. Platt vs. Isotonic Validation Calibration Summary

| Horizon | Model | Raw Val Brier / ECE | Platt Val Brier / ECE | Isotonic Val Brier / ECE | Selected | Locked Test Brier / ECE |
|---|---|---:|---:|---:|---|---:|
| 90d | Logistic Regression | 0.0954 / 0.1371 | 0.0229 / 0.0046 | 0.0230 / 0.0046 | **Platt** | 0.0205 / 0.0070 |
| 90d | Random Forest | 0.0332 / 0.0522 | 0.0209 / 0.0046 | 0.0208 / 0.0050 | **Isotonic** | 0.0176 / 0.0033 |
| 90d | Xgboost | 0.0513 / 0.0756 | 0.0201 / 0.0036 | 0.0202 / 0.0019 | **Platt** | 0.0176 / 0.0043 |
| 180d | Logistic Regression | 0.0909 / 0.1201 | 0.0585 / 0.0161 | 0.0574 / 0.0091 | **Isotonic** | 0.0495 / 0.0069 |
| 180d | Random Forest | 0.0506 / 0.0475 | 0.0455 / 0.0091 | 0.0453 / 0.0050 | **Isotonic** | 0.0406 / 0.0062 |
| 180d | Xgboost | 0.0626 / 0.0796 | 0.0450 / 0.0081 | 0.0451 / 0.0057 | **Platt** | 0.0404 / 0.0103 |

### B. Operating Threshold Trade-Offs on Locked Test (XGBoost + Platt)

| Horizon | Operating Point | Threshold | Precision (PPV) | Sensitivity (Recall) | Specificity | Alert Rate | `TN / FP / FN / TP` | Payer / Care-Management Operational Interpretation |
|---|---|---:|---:|---:|---:|---:|---|---|
| 90d | `default_0_50` | 0.5000 | 0.6885 | 0.2675 | 0.9965 | 1.08% | `5448 / 19 / 115 / 42` | High PPV but misses most positives at 3% 90d incidence |
| 90d | `max_f1` | 0.2402 | 0.4804 | 0.6242 | 0.9806 | 3.63% | `5361 / 106 / 59 / 98` | Balanced alert precision and case capture for constrained care-manager capacity |
| 90d | `high_sensitivity_screening` | 0.1233 | 0.3553 | 0.7898 | 0.9588 | 6.21% | `5242 / 225 / 33 / 124` | High-recall triage screen (~10x enrichment at 90d) for human review queues |
| 180d | `default_0_50` | 0.5000 | 0.7230 | 0.7138 | 0.9675 | 10.50% | `4432 / 149 / 156 / 389` | High PPV but misses most positives at 3% 90d incidence |
| 180d | `max_f1` | 0.4328 | 0.6995 | 0.7560 | 0.9614 | 11.49% | `4404 / 177 / 133 / 412` | Balanced alert precision and case capture for constrained care-manager capacity |
| 180d | `high_sensitivity_screening` | 0.3919 | 0.6843 | 0.7835 | 0.9570 | 12.17% | `4384 / 197 / 118 / 427` | High-recall triage screen (~10x enrichment at 90d) for human review queues |

---

## 4. Feature Importance & Predictive Domain Analysis

Chart: `docs/plots/module11/feature_importance_comparison.svg`

*(Weights extracted purely read-only from frozen Step 11.2 `.joblib` artifacts; associations reflect synthetic predictor relationships, not causal or clinical proof.)*

| Feature Group | 90d LR (% `|coef|`) | 90d RF (%) | 90d XGB (%) | 180d LR (% `|coef|`) | 180d RF (%) | 180d XGB (%) |
|---|---:|---:|---:|---:|---:|---:|
| eGFR & Creatinine | 59.76% | 39.37% | **38.16%** | 48.13% | 31.84% | **22.04%** |
| eGFR Trends & Rates | 2.41% | 26.52% | **16.38%** | 6.04% | 37.51% | **23.13%** |
| UACR & Proteinuria | 3.48% | 2.87% | **5.43%** | 3.74% | 6.30% | **7.62%** |
| Obs Frequency & Missingness | 5.03% | 21.01% | **16.37%** | 4.61% | 17.11% | **23.38%** |
| CKD Stage & AKI History | 17.36% | 2.17% | **7.54%** | 27.60% | 1.06% | **10.16%** |
| Diabetes & Hypertension | 0.70% | 1.88% | **3.24%** | 1.82% | 1.67% | **2.39%** |
| Medication Indicators | 8.25% | 0.52% | **5.21%** | 5.00% | 0.31% | **4.34%** |
| Electrolytes & Chemistry | 0.18% | 3.29% | **3.83%** | 0.43% | 2.32% | **3.18%** |
| Hemoglobin | 0.06% | 0.72% | **0.62%** | 0.07% | 0.59% | **0.49%** |
| Demographics & Vitals | 2.77% | 1.65% | **3.22%** | 2.56% | 1.30% | **3.28%** |

- **90d vs. 180d Pattern Shift:** Short-term 90-day XGBoost concentrates heavily on point-in-time renal severity (`latest_egfr` `15.31%`, `latest_creatinine` `14.18%`, `eGFR & Creatinine` `38.16%` total), while 180-day XGBoost shifts weight toward longitudinal trajectory & cadence (`egfr_ols_slope_per_year_90d_3obs` `14.59%`, `egfr_count_365d` `10.56%`, `eGFR Trends & Rates` + `Obs Frequency & Missingness` `46.51%` combined).
- **Supporting Panels & Context:** `UACR & Proteinuria` (`5.43%` at 90d, `7.62%` at 180d in XGBoost), `CKD Stage & AKI History` (`7.54%` / `10.16%`), `Medication Indicators` (`5.21%` / `4.34%`), `Electrolytes & Chemistry` (`3.83%` / `3.18%`), `Diabetes & Hypertension`, and `Hemoglobin` contribute secondary stratification.

---

## 5. Consolidated Subgroup Performance (Locked Test XGBoost + Platt)

Chart: `docs/plots/module11/subgroup_performance_comparison.svg`

| Horizon | Group Dimension | Subgroup | `n` | Positives | Sufficient? | PR-AUC | ROC-AUC | Screening Sensitivity |
|---|---|---|---:|---:|---|---:|---:|---:|
| 90d | CKD Stage | `G1` | 207 | 0 | Insufficient Sample | — | — | — |
| 90d | CKD Stage | `G2` | 572 | 1 | Insufficient Sample | 0.0256 | 0.9335 | 0.0000 |
| 90d | CKD Stage | `G3a` | 682 | 6 | Insufficient Sample | 0.4333 | 0.9872 | 0.3333 |
| 90d | CKD Stage | `G3b` | 1,017 | 36 | Yes | 0.5088 | 0.9486 | 0.8333 |
| 90d | CKD Stage | `G4` | 852 | 53 | Yes | 0.4693 | 0.9315 | 0.7925 |
| 90d | CKD Stage | `G5` | 529 | 61 | Yes | 0.6625 | 0.9124 | 0.8197 |
| 90d | CKD Stage | `UNCONFIRMED` | 1,765 | 0 | Insufficient Sample | — | — | — |
| 90d | Diabetes | `non_diabetic` | 3,305 | 78 | Yes | 0.4876 | 0.9718 | 0.7821 |
| 90d | Diabetes | `diabetic` | 2,319 | 79 | Yes | 0.6141 | 0.9696 | 0.7975 |
| 90d | Hypertension | `normotensive` | 1,982 | 38 | Yes | 0.5935 | 0.9791 | 0.7368 |
| 90d | Hypertension | `hypertensive` | 3,642 | 119 | Yes | 0.5377 | 0.9670 | 0.8067 |
| 90d | Outcome Subtype (`vs all neg`) | `dialysis_initiation` | — | 60 | Yes | 0.4870 | 0.9789 | 0.8167 |
| 90d | Outcome Subtype (`vs all neg`) | `kidney_failure` | — | 36 | Yes | 0.3424 | 0.9799 | 0.8889 |
| 90d | Outcome Subtype (`vs all neg`) | `ckd_category_worsening_25` | — | 34 | Yes | 0.1378 | 0.9697 | 0.7647 |
| 90d | Outcome Subtype (`vs all neg`) | `sustained_egfr_decline_30` | — | 27 | Yes | 0.0958 | 0.9433 | 0.6296 |
| 180d | CKD Stage | `G1` | 195 | 3 | Insufficient Sample | 0.7193 | 0.9722 | 0.3333 |
| 180d | CKD Stage | `G2` | 526 | 24 | Yes | 0.5485 | 0.9035 | 0.4583 |
| 180d | CKD Stage | `G3a` | 639 | 41 | Yes | 0.7247 | 0.9536 | 0.7805 |
| 180d | CKD Stage | `G3b` | 921 | 117 | Yes | 0.7854 | 0.9503 | 0.7521 |
| 180d | CKD Stage | `G4` | 766 | 218 | Yes | 0.8274 | 0.9280 | 0.8165 |
| 180d | CKD Stage | `G5` | 463 | 142 | Yes | 0.8256 | 0.9191 | 0.8239 |
| 180d | CKD Stage | `UNCONFIRMED` | 1,616 | 0 | Insufficient Sample | — | — | — |
| 180d | Diabetes | `non_diabetic` | 3,012 | 268 | Yes | 0.7736 | 0.9692 | 0.7799 |
| 180d | Diabetes | `diabetic` | 2,114 | 277 | Yes | 0.8137 | 0.9649 | 0.7870 |
| 180d | Hypertension | `normotensive` | 1,803 | 116 | Yes | 0.8195 | 0.9786 | 0.7759 |
| 180d | Hypertension | `hypertensive` | 3,323 | 429 | Yes | 0.7870 | 0.9608 | 0.7855 |
| 180d | Outcome Subtype (`vs all neg`) | `dialysis_initiation` | — | 115 | Yes | 0.5503 | 0.9777 | 0.8000 |
| 180d | Outcome Subtype (`vs all neg`) | `kidney_failure` | — | 144 | Yes | 0.7117 | 0.9817 | 0.8472 |
| 180d | Outcome Subtype (`vs all neg`) | `ckd_category_worsening_25` | — | 120 | Yes | 0.4429 | 0.9605 | 0.7750 |
| 180d | Outcome Subtype (`vs all neg`) | `sustained_egfr_decline_30` | — | 166 | Yes | 0.4433 | 0.9536 | 0.7229 |

---

## 6. Generalization & Limitations

Chart: `docs/plots/module11/validation_vs_test_performance.svg`

- **Prevalence Shift & PR-AUC Delta:** Test positive prevalence is slightly lower than validation (`2.79%` vs `3.28%` at 90d; `10.63%` vs `12.70%` at 180d), explaining the `-0.0235` (90d) and `-0.0233` (180d) PR-AUC shifts on XGBoost, while rank discrimination (`ROC-AUC` `+0.0022` / `+0.0015`) and Brier Score (`-0.0025` / `-0.0045`) improved on test.
- **Screening Recall Drift:** Frozen validation screening thresholds yielded `78.98%` (90d) and `78.35%` (180d) recall on test — within normal binomial sampling variance on `157` and `545` test positives (`no` post-hoc retuning performed).
- **Synthetic Scope & External Validity:** Synthetic patient trajectories cannot substitute for prospective EHR validation across multi-site populations, uncoded comorbidities, and real-world care disparities.

---

## 7. Final Horizon-Specific Recommendations

### 90D Recommendation: **XGBOOST + Platt Calibration**
- **Test PR-AUC:** `0.5503` | **Test ROC-AUC:** `0.9710` | **Test Brier:** `0.0176` | **Test ECE:** `0.0043`
- **Artifact:** `models/module11/horizon_90d/calibrated_xgboost.joblib`
- **Rationale:** XGBoost + Platt achieved the highest 90-day CV (0.5474), validation (0.5738), and locked-test PR-AUC (0.5503) and ROC-AUC (0.9710), alongside lowest test Brier Score (0.0176) and Platt probability preservation without isotonic step-tie ranking degradation. Random Forest + Isotonic achieved slightly lower test ECE (0.0033 vs 0.0043) and marginal +0.0026 F1/+0.0020 screening precision on test at its single cutoff, making RF a strong lightweight runner-up.

### 180D Recommendation: **XGBOOST + Platt Calibration**
- **Test PR-AUC:** `0.7930` | **Test ROC-AUC:** `0.9676` | **Test Brier:** `0.0404` | **Test ECE:** `0.0103`
- **Artifact:** `models/module11/horizon_180d/calibrated_xgboost.joblib`
- **Rationale:** XGBoost + Platt delivered the top 180-day validation (0.8163) and locked-test PR-AUC (0.7930), highest ROC-AUC (0.9676), lowest Brier Score (0.0404), and higher screening sensitivity (0.7835 vs 0.7780 for RF) while remaining well-calibrated (ECE 0.0103). Random Forest + Isotonic achieved lower ECE (0.0062) and slightly higher F1 (0.7352 vs 0.7266) at Max-F1, remaining the secondary baseline.

# PredictMed — Module 11, Step 11.4: Final Locked Test Evaluation Report

**Date:** 2026-12-16  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Evaluation Module:** [evaluation.py](file:///d:/PredictMed/src/predictmed/ml/evaluation.py)  
**Machine-Readable Results:** [MODULE_11_STEP_4_FINAL_TEST_METRICS.json](file:///d:/PredictMed/docs/MODULE_11_STEP_4_FINAL_TEST_METRICS.json)  
**Comparison CSV:** [MODULE_11_STEP_4_MODEL_COMPARISON.csv](file:///d:/PredictMed/docs/MODULE_11_STEP_4_MODEL_COMPARISON.csv)  
**Evaluation Plots (`docs/plots/`):**  
- [horizon_90d_test_confusion_matrices.svg](file:///d:/PredictMed/docs/plots/horizon_90d_test_confusion_matrices.svg), [horizon_90d_test_reliability.svg](file:///d:/PredictMed/docs/plots/horizon_90d_test_reliability.svg), [horizon_90d_test_pr_roc_curves.svg](file:///d:/PredictMed/docs/plots/horizon_90d_test_pr_roc_curves.svg)  
- [horizon_180d_test_confusion_matrices.svg](file:///d:/PredictMed/docs/plots/horizon_180d_test_confusion_matrices.svg), [horizon_180d_test_reliability.svg](file:///d:/PredictMed/docs/plots/horizon_180d_test_reliability.svg), [horizon_180d_test_pr_roc_curves.svg](file:///d:/PredictMed/docs/plots/horizon_180d_test_pr_roc_curves.svg)  
- [module11_step4_model_comparison.svg](file:///d:/PredictMed/docs/plots/module11_step4_model_comparison.svg)

> **Synthetic Data Notice:** Dataset v1.1 (`PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1`) is synthetic. Results evaluate generalization on synthetic longitudinal trajectories and **do not** constitute clinical validation or support clinical deployment.

---

## 1. Pre- & Post-Evaluation Integrity Verification

- `horizon_90d/test.parquet` SHA-256 (unchanged before and after evaluation):  
  `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
- `horizon_180d/test.parquet` SHA-256 (unchanged before and after evaluation):  
  `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
- All `6` Step 11.2 base `.joblib` files, `6` Step 11.3 `calibrated_*.joblib` files, `training_config.json`, `calibration_config.json`, and `thresholds.json` passed hash and existence verification both before and after evaluation (`0` modifications, `0` refitting/tuning calls).

---

## 2. Final Locked Test Comparison Across All Three Models

### A. 90-Day Horizon (`n = 5,624` examples across `1,436` patients, `157` positives [`2.7916%`])

| Model | Calibration | Test PR-AUC | Test ROC-AUC | Test Brier | Test ECE | Operating Point | Threshold | Precision | Recall / Sens. | Specificity | F1 | Accuracy | Alert Rate | FPR | FNR | `TN / FP / FN / TP` |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Logistic Regression** | Platt | 0.4037 | 0.9605 | 0.0205 | 0.0070 | Default `0.50` | 0.5000 | 0.5143 | 0.1146 | 0.9969 | 0.1875 | 0.9723 | 0.62% | 0.0031 | 0.8854 | `5450 / 17 / 139 / 18` |
| **Logistic Regression** | Platt | 0.4037 | 0.9605 | 0.0205 | 0.0070 | Frozen Max-F1 | 0.2404 | 0.4748 | 0.4204 | 0.9866 | 0.4459 | 0.9708 | 2.47% | 0.0134 | 0.5796 | `5394 / 73 / 91 / 66` |
| **Logistic Regression** | Platt | 0.4037 | 0.9605 | 0.0205 | 0.0070 | Frozen Screening 80% | 0.1073 | 0.2938 | 0.7898 | 0.9455 | 0.4283 | 0.9411 | 7.50% | 0.0545 | 0.2102 | `5169 / 298 / 33 / 124` |
| **Random Forest** | Isotonic | 0.5201 | 0.9702 | 0.0176 | **0.0033** | Default `0.50` | 0.5000 | 0.6727 | 0.2357 | 0.9967 | 0.3491 | 0.9755 | 0.98% | 0.0033 | 0.7643 | `5449 / 18 / 120 / 37` |
| **Random Forest** | Isotonic | 0.5201 | 0.9702 | 0.0176 | **0.0033** | Frozen Max-F1 | 0.3284 | **0.4923** | 0.6115 | 0.9819 | **0.5455** | 0.9716 | 3.47% | 0.0181 | 0.3885 | `5368 / 99 / 61 / 96` |
| **Random Forest** | Isotonic | 0.5201 | 0.9702 | 0.0176 | **0.0033** | Frozen Screening 80% | 0.1130 | **0.3573** | 0.7898 | **0.9592** | **0.4921** | 0.9545 | 6.17% | 0.0408 | 0.2102 | `5244 / 223 / 33 / 124` |
| **XGBoost [Prior Sel.]** | Platt | **0.5503** | **0.9710** | **0.0176** | 0.0043 | Default `0.50` | 0.5000 | **0.6885** | 0.2675 | 0.9965 | 0.3853 | **0.9762** | 1.08% | 0.0035 | 0.7325 | `5448 / 19 / 115 / 42` |
| **XGBoost [Prior Sel.]** | Platt | **0.5503** | **0.9710** | **0.0176** | 0.0043 | Frozen Max-F1 | 0.2402 | 0.4804 | **0.6242** | 0.9806 | 0.5429 | 0.9707 | 3.63% | 0.0194 | 0.3758 | `5361 / 106 / 59 / 98` |
| **XGBoost [Prior Sel.]** | Platt | **0.5503** | **0.9710** | **0.0176** | 0.0043 | Frozen Screening 80% | 0.1233 | 0.3553 | 0.7898 | 0.9588 | 0.4901 | 0.9541 | 6.21% | 0.0412 | 0.2102 | `5242 / 225 / 33 / 124` |

### B. 180-Day Horizon (`n = 5,126` examples across `1,441` patients, `545` positives [`10.6321%`])

| Model | Calibration | Test PR-AUC | Test ROC-AUC | Test Brier | Test ECE | Operating Point | Threshold | Precision | Recall / Sens. | Specificity | F1 | Accuracy | Alert Rate | FPR | FNR | `TN / FP / FN / TP` |
|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **Logistic Regression** | Isotonic | 0.6618 | 0.9488 | 0.0495 | 0.0069 | Default `0.50` | 0.5000 | 0.6948 | 0.6349 | 0.9668 | 0.6635 | 0.9315 | 9.72% | 0.0332 | 0.3651 | `4429 / 152 / 199 / 346` |
| **Logistic Regression** | Isotonic | 0.6618 | 0.9488 | 0.0495 | 0.0069 | Frozen Max-F1 | 0.4277 | 0.6721 | 0.6807 | 0.9605 | 0.6764 | 0.9307 | 10.77% | 0.0395 | 0.3193 | `4400 / 181 / 174 / 371` |
| **Logistic Regression** | Isotonic | 0.6618 | 0.9488 | 0.0495 | 0.0069 | Frozen Screening 80% | 0.2697 | 0.6008 | **0.8092** | 0.9360 | 0.6896 | 0.9226 | 14.32% | 0.0640 | 0.1908 | `4288 / 293 / 104 / 441` |
| **Random Forest** | Isotonic | 0.7794 | 0.9652 | 0.0406 | **0.0062** | Default `0.50` | 0.5000 | **0.7361** | 0.7064 | **0.9699** | **0.7210** | **0.9419** | 10.20% | 0.0301 | 0.2936 | `4443 / 138 / 160 / 385` |
| **Random Forest** | Isotonic | 0.7794 | 0.9652 | 0.0406 | **0.0062** | Frozen Max-F1 | 0.4706 | **0.7106** | **0.7615** | **0.9631** | **0.7352** | **0.9417** | 11.39% | 0.0369 | 0.2385 | `4412 / 169 / 130 / 415` |
| **Random Forest** | Isotonic | 0.7794 | 0.9652 | 0.0406 | **0.0062** | Frozen Screening 80% | 0.3613 | **0.6906** | 0.7780 | **0.9585** | **0.7317** | **0.9393** | 11.98% | 0.0415 | 0.2220 | `4391 / 190 / 121 / 424` |
| **XGBoost [Prior Sel.]** | Platt | **0.7930** | **0.9676** | **0.0404** | 0.0103 | Default `0.50` | 0.5000 | 0.7230 | 0.7138 | 0.9675 | 0.7184 | 0.9405 | 10.50% | 0.0325 | 0.2862 | `4432 / 149 / 156 / 389` |
| **XGBoost [Prior Sel.]** | Platt | **0.7930** | **0.9676** | **0.0404** | 0.0103 | Frozen Max-F1 | 0.4328 | 0.6995 | 0.7560 | 0.9614 | 0.7266 | 0.9395 | 11.49% | 0.0386 | 0.2440 | `4404 / 177 / 133 / 412` |
| **XGBoost [Prior Sel.]** | Platt | **0.7930** | **0.9676** | **0.0404** | 0.0103 | Frozen Screening 80% | 0.3919 | 0.6843 | 0.7835 | 0.9570 | 0.7305 | 0.9385 | 12.17% | 0.0430 | 0.2165 | `4384 / 197 / 118 / 427` |

---

## 3. Validation-vs-Test Comparison

| Horizon | Model | Val → Test PR-AUC (Delta) | Val → Test ROC-AUC (Delta) | Val → Test Brier (Delta) | Val → Test ECE (Delta) | Val → Test F1 (`@Max-F1`) | Val → Test Recall (`@Scr80`) |
|---|---|---:|---:|---:|---:|---:|---:|
| **90d** | Logistic Regression | 0.4497 → 0.4037 (-0.0460) | 0.9554 → 0.9605 (+0.0051) | 0.0229 → 0.0205 (-0.0024) | 0.0046 → 0.0070 (+0.0023) | 0.5013 → 0.4459 | 0.8066 → 0.7898 |
| **90d** | Random Forest | 0.5172 → 0.5201 (+0.0029) | 0.9672 → 0.9702 (+0.0030) | 0.0208 → 0.0176 (-0.0032) | 0.0050 → 0.0033 (-0.0017) | 0.5420 → 0.5455 | 0.8453 → 0.7898 |
| **90d** | **XGBoost** | **0.5738 → 0.5503 (-0.0235)** | **0.9689 → 0.9710 (+0.0022)** | **0.0201 → 0.0176 (-0.0025)** | **0.0036 → 0.0043 (+0.0007)** | **0.5688 → 0.5429** | **0.8011 → 0.7898** |
| **180d** | Logistic Regression | 0.6904 → 0.6618 (-0.0285) | 0.9465 → 0.9488 (+0.0023) | 0.0574 → 0.0495 (-0.0079) | 0.0091 → 0.0069 (-0.0022) | 0.6851 → 0.6764 | 0.8040 → 0.8092 |
| **180d** | Random Forest | 0.8006 → 0.7794 (-0.0212) | 0.9653 → 0.9652 (-0.0001) | 0.0453 → 0.0406 (-0.0046) | 0.0050 → 0.0062 (+0.0012) | 0.7574 → 0.7352 | 0.8227 → 0.7780 |
| **180d** | **XGBoost** | **0.8163 → 0.7930 (-0.0233)** | **0.9661 → 0.9676 (+0.0015)** | **0.0450 → 0.0404 (-0.0045)** | **0.0081 → 0.0103 (+0.0022)** | **0.7571 → 0.7266** | **0.8009 → 0.7835** |

**Generalization Assessment:**  
`PR-AUC` changes (`-0.021` to `-0.024` for XGBoost) align with the lower baseline prevalence in the held-out test partition (`2.79%` vs `3.28%` at 90d; `10.63%` vs `12.70%` at 180d), whereas rank ordering (`ROC-AUC` `+0.0015` to `+0.0022` higher on test) and Brier Score (`-0.0025` to `-0.0045` lower on test) remained stable or improved with no signs of overfitting. While **XGBoost + Platt** holds the highest PR-AUC, ROC-AUC, and lowest Brier Score across both test horizons, **Random Forest + Isotonic** achieved the lowest ECE (`0.0033` / `0.0062`) and slightly higher F1 at the single frozen `max_f1` cutoff (`0.5455` vs `0.5429` at 90d; `0.7352` vs `0.7266` at 180d).

---

## 4. Subgroup Evaluation (Selected XGBoost + Platt)

*(Subgroups with `< 50` rows or `< 10` positives/negatives are marked **Insufficient Sample** to prevent misleading variance.)*

### A. Clinical Comorbidity & Stage Subgroups

| Horizon | Subgroup | Rows | Positives | Sufficient? | PR-AUC | ROC-AUC | Sensitivity (`@Scr80`) |
|---|---|---:|---:|---|---:|---:|---:|
| **90d** | Stage `G1` | 207 | 0 | Insufficient | — | — | — |
| **90d** | Stage `G2` | 572 | 1 | Insufficient | 0.0256 | 0.9335 | 0.0000 |
| **90d** | Stage `G3a` | 682 | 6 | Insufficient | 0.4333 | 0.9872 | 0.3333 |
| **90d** | Stage `G3b` | 1,017 | 36 | Yes | 0.5088 | 0.9486 | 0.8333 |
| **90d** | Stage `G4` | 852 | 53 | Yes | 0.4693 | 0.9315 | 0.7925 |
| **90d** | Stage `G5` | 529 | 61 | Yes | 0.6626 | 0.9124 | 0.8197 |
| **90d** | `UNCONFIRMED` CKD | 1,765 | 0 | Insufficient | — | — | — |
| **90d** | Diabetes = `0` / `1` | 3,305 / 2,319 | 78 / 79 | Yes / Yes | 0.4876 / 0.6141 | 0.9718 / 0.9696 | 0.7821 / 0.7975 |
| **90d** | Hypertension = `0` / `1` | 1,982 / 3,642 | 38 / 119 | Yes / Yes | 0.5935 / 0.5377 | 0.9791 / 0.9670 | 0.7368 / 0.8067 |
| **180d** | Stage `G1` | 195 | 3 | Insufficient | 0.7193 | 0.9722 | 0.3333 |
| **180d** | Stage `G2` | 526 | 24 | Yes | 0.5485 | 0.9035 | 0.4583 |
| **180d** | Stage `G3a` | 639 | 41 | Yes | 0.7247 | 0.9536 | 0.7805 |
| **180d** | Stage `G3b` | 921 | 117 | Yes | 0.7854 | 0.9503 | 0.7521 |
| **180d** | Stage `G4` | 766 | 218 | Yes | 0.8274 | 0.9280 | 0.8165 |
| **180d** | Stage `G5` | 463 | 142 | Yes | 0.8256 | 0.9191 | 0.8239 |
| **180d** | `UNCONFIRMED` CKD | 1,616 | 0 | Insufficient | — | — | — |
| **180d** | Diabetes = `0` / `1` | 3,012 / 2,114 | 268 / 277 | Yes / Yes | 0.7736 / 0.8137 | 0.9692 / 0.9649 | 0.7799 / 0.7870 |
| **180d** | Hypertension = `0` / `1` | 1,803 / 3,323 | 116 / 429 | Yes / Yes | 0.8195 / 0.7870 | 0.9786 / 0.9608 | 0.7759 / 0.7855 |

### B. Outcome Subtype Sensitivity (`XGBoost + Platt`, positives contrasted against all test negatives)

| Horizon | Outcome Subtype | Test Positives | Sensitivity `@Max-F1` | Sensitivity `@Scr80` | `vs_all_negatives` PR-AUC | `vs_all_negatives` ROC-AUC |
|---|---|---:|---:|---:|---:|---:|
| **90d** | `kidney_failure` | 36 | **0.7778** | **0.8889** | 0.3424 | 0.977+ (see JSON) |
| **90d** | `dialysis_initiation` | 60 | 0.6667 | **0.8167** | 0.4870 | — |
| **90d** | `ckd_category_worsening_25` | 34 | 0.5294 | 0.7647 | 0.1378 | — |
| **90d** | `sustained_egfr_decline_30` | 27 | 0.4444 | 0.6296 | 0.0958 | — |
| **180d** | `kidney_failure` | 144 | **0.8403** | **0.8472** | 0.7117 | 0.9817 |
| **180d** | `dialysis_initiation` | 115 | 0.7478 | **0.8000** | 0.5503 | 0.9777 |
| **180d** | `ckd_category_worsening_25` | 120 | 0.7250 | 0.7750 | 0.4429 | 0.9605 |
| **180d** | `sustained_egfr_decline_30` | 166 | 0.7108 | 0.7229 | 0.4433 | 0.9536 |

*(Exact 90d subtype ROC-AUC values are recorded inside [MODULE_11_STEP_4_FINAL_TEST_METRICS.json](file:///d:/PredictMed/docs/MODULE_11_STEP_4_FINAL_TEST_METRICS.json).)*

---

## 5. Caveats & Operational Limitations

1. **Frozen Screening Recall Shift:** Because validation screening thresholds targeted `80.0%` recall (`0.1233` at 90d, `0.3919` at 180d), test recall landed at **`78.98%`** (90d XGBoost/RF/LR) and **`78.35%`** (180d XGBoost) — ~`1–1.7%` below nominal `80%`, within expected binomial sampling variance for `157`–`545` positives. Thresholds were **not** retuned on test.
2. **Early-Stage Power:** `G1`, `G2`, and `G3a` have `0`–`6` positives over 90 days in the test partition and should not be interpreted quantitatively without larger cohorts.
3. **Synthetic Cohort Boundary:** All metrics evaluate synthetic Dataset v1.1 data only and require real-world external clinical validation before any healthcare decision support use.

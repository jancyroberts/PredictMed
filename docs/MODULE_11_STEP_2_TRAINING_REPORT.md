# PredictMed — Module 11, Step 11.2: Training & Validation Report

**Date:** 2026-12-16  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Training Script:** [training.py](file:///d:/PredictMed/src/predictmed/ml/training.py)  
**Metrics JSON:** [MODULE_11_STEP_2_TRAINING_METRICS.json](file:///d:/PredictMed/docs/MODULE_11_STEP_2_TRAINING_METRICS.json)  
**Status:** Step 11.2 Complete (`test.parquet` untouched & SHA-256 verified; final test evaluation deferred until calibration & Step 11.4 approval)

---

## 1. Environment & Isolation Summary

Installed solely inside the project virtual environment (`/mnt/d/PredictMed/.venv`; global system Python untouched):
- `scikit-learn == 1.10.0`
- `xgboost == 3.4.1`
- `scipy == 1.18.1`
- `joblib == 1.6.0`

Strict separation invariants verified:
- All preprocessors (`SimpleImputer`, missingness indicators, `StandardScaler`, `OneHotEncoder`) were wrapped inside `sklearn.pipeline.Pipeline` and fit **exclusively on training folds** (`CV`) and **`train.parquet`** (`final fit`).
- Hyperparameter selection used `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` grouped by `patient_id` (`0` patient overlap verified programmatically across every CV fold).
- Class imbalance handled via `class_weight="balanced"` (Logistic Regression), `class_weight="balanced_subsample"` (Random Forest), and `scale_pos_weight = neg / pos` (`29.6588` for 90d, `6.5726` for 180d in XGBoost with `eval_metric="aucpr"`).
- Locked test files verified unchanged before & after training:
  - `horizon_90d/test.parquet`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - `horizon_180d/test.parquet`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`

---

## 2. Horizon 1: 90-Day Prediction (`train=27,133`, `val=5,510`, `val_pos=181` [3.285%])

### Model Comparison on Validation Set

| Model | Best Hyperparameters | 5-Fold CV PR-AUC | Val PR-AUC | Val ROC-AUC | F1 (@0.5) | Precision / Recall (@0.5) | Sensitivity / Specificity (@0.5) | Brier Score | ECE (10-bin) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Logistic Regression** (`balanced`) | `alpha=0.2` | 0.4005 | 0.4497 | 0.9554 | 0.2867 | 0.1703 / 0.9061 | 90.61% / 85.01% | 0.0954 | 0.1371 |
| **Random Forest** (`balanced_subsample`) | `n_estimators=300, max_depth=16, min_samples_leaf=10, max_features='sqrt'` | 0.5326 | 0.5326 | 0.9677 | 0.5104 | 0.3879 / 0.7459 | 74.59% / 96.00% | 0.0332 | 0.0522 |
| **XGBoost** (`scale_pos_weight=29.66`) **[Selected]** | `n_estimators=250, max_depth=6, learning_rate=0.03, subsample=0.8, colsample_bytree=0.7, min_child_weight=15, reg_lambda=10.0` | **0.5474** | **0.5738** | **0.9689** | 0.4338 | 0.2880 / 0.8785 | 87.85% / 92.63% | 0.0513 | 0.0756 |

- **Validation Confusion Matrices (`@ threshold = 0.50`):**
  - Logistic Regression: `TN=4,530, FP=799, FN=17, TP=164`
  - Random Forest: `TN=5,116, FP=213, FN=46, TP=135`
  - XGBoost: `TN=4,936, FP=393, FN=22, TP=159`
- **Selected Model (`xgboost`) Top-5 Feature Importances:**
  1. `num__latest_egfr` (`0.1531`)
  2. `num__latest_creatinine` (`0.1418`)
  3. `num__egfr_ols_slope_per_year_90d_3obs` (`0.0594`)
  4. `num__egfr_count_365d` (`0.0515`)
  5. `num__egfr_min_365d` (`0.0467`)

---

## 3. Horizon 2: 180-Day Prediction (`train=24,785`, `val=5,062`, `val_pos=643` [12.703%])

### Model Comparison on Validation Set

| Model | Best Hyperparameters | 5-Fold CV PR-AUC | Val PR-AUC | Val ROC-AUC | F1 (@0.5) | Precision / Recall (@0.5) | Sensitivity / Specificity (@0.5) | Brier Score | ECE (10-bin) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Logistic Regression** (`balanced`) | `alpha=0.2` | 0.6776 | 0.6967 | 0.9465 | 0.6414 | 0.4953 / 0.9098 | 90.98% / 86.51% | 0.0909 | 0.1201 |
| **Random Forest** (`balanced_subsample`) | `n_estimators=400, max_depth=12, min_samples_leaf=5, max_features=0.3` | **0.8032** | 0.8111 | 0.9655 | 0.7558 | 0.6870 / 0.8398 | 83.98% / 94.43% | 0.0506 | 0.0475 |
| **XGBoost** (`scale_pos_weight=6.57`) **[Selected]** | `n_estimators=250, max_depth=6, learning_rate=0.03, subsample=0.8, colsample_bytree=0.7, min_child_weight=15, reg_lambda=10.0` | 0.8030 | **0.8163** | **0.9661** | 0.7297 | 0.6133 / 0.9005 | 90.05% / 91.74% | 0.0626 | 0.0796 |

- **Validation Confusion Matrices (`@ threshold = 0.50`):**
  - Logistic Regression: `TN=3,823, FP=596, FN=58, TP=585`
  - Random Forest: `TN=4,173, FP=246, FN=103, TP=540`
  - XGBoost: `TN=4,054, FP=365, FN=64, TP=579`
- **Selected Model (`xgboost`) Top-5 Feature Importances:**
  1. `num__egfr_ols_slope_per_year_90d_3obs` (`0.1459`)
  2. `num__egfr_count_365d` (`0.1056`)
  3. `num__latest_egfr` (`0.0775`)
  4. `num__egfr_obs_per_year_365d` (`0.0564`)
  5. `num__latest_creatinine` (`0.0421`)

---

## 4. Saved Artifacts

- **90-Day Horizon (`models/module11/horizon_90d/`):**
  - `logistic_regression.joblib`, `random_forest.joblib`, `xgboost.joblib`, `training_config.json`
- **180-Day Horizon (`models/module11/horizon_180d/`):**
  - `logistic_regression.joblib`, `random_forest.joblib`, `xgboost.joblib`, `training_config.json`
- **Metrics & Docs:**
  - [MODULE_11_STEP_2_TRAINING_METRICS.json](file:///d:/PredictMed/docs/MODULE_11_STEP_2_TRAINING_METRICS.json)
  - [MODULE_11_STEP_2_TRAINING_REPORT.md](file:///d:/PredictMed/docs/MODULE_11_STEP_2_TRAINING_REPORT.md)

---

## 5. Key Observations & Caveats

1. **Calibration Shift from Class Weighting:** Uncalibrated `class_weight="balanced"` (Logistic Regression) and `scale_pos_weight` (XGBoost) yield elevated validation ECE (`0.0756`–`0.1371`) despite strong ranking (`PR-AUC` `0.5738` at 90d, `0.8163` at 180d; `ROC-AUC` `0.9689` / `0.9661`). Post-hoc probability calibration and operating-threshold tuning belong cleanly to the next step before any test evaluation.
2. **Synthetic Data Restriction:** Results reflect performance solely on synthetic v1.1 trajectories and **must not** be interpreted as clinical validation or used for deployment.

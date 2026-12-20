# PredictMed — Module 13, Step 4: Advanced Longitudinal eGFR Forecasting Model Development

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Dataset Source:** Module 13.2 Longitudinal Forecasting Datasets (`data/processed/v1.1/forecasting_datasets/`, synthetic Dataset `v1.1`)  
**Benchmark Reference:** Module 13.3 Selected Ridge Baseline + Persistence Reference  
**Validation Disclaimer:** **SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE.** Results evaluate nonlinear forecasting performance on synthetic Dataset `v1.1` validation partitions only and do not establish clinical accuracy or utility.

---

## 1. Dependencies, Safeguards & Data Partitions

- **Installed Regressors Used:**
  - `RandomForestRegressor` (`scikit-learn 1.10.0`)
  - `HistGradientBoostingRegressor` (`scikit-learn 1.10.0`)
  - `XGBRegressor` (`xgboost 3.4.1`, `tree_method="hist"`)
  - Zero new dependencies installed.
- **Sealed & Frozen Artifacts Verified Before & After Training:**
  - Module 13 `horizon_180d/test.parquet` SHA-256 unchanged: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - Module 13 `horizon_90d/test.parquet` SHA-256 unchanged: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`
  - Module 13.3 baseline artifacts (`models/module13/step3_baselines/`) and Module 11 locked test SHA-256 digests (`30ed86a7...`, `b7eea1ef...`) unchanged.
- **Partition Sizes (`train` / `validation`, Zero Patient Overlap):**
  - **180-Day (Primary):** Train = `17,465` rows (`4,910` patients) | Validation = `3,610` rows (`1,051` patients)
  - **90-Day (Secondary):** Train = `22,780` rows (`3,547` patients) | Validation = `4,648` rows (`761` patients)

---

## 2. Features, Preprocessing & Cross-Validation Tuning

- **Exact Feature Contract (`67` strictly causal features, `report_datetime <= t0`):** Preserves all `55` Module 11 features + `12` causal trajectory covariates (`0` overlap with `FORBIDDEN_TARGET_AND_PII_COLUMNS`).
- **Train-Only Tree Preprocessing:** Fold-local `ColumnTransformer(scale_numeric=False)` fitted exclusively inside each training fold (median+indicator imputation for 42 numerics, most-frequent for 21 binaries, `"MISSING"` + one-hot encoding for 4 categoricals; `96` transformed columns).
- **CV Methodology:** 5-fold `GroupKFold(n_splits=5)` grouped by `patient_id` inside `train.parquet`, testing both `"direct"` vs `"residual_delta"` (`latest_egfr + ΔeGFR`) target formulation, L1/L2 losses, and `"patient_balanced"` vs `"uniform"` training sample weights under primary selection criterion **CV patient-balanced MAE**.
- **Key Empirical CV Finding (`direct` vs `residual_delta`):** Across all 3 nonlinear families and both horizons, persistence-anchored `residual_delta` outperformed `direct` level fitting cleanly in CV (avoiding tree step-quantization across wide baseline eGFR `[2, 125]` ranges), e.g., `180d` HGBR CV Pat-MAE improved from `2.8850` (`direct`) to `2.8548` (`residual_delta`, MSE) and **`2.7493`** (`residual_delta`, `loss="absolute_error"`).
- **Winning CV Hyperparameters (All Output Clips Verified: `0` Out-of-Bounds Validation Predictions):**
  - **180-Day `hist_gradient_boosting` (Winner):** `target_mode="residual_delta", loss="absolute_error", learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0, sample_weight_mode="uniform"` (`CV Pat-MAE = 2.7493`, `train-val MAE gap = 0.3262`).
  - **180-Day `xgboost`:** `target_mode="residual_delta", objective="reg:absoluteerror", n_estimators=300, max_depth=5, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8, min_child_weight=10, reg_lambda=5.0, sample_weight_mode="uniform"` (`CV Pat-MAE = 2.7899`, `gap = 0.1591`).
  - **180-Day `random_forest`:** `target_mode="residual_delta", n_estimators=200, max_depth=10, min_samples_leaf=10, max_features=0.6, sample_weight_mode="uniform"` (`CV Pat-MAE = 2.8243`, `gap = 0.2641`).
  - **90-Day `hist_gradient_boosting` (Winner):** `target_mode="residual_delta", loss="absolute_error", learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0, sample_weight_mode="uniform"` (`CV Pat-MAE = 1.5511`, `train-val MAE gap = 0.2207`).
  - **90-Day `xgboost`:** `target_mode="residual_delta", objective="reg:absoluteerror", n_estimators=300, max_depth=5, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8, min_child_weight=10, reg_lambda=5.0, sample_weight_mode="uniform"` (`CV Pat-MAE = 1.5580`, `gap = 0.1457`).
  - **90-Day `random_forest`:** `target_mode="residual_delta", n_estimators=200, max_depth=12, min_samples_leaf=10, max_features=0.6, sample_weight_mode="patient_balanced"` (`CV Pat-MAE = 1.5573`, `gap = 0.4653`).

---

## 3. Full Validation Comparison Tables (`validation.parquet` Only; `test.parquet` Sealed)

### Table 1 — 180-Day Horizon (Primary; Validation `n = 3,610` rows across `1,051` patients)

| Model | Selected | Pat-Bal MAE | Pat-Bal RMSE | Pat-Bal R² | Visit MAE | Visit RMSE | Visit R² | P95 AE | Pat-Bal Bias | `G1-G2` Pat-MAE | `G3a-G3b` Pat-MAE | `G4-G5` Pat-MAE | Dir Acc (Pat-Bal) | Worsen Recall |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `persistence` | | `3.9101` | `5.8762` | `0.9689` | `3.5415` | `5.2439` | `0.9738` | `11.20` | `+2.4605` | `4.7314` | `6.0972` | `2.8646` | `0.4869` | `0.0000` |
| `linear_trend` | | `4.3656` | `6.7740` | `0.9587` | `3.4750` | `5.6427` | `0.9697` | `12.13` | `-0.5819` | `5.8399` | `5.4476` | `2.7060` | `0.5631` | `0.7234` |
| `ridge` (M13.3 Bench) | | `3.0895` | `5.0340` | `0.9772` | `2.2967` | `4.0054` | `0.9847` | `8.04` | `-0.2077` | `4.3356` | `4.0707` | `1.5373` | `0.6095` | `0.7054` |
| `elastic_net` | | `3.1522` | `5.1487` | `0.9761` | `2.3538` | `4.1111` | `0.9839` | `8.32` | `-0.2403` | `4.4657` | `4.1760` | `1.5626` | `0.6129` | `0.7221` |
| `random_forest` | | `2.8385` | **`4.7216`** | **`0.9799`** | `2.0754` | `3.7443` | `0.9867` | `7.30` | **`-0.0293`** | `4.1265` | `3.6220` | `1.2725` | `0.6461` | `0.6918` |
| **`hist_gradient_boosting`** | **✓** | **`2.7528`** | `4.7321` | `0.9798` | **`2.0160`** | **`3.7296`** | **`0.9868`** | **`7.28`** | `+0.2773` | **`4.0602`** | **`3.4716`** | **`1.2292`** | **`0.6624`** | `0.6809` |
| `xgboost` | | `2.7973` | `4.7944` | `0.9793` | `2.0492` | `3.7919` | `0.9863` | `7.46` | `+0.2251` | `4.0741` | `3.5836` | `1.2935` | `0.6585` | `0.6757` |

### Table 2 — 90-Day Horizon (Secondary; Validation `n = 4,648` rows across `761` patients)

| Model | Selected | Pat-Bal MAE | Pat-Bal RMSE | Pat-Bal R² | Visit MAE | Visit RMSE | Visit R² | P95 AE | Pat-Bal Bias | `G1-G2` Pat-MAE | `G3a-G3b` Pat-MAE | `G4-G5` Pat-MAE | Dir Acc (Pat-Bal) | Worsen Recall |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `persistence` | | `2.1265` | `3.3163` | `0.9661` | `1.7731` | `2.6891` | `0.9560` | `5.67` | `+1.3992` | `6.6936` | `3.2194` | `1.5477` | `0.5399` | `0.0000` |
| `linear_trend` | | `2.3009` | `3.8653` | `0.9539` | `1.6174` | `2.7099` | `0.9553` | `5.75` | `-0.6618` | `5.5950` | `3.0827` | `1.5600` | `0.5755` | `0.7365` |
| `ridge` (M13.3 Bench) | | `1.8232` | `2.9238` | `0.9736` | `1.2113` | `2.0012` | `0.9756` | `4.12` | `-0.2984` | `5.2946` | `2.5854` | `1.0545` | `0.6085` | `0.5854` |
| `elastic_net` | | `1.8748` | `2.9616` | `0.9730` | `1.2415` | `2.0165` | `0.9752` | `4.19` | `-0.3129` | `5.4681` | `2.5971` | `1.1029` | `0.5770` | `0.5497` |
| `random_forest` | | `1.6623` | `2.9770` | `0.9727` | `1.0989` | `1.9712` | `0.9763` | `3.73` | `-0.1054` | `5.8598` | `2.2563` | `0.9303` | `0.6629` | `0.5788` |
| **`hist_gradient_boosting`** | **✓** | **`1.5507`** | **`2.6474`** | **`0.9784`** | **`1.0548`** | **`1.8377`** | **`0.9794`** | **`3.52`** | **`-0.0599`** | **`4.8991`** | **`2.1776`** | **`0.9205`** | **`0.6790`** | **`0.6258`** |
| `xgboost` | | `1.5805` | `2.6874` | `0.9777` | `1.0691` | `1.8582` | `0.9790` | `3.62` | `-0.0720` | `5.0610` | `2.2198` | `0.9327` | `0.6757` | `0.6217` |

*(Provisional analytical direction bands preserved unchanged from Module 13.3: `±2.5` at `180d` and `±1.5 mL/min/1.73m²` at `90d`; not clinical diagnostic thresholds.)*

---

## 4. Model Selection & Justification

1. **Selected Model for Both Horizons (`180d` Primary & `90d` Secondary): `hist_gradient_boosting`** (`HistGradientBoostingRegressor` with `loss="absolute_error"` and `target_mode="residual_delta"`).
2. **Comparison vs Ridge Baseline:**
   - **`180d`:** Reduces patient-balanced validation MAE by **`-0.3367` (`-10.9%`: `3.0895 → 2.7528`)**, patient-balanced RMSE by **`-0.3019` (`-6.0%`: `5.0340 → 4.7321`)**, P95 error (`8.04 → 7.28`), and `|Err|>10` errors (`118 → 92`), while beating Ridge across **every CKD band** (`G1-G2`: `-0.2754`, `G3a-G3b`: `-0.5991`, `G4-G5`: `-0.3081`) and boosting direction accuracy (`0.6095 → 0.6624`).
   - **`90d`:** Reduces patient-balanced validation MAE by **`-0.2725` (`-14.9%`: `1.8232 → 1.5507`)**, patient-balanced RMSE by **`-0.2764` (`-9.5%`: `2.9238 → 2.6474`)**, P95 error (`4.12 → 3.52`), nears zero bias (`-0.2984 → -0.0599`), and beats Ridge across **every CKD band** (`G1-G2`: `-0.3955`, `G3a-G3b`: `-0.4078`, `G4-G5`: `-0.1340`).
   - **Why `random_forest` was rejected at `90d`:** Degraded `G1-G2` (`5.8598` vs Ridge `5.2946`, `+0.5652` worse) and patient-balanced RMSE (`2.9770 > 2.9238`), illustrating why patient-balanced & cross-stage gating prevents visit-weighted metric bias.
   - **Strong Runner-Up (`xgboost`):** Ranked second on both horizons (`2.7973` / `1.5805` Pat-MAE) with minimal overfitting gap (`0.1591` / `0.1457`).
   - **Top Predictive Signals (Validation Permutation / Gain):** `latest_egfr`, `egfr_slope_per_year_365d`, `egfr_ols_r2_365d`, `egfr_time_weighted_mean_180d/90d`, `days_since_previous_egfr`, and `egfr_abs_change_last`.

---

## 5. Generated Files, Artifacts & Verification Results

- **Code & Tests:** `src/predictmed/forecasting/advanced_models.py`, `src/predictmed/forecasting/train_advanced.py`, `tests/forecasting/test_step13_4_advanced.py`
- **Model Artifacts (`models/module13/step4_advanced/horizon_{180,90}d/`):** `random_forest.joblib`, `hist_gradient_boosting.joblib`, `xgboost.joblib`, `model_metadata.json`, `feature_manifest.json`, `hyperparameter_search_results.json`, `validation_evaluation_report.json`
- **Comparison Reports & SVG Charts:** `docs/module13/module13_4_advanced_metrics.json`, `docs/module13/module13_4_advanced_comparison.csv`, `docs/plots/module13/horizon_{180,90}d_advanced_pred_vs_obs.svg`, `docs/plots/module13/horizon_{180,90}d_advanced_comparison.svg`
- **Automated Test Execution:**
  - `PYTHONPATH=.:src .venv/bin/pytest -v tests/forecasting/`: **13 passed** in `24.39s` (`8` Module 13.2 + `3` Module 13.3 + `2` Module 13.4 safeguard, bounds, reproducibility, and seal tests).
  - `PYTHONPATH=.:src .venv/bin/pytest -v -m "not integration"`: **106 passed, 7 deselected** (`integration`-marked tests excluded) in `92.62s` across all non-integration API, ML, feature engineering, timeline, Kafka, and forecasting suites.
- **Limitations:** Synthetic Dataset `v1.1` only; `90d` `G1-G2` validation subset remains small (`74` rows / `58` patients); sealed `test.parquet` partitions remain uninspected pending final evaluation.

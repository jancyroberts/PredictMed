# PredictMed — Module 13, Step 3: Baseline eGFR Forecasting Model Development

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Dataset Source:** Module 13.2 Longitudinal Forecasting Datasets (`data/processed/v1.1/forecasting_datasets/`, synthetic Dataset `v1.1`)  
**Objectives:** Continuous future eGFR forecasting at **180 days (primary)** and **90 days (secondary)**. (`30d` excluded as experimental.)  
**Validation Disclaimer:** **SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE.** Results quantify algorithmic baseline behavior on synthetic data only and do not establish clinical accuracy or utility.

---

## 1. Experimental Safeguards & Data Partitions

- **Strict Split Isolation:** Models were trained and cross-validated (`GroupKFold(n_splits=5)` grouped by `patient_id`) **exclusively** on `train.parquet` and compared/selected on `validation.parquet`.
- **Sealed Test Partition Integrity:** Neither `horizon_180d/test.parquet` nor `horizon_90d/test.parquet` was loaded or inspected during training, preprocessing, hyperparameter selection, or reporting:
  - `horizon_180d/test.parquet` SHA-256 verified unchanged before & after: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - `horizon_90d/test.parquet` SHA-256 verified unchanged before & after: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`
  - Module 11 locked test SHA-256 checksums (`30ed86a7...`, `b7eea1ef...`) and Model 11/12 artifacts remain completely untouched.
- **Partition Counts:**
  - **180-Day (Primary):** Train = `17,465` rows (`4,910` patients) | Validation = `3,610` rows (`1,051` patients) | Patient overlap = `0`.
  - **90-Day (Secondary):** Train = `22,780` rows (`3,547` patients) | Validation = `4,648` rows (`761` patients) | Patient overlap = `0`.

---

## 2. Features & Preprocessing Contract

- **Exact Feature Contract (`67` causal features, strictly `report_datetime <= t0`):**
  - Preserves all `55` Module 11 `MODEL_FEATURES` plus `12` causal trajectory covariates (`egfr_time_weighted_mean_90d`, `egfr_time_weighted_mean_180d`, `egfr_time_weighted_mean_365d`, `egfr_std_365d`, `egfr_obs_span_days_365d`, `egfr_ols_r2_365d`, `egfr_ols_intercept_at_t0`, `egfr_abs_change_from_earliest_365d`, `egfr_rebound_from_min`, `egfr_prior_drop_with_recovery_flag`, `egfr_count_90d`, `egfr_count_180d`).
  - Verified disjoint from `FORBIDDEN_TARGET_AND_PII_COLUMNS` (`0` overlap).
- **Train-Only Preprocessing Pipeline (`ColumnTransformer`):**
  - `42` Numeric features: `SimpleImputer(strategy="median", add_indicator=True)` → `StandardScaler()`
  - `21` Binary features: `SimpleImputer(strategy="most_frequent")`
  - `4` Categorical features (`sex`, `confirmed_ckd_stage`, `latest_egfr_category`, `latest_uacr_category`): `SimpleImputer(strategy="constant", fill_value="MISSING")` → `OneHotEncoder(handle_unknown="ignore", sparse_output=False)`
  - Expands to `96` transformed columns; predictions clipped cleanly to documented physiological range `[1.0, 150.0]` (`0` validation predictions triggered out-of-bounds clipping across all 8 models).

---

## 3. Baseline Models & Controlled Hyperparameter Tuning

1. **Persistence (`persistence`):** Predicts `latest_egfr` at `t0`.
2. **Historical Linear Trend (`linear_trend`):** Extrapolates pre-index OLS trend `egfr_ols_intercept_at_t0 + egfr_slope_per_year_365d * (horizon_days / 365.25)`.
3. **Ridge Regression (`ridge`):** Grid over `alpha ∈ {0.1, 1.0, 10.0, 50.0, 200.0}` × `sample_weight_mode ∈ {"patient_balanced", "uniform"}` (10 trials × 5 CV folds).
   - **180d CV Winner:** `{"alpha": 0.1, "sample_weight_mode": "uniform"}` (`CV Pat-Balanced MAE = 3.1643`, `96/96` non-zero weights).
   - **90d CV Winner:** `{"alpha": 0.1, "sample_weight_mode": "uniform"}` (`CV Pat-Balanced MAE = 1.7491`, `96/96` non-zero weights).
4. **Elastic Net (`elastic_net`):** Grid over `alpha ∈ {0.05, 0.25, 1.0, 5.0}` × `l1_ratio ∈ {0.2, 0.5, 0.8}` × `sample_weight_mode ∈ {"patient_balanced", "uniform"}` (24 trials × 5 CV folds, `max_iter=15000`, zero convergence warnings).
   - **180d CV Winner:** `{"alpha": 0.05, "l1_ratio": 0.8, "sample_weight_mode": "uniform"}` (`CV Pat-Balanced MAE = 3.1707`, `40/96` non-zero weights).
   - **90d CV Winner:** `{"alpha": 0.05, "l1_ratio": 0.8, "sample_weight_mode": "uniform"}` (`CV Pat-Balanced MAE = 1.8123`, `27/96` non-zero weights).

---

## 4. Validation Comparison Tables

### Table 1 — 180-Day Horizon (Primary; Validation `n = 3,610` rows across `1,051` patients)

| Model | Selected | Pat-Bal MAE | Pat-Bal RMSE | Pat-Bal R² | Visit MAE | Visit RMSE | Visit R² | Med AE | P95 AE | Max \|Err\| | `\|Err\| > 10` | `\|Err\| > 20` | Pat-Bal Bias | Dir Acc (Pat-Bal) | Worsen Recall |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `persistence` | | `3.9101` | `5.8762` | `0.9689` | `3.5415` | `5.2439` | `0.9738` | `2.5000` | `11.2000` | `46.2000` | `235` | `22` | `+2.4605` | `0.4869` | `0.0000` |
| `linear_trend` | | `4.3656` | `6.7740` | `0.9587` | `3.4750` | `5.6427` | `0.9697` | `1.9002` | `12.1271` | `47.1330` | `280` | `43` | `-0.5819` | `0.5631` | `0.7234` |
| **`ridge`** | **✓** | **`3.0895`** | **`5.0340`** | **`0.9772`** | **`2.2967`** | **`4.0054`** | **`0.9847`** | `1.1362` | **`8.0365`** | `43.5555` | **`118`** | **`16`** | **`-0.2077`** | `0.6095` | `0.7054` |
| `elastic_net` | | `3.1522` | `5.1487` | `0.9761` | `2.3538` | `4.1111` | `0.9839` | `1.1233` | `8.3174` | `43.5324` | `123` | `21` | `-0.2403` | `0.6129` | `0.7221` |

### Table 2 — 90-Day Horizon (Secondary; Validation `n = 4,648` rows across `761` patients)

| Model | Selected | Pat-Bal MAE | Pat-Bal RMSE | Pat-Bal R² | Visit MAE | Visit RMSE | Visit R² | Med AE | P95 AE | Max \|Err\| | `\|Err\| > 10` | `\|Err\| > 20` | Pat-Bal Bias | Dir Acc (Pat-Bal) | Worsen Recall |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `persistence` | | `2.1265` | `3.3163` | `0.9661` | `1.7731` | `2.6891` | `0.9560` | `1.2000` | `5.6650` | `26.1000` | `39` | `2` | `+1.3992` | `0.5399` | `0.0000` |
| `linear_trend` | | `2.3009` | `3.8653` | `0.9539` | `1.6174` | `2.7099` | `0.9553` | `0.9142` | `5.7530` | `29.0284` | `55` | `5` | `-0.6618` | `0.5755` | `0.7365` |
| **`ridge`** | **✓** | **`1.8232`** | **`2.9238`** | **`0.9736`** | **`1.2113`** | **`2.0012`** | **`0.9756`** | `0.6911` | **`4.1150`** | **`21.4261`** | **`20`** | `1` | **`-0.2984`** | **`0.6085`** | `0.5854` |
| `elastic_net` | | `1.8748` | `2.9616` | `0.9730` | `1.2415` | `2.0165` | `0.9752` | `0.7439` | `4.1932` | `22.6307` | `22` | `1` | `-0.3129` | `0.5770` | `0.5497` |

*(Provisional analytical direction-agreement stability bands: `±2.5 mL/min/1.73m²` at `180d` [KDIGO 2012 `5/yr * 0.5yr`], `±1.5 mL/min/1.73m²` at `90d`; `worsening` if `Δ < -band`, `improving` if `Δ > +band`, `stable` otherwise. These are analytical evaluation bands, not clinical diagnostic rules. Persistence always predicts `Δ = 0` (`stable`), yielding `0.0000` recall on worsening trajectories.)*

---

## 5. Stage & eGFR-Band Validation Performance (Patient-Balanced MAE)

### Table 3 — Validation Patient-Balanced MAE by Baseline eGFR Range

| Horizon | eGFR Band (`n` rows / `pats`) | `persistence` | `linear_trend` | **`ridge`** | `elastic_net` | Ridge vs Persistence |
|---|---|---:|---:|---:|---:|---:|
| **180d** | `G1-G2 (>=60)` (`997` / `435`) | `4.7314` | `5.8399` | **`4.3356`** | `4.4657` | **`-0.3958` (`-8.4%`)** |
| **180d** | `G3a-G3b (30-59)` (`513` / `334`) | `6.0972` | `5.4476` | **`4.0707`** | `4.1760` | **`-2.0265` (`-33.2%`)** |
| **180d** | `G4-G5 (<30)` (`2,100` / `474`) | `2.8646` | `2.7060` | **`1.5373`** | `1.5626` | **`-1.3273` (`-46.3%`)** |
| **90d** | `G1-G2 (>=60)` (`74` / `58` — small sample) | `6.6936` | `5.5950` | **`5.2946`** | `5.4681` | **`-1.3990` (`-20.9%`)** |
| **90d** | `G3a-G3b (30-59)` (`899` / `425`) | `3.2194` | `3.0827` | **`2.5854`** | `2.5971` | **`-0.6340` (`-19.7%`)** |
| **90d** | `G4-G5 (<30)` (`3,675` / `527`) | `1.5477` | `1.5600` | **`1.0545`** | `1.1029` | **`-0.4932` (`-31.9%`)** |

### Table 4 — Validation Patient-Balanced MAE by Confirmed CKD Stage (`confirmed_ckd_stage`)

| Horizon | Stage (`n` rows) | `persistence` | `linear_trend` | **`ridge`** | `elastic_net` |
|---|---|---:|---:|---:|---:|
| **180d** | `G1` (`111`) / `G2` (`311`) | `7.5317` / `5.6785` | `9.6055` / `6.7940` | **`6.1351` / `4.4435`** | `6.3264` / `4.6132` |
| **180d** | `G3a` (`179`) / `G3b` (`418`) | `6.5632` / `5.0550` | `6.5797` / `4.5225` | **`5.0502` / `2.9803`** | `5.0706` / `3.0620` |
| **180d** | `G4` (`924`) / `G5` (`954`) | `3.0437` / `1.7018` | `2.4063` / `1.4659` | **`1.2003`** / `0.7156` | `1.2006` / **`0.6837`** |
| **180d** | `Unconfirmed/Missing` (`713`) | `4.5756` | `4.6706` | **`3.4225`** | `3.6193` |
| **90d** | `G1` (`18`, small) / `G2` (`81`) | **`5.3567`** / `5.9791` | `6.2030` / `6.2702` | `5.7785` / **`4.5220`** | `5.7353` / `4.6221` |
| **90d** | `G3a` (`192`) / `G3b` (`908`) | `4.1359` / `2.6064` | `3.9570` / `2.5408` | `3.1287` / **`2.0163`** | **`3.0788`** / `2.0792` |
| **90d** | `G4` (`1,476`) / `G5` (`1,828`) | `1.7546` / `0.9904` | `1.7126` / `0.8877` | **`1.0991` / `0.5416`** | `1.1509` / `0.5533` |
| **90d** | `Unconfirmed/Missing` (`145`) | `3.6552` | `2.7079` | `1.9525` | **`1.9032`** |

---

## 6. Model Selection Justification

1. **Selected Baseline (Both `180d` Primary and `90d` Secondary): `ridge`**
   - **Patient-Balanced & Visit-Weighted Gains:** At `180d`, Ridge reduces patient-balanced MAE by **`21.0%`** (`3.9101 → 3.0895`) and RMSE by **`14.3%`** (`5.8762 → 5.0340`). At `90d`, Ridge reduces patient-balanced MAE by **`14.3%`** (`2.1265 → 1.8232`) and RMSE by **`11.8%`** (`3.3163 → 2.9238`).
   - **Uniform Cross-Stage Improvement:** Unlike unregularized `linear_trend` (which degraded G1–G2 by `+1.1085` MAE at `180d` and increased outliers to `43` errors `> 20`), Ridge beats persistence simultaneously in **every major eGFR band** (`G1-G2`, `G3a-G3b`, `G4-G5`), halves median error (`2.50 → 1.14` at `180d`), cuts systematic decline over-prediction bias (`+2.46 → -0.21` at `180d`), and drops large errors `|Err| > 10` by ~50% (`235 → 118` at `180d`, `39 → 20` at `90d`).
   - **Ridge vs Elastic Net:** Elastic Net achieves near-identical validation accuracy with compact sparsity (`40/96` features at `180d`, `27/96` at `90d`), while Ridge achieves slightly lower patient-balanced MAE, RMSE, P95, and `|Err|>10` counts across both horizons.

---

## 7. Generated Artifacts, Visualizations & Automated Verification

### Source, Test & Deliverable Files
- Code: `src/predictmed/forecasting/baselines.py`, `src/predictmed/forecasting/evaluation_baselines.py`, `src/predictmed/forecasting/train_baselines.py`
- Artifacts (`models/module13/step3_baselines/horizon_{180,90}d/`): `persistence.joblib`, `linear_trend.joblib`, `ridge.joblib`, `elastic_net.joblib`, `model_metadata.json`, `feature_manifest.json`, `validation_evaluation_report.json`
- Reports & Charts: `docs/module13/module13_3_baseline_metrics.json`, `docs/module13/module13_3_baseline_comparison.csv`, `docs/plots/module13/horizon_{180,90}d_pred_vs_obs.svg`, `docs/plots/module13/horizon_{180,90}d_baseline_comparison.svg`
- Tests: `tests/forecasting/test_step13_3_baselines.py`

### Automated Test Execution
- `PYTHONPATH=.:src .venv/bin/pytest -v tests/forecasting/`: **11 passed** in `21.31s` (`8` Module 13.2 tests + `3` Module 13.3 safeguard, preprocessing, reproducibility, and seal tests).
- `PYTHONPATH=.:src .venv/bin/pytest -v -m "not integration"`: **104 passed, 7 deselected** (`integration`-marked tests excluded) in `92.53s` across all non-integration API, ML, feature engineering, timeline, Kafka, and forecasting suites.

### Limitations & Notes
1. **Synthetic Data Only:** All targets and covariates come from synthetic Dataset `v1.1`; no real-world clinical validation has occurred.
2. **Small-Sample 90d G1 Subgroup:** At `90d`, confirmed `G1` (`n=18`) and latest `G1` (`n=16`) are sparse due to ~6-month outpatient scheduling cadence in early CKD.
3. **Outpatient Non-Dialysis Scope:** Targets apply to pre-dialysis outpatient visits inside `±14d`; future clinical care decisions must never use predicted eGFR as a substitute for measured laboratory results.

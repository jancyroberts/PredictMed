# PredictMed — Module 13, Step 5: Locked Test Evaluation, Forecast Reliability & Prediction Intervals

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Dataset Source:** Module 13.2 Locked Test Partitions (`data/processed/v1.1/forecasting_datasets/`, synthetic Dataset `v1.1`)  
**Frozen Selected Model:** `HistGradientBoostingRegressor` (`target_mode="residual_delta"`, `loss="absolute_error"`) from Module 13.4  
**Validation Disclaimer:** **SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE.** Results reflect single-shot held-out synthetic Dataset `v1.1` evaluation only. Never describe a forecast as an observed laboratory result or use it for clinical decision-making.

---

## 1. Pre-Evaluation Audit & Frozen Configuration Verification

Before opening any test target values, the pre-evaluation audit confirmed:
- **Frozen Model Selection:** `hist_gradient_boosting` confirmed selected for both `180d` (primary) and `90d` (secondary) (`learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0, loss="absolute_error", target_mode="residual_delta", sample_weight_mode="uniform"`).
- **Exact Feature Contract:** Unchanged `67` strictly causal features (`report_datetime <= t0`, `0` forbidden target or PII columns).
- **Sealed Test Partition SHA-256 Hashes Verified Before & After:**
  - `horizon_180d/test.parquet`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340` (`3,727` rows across `1,053` unique patients; `0` overlap with `train`/`validation`).
  - `horizon_90d/test.parquet`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385` (`4,847` rows across `756` unique patients; `0` overlap with `train`/`validation`).
  - Module 11 locked test SHA-256 digests (`30ed86a7...`, `b7eea1ef...`), Module 13.3 baselines, and Module 13.4 artifacts remained completely untouched.
- **No Retuning or Reselection on Test:** Frozen `hist_gradient_boosting.joblib` was evaluated once; `ridge.joblib` and `persistence.joblib` were evaluated alongside strictly as comparison benchmarks.

---

## 2. One-Time Locked Test Performance Results

Uncertainty intervals around point estimates were computed via **1,000-replicate patient-cluster bootstrap** (resampling unique `patient_id` clusters with replacement so within-patient serial correlation is respected).

### Table 1 — 180-Day Horizon (Primary; Locked Test `n = 3,727` examples, `1,053` patients)

| Model | Pat-Bal MAE `[95% Cluster CI]` | Pat-Bal RMSE `[95% CI]` | Pat-Bal R² `[95% CI]` | Visit MAE `[95% CI]` | Visit RMSE | Med AE | P95 AE | Pat-Bal Bias | `G1-G2` (`989`/`439`) | `G3a-G3b` (`501`/`320`) | `G4-G5` (`2,237`/`479`) | Dir Acc (Pat-Bal) | Worsen Recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`hist_gradient_boosting`** | **`2.7011`** `[2.5127, 2.8943]` | **`4.6691`** `[4.1704, 5.1972]` | **`0.9800`** `[0.9746, 0.9843]` | **`1.9962`** `[1.8780, 2.1260]` | **`3.7455`** | **`0.9216`** | **`7.2379`** | **`+0.2372`** | **`4.0701`** | **`3.5761`** | **`1.1780`** | **`0.6866`** | **`0.6962`** |
| `ridge` (M13.3 Bench) | `3.1356` `[2.9279, 3.3464]` | `5.1183` `[4.6020, 5.6476]` | `0.9760` `[0.9701, 0.9808]` | `2.3172` `[2.1904, 2.4567]` | `4.0990` | `1.1335` | `8.4814` | `-0.2661` | `4.4631` | `4.1805` | `1.5491` | `0.6134` | `0.6949` |
| `persistence` | `3.9238` `[3.7150, 4.1589]` | `5.8904` `[5.4148, 6.4109]` | `0.9682` `[0.9613, 0.9737]` | `3.5014` `[3.3374, 3.6713]` | `5.2017` | `2.4000` | `11.0700` | `+2.3800` | `5.0492` | `5.8877` | `2.7765` | `0.4931` | `0.0000` |

### Table 2 — 90-Day Horizon (Secondary; Locked Test `n = 4,847` examples, `756` patients)

| Model | Pat-Bal MAE `[95% Cluster CI]` | Pat-Bal RMSE `[95% CI]` | Pat-Bal R² `[95% CI]` | Visit MAE `[95% CI]` | Visit RMSE | Med AE | P95 AE | Pat-Bal Bias | `G1-G2` (`85`/`56`) | `G3a-G3b` (`881`/`404`) | `G4-G5` (`3,881`/`521`) | Dir Acc (Pat-Bal) | Worsen Recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`hist_gradient_boosting`** | **`1.5925`** `[1.4359, 1.7402]` | `3.0625` `[2.4448, 3.7495]` | `0.9713` `[0.9557, 0.9825]` | **`1.0540`** `[0.9756, 1.1322]` | **`1.9585`** | **`0.5788`** | **`3.3836`** | **`+0.0394`** | **`5.7181`** | **`2.2510`** | **`0.8937`** | **`0.6861`** | **`0.6265`** |
| `ridge` (M13.3 Bench) | `1.7615` `[1.6140, 1.9042]` | **`3.0457`** `[2.5488, 3.6004]` | **`0.9716`** `[0.9588, 0.9806]` | `1.1764` `[1.1003, 1.2587]` | `2.0173` | `0.6762` | `3.8724` | `-0.1771` | `5.7360` | `2.5302` | `1.0040` | `0.6523` | `0.5941` |
| `persistence` | `2.2181` `[2.0438, 2.3856]` | `3.8157` `[3.1518, 4.4969]` | `0.9554` `[0.9383, 0.9675]` | `1.7662` `[1.6639, 1.8749]` | `2.8018` | `1.2000` | `5.4000` | `+1.5028` | `8.4756` | `3.3500` | `1.4516` | `0.5350` | `0.0000` |

### Table 3 — `latest_egfr_category` Patient-Balanced Test MAE (`hist_gradient_boosting`)

| Horizon | `G1` (`n`) | `G2` (`n`) | `G3a` (`n`) | `G3b` (`n`) | `G4` (`n`) | `G5` (`n`) |
|---|---:|---:|---:|---:|---:|---:|
| **180d** | `4.0668` (`383`) | `4.1871` (`606`) | `4.6293` (`143`) | `3.1345` (`358`) | `1.5028` (`917`) | `0.6531` (`1,320`) |
| **90d** | `8.3266` (`22`, small) | `4.4596` (`63`) | `3.2639` (`110`) | `2.0515` (`771`) | `1.1889` (`1,533`) | `0.5451` (`2,348`) |

*(Provisional analytical direction bands preserved unchanged: `±2.5` [`180d`] and `±1.5` [`90d`] mL/min/1.73m²; non-clinical thresholds.)*

---

## 3. Prediction Uncertainty & Conformal Interval Methodology

### Methodology (`uncertainty.py`)
- **Out-of-Fold Calibration Source:** Module 13.4 did not persist individual fold residuals, so 5-fold patient-grouped out-of-fold (OOF) residuals were generated strictly inside `train.parquet` (`GroupKFold(n_splits=5)`, zero patient overlap; `17,465` OOF rows across `4,910` patients for `180d`; `22,780` OOF rows across `3,547` patients for `90d`). **Test residuals were never used in calibration.**
- **Distinction Between Point Forecast & Prediction Interval:** The point forecast (`pred_hist_gradient_boosting`) estimates expected future eGFR (conditioned on `t0` trends), whereas the prediction interval `[pi_lower, pi_upper]` estimates the plausible range where an exchangeable new patient's observed future eGFR falls with target probability `1 - α` under synthetic v1.1 exchangeability (clipped cleanly to physiological domain `[1.0, 150.0]`).
- **Stage-Stratified (Mondrian) Patient-Weighted Conformal Calibration (Primary):** Because forecast error scales strongly with baseline eGFR stage (`G1-G2` MAE ~`4–6` vs `G4-G5` MAE ~`0.9–1.2`), weighted finite-sample conformal quantiles (using inverse patient visit count weights `w = 1 / n_{patient, band}` within each band so every patient receives unit calibration mass) were computed separately within `G1-G2 (>=60)`, `G3a-G3b (30-59)`, and `G4-G5 (<30)`, targeting **patient-balanced marginal coverage**.
- **Patient-Max Simultaneous Conformal (Secondary Sensitivity):** Evaluated using per-patient $\max |y - \hat{y}_{\text{OOF}}|$ inside each band to quantify intervals required when simultaneous coverage across *all* repeated visits of a patient is desired.

### Table 4 — Locked Test Conformal Interval Coverage & Widths (Primary Strategy: `mondrian_patient_weighted_marginal`)

| Horizon | Nominal Level | Pat-Bal Coverage | Visit Coverage | Patient-Simultaneous Cov | Outside Count (`N`) | Mean Width | Median Width | `G1-G2` Cov / Width | `G3a-G3b` Cov / Width | `G4-G5` Cov / Width |
|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **180d** | **80%** | **`0.8144`** | `0.8471` | `0.6382` | `570 / 3,727` | `6.61` | `3.29` | `0.8072 / 12.11` | `0.8072 / 10.59` | `0.8051 / 3.29` |
| **180d** | **90%** | **`0.9124`** | `0.9351` | `0.8234` | `242 / 3,727` | `10.22` | `5.35` | `0.9054 / 17.23` | `0.9193 / 18.07` | `0.9005 / 5.35` |
| **180d** | **95%** | **`0.9589`** | `0.9716` | `0.9117` | `106 / 3,727` | `14.62` | `8.18` | `0.9466 / 23.33` | `0.9469 / 26.18` | `0.9654 / 8.18` |
| **90d** | **80%** | **`0.8059`** | `0.8473` | `0.4934` | `740 / 4,847` | `3.59` | `2.76` | `0.7518 / 13.73` | `0.7720 / 6.24` | `0.8088 / 2.76` |
| **90d** | **90%** | **`0.9083`** | `0.9334` | `0.7249` | `323 / 4,847` | `5.34` | `4.11` | `0.8357 / 22.49` | `0.9040 / 9.10` | `0.9012 / 4.11` |
| **95%** | **95%** | **`0.9566`** | `0.9721` | `0.8690` | `135 / 4,847` | `7.82` | `5.73` | `0.9250 / 43.00` | `0.9552 / 13.65` | `0.9515 / 5.73` |

*(Secondary `mondrian_patient_max_simultaneous` achieves test patient-simultaneous coverage of **`79.6%` / `90.0%` / `94.0%`** at `180d` and **`77.5%` / `89.6%` / `93.9%`** at `90d`, with wider bands `9.23 / 13.61 / 18.13` [`180d`] and `5.82 / 8.11 / 10.79` [`90d`].)*

---

## 4. Forecast Reliability & Error Analysis

1. **Distribution Alignment Across Splits:** Mean `latest_egfr` and `target_egfr` align closely across `train / validation / test` (`180d` target means `33.89 / 35.51 / 34.67`; `90d` target means `18.83 / 18.75 / 18.82`), with near-zero test bias (`+0.2372` at `180d`, `+0.0394` at `90d` vs persistence `+2.3800` / `+1.5028`).
2. **Steady-State vs Acute/Extreme Events:** On non-extreme, non-AKI test targets (`180d`: `3,712` rows), HGBR achieves `Pat-MAE = 2.5834`, `Visit-MAE = 1.9267`, `R² = 0.9837` (`90d`: `4,841` rows, `Pat-MAE = 1.5402`, `Visit-MAE = 1.0372`). Even in `prior_dip_recovery_pattern` (`180d`: `512` rows / `277` patients), `Pat-MAE` is **`1.7169`** (`90d`: `1.2652`).
3. **Failure Modes & Extreme Errors:**
   - **Extreme Jumps (`|ΔeGFR| > 30`):** Rare sudden drops (`6` test rows at `180d`, `Pat-MAE = 33.34`, `max = 39.14`; `3` test rows at `90d`, `Pat-MAE = 27.81`, `max = 37.85`) cannot be predicted from routine outpatient covariates at `t0`. Those `3` rows at `90d` (`0.062%`, whereas validation had `0.00%`) explain why `90d` test `Pat-RMSE` was `3.0625` vs Ridge `3.0457` even while HGBR beat Ridge on MAE and P95.
   - **Acute Outpatient AKI Windows:** Observations where `index_in_aki_window=True` (`10` rows at `180d`, `Pat-MAE = 10.18`; `11` rows at `90d`, `Pat-MAE = 9.97`) or `target_in_aki_window=True` (`9` rows at `180d`, `Pat-MAE = 10.78`, overprediction bias `+8.72`) show sharp errors due to unmodeled acute renal insults.
   - **Sparse Early-CKD (`G1-G2`) Limitations at `90d`:** Only `85` test examples (`56` patients; `22` `G1`) qualify at `90d`. Coupled with occasional sharp fluctuating drops, `90d G1-G2` conformal intervals become very wide (`mean_width = 43.00` at `95%`) and slightly under-cover at `80%`/`90%` (`75.2%` / `83.6%`), whereas `180d` intervals achieve exact nominal coverage across every stage (`80.7%–96.5%`).
   - **Clipping Boundary Safety:** `0` unclipped test predictions fell `< 1.0` or `> 150.0` at either horizon.

---

## 5. Readiness Assessment & Artifacts

- **Inference Packaging Readiness:** **Ready for synthetic-data prototype packaging** — `180d` HistGradientBoosting (`Pat-MAE 2.7011`, `R² 0.9800`, calibrated `80/90/95%` Mondrian conformal intervals) and `90d` HistGradientBoosting (`Pat-MAE 1.5925`, `R² 0.9713`; with explicit early-stage sparsity warning for `G1-G2` at `90d`) have clean, deterministic `.joblib` + `conformal_calibrator.json` artifacts. Any downstream API/UI exposure **must** retain synthetic-only disclaimers, surface prediction intervals alongside point forecasts, and flag acute AKI / extreme-change uncertainty.
- **Generated Files:**
  - Modules & Tests: `src/predictmed/forecasting/uncertainty.py`, `src/predictmed/forecasting/final_evaluation.py`, `tests/forecasting/test_step13_5_final_evaluation.py`
  - Evaluation Artifacts (`models/module13/step5_final_evaluation/horizon_{180,90}d/`): `oof_calibration_residuals.parquet`, `conformal_calibrator.json`, `test_predictions.parquet` (pseudonymized `patient_ref`), `locked_test_evaluation_report.json`, `evaluation_metadata.json`
  - Summary CSVs/JSON & SVG Plots: `docs/module13/module13_5_locked_test_metrics.json`, `module13_5_locked_test_comparison.csv`, `module13_5_uncertainty_intervals.csv`, `module13_5_bootstrap_confidence_intervals.csv`, `docs/plots/module13/horizon_{180,90}d_test_{pred_vs_obs,error_distribution,interval_coverage_width}.svg`
- **Automated Verification Results:**
  - `PYTHONPATH=.:src .venv/bin/pytest -v tests/forecasting/`: **15 passed** in `18.31s` (`8` Module 13.2 + `3` Module 13.3 + `2` Module 13.4 + `2` Module 13.5 OOF conformal, interval monotonicity, pseudonymization, reproduction, and seal tests).
  - `PYTHONPATH=.:src .venv/bin/pytest -v -m "not integration"`: **108 passed, 7 deselected** (`integration`-marked tests excluded) in `112.01s` across all non-integration API, ML, feature engineering, timeline, Kafka, and forecasting suites.

# PredictMed — Module 13, Step 2: Longitudinal eGFR Forecast Target Generation

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Dataset Source:** `PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1` (canonical Hospital tables; unmodified)  
**Scope:** Leakage-free future outpatient eGFR forecast target generation (`180d` primary, `90d` secondary; `30d` retained as excluded/experimental).  
**Important Status:** Dataset & baseline preparation only. Advanced ML forecasting models are **not** trained in Step 13.2. All statistics reflect synthetic Dataset v1.1 validation structures only and do not establish clinical validity.

---

## 1. Executive Summary & Architectural Separation

| Item | Decision / Verified Outcome |
|---|---|
| **Primary Horizon** | `180 days` (`±14 days` window) — `24,802` usable targets across `7,014` patients (`70.14%` of cohort) |
| **Secondary Horizon** | `90 days` (`±14 days` window) — `32,275` usable targets across `5,064` patients (`50.64%` of cohort; G3a–G5 concentrated) |
| **Experimental / Excluded Horizon** | `30 days` — excluded as general-cohort target (`96.9%–98.4%` G4–G5 selection bias and `81%–91%` missing follow-up established in Module 13.1) |
| **Forecast Index Dates (`t0`)** | `97,518` valid pre-dialysis outpatient eGFR index events (`9,963` unique patients) requiring `>= 2` outpatient eGFR observations within `[t0 - 365d, t0]` spanning `>= 60.0 days` |
| **Point-in-Time Cutoff** | Strict `report_datetime <= t0` for all predictor labs/diagnoses/prescriptions; targets anchored strictly after `t0` (`target_collection_datetime > t0` and `target_report_datetime > t0`) |
| **Multiple Measurements Strategy** | Single nearest pre-dialysis outpatient eGFR to `index_collection_datetime + H` inside `[H - 14d, H + 14d]` (earliest `collection_datetime` then `result_id` deterministic tie-break) |
| **Dialysis (`N18.6`) Handling** | Never fabricates post-dialysis eGFRs; `4,853` (`180d`) and `2,479` (`90d`) unobserved post/peridialysis windows explicitly flagged `censored_dialysis = True` |
| **Patient-Level Splits** | Independent deterministic stratified `70 / 15 / 15` split (`seed = 20261217`): `7,000 train / 1,500 validation / 1,500 test`, `0` patient overlap; Module 11 locked test SHA-256 unchanged |
| **Baseline Feature Matrix** | `67` strictly causal features (`55` Module 11 features + `12` causal trajectory covariates); `0` forbidden target/PII columns; train/val persistence & OLS baselines ready (`test.parquet` locked/uninspected) |

---

## 2. Forecast Index Date Definition (`t0`)

Historical prediction index dates are constructed from `Hospital/lab_results.csv` (`test_code == "EGFR"`) joined with `Hospital/lab_reports.csv` and `Hospital/encounters.csv` under the following rules:

1. **Encounter Filter:** Only `Outpatient` encounters (`encounter_type == "Outpatient"`) qualify as index dates; all `2,082` acute/inpatient eGFR measurements are excluded from index anchors and forecast targets so acute inpatient renal shifts are not treated as steady-state outpatient baselines or targets.
2. **Causal Availability Timestamp (`t0`):** Prediction index timestamp is set to `t0 = index_report_datetime` (always `>= index_collection_datetime`), guaranteeing delayed laboratory results (`2–25h` report lag in Dataset v1.1) cannot leak into inputs at prediction time.
3. **Pre-Dialysis Eligibility:** Index visits with `t0 >= dialysis_date` (`ICD-10 N18.6`) are excluded (`0` observed eGFR measurements exist on/after `N18.6` in canonical v1.1).
4. **Minimum Longitudinal History:** Requires `>= 2` outpatient pre-dialysis eGFR observations with `report_datetime <= t0` inside `[t0 - 365d, t0]` and collection span `>= 60.0 days`, guaranteeing linear slope estimation (`egfr_slope_per_year_365d`, `egfr_ols_intercept_at_t0`) is strictly defined with zero missingness on every index event.
5. **Yield:** `97,518` valid index events across `9,963` unique patients (`99.63%` of the `10,000`-patient cohort).

---

## 3. Target Horizon & Window Tolerance Selection (`±7d` vs `±14d` vs `±30d`)

Targets are measured from biological sample collection timestamp (`target_anchor = index_collection_datetime + timedelta(days=H)`). Table 1 summarizes the empirical sensitivity audit (`target_generation_config.json`), evaluating structural window quality across all `97,518` index events while restricting baseline error comparison strictly to `train + validation` patients (`test` remains locked).

### Table 1 — Window Tolerance Sensitivity Analysis (All Eligible Index Events; Baseline MAE/RMSE on `train + validation` Only)

| Horizon | Tolerance | Usable Targets | Usable Patients (%) | Median \|Offset\| (d) | Multi-Meas Windows (%) | Max \|Mean − Nearest\| (eGFR) | Dialysis Censored | Missing Follow-up | Dev Persistence MAE / RMSE | Dev Linear Extrap MAE / RMSE |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **180d (Primary)** | `±7d` | `11,406` | `5,295` (`52.95%`) | `3.880` | `0` (`0.000%`) | `0.000` | `4,656` | `80,476` | `3.6223 / 5.3035` | `3.4994 / 5.7038` |
| **180d (Primary)** | **`±14d`** | **`24,802`** | **`7,014` (`70.14%`)** | **`7.875`** | **`10` (`0.040%`)** | **`9.200`** | **`4,853`** | **`66,819`** | **`3.4990 / 5.1861`** | **`3.4048 / 5.5976`** |
| **180d (Primary)** | `±30d` | `54,167` | `8,418` (`84.18%`) | `15.008` | `8,211` (`15.159%`) | `19.350` | `4,706` | `37,451` | `3.3037 / 4.9341` | `3.4596 / 5.6737` |
| **90d (Secondary)** | `±7d` | `17,634` | `4,547` (`45.47%`) | `3.073` | `5` (`0.028%`) | `0.650` | `2,414` | `77,191` | `1.8297 / 2.8572` | `1.6970 / 3.0153` |
| **90d (Secondary)** | **`±14d`** | **`32,275`** | **`5,064` (`50.64%`)** | **`6.069`** | **`30` (`0.093%`)** | **`1.650`** | **`2,479`** | **`62,442`** | **`1.7658 / 2.7883`** | **`1.6363 / 2.8929`** |
| **90d (Secondary)** | `±30d` | `51,017` | `5,752` (`57.52%`) | `10.925` | `5,827` (`11.422%`) | `18.200` | `2,402` | `43,697` | `1.7943 / 2.8538` | `1.7454 / 3.0563` |

### Scientific Justification for Selecting `±14 days`
1. **Why reject `±30d` despite higher sample count:** Widening to `±30d` creates **`8,211` (`15.16%`)** multi-measurement window collisions at `180d` and **`5,827` (`11.42%`)** at `90d`, where averaging vs selecting nearest can diverge by up to **`19.35 mL/min/1.73m²`**. Moreover, a `61-day` window represents `±33.3%` horizon uncertainty at `90d` (median offset `10.93d`), causes unregularized linear extrapolation at `180d` to degrade worse than persistence (`3.4596` vs `3.3037` MAE), and introduces target-window/dialysis boundary collisions where pre-dialysis measurements precede same-window `N18.6` onset (`0` such collisions occur at `±14d`).
2. **Why choose `±14d` over `±7d`:** `±7d` sacrifices almost half the cohort at `180d` (`52.95%` vs `70.14%` patients; `11,406` vs `24,802` rows), whereas `±14d` captures routine outpatient scheduling jitter (`median |offset| = 7.875d` at `180d`, `6.069d` at `90d`) while keeping multi-measurement collisions negligible (**`0.040%`** at `180d`, **`0.093%`** at `90d`).

---

## 4. Multiple Measurements & Repeated Visit Correlation

- **Inside Target Tolerance Windows (`10 / 24,802` at `180d`, `30 / 32,275` at `90d`):** Selected the single observed outpatient measurement with minimum `|collection_datetime - target_anchor_datetime|`, breaking exact ties deterministically by earliest `collection_datetime` then lexicographically smallest `result_id`. Mean window aggregation was rejected because averaging distinct visit dates muddies true elapsed horizon `target_horizon_elapsed_days` and dampens biological variance. Full window metadata (`target_window_obs_count`, `target_window_mean_egfr`, `target_delta_days`) is preserved in the audit schema.
- **Multiple Index Dates per Patient:** Because eligible patients contribute longitudinal visits (`180d`: `min=1`, `median=3.0`, `mean=3.536`, `max=25` usable visits/patient; `90d`: `min=1`, `median=5.0`, `mean=6.373`, `max=28`), downstream training and CV **must** group by `patient_id`. Each usable Parquet dataset includes `patient_visit_count_in_split` and `sample_weight_patient_balanced = 1.0 / patient_visit_count_in_split` so evaluation can report both **visit-weighted** and **patient-equal-weighted** error without treating repeated visits as independent patients.

---

## 5. Dialysis Censoring, Administrative Right-Censoring & Target Quality Audit

From `data/processed/v1.1/forecasting_datasets/target_quality_report.json` across all `97,518` index events (`study_max_collection_datetime = 2026-06-29 10:53:00`):

### Table 2 — Target Eligibility, Censoring & Clinical Pattern Breakdown (`±14d`)

| Category / Flag | 180-Day Primary (`N = 97,518`) | 90-Day Secondary (`N = 97,518`) | Handling Rule |
|---|---:|---:|---|
| **`observed` (`eligible_for_forecasting=True`)** | **`24,802`** (`7,014` pats) | **`32,275`** (`5,064` pats) | Valid observed outpatient pre-dialysis eGFR target |
| **`censored_dialysis` (`N18.6`)** | **`4,853`** | **`2,479`** | `N18.6` onset before/within target window with no pre-dialysis lab; `target_egfr = NULL`, never fabricated |
| **`censored_administrative`** | **`1,044`** | **`322`** | Target window extends past `2026-06-29 10:53:00` with no observed measurement |
| **`missing_followup`** | **`66,819`** | **`62,442`** | Window falls within study span, no outpatient eGFR observed (visit interval wider than `±14d` around landmark) |
| **`chronology_invalid` / `duplicate_blocked`** | **`0` / `0`** | **`0` / `0`** | Strictly verified `0` inverted timestamps or duplicate-timestamp collisions |
| **Index in AKI (`N17.9`) window** | `191` all / `66` usable | `191` all / `62` usable | Preserved & explicitly flagged (`index_in_aki_window`), not silently discarded |
| **Target in AKI (`N17.9`) window** | `37` usable | `17` usable | Preserved & explicitly flagged (`target_in_aki_window`) for sensitivity slicing |
| **Prior AKI (`N17.9`) history at `t0`** | `549` usable | `1,365` usable | Causal indicator (`prior_aki_history <= t0`) |
| **Prior dip-and-recovery trajectory (`<= t0`)** | `3,306` usable | `6,297` usable | Causal indicator (`prior_dip_recovery_pattern`) |
| **Extreme ΔeGFR (`|ΔeGFR| > 30`)** | `36` usable | `12` usable | Preserved & flagged (`is_extreme_change_gt30`) |

### Baseline CKD Stage Representation (`observed` Targets)

| Stage at `t0` (`latest_egfr_category`) | 180-Day Rows (`%`) | 90-Day Rows (`%`) |
|---|---:|---:|
| `G1` (`>=90`) | `2,395` (`9.66%`) | `99` (`0.31%`) |
| `G2` (`60–89.9`) | `4,107` (`16.56%`) | `415` (`1.29%`) |
| `G3a` (`45–59.9`) | `935` (`3.77%`) | `762` (`2.36%`) |
| `G3b` (`30–44.9`) | `2,464` (`9.93%`) | `5,405` (`16.75%`) |
| `G4` (`15–29.9`) | `6,083` (`24.53%`) | `9,970` (`30.89%`) |
| `G5` (`<15`) | `8,818` (`35.55%`) | `15,624` (`48.41%`) |

*(Note: `90d` predominantly captures G3b–G5 (`96.05%`) due to `~6m` visit cadence in G1–G2, whereas `180d` robustly represents every CKD stage G1–G5.)*

---

## 6. Independent Patient-Level Data Splitting (`patient_split_manifest.json`)

To comply with strict separation from Module 11 classification artifacts, Module 13 created an **independent deterministic stratified `70 / 15 / 15` patient-level split** across all `10,000` patients (`MODULE_13_SPLIT_SEED = 20261217`), stratified by baseline eGFR band × dialysis-ever × 180d target availability:

- **Train:** `7,000` patients (`17,465` usable 180d rows across `4,910` patients; `22,780` usable 90d rows across `3,547` patients)
- **Validation:** `1,500` patients (`3,610` usable 180d rows across `1,051` patients; `4,648` usable 90d rows across `761` patients)
- **Test (LOCKED):** `1,500` patients (`3,727` usable 180d rows across `1,053` patients; `4,847` usable 90d rows across `756` patients)
- **Patient Overlap:** `0` across all partition pairs.
- **Independence vs Module 11:** Cross-tabulating against Module 11's `7,000 / 1,500 / 1,500` classification splits confirms randomized independence (only `223 / 1,500` test patients coincide by chance vs `1,039` from M11 train and `238` from M11 validation). Both Module 11 locked test checksums (`30ed86a7...`, `b7eea1ef...`) remain byte-identical.

---

## 7. Baseline Forecasting Readiness (`train` & `validation` Only; `test` Locked)

All datasets expose `67` leakage-free causal features (`55` Module 11 features + `12` time-weighted/OLS/transient longitudinal eGFR covariates) with **`0%` missingness** on core anchors (`latest_egfr`, `egfr_slope_per_year_365d`, `egfr_ols_intercept_at_t0`, `age_years`, `sex`).

### Table 3 — Verified Baseline Error Readiness (`validation` Partition; `test.parquet` Uninspected)

| Horizon | Baseline | Visit-Weighted MAE | Visit-Weighted RMSE | Patient-Balanced MAE | Patient-Balanced RMSE |
|---|---|---:|---:|---:|---:|
| **`180d` (Val)** | **Persistence (`y_hat = latest_egfr`)** | `3.5415` | `5.2439` | `3.9101` | `5.8762` |
| **`180d` (Val)** | **Unregularized OLS Extrapolation** | `3.4750` | `5.6427` | `4.3656` | `6.7740` |
| **`90d` (Val)** | **Persistence (`y_hat = latest_egfr`)** | `1.7731` | `2.6891` | `2.1265` | `3.3163` |
| **`90d` (Val)** | **Unregularized OLS Extrapolation** | `1.6174` | `2.7099` | `2.3009` | `3.8653` |

**Key Diagnostic Finding:** On patient-equal-weighted evaluation (`sample_weight_patient_balanced`), unregularized linear trend extrapolation underperforms persistence (`4.3656` vs `3.9101` MAE at `180d`) because sparse 2-point historical slopes in G1–G2 patients amplify noise when extrapolated forward. This confirms the rationale for regularized shrinkage / covariate-adjusted forecasting models in Module 13.3+.

---

## 8. Data Leakage & Integrity Verification (`data_leakage_verification.json`)

Every generated row across `horizon_180d` (`24,802` rows) and `horizon_90d` (`32,275` rows) passed automated checks:
- `patient_overlap_train_val == 0`, `patient_overlap_train_test == 0`, `patient_overlap_val_test == 0`
- `forbidden_columns_in_features == 0` (`FORECASTING_MODEL_FEATURES ∩ FORBIDDEN_TARGET_AND_PII_COLUMNS = ∅`)
- `future_source_report_leaks == 0` (`latest_source_report_datetime <= index_datetime` on 100% of rows)
- `future_index_collection_leaks == 0` (`index_collection_datetime <= index_datetime`)
- `nonfuture_target_collection_leaks == 0` (`target_collection_datetime > index_collection_datetime`)
- `target_before_index_report_leaks == 0` (`target_collection_datetime > index_datetime`)
- `post_dialysis_target_leaks == 0`
- Locked test SHA-256 digests recorded:
  - `horizon_180d/test.parquet`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - `horizon_90d/test.parquet`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`
  - Module 11 `horizon_90d/test.parquet`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f` (intact)
  - Module 11 `horizon_180d/test.parquet`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4` (intact)

---

## 9. Generated Deliverables & Automated Verification

### Source & Test Modules Created
- `src/predictmed/forecasting/__init__.py`
- `src/predictmed/forecasting/config.py`
- `src/predictmed/forecasting/targets.py`
- `src/predictmed/forecasting/splitting.py`
- `src/predictmed/forecasting/quality.py`
- `src/predictmed/forecasting/pipeline.py`
- `tests/forecasting/test_step13_2_target_generation.py`

### Dataset & Report Artifacts Generated (`data/processed/v1.1/forecasting_datasets/`)
- `horizon_180d/train.parquet`, `validation.parquet`, `test.parquet`, `all_index_events_audit.parquet`
- `horizon_90d/train.parquet`, `validation.parquet`, `test.parquet`, `all_index_events_audit.parquet`
- `patient_split_assignments.parquet`
- `patient_split_manifest.json`
- `target_generation_config.json`
- `target_quality_report.json`
- `data_leakage_verification.json`

### Automated Test Execution
- `pytest -v tests/forecasting/test_step13_2_target_generation.py tests/ml/test_step11_1_dataset_prep.py`: **11 passed** in `17.00s` (`8` Module 13.2 tests + `3` Module 11.1 dataset prep regression tests).
- `PYTHONPATH=.:src pytest -v -m "not integration"`: **101 passed, 7 deselected** (`integration`-marked tests excluded cleanly) in `87.15s` across API, ML, feature engineering, timeline, Kafka, and forecasting suites.

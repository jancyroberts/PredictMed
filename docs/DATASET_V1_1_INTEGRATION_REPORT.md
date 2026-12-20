# PredictMed — Phase 1: Dataset v1.1 Integration & Independent Verification Report

**Project:** PredictMed – Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Dataset Integrated:** `PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1`  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Machine-Readable Validation Output:** [v1_1_validation_results.json](file:///d:/PredictMed/docs/v1_1_validation_results.json)  
**Independent Feature Summary Output:** `data/processed/v1.1/independent_features/feature_pipeline_summary.json`

---

## 1. Dataset Inventory

The source archive `data/raw/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1.zip` (`126,045,804` bytes, SHA-256 `2a542302ffeab41a34d2c388adf68ccb4945bc1cd73a45396b6828a1ef456977`) remains unmodified. All `31` files inside the archive extracted cleanly (`TESTZIP_BAD_FILE: None`) into `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/`. The original 20-patient development dataset (`data/raw/PredictMed_Initial_Development_Dataset`) remains completely preserved.

| Folder | File | Size (Bytes) | Role |
|---|---|---|---|
| `Documentation/` | `README.md` | 5,678 | Dataset documentation and anti-leakage guidance |
| `Documentation/` | `clinical_assumptions_and_references.md` | 6,725 | Clinical equations and staging assumptions |
| `Documentation/` | `generation_configuration.json` | 2,479 | Cohort size, horizons, splits, seeds |
| `Documentation/` | `data_dictionary.xlsx`, `dataset_summary.xlsx`, `clinical_consistency_report.xlsx`, `feature_completeness_report.xlsx`, `outcome_distribution_report.xlsx`, `patient_variation_summary.xlsx`, `validation_report.xlsx` | 966,761 total | Supplied workbooks (independently re-verified, not assumed accurate) |
| `Hospital/` | `patients.csv` | 1,628,473 | Patient master (10,000 patients) |
| `Hospital/` | `encounters.csv` | 35,771,612 | Clinical encounters |
| `Hospital/` | `diagnoses.csv` | 10,345,072 | ICD-10 diagnoses and CKD staging |
| `Hospital/` | `vitals.csv` | 12,709,698 | Longitudinal vital signs and BMI |
| `Hospital/` | `lab_reports.csv` | 83,295,668 | Laboratory report headers and dual timestamps |
| `Hospital/` | `lab_results.csv` | 308,226,049 | 43-analyte laboratory measurements |
| `Hospital/` | `prescriptions.csv` | 30,879,932 | Longitudinal prescriptions and dialysis orders |
| `Hospital/` | `Hospital_Data.xlsx` | 64,187,891 | Consolidated Excel workbook |
| `Insurance/` | `insurance_members.csv` | 638,020 | Payer member profiles |
| `Insurance/` | `insurance_policies.csv` | 2,745,336 | Insurance policies |
| `Insurance/` | `insurance_claims.csv` | 1,550,349 | Inpatient/dialysis payer claims |
| `Insurance/` | `Claimed_Members.xlsx`, `Insurance_Data.xlsx`, `Unclaimed_Members.xlsx` | 2,512,491 total | Insurance Excel workbooks |
| `ML_Dataset/` | `prediction_examples.csv` | 4,017,242 | 49,843 prediction index timestamps and split keys |
| `ML_Dataset/` | `synthetic_outcome_labels.csv` | 71,584,688 | 99,686 (90d + 180d) outcome label rows |
| `ML_Dataset/` | `model_feature_candidates.csv` | 8,758,133 | Supplied reference feature candidates |
| `ML_Dataset/` | `patient_split_assignments.csv` | 328,077 | 10,000 patient-level train/validation/test assignments |
| `ML_Dataset/` | `prediction_dataset_joined.csv` | 9,930,185 | Joined reference ML dataset |
| `generator/` | `generate_dataset.py`, `requirements.txt` | 177,638 total | Dataset generation and validation script |

---

## 2. Actual Record Counts for All Ten Canonical Tables

Total canonical records verified across the 10 CSV tables: **`4,861,887` rows**.

| Domain | Canonical Table | CSV Row Count | Iceberg (`lakehouse.predictmed_v1_1.*`) Count | Unique Primary Keys |
|---|---|---:|---:|---:|
| Hospital | `patients` | 10,000 | 10,000 | 10,000 (`patient_id`: `PAT000001`–`PAT010000`) |
| Hospital | `encounters` | 138,134 | 138,134 | 138,134 |
| Hospital | `diagnoses` | 56,831 | 56,831 | 56,831 |
| Hospital | `vitals` | 139,522 | 139,522 | 139,522 |
| Hospital | `lab_reports` | 447,795 | 447,795 | 447,795 |
| Hospital | `lab_results` | 3,793,908 | 3,793,908 | 3,793,908 |
| Hospital | `prescriptions` | 282,502 | 282,502 | 282,502 |
| Insurance | `insurance_members` | 6,030 | 6,030 | 6,030 |
| Insurance | `insurance_policies` | 32,091 | 32,091 | 32,091 |
| Insurance | `insurance_claims` | 5,070 | 5,070 | 5,070 |
| **Total** | **All 10 canonical tables** | **4,861,887** | **4,861,887** | **4,861,887** |

---

## 3. Schema Validation Results

- Verified against `predictmed.data.loader.TABLE_SPECS` using [v1_1_validator.py](file:///d:/PredictMed/src/predictmed/data/v1_1_validator.py):
  - All `10` canonical tables exist at the expected paths under `Hospital/` and `Insurance/`.
  - All `10` tables match the exact column names and column ordering in `TABLE_SPECS` (`0` column mismatches).
  - All primary keys are non-null and unique (`0` duplicates across `4,861,887` rows).
  - All numeric columns (`vitals`, `lab_results.result_value`, `insurance_policies`, `insurance_claims`) and date/timestamp columns parse without error (`0` unparseable values).
  - `lab_results` enforces exact mutual exclusion between numeric `result_value` and qualitative `result_text` (`0` rows with both populated or both null across `3,793,908` rows).
  - Extended `src/predictmed/features/units.py` and `src/predictmed/features/validation.py` to cover all `43` laboratory test codes in v1.1 (adding `UPCR`, `URINE_RBC`, `URINE_WBC`, qualitative dipstick/microscopy codes `URINE_PRO`/`URINE_GLU`/`URINE_BLOOD`/`URINE_CAST`, `FBG`, `RBG`, `PPBG`, `MG`, `HB`, `HCT`, `RBC`, `WBC`, `PLT`, `MCV`, `MCH`, `MCHC`, `FERRITIN`, `IRON`, `TIBC`, `TSAT`, `PTH`, `VITD`).

---

## 4. Structural Integrity Results

All **71 Structural** checks, **11 Chronology** checks, and **3 Insurance** checks in [v1_1_validation_results.json](file:///d:/PredictMed/docs/v1_1_validation_results.json) **PASSED (`0` failures, `0` flags)**:

- **Cohort & Orphan Checks:** Exactly `10,000` unique patients; every patient has `>= 1` encounter; every `lab_reports` row has `>= 1` `lab_results` row.
- **Foreign-Key Integrity (`0` violations):** Verified `patient_id` and `encounter_id` across `encounters`, `diagnoses`, `vitals`, `lab_reports`, `prescriptions`; `lab_results.lab_report_id -> lab_reports.lab_report_id`; nullable `patients.insurance_member_id -> insurance_members.insurance_member_id`; `insurance_policies` and `insurance_claims` FKs; encounter-level `patient_id` ownership; and claim-level `policy_id -> insurance_member_id` consistency.
- **Chronology & Payer Integrity (`0` violations):** Verified `report_datetime >= received_datetime >= collection_datetime` across all `447,795` lab reports; encounter discharge rules (`discharge_date` present iff `encounter_type == "Inpatient"`, `discharge_date >= encounter_date`); labs and vitals collected within encounter bounds; diagnosis/prescription dates aligned to encounter dates; `patients.registration_date == min(encounter_date)`; insurance claim timelines inside active policy windows; `approved_amount + rejected_amount == bill_amount` on settled claims; and demographic equality (`name`, `dob`, `gender`) between linked patients and insurance members.

---

## 5. Clinical Consistency Results

All **46 Clinical Consistency** checks passed independently (`0` failed, `0` flagged):

| Clinical Section | Checks Run | Passed | Key Independent Verifications |
|---|---:|---:|---|
| Renal & Albuminuria | 6 | 6 | `EGFR` matches CKD-EPI 2021 (race-free) from paired `CREAT`, DOB/collection age, and sex within `<= 0.06` across all eGFR reports; `0` eGFR reports on/after dialysis start (`N18.6`); `UACR = UALB / (UCREAT/100)` (`<= 0.11`); `UPCR = UPROT / UCREAT * 1000` (`<= 0.6`); `UPROT*10 >= UALB`; `UREA = BUN * 2.14` (`<= 0.16`). |
| CKD Staging & Persistence | 4 | 4 | Confirmed `N18.1`–`N18.5` diagnoses backed by `>= 90`-day persistent outpatient non-AKI eGFR; `ckd_stage` agrees with ICD-10; `G1`/`G2` carry kidney-damage evidence (`UACR >= 30` or structural marker); documented A-categories agree with latest UACR. |
| Diabetes & Glycemia | 5 | 5 | `eAG = 28.7 * HbA1c - 46.7` (`<= 0.51`); single diabetes type per patient; non-diabetics satisfy `HbA1c < 6.5`, `FBG < 126`, `RBG < 200`; diabetics have `HbA1c >= 6.5` or therapy; glucose-lowering agents prescribed only to diabetics. |
| Anemia & Hematology | 6 | 6 | `MCHC`, `MCH`, `MCV`, and `TSAT = IRON/TIBC*100` exact within `<= 0.06`; physiological `MCHC`/`MCV` bounds; anemia diagnoses (`D63.1`/`D50.9`) supported by prior low hemoglobin (`<13 M`, `<12 F`). |
| Electrolytes | 10 | 10 | `NA` (`125–150`), `K` (`2.8–7.0`), `CL` (`88–116`), `HCO3` (`10–33`), `CA` (`6.5–11.8`), `PHOS` (`1.8–9.0`), `MG` (`1.3–3.2`), `ALB` (`2.0–5.3`), `URIC` (`2.0–12.0`), and anion gap `Na - Cl - HCO3` (`5–22` mmol/L). |
| Blood Pressure & Vitals | 4 | 4 | Non-hypertensive median SBP `< 140` mmHg; pulse pressure `>= 25` mmHg; SBP/HR/Temp/SpO2 within physiological bounds; `BMI = weight / (height/100)^2` within `<= 0.06`. |
| Dialysis Chronology | 5 | 5 | `N18.6` aligns with `Haemodialysis session (4 hours)` initiation date; `Dialysis Review` encounters and `Serum (pre/post-dialysis)` reports occur strictly after initiation; last pre-dialysis eGFR `< 15`; post-dialysis creatinine `<` pre-dialysis creatinine. |
| Medication Chronology & Safety | 10 | 10 | Verified Metformin, SGLT2i, Finerenone, Spironolactone, RASi, ESA, and dialysis-only initiation/eGFR/K thresholds; `<= 1` ACEi/ARB agent per patient; `0` contraindicated NSAIDs, nitrofurantoin, or glyburide prescriptions. |
| Reference Ranges & Flags | 2 | 2 | Recomputed all `3,793,908` reference range strings and `N`/`L`/`H`/`LL`/`HH`/`A` abnormal flags by analyte, value, and patient sex (`0` mismatches). |

---

## 6. Independent Feature-Generation Statistics

Implemented in [v1_1_pipeline.py](file:///d:/PredictMed/src/predictmed/features/v1_1_pipeline.py) reusing PredictMed's `standardize_measurement`, `validate_plausible_value`, `filter_observations_point_in_time`, `compute_numeric_trends`, `compute_egfr_transient_features`, `_flatten_trend_fields`, and `PatientLabFeatureRow`:

- **Examples Generated:** `49,843` prediction index timestamps (`t0`), 365-day historical lookback (`lookback_days = 365`).
- **Output Artifacts:**
  - Independent ML dataset (`66` columns including renal trends, supporting chemistry/hematology, vitals, point-in-time comorbidities/medications/dialysis flags, observation frequencies, missingness indicators, and split/horizon metadata): `data/processed/v1.1/independent_features/independent_model_feature_candidates.parquet`
  - Iceberg-compatible JSONL (`PatientLabFeatureRow`): `data/processed/v1.1/independent_features/patient_lab_features_v1_1.jsonl` (`49,843` validated rows, `ingestion_source = "v1.1_independent_pipeline"`)
- **Cohort & Treatment Prevalence Across the `49,843` Prediction Examples:**
  - CKD stages at `t0`: `G1`: `2,116` (`4.25%`), `G2`: `5,455` (`10.94%`), `G3a`: `6,734` (`13.51%`), `G3b`: `8,408` (`16.87%`), `G4`: `7,867` (`15.78%`), `G5`: `6,237` (`12.51%`), Unconfirmed / Non-CKD (`NaN`): `13,026` (`26.13%`).
  - Clinical conditions at `t0`: Diabetes `41.21%`, Hypertension `66.36%`, CVD `10.90%`, AKI history `4.06%`, Heart Failure `3.55%`, Pre-index Maintenance Dialysis `0.00%` (by eligibility design: `t0 < dialysis_initiation_date`).
  - Active treatments at `t0` (derived without reading `medication_status`): RASi `54.06%`, SGLT2i `34.26%`, Insulin `11.75%`, ESA `2.28%`.
- **Reconciliation vs. Supplied `ML_Dataset/model_feature_candidates.csv` (`35` shared columns across `49,843` rows):**
  - `28 / 35` columns achieved **`100.0000%`** exact/tolerance agreement (`49,843 / 49,843`), including `latest_egfr`, `latest_creatinine`, `baseline_egfr`, `egfr_min_365d`, `egfr_max_365d`, `egfr_slope_per_year_365d`, `egfr_count_365d`, `days_since_previous_egfr`, vitals, comorbidities, and all 4 medication indicators (`on_rasi`, `on_sglt2i`, `on_insulin`, `on_esa`).
  - `7` latest-lab columns exhibited tiny `1–21` row (`0.002%–0.042%`) differences: `latest_hba1c` (`21` mismatches, `99.9579%`), `latest_uacr` (`4`, `99.992%`), `latest_uacr_category` (`4`, `99.992%`), `latest_hemoglobin` (`3`, `99.994%`), `latest_phosphorus` (`2`, `99.996%`), `latest_serum_albumin` (`2`, `99.996%`), `latest_potassium` (`1`, `99.998%`), `latest_bicarbonate` (`1`, `99.998%`). Direct inspection confirmed the sole root cause: `PredictMed`'s `filter_observations_point_in_time` enforces a strict datetime lower bound `collection_datetime >= t0 - 365 days` (to the second), whereas `model_feature_candidates.csv` truncated the lower bound to midnight (`collection_datetime.date() >= t0.date() - 365 days`).

---

## 7. Missing-Value Statistics

### A. Canonical CSV Tables (`4,861,887` rows)

| Table | Column | Null Count | Clinical / Structural Cause |
|---|---|---:|---|
| `patients` | `insurance_member_id`, `insurance_provider`, `policy_number` | 3,970 | Uninsured patients (`39.7%`), intentionally preserved |
| `encounters` | `discharge_date` | 136,145 | Non-inpatient encounters (`Outpatient` + `Dialysis Review`) |
| `diagnoses` | `ckd_stage` | 41,383 | Non-CKD / unconfirmed diagnoses |
| `diagnoses` | `diabetes_type` | 50,373 | Non-diabetes diagnoses |
| `diagnoses` | `notes` | 1,295 | Diagnoses without free-text notes |
| `lab_results` | `result_value`, `unit` | 187,228 | Qualitative dipstick/microscopy (`URINE_PRO`, `URINE_GLU`, `URINE_BLOOD`, `URINE_CAST`; 4 × 46,807) |
| `lab_results` | `result_text` | 3,606,680 | Numeric analytes (populate `result_value` instead) |
| `insurance_claims` | `approved_amount`, `rejected_amount`, `settlement_date` | 2 | Pending unsettled claims |

### B. Engineered Features (`49,843` prediction rows)

| Feature | Missingness (%) | Cause |
|---|---:|---|
| `dialysis_initiation_date` | 100.000% | By design `t0 < dialysis_initiation_date` |
| `uacr_slope_per_year_365d` | 61.387% | Strict OLS slope requires `>= 3` UACR obs spanning `>= 90` days |
| `confirmed_ckd_stage` | 26.134% | Control / At-Risk examples without confirmed CKD stage `<= t0` |
| `egfr_ols_slope_per_year_90d_3obs` | 25.598% | PredictMed default `>= 3` obs spanning `>= 90` days (`egfr_slope_per_year_365d` 2-obs/60d missingness is `0.002%`) |
| `uacr_pct_change_last` | 14.106% | Fewer than `2` UACR measurements in 365d |
| `latest_hba1c` | 5.126% | Sparse HbA1c ordering in non-diabetics within `[t0-365d, t0]` |
| `latest_hemoglobin` | 0.817% | Missing investigation within 365d window |
| `latest_phosphorus`, `latest_calcium`, `latest_serum_albumin` | 0.805% | Missing investigation within 365d window |
| `latest_uacr`, `latest_uacr_category` | 0.622% | Missing UACR within 365d window |
| `latest_potassium`, `latest_sodium`, `latest_bicarbonate` | 0.546% | Missing BMP within 365d window |
| `egfr_pairwise_annualized_rate` | 0.134% | Consecutive eGFR `< 30` days apart |
| `egfr_abs_change_last`, `egfr_pct_change_last` | 0.018% | Fewer than `2` raw eGFR obs in strict timestamp window |

---

## 8 & 9. Outcome Distribution and 90-Day / 180-Day Example Counts

All **`73,240`** eligible outcome labels (`38,267` at 90d + `34,973` at 180d) were independently re-derived from raw `lab_results`, `lab_reports`, `encounters`, and `diagnoses` with **`0` mismatches**.

| Horizon | Eligible Total | Positive (`1`) | Negative (`0`) | Positive Rate (Eligible) | Ineligible |
|---|---:|---:|---:|---:|---:|
| **90-day (Primary)** | 38,267 | **1,223** | 37,044 | 3.20% | 11,576 |
| **180-day (Secondary)** | 34,973 | **4,461** | 30,512 | 12.76% | 14,870 |

- **90-Day Positive Breakdown (`1,223`):** `dialysis_initiation` (`497`), `kidney_failure` (`291`), `ckd_category_worsening_25` (`233`), `sustained_egfr_decline_30` (`202`). Target threshold `>= 1,000` **PASSED**.
- **90-Day Ineligibility Reasons (`11,576`):** `insufficient_follow_up` (`10,690`), `onset_timing_ambiguous` (`856`), `decline_without_confirmatory_follow_up` (`30`).
- **180-Day Positive Breakdown (`4,461`):** `sustained_egfr_decline_30` (`1,402`), `kidney_failure` (`1,205`), `dialysis_initiation` (`968`), `ckd_category_worsening_25` (`886`).
- **180-Day Ineligibility Reasons (`14,870`):** `insufficient_follow_up` (`13,709`), `onset_timing_ambiguous` (`995`), `decline_without_confirmatory_follow_up` (`166`).

---

## 10. Point-in-Time Leakage Verification

- Verified `latest_source_report_datetime <= index_datetime` across all `49,843 / 49,843` (`100%`) independent feature rows.
- Confirmed [v1_1_pipeline.py](file:///d:/PredictMed/src/predictmed/features/v1_1_pipeline.py) never inspects `diagnoses.diagnosis_status`, `prescriptions.medication_status`, insurance claims, split/category columns, or outcome labels when generating predictors.
- Verified via automated isolation test (`test_v1_1_point_in_time_delayed_report_and_status_leakage_isolation`) that:
  1. Results collected before `t0` with `report_datetime > t0` are excluded.
  2. Results collected after `t0` are excluded.
  3. Future `diagnosis_status` updates (`superseded`), future `N18.6` dialysis diagnoses, and future prescriptions do not mutate features computed at earlier `t0`.

---

## 11. Patient-Level Split Verification

- Verified `ML_Dataset/patient_split_assignments.csv`:
  - **`train`:** `7,000` patients (`70.0%`)
  - **`validation`:** `1,500` patients (`15.0%`)
  - **`test`:** `1,500` patients (`15.0%`)
  - Cross-split patient overlap: **`0`** (`train ∩ validation = ∅`, `train ∩ test = ∅`, `validation ∩ test = ∅`).
  - Example-level split inheritance (`prediction_examples.csv`): `0` discrepancies across `49,843` rows.

---

## 12. Iceberg Integration Results

Using Apache Spark 3.5.7 inside `predictmed-spark`, Iceberg REST Catalog (`:8181`), and MinIO (`:9000`):

1. **Isolated Canonical Namespace (`lakehouse.predictmed_v1_1`):**
   - Executed via [v1_1_pipeline.py](file:///d:/PredictMed/src/predictmed/lakehouse/v1_1_pipeline.py) and [v1_1_spark_ingest.py](file:///d:/PredictMed/src/predictmed/lakehouse/v1_1_spark_ingest.py).
   - Preserved all canonical CSV columns and ingested **`4,861,887` rows** across all 10 tables tagged with `dataset_version = "v1.1"`, `ingestion_source = "v1.1_canonical_batch"`, and `ingested_at`.
2. **Existing Dev-20 Preserved:**
   - `lakehouse.predictmed.patient_timeline` (`20` `HP*` patients), `clinical_events` (`3,366`), `insurance_events` (`80`), and `kidney_observations` (`2,134`) remain completely untouched and continue powering FastAPI and the React dashboard.
3. **Version-Isolated Feature Store (`lakehouse.predictmed.patient_lab_features`):**
   - Idempotently merged (`ON patient_id, index_date, lookback_days, ingestion_source`) all **`49,843`** `v1.1` feature rows (`ingestion_source = "v1.1_independent_pipeline"`) alongside the **`134`** dev-20 rows (`ingestion_source = "phase6_feature_engine"`), totaling **`49,977` rows** verified via PyIceberg REST scans.

---

## 13. Test Execution Results

- **Full Python Pytest Suite (`pytest -v`):** **`63 passed, 0 failed, 0 skipped`** in `363.26s` across:
  - API unit & mock tests (`tests/api/test_patients_api.py`, `tests/api/test_clinical_kidney_insurance_api.py`)
  - Live FastAPI + PyIceberg integration tests (`tests/api/test_iceberg_integration.py`)
  - Lab trend engine unit tests (`tests/features/test_lab_trend_engine.py`)
  - Dataset v1.1 schema, unit conversion, leakage isolation, split, and output checks (`tests/features/test_v1_1_pipeline.py`)
  - Feature store Iceberg persistence & retrieval (`tests/features/test_feature_store_integration.py`)
  - Historical Iceberg ingestion (`tests/lakehouse/test_historical_ingestion.py`)
  - Dataset v1.1 canonical + isolated feature store Iceberg integration (`tests/lakehouse/test_v1_1_iceberg_integration.py`)
  - Kafka producer/consumer/DLQ unit and live broker integration (`tests/test_kafka_ingestion.py`, `tests/test_kafka_integration.py`, `tests/test_lab_event.py`)
  - Loader and timeline engine tests (`tests/timeline/test_data_loader.py`, `tests/timeline/test_timeline_engine.py`)
- **Frontend Regression Checks:**
  - `npm run lint` (`oxlint`): `0` warnings, `0` errors (`229ms`).
  - `npx vitest run --pool=forks --no-file-parallelism`: `4 passed (4)` in `src/test/Dashboard.test.tsx`.
  - `npm run build` (`tsc -b && vite build`): `✓ 2900 modules transformed`, succeeded cleanly.

*(Note: during live integration debugging, two existing regression assertions were updated strictly for compatibility with the shared feature store namespace and multi-dataset coexistence: `tests/api/test_iceberg_integration.py` switched from exact `==` over 4 table names to `issubset` including `patient_lab_features`, and `src/predictmed/lakehouse/feature_spark_ingest.py` / `tests/features/test_feature_store_integration.py` scoped dev-20 assertions to `ingestion_source == "phase6_feature_engine"` so `49,843` `v1.1` rows can coexist cleanly without breaking dev-20 regression checks.)*

---

## 14. Known Limitations

1. **Synthetic Generation Process:** Data originates from a mechanistic CKD simulator; despite high clinical plausibility, real-world EHR uncoded comorbidities, cross-institution lab unit heterogeneity, and non-random missingness patterns will require external clinical calibration before any clinical deployment.
2. **Pre-Dialysis Index Constraint:** All `49,843` prediction index timestamps have `dialysis_status = 0` because prediction examples are restricted to pre-dialysis patients (`dialysis_initiation` is a target outcome).
3. **Class Imbalance at 90 Days:** Eligible 90-day positives represent `3.20%` (`1,223 / 38,267`), requiring appropriate calibration, threshold tuning, PR-AUC evaluation, and cost-sensitive or weighted loss handling during Module 11 training.
4. **Ineligible Follow-up Exclusion:** `23.2%` of 90d and `29.8%` of 180d index examples lack sufficient confirmatory follow-up (`>= t0 + horizon + 90 days`) and are excluded from supervised training/evaluation. Downstream modeling must account for right-censoring near `DATA_CUT` (`2026-06-30`).
5. **Dual Slope Definitions:** PredictMed's canonical trend engine sets `ols_slope_per_year` to `NULL` unless `>= 3` measurements span `>= 90` days (`25.60%` missing), whereas the `v1.1` candidate feature uses `>= 2` observations spanning `>= 60` days (`0.002%` missing). Both columns are retained in the independent feature table.

---

## 15. Issues Requiring Clinical Review

1. **Censored / Ambiguous Events:** `856` 90-day and `995` 180-day examples are marked `onset_timing_ambiguous`, plus `30` (90d) and `166` (180d) `decline_without_confirmatory_follow_up`. Clinical/modeling leads should verify whether right-censored survival modeling should be paired with binary classification in future iterations.
2. **Boundary-Day Lookback Semantics:** Clinicians/ML leads should confirm whether the strict exact-timestamp 365-day lookback (`t0 - 365 days` to second precision, used in PredictMed's point-in-time engine) or calendar-day midnight truncation (`t0.date() - 365 days`) should be standardized for Module 11.
3. **Acute Kidney Injury (AKI) Exclusions:** Outpatient eGFR eligibility filters out encounters with inpatient types and `episode_window` intervals documented in `diagnoses.notes`; future EHR feeds lacking structured `episode_window` annotations in free-text notes will require explicit inpatient/ED encounter exclusion logic.

---

## 16. Readiness Assessment for Baseline ML Model Development

**Status: READY FOR MODULE 11 BASELINE ML MODEL DEVELOPMENT (on synthetic v1.1 data).**

- All `10` canonical tables (`4,861,887` rows) are extracted, validated (`145/145` checks passed), and persisted in Iceberg (`lakehouse.predictmed_v1_1.*`).
- `49,843` independent, leakage-free point-in-time feature rows and validated `90d` (`1,223` positive) / `180d` (`4,461` positive) targets exist across clean `7,000 / 1,500 / 1,500` patient-level splits and are persisted in `lakehouse.predictmed.patient_lab_features` (`ingestion_source = "v1.1_independent_pipeline"`).
- No ML model training or AI agent code was created during Phase 1, and all existing dev-20 API, dashboard, Kafka, and Iceberg behaviors remain intact (`63/63` pytest passing; frontend lint/tests/build passing).

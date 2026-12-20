# PredictMed – Laboratory Trend Engine & Iceberg Feature Store

**Status:** Implemented & Verified (Data-Engineering Layer Only — No ML Model Training or AI Agents)  
**Feature Schema Version:** `1.0.0`  
**Iceberg Target Table:** `lakehouse.predictmed.patient_lab_features`

---

## 1. Architecture Overview

The Laboratory Trend Engine converts longitudinal patient laboratory and vital observations into deterministic, point-in-time feature rows suitable for future CKD deterioration modeling (Module 11), without introducing ML models, synthetic labels, PII, or payer/insurance leakage:

```text
  PatientTimeline (Phase 3) / Lakehouse Records
         │
         ▼
  1. Unit Standardization (src/predictmed/features/units.py)
     - Preserves original_value & original_unit
     - Normalizes whitespace/superscript (mL/min/1.73 m2 == mL/min/1.73 m² == mL/min/1.73m2)
     - Deterministic conversions only (e.g. CREAT umol/L -> mg/dL, UACR mg/mmol -> mg/g)
     - Rejects missing/ambiguous units (unit_conversion_error_count)
         │
         ▼
  2. Validation & Qualitative Encoding (src/predictmed/features/validation.py)
     - Conservative plausibility bounds (flags impossible values without altering raw data)
     - Qualitative UPROT_DS ordinal map (Negative=0.0, Trace=0.5, 1+=1.0, 2+=2.0, 3+=3.0)
     - Deterministic same-timestamp duplicate handling (latest report_datetime -> median)
         │
         ▼
  3. Point-in-Time Leakage Gate (src/predictmed/features/point_in_time.py)
     - Availability gate: COALESCE(report_datetime, collection_datetime) <= t0
     - Clinical interval axis: collection_datetime
     - Strict exclusion of delayed reports (collection <= t0 < report) and future events (> t0)
         │
         ▼
  4. Time-Aware Trend Engine (src/predictmed/features/trends.py)
     - Primary lookback: 365 days; summary windows: 90 & 180 days
     - Pairwise annualized rate (guarded: Δt >= 30 days)
     - OLS regression slope/yr (guarded: n >= 3 & span >= 90 days)
     - Trapezoidal calendar-time-weighted averages & descriptive eGFR drop/recovery flags
         │
         ▼
  5. Feature Generation & Iceberg Storage (generator.py -> feature_pipeline.py -> feature_spark_ingest.py)
     - Writes lakehouse.predictmed.patient_lab_features (partitioned by months(index_date))
     - Idempotent MERGE INTO keyed by (patient_id, index_date, lookback_days)
```

---

## 2. Supported Parameters

- **Primary Kidney:** `EGFR` (`mL/min/1.73 m2`), `CREAT` (`mg/dL`), `UACR` (`mg/g`).
- **Extended Renal Panel:** `UALB` (`mg/L`), `UCREAT` (`mg/dL`), `UPROT` (`mg/dL`), `UPROT_DS` (qualitative ordinal), `BUN` (`mg/dL`), `UREA` (`mg/dL`), `NA` (`mmol/L`, literal `'NA'` preserved), `K` (`mmol/L`), `CL` (`mmol/L`), `HCO3` (`mmol/L`), `PHOS` (`mg/dL`), `CA` (`mg/dL`), `ALB` (`g/dL`), `URIC` (`mg/dL`), `UPH` (`pH`), `USG` (`ratio`).
- **Additional Clinical & Vitals (read from `clinical_events`):** `HBA1C` (`%`), `FBS` (`mg/dL`), `PPBS` (`mg/dL`), `EAG` (`mg/dL`), `SYSTOLIC_BP` (`mmHg`), `DIASTOLIC_BP` (`mmHg`), `HEART_RATE` (`bpm`), `RESPIRATORY_RATE` (`breaths/min`), `TEMPERATURE` (`C`), `SPO2` (`%`), `HEIGHT_CM` (`cm`), `WEIGHT_KG` (`kg`), `BMI` (`kg/m2`).

---

## 3. Trend Calculations & Engineering Defaults

These settings are engineering defaults (not clinical diagnostic or treatment thresholds):

- **Lookback Windows:** `365` days primary (`[t0 - 365d, t0]`), plus `90`-day and `180`-day summary windows.
- **Annualization Constant:** `365.25` days/year.
- **Pairwise Annualized Rate:** `(v_latest - v_prev) / ((t_latest - t_prev) / 365.25)`, computed only when `n >= 2` and `(t_latest - t_prev) >= 30.0` days (`NULL` otherwise).
- **Long-Term OLS Linear Slope:** Ordinary least squares regression of standardized values against elapsed `collection_datetime` in years, computed only when `n >= 3` and `(t_latest - t_first) >= 90.0` days (`NULL` otherwise), paired with `ols_r2`.
- **Calendar-Time-Weighted Average:** Trapezoidal integration over actual elapsed collection intervals inside `90d`, `180d`, and `365d` windows (`_time_weighted_mean`), preventing closely spaced cluster visits from skewing averages.
- **Transient eGFR Drop & Recovery Descriptors:** `egfr_historical_min`, `egfr_historical_max`, `egfr_rebound_from_min`, `egfr_rebound_pct_from_min`, `egfr_chronological_max_drop_pct`, `egfr_prior_drop_with_recovery_flag`, and `egfr_long_term_direction` (strictly descriptive; assigns no AKI or CKD label).

---

## 4. Unit Standardization Rules

Implemented in [src/predictmed/features/units.py](file:///D:/PredictMed/src/predictmed/features/units.py) and shared with [src/predictmed/timeline/kidney.py](file:///D:/PredictMed/src/predictmed/timeline/kidney.py) and [src/predictmed/lakehouse/exporter.py](file:///D:/PredictMed/src/predictmed/lakehouse/exporter.py):

- **Formatting Normalization:** Strips whitespace, replaces `²` with `2` and `µ`/`μ` with `u`, lowercases (`'mL/min/1.73 m2'`, `'mL/min/1.73 m²'`, and `'mL/min/1.73m2'` resolve identically).
- **Safe Conversions:** `CREAT` `umol/L -> mg/dL` (`÷ 88.42`), `UACR` `mg/mmol -> mg/g` (`× 8.84`), `UALB` `mg/dL -> mg/L` (`× 10`), `ALB` `g/L -> g/dL` (`× 0.1`), `URIC` `umol/L -> mg/dL` (`÷ 59.48`), glucose `mmol/L -> mg/dL` (`× 18.0182`), monovalent electrolytes `mEq/L -> mmol/L` (`× 1.0`), etc.
- **Refused Conversions:** Missing units or ambiguous/unconvertible units (e.g., `UPROT` in `mg/24h` without urine volume) set `standardized_value = None` and increment `unit_conversion_error_count`.

---

## 5. Missing Values & Point-in-Time Leakage Prevention

- **Missing Values:** Missing measurements remain `NULL` with explicit `*_is_missing` and `*_obs_count` indicators (`0` when unobserved; never imputed to `0` or `"Normal"`).
- **Backward-Compatible `report_datetime` Propagation:** Added nullable `report_datetime` across `KidneyObservation` ([kidney.py](file:///D:/PredictMed/src/predictmed/timeline/kidney.py)), `kidney_observations` DDL & schema evolution (`ALTER TABLE ... ADD COLUMNS` + `MERGE` backfill in [spark_ingest.py](file:///D:/PredictMed/src/predictmed/lakehouse/spark_ingest.py)), and `KidneyObservationItem` ([api/schemas.py](file:///D:/PredictMed/src/predictmed/api/schemas.py)).
- **Kafka `LabEvent` Timestamp Semantics:** [src/predictmed/schemas/lab_event.py](file:///D:/PredictMed/src/predictmed/schemas/lab_event.py) adds optional `collection_datetime`, `report_datetime`, `timestamp_semantics`, and `resolve_point_in_time_timestamps()` so legacy `observed_at`-only payloads explicitly flag `report_timestamp_missing=True` instead of silently equating draw time with report availability time.
- **PII & Payer Isolation:** `PatientLabFeatureRow` excludes `patient_name`, `phone_number`, `address`, and all `insurance_*` fields.

---

## 6. Feature Store Schema (`lakehouse.predictmed.patient_lab_features`)

- **Format & Partitioning:** Apache Iceberg v2, partitioned by `months(index_date)`.
- **Deduplication / Merge Key:** `(patient_id, index_date, lookback_days)`.
- **Column Groups:**
  - Keys & window: `patient_id`, `index_date`, `lookback_days`, `lookback_start`.
  - Point-in-time clinical context (`<= index_date`): `age_at_index_years`, `gender`, `confirmed_ckd_at_index`, `ckd_stage_at_index`, `diabetes_at_index`, `hypertension_at_index`.
  - Flattened typed trends for `egfr`, `creat`, `uacr`, `hba1c`, `sbp`, `dbp`, `bmi` + qualitative `uprot_ds_*` + transient `egfr_*` descriptors.
  - Full JSON trend maps (`renal_panel_trends_json`, `additional_clinical_trends_json`) covering all `19` renal + `4` glycemic + `9` vital metrics.
  - Quality & provenance: `unit_conversion_error_count`, `invalid_value_count`, `duplicate_observation_count`, `missing_report_timestamp_count`, `excluded_future_count`, `excluded_delayed_report_count`, `sufficient_egfr_history_flag`, `source_observation_ids_json`, `feature_schema_version`, `computed_at`, `ingestion_source`.

---

## 7. Verification & Integration Test Results (`2026-12-14`)

- **Complete Python Test Suite (`pytest -v`):** **`58 passed, 0 failed`** in `209.20s`:
  - `tests/features/test_lab_trend_engine.py`: `9/9` unit tests passed (absolute & percentage changes with zero-denominator guard, pairwise `>= 30d` rate & OLS `n >= 3, span >= 90d` slope, irregular interval trapezoidal time-weighted mean, literal `"NA"` & missing/qualitative `UPROT_DS` handling, unit standardization & rejection of ambiguous units, deterministic same-timestamp duplicate resolution, transient eGFR drop/recovery descriptors, delayed-report & future-data leakage prevention, multi-landmark reproducibility & `134`-row JSONL export).
  - `tests/features/test_feature_store_integration.py`: `1/1` live integration test passed — verified `run_historical_ingestion()` (`20` / `3,366` / `80` / `2,134`), `report_datetime` backfill across all `2,134` `kidney_observations` rows, idempotent double-run `run_feature_store_ingestion()` into `lakehouse.predictmed.patient_lab_features` (`134` rows across `20` patients), PyIceberg retrieval, and zero PII/insurance columns.
  - Existing regression tests (`48/48` passed): Phase 3 `test_data_loader.py` (`5`), `test_timeline_engine.py` (`10`), `test_lab_event.py` (`3`), `test_kafka_ingestion.py` (`13`), `test_kafka_integration.py` (`1`), `test_historical_ingestion.py` (`2`), `test_patients_api.py` (`6`), `test_clinical_kidney_insurance_api.py` (`5`), `test_iceberg_integration.py` (`3`).
- **Docker Services Health:** `predictmed-kafka`, `predictmed-minio` (`healthy`), `predictmed-iceberg-rest` (`healthy`), and `predictmed-spark` (`healthy`).
- **FastAPI Live Endpoints (`:8000`):** Verified `GET /health` (`catalog_reachable: true`, `5` Iceberg tables including `patient_lab_features`), `/patients` (`20`), `/patients/HP00037/kidney-observations` (`report_datetime` populated alongside `observed_at`), `/timeline/clinical` (`178`), and `/insurance` (`5`).
- **Frontend Regression Checks (`frontend/`):** `oxlint` (`0` warnings/errors), `tsc -b && vite build` (`37.02s`), `vitest run --pool=threads` (`4/4` passed; note default `forks` pool timed out at 60s under WSL DrvFs I/O load), and live browser verification across all `9` React routes (`0` console errors, `0` 4xx/5xx API errors).

---

## 8. Known Limitations & Future ML Scope

- **Small Synthetic Dataset (`N = 20`):** The current cohort is strictly for engineering and testing; it is **not** sufficient for ML model training, calibration, or clinical validation.
- **Legacy Records Without `report_datetime`:** Older/streaming `LabEvent` records omitting `report_datetime` cannot prove availability delay without explicit timestamp metadata; `filter_observations_point_in_time` documents these via `missing_report_timestamp_count` (and supports `missing_report_policy="exclude"` for strict exclusion).
- **Implemented Now vs. Future ML Scope:**
  - **Implemented:** Deterministic unit conversion, validation, dual-timestamp leakage filtering, time-aware numeric & qualitative trend engineering, Iceberg `patient_lab_features` storage, and automated unit/leakage/integration tests.
  - **Future Scope (Not Implemented):** Expanding beyond the `20`-patient synthetic dev slice, locking supervised deterioration labels (`y`) & cohort splits, training/calibrating CKD progression ML models (Module 11), Agentic AI reasoning (Module 11A), and Care Manager HIL persistence (Module 12).

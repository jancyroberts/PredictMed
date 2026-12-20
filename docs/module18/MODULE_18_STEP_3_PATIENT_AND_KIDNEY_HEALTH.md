# MODULE 18.3 — Patients, Patient Details, Kidney Health & Authentic Historical eGFR Integration

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Date:** 2026-12-18  
**Status:** COMPLETE (`SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`)

---

## 1. Summary

Module 18.3 completes the patient-centric clinical and predictive monitoring experience across **Patients Directory**, **Patient Details**, **Kidney Health**, and the unified **Observed History + Forecast eGFR Chart**, built on top of the Module 18.2 design system ([MODULE_18_STEP_1_DASHBOARD_REDESIGN_SPEC.md](file:///D:/PredictMed/docs/module18/MODULE_18_STEP_1_DASHBOARD_REDESIGN_SPEC.md)).

To bridge the historical eGFR gap honestly without generating artificial history, a strictly causal, read-only endpoint `GET /api/v1/forecast/patients/{patient_ref}/history` was added using existing Dataset v1.1 CSV source tables (`Hospital/lab_reports.csv`, `Hospital/lab_results.csv`, `Hospital/encounters.csv`) for non-test patients only. All frozen Module 11/13 models, calibration artifacts, thresholds, and sealed test partitions remain untouched.

---

## 2. Backend & API Mapping

### 2.1 Authentic Historical eGFR & UACR Endpoint (`GET /api/v1/forecast/patients/{patient_ref}/history`)
- **Router & Store:** [src/predictmed/api/routers/forecast.py](file:///D:/PredictMed/src/predictmed/api/routers/forecast.py), [src/predictmed/forecasting/cohort_store.py](file:///D:/PredictMed/src/predictmed/forecasting/cohort_store.py), [src/predictmed/forecasting/schemas.py](file:///D:/PredictMed/src/predictmed/forecasting/schemas.py).
- **Behavior:**
  - Resolves either `PAT...` synthetic ID or `PM-...` pseudonymous reference.
  - Strictly blocks sealed `test` split patients with HTTP `422` (`PATIENT_OUTSIDE_FORECASTING_COHORT`).
  - Returns HTTP `404` (`PATIENT_NOT_FOUND`) for unknown identifiers.
  - Reads authentic historical `EGFR` and `UACR` measurements (`collection_datetime`, `report_datetime`, `value`, `unit`, `reference_range`, `result_flag`, `encounter_type`, `test_method`) with per-patient in-memory caching.
  - Applies strict temporal cutoff (`report_datetime <= anchor_cutoff_index_date`) and reports `excluded_future_after_index_count`, `source_metadata`, and `data_quality` counts.
  - If source CSV tables are unavailable in a minimal runtime, returns `history_available=false` with transparent quality notes instead of fabricating observations.

### 2.2 Dataset v1.1 Directory Enhancements (`GET /api/v1/ml/v1_1/patients`)
- **Files:** [src/predictmed/ml/prediction_schema.py](file:///D:/PredictMed/src/predictmed/ml/prediction_schema.py), [src/predictmed/ml/v1_1_cohort.py](file:///D:/PredictMed/src/predictmed/ml/v1_1_cohort.py), [src/predictmed/api/routers/ml.py](file:///D:/PredictMed/src/predictmed/api/routers/ml.py).
- Added optional `latest_uacr` and `patient_ref` fields on `V11PatientSummary` directly from existing Dataset v1.1 feature store records.
- Added additive `offset`, `stage`, and `eligibility` query parameters along with `limit`, `offset`, and `returned` metadata on `V11PatientListResponse`.

---

## 3. Frontend UI Changes

### 3.1 Services & Type Contracts
- **[frontend/src/types/api.ts](file:///D:/PredictMed/frontend/src/types/api.ts):** Added `ForecastPatientHistoryResponse`, `HistoricalLabObservation`, `HistoricalSourceMetadata`, `HistoricalDataQualityInfo`, and additive `V11PatientSummary.latest_uacr`, `patient_ref`, and pagination metadata.
- **[frontend/src/services/forecastService.ts](file:///D:/PredictMed/frontend/src/services/forecastService.ts):** Added `fetchForecastPatientHistory`.
- **[frontend/src/services/mlService.ts](file:///D:/PredictMed/frontend/src/services/mlService.ts):** Extended `fetchV11Patients` parameters (`offset`, `stage`, `eligibility`).

### 3.2 Patients Directory (`Patients.tsx`)
- **[frontend/src/pages/Patients.tsx](file:///D:/PredictMed/frontend/src/pages/Patients.tsx):**
  - Unified cohort switcher separating **Dataset v1.1 ML & Forecast Cohort** (`PAT...`) and **Lakehouse Clinical Cohort** (`HP...`).
  - Debounced Patient ID/name search, confirmed CKD stage filter (`G1`–`G5`, `Unconfirmed`), ML eligibility filter (`Eligible 90d & 180d`, `Ineligible`), and Phase 3 insurance filter.
  - Displays confirmed CKD stage separately from latest eGFR G-category, latest observed eGFR, latest observed UACR when available, last measurement date (`index_datetime`), eligibility status, pagination (`Prev` / `Next`), and direct navigation to Details, Kidney Health, and Risk Assessment.

### 3.3 Patient Details (`PatientDetails.tsx`)
- **[frontend/src/pages/PatientDetails.tsx](file:///D:/PredictMed/frontend/src/pages/PatientDetails.tsx):**
  - Supports both Dataset v1.1 (`PAT...` / `PM-...`) and Lakehouse (`HP...`) patient identifiers cleanly.
  - Structured into four clear clinical sections:
    1. **Patient Overview** (IDs, demographics, confirmed CKD stage only when source data supports it, separated from latest eGFR category).
    2. **Kidney Health** (latest eGFR, latest UACR, dates, historical observation counts, and validated data-quality warnings).
    3. **Risk Assessment** (90-day and 180-day risk probabilities, provisional `LOW`/`MEDIUM`/`HIGH` categories, and non-diagnostic governance copy loaded non-blockingly).
    4. **Longitudinal eGFR Forecast** (distinctly separates model estimates from observed labs and links directly to Kidney Health forecast charts).
  - Preserves existing Lakehouse diagnosis, vital sign, prescription, insurance separation, and kidney lab tables.

### 3.4 Kidney Health & Forecast Chart (`KidneyMonitoring.tsx`, `LongitudinalEgfrForecastChart.tsx`)
- **[frontend/src/pages/KidneyMonitoring.tsx](file:///D:/PredictMed/frontend/src/pages/KidneyMonitoring.tsx):**
  - Loads pre-index historical observations via `fetchForecastPatientHistory`, feeds `observed_egfr` into `LongitudinalEgfrForecastSection`, displays `Pre-Index Historical Kidney Telemetry` quality cards, renders an `Observed UACR History` chart (zero forecast extrapolation), and provides a chronological `Measured Pre-Index Kidney History` table.
  - Preserves the Lakehouse Renal Panel Explorer (`KidneySeriesChart`, qualitative `UPROT_DS`, literal `NA`, verbatim units) on `/kidney`, `/patients/:patientId/kidney`, and via the cohort switcher.
- **[frontend/src/components/charts/LongitudinalEgfrForecastChart.tsx](file:///D:/PredictMed/frontend/src/components/charts/LongitudinalEgfrForecastChart.tsx):**
  - Renders solid teal line (`#0f766e`) for observed eGFR, dashed sky line (`#0284c7`) for forecast estimate, shaded prediction interval band, vertical `Forecast Start` line, `Model-Generated Forecast Estimate` badge, explicit `mL/min/1.73 m²` units, and full measurement-date tooltips.
- **[frontend/src/pages/RiskAssessment.tsx](file:///D:/PredictMed/frontend/src/pages/RiskAssessment.tsx):** Added `?patient=` query parameter support for cross-page navigation from Patients and Patient Details.

---

## 4. Verification Results

### 4.1 Backend Integration & Schema Tests
Executed inside WSL Ubuntu (`/mnt/d/PredictMed`) via `PYTHONPATH=. .venv/bin/pytest -v tests/api/test_forecast_api.py tests/api/test_ml_api.py`:
- **13 passed (0 failed, 0 skipped)** (`test_forecast_api.py`: 6 passed, `test_ml_api.py`: 7 passed).
- Verified causal historical retrieval, pseudonymous ref resolution, 404 unknown ID handling, 422 sealed test-split blocking, Module 11/13 OpenAPI & health compatibility, and sealed test Parquet SHA-256 checksum integrity.

### 4.2 Frontend Lint, Build & Tests
Executed inside WSL Ubuntu (`/mnt/d/PredictMed/frontend`) after final edits:
- **Lint (`npm run lint` / `oxlint`):** **Passed** — `0 warnings`, `0 errors` across `53` files (`116` rules).
- **TypeScript & Vite Build (`npm run build` / `tsc -b && vite build`):** **Passed** — built `2918` modules (`dist/assets/index-CL79v2pz.js`, `dist/assets/index-CxK1WYLt.css`).
- **Vitest Suite (`npm run test` / `vitest run`):** **Passed** — **5 test files passed, 19 tests passed (0 failed, 0 skipped)**:
  - `src/test/MlPreview.test.tsx`: `4 passed`
  - `src/test/ForecastSection.test.tsx`: `5 passed`
  - `src/test/PatientAndKidneyHealth.test.tsx`: `3 passed`
  - `src/test/Dashboard.test.tsx`: `5 passed`
  - `src/test/Overview.test.tsx`: `2 passed`

---

## 5. Known Limitations & Governance Boundaries

1. **Historical Observation Source Latency:** Uncached historical lookups in `ForecastingCohortStore._load_patient_raw_renal_rows` stream `Hospital/lab_results.csv` (~294 MB CSV) by chunk on the first request for a patient and cache that patient's renal rows in memory afterwards.
2. **Cohort Separation Preserved:** Phase 3 Lakehouse patients (`HP...`) and Dataset v1.1 patients (`PAT...`) remain separated cleanly; Dataset v1.1 forecasting is never extrapolated onto Phase 3 records.
3. **Synthetic Validation Boundary:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.

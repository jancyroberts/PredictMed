# PredictMed — Module 12 Final Audit and End-to-End Integration Report

> [!CAUTION]
> **Status:** `SYNTHETIC_DATA_VALIDATION_ONLY`
> **Clinical Validation Status:** `NOT_CLINICALLY_VALIDATED`
> **Deployment Status:** `NOT_APPROVED_FOR_CLINICAL_USE`
>
> All Module 11 models, Platt calibration parameters, frozen screening/Max-F1 thresholds, the 55-feature contract (`MODEL_FEATURES`), and locked test Parquet partitions were preserved untouched throughout Module 12.

---

## 1. Repository Inspection Summary

A complete repository audit was executed prior to making fixes across the backend inference layer, Dataset v1.1 non-test feature store, FastAPI router, and React dashboard:

- **ML Packaging & Inference Layer (`src/predictmed/ml/`):**
  - `model_registry.py` (`ModelRegistry`, `build_model_manifest`): Enforces SHA-256 verification against `docs/module11/MODULE_11_MODEL_MANIFEST.json`, `calibrated_xgboost.joblib`, `calibration_config.json`, and `thresholds.json` inside `models/module11/horizon_{90,180}d/`.
  - `inference.py` (`CkdDeteriorationInferenceService`): Executes frozen Step 11.2 preprocessors and dual-horizon Platt-calibrated XGBoost models across the exact 55 ordered `MODEL_FEATURES`.
  - `prediction_schema.py`: Defines `FeatureInput`, `PredictionRequest`, `PredictionResponse`, `PatientMlFeaturesResponse`, `V11PatientSummary`, and `V11PatientListResponse`.
  - `v1_1_cohort.py` (`V11FeatureStore`): Serves non-test (`split in ('train', 'validation')`) Dataset v1.1 patient summaries and point-in-time feature rows from `independent_model_feature_candidates.parquet` and `Hospital/patients.csv` (`8,248` unique non-test patients), explicitly rejecting locked `test`-split-only patients and Phase 3 20-patient development IDs (`HP*`).
- **FastAPI Layer (`src/predictmed/api/`):**
  - `routers/ml.py`: Exposes `/api/v1/ml/health`, `/api/v1/ml/models`, `/api/v1/ml/predict`, `/api/v1/ml/v1_1/patients`, `/api/v1/ml/v1_1/patients/{patient_id}/features`, and `/api/v1/ml/patients/{patient_id}/features`.
  - `app.py`: Isolates ML inference from lakehouse routes (`/health`, `/patients`, `/timelines`, `/kidney`, `/insurance`).
- **React Dashboard (`frontend/src/`):**
  - `pages/Overview.tsx`: Redesigned compact Clinical Cohort Overview (4 KPI cards, 5-row Patient Overview table, Selected Patient Snapshot with sequential cached snapshots, Data Source Status footer).
  - `pages/ClinicalAlerts.tsx`: Renders **CKD Deterioration Risk Assessment** (`components/CkdModelPredictionsSection.tsx` + `components/charts/FutureRiskHorizonChart.tsx` + `utils/riskMapping.ts`), compact **Data Quality Notices** (Phase 3 `HP*` cohort), and compact **Planned Capabilities**.

---

## 2. Existing Architecture

PredictMed runs as a decoupled two-tier local stack backed by Dockerized storage services:
- **Storage & Lakehouse:** Apache Iceberg REST Catalog (`:8181`), MinIO S3-compatible object storage (`:9000/:9001`), Apache Spark (`:4040`), and Apache Kafka (`:9092`), plus the verified Dataset v1.1 feature parquet (`data/processed/v1.1/independent_features/independent_model_feature_candidates.parquet`).
- **Backend API (`uvicorn predictmed.api.app:app --port 8000`):** Serves read-only lakehouse clinical/timeline/insurance endpoints alongside isolated, checksum-verified ML inference routes.
- **Frontend UI (`vite --port 5173`):** React 19 + TypeScript + TailwindCSS + Recharts (`Overview`, `Patients`, `PatientDetails`, `PatientTimeline`, `KidneyMonitoring`, `ClinicalAlerts`, `Insurance`, `CareManagerReviews`, `Settings`).

---

## 3. Patient-to-Dashboard Workflow Trace

1. **Patient Selection (`/alerts`):** `CkdModelPredictionsSection` calls `GET /api/v1/ml/v1_1/patients?limit=500` (with live search) via `fetchV11Patients()` (`services/mlService.ts`). Only non-test Dataset v1.1 patients (`PAT*`) appear.
2. **Feature Retrieval:** Selecting a patient and clicking **Run Prediction** invokes `GET /api/v1/ml/models` and `GET /api/v1/ml/v1_1/patients/{patient_id}/features`. `V11FeatureStore` extracts the patient's latest dual-horizon eligible point-in-time feature row (or latest ineligible row if never dual-eligible) and validates all `55` ordered columns against `FeatureInput`.
3. **Ineligibility Gate:** When `eligible === false` (e.g., `PAT000017`), the UI renders explicit `ineligibility_reasons` and skips `POST /api/v1/ml/predict` without inventing default clinical measurements.
4. **FastAPI Inference Request:** When `eligible === true`, the frontend submits `{ patient_ref, operating_mode: "screening", features }` to `POST /api/v1/ml/predict` using the pseudonymous `PM-...` reference (stripping patient names, phones, and addresses from the prediction payload).
5. **Model Execution & Rendering:** `CkdDeteriorationInferenceService` executes the frozen `90d` and `180d` calibrated pipelines and returns calibrated probabilities, frozen threshold comparisons, and operational tiers. The frontend maps tiers to provisional `LOW` / `MEDIUM` / `HIGH` badges, updates **90-Day Risk Prediction** and **180-Day Risk Prediction** cards, plots discrete `Today (Index)` / `90 Days` / `180 Days` values in **Future CKD Deterioration Risk**, and renders the patient-specific interpretation panel.

---

## 4. CKD Staging Investigation (`PAT000010`: eGFR `34.4`, `G3a` vs. `G3b`)

### Root Cause
Raw inspection of `PAT000010` in Dataset v1.1 (`Hospital/diagnoses.csv`, `Hospital/lab_results.csv`, `ML_Dataset/model_feature_candidates.csv`, and `independent_model_feature_candidates.parquet`) verified:
- `2020-12-01 09:55:00`: outpatient `eGFR = 53.40 mL/min/1.73m2` (KDIGO band `G3a`, `[45, 60)`).
- `2021-09-25 07:51:00`: outpatient `eGFR = 34.40 mL/min/1.73m2` (KDIGO band `G3b`, `[30, 45)`).
- `2021-09-25`: Diagnosis `DGN00000048` (`N18.31`, **`ckd_stage = G3a`**) recorded with note *"Persistent evidence; evidence_window=2020-12-01..2021-09-25; latest eGFR 34.4 mL/min/1.73m2..."*.
- `2022-01-17 09:24:00`: second `< 45` reading `eGFR = 33.90 mL/min/1.73m2` confirmed **`N18.32` (`G3b`)** (`DGN00000049`).

Per Dataset v1.1's documented clinical persistence rule (`Documentation/clinical_assumptions_and_references.md` line 30):
> *"All eligible outpatient eGFR over at least 90 days on the same side of the current stage; the stage nearest the old one is assigned."*

Because `2020-12-01` (`53.40`) was in `G3a` and `2021-09-25` (`34.40`) was only the first reading below `45`, the dual-eligible feature row at `2021-09-26 09:19:00` accurately recorded:
- `confirmed_ckd_stage = "G3a"` (≥ 90-day confirmed persistent diagnosis stage)
- `latest_egfr = 34.4`
- `latest_egfr_category = "G3b"` (instantaneous KDIGO category from `_gcat_label(34.4)`).

### Bug Identified & Fixed
- **Gap:** `PatientMlFeaturesResponse`, `V11PatientSummary`, and `CkdModelPredictionsSection.tsx` originally omitted `latest_egfr_category` and rendered `"Current CKD Stage: G3a"` beside `"Latest eGFR: 34.4 mL/min/1.73 m²"` (`5,121` non-test rows in v1.1 exhibit `confirmed_ckd_stage != latest_egfr_category`).
- **Resolution:** Added `latest_egfr_category` to backend schemas (`prediction_schema.py`, `v1_1_cohort.py`, `patient_features.py`) and frontend types (`api.ts`), and updated `CkdModelPredictionsSection.tsx` to display **Confirmed CKD Stage** (`≥90d persistent diagnosis`) and **Latest eGFR Category** (`Single-reading KDIGO band`) separately—plus an automatic explanatory callout whenever they differ.

---

## 5. Multiple-Patient API & Edge-Case Verification Results

Executed against live `create_app()` via `TestClient` (and confirmed via live browser against `http://localhost:8000`):

| Case / ID | Endpoint Result | `confirmed_ckd_stage` | `latest_egfr` (`latest_egfr_category`) | 90-Day Prob (Tier) | 180-Day Prob (Tier) | Behavior Verified |
|---|---|---:|---:|---:|---:|---|
| **`PAT000010`** (`2021-09-26`) | `200 OK` | `G3a` | `34.4` (`G3b`) | `0.001709` (`0.17%`, **LOW**) | `0.220628` (`22.06%`, **LOW**) | Persistence `G3a` vs single-reading `G3b` distinguished cleanly |
| **`PAT000014`** (`2023-10-10`) | `200 OK` | `G5` | `8.3` (`G5`) | `0.667575` (`66.76%`, **HIGH**) | `0.870569` (`87.06%`, **HIGH**) | Above both frozen screening (`12.33%` / `39.19%`) and Max-F1 cutoffs |
| **`PAT000406`** (`2023-06-19`) | `200 OK` | `G5` | `9.7` (`G5`) | `0.111078` (`11.11%`, **LOW**) | `0.337580` (`33.76%`, **LOW**) | Matches chart values (`11.11%` / `33.76%`) |
| **`PAT000171`** (`2024-10-14`) | `200 OK` | `G4` | `12.6` (`G5`) | `0.109496` (`10.95%`, **LOW**) | `0.803050` (`80.31%`, **HIGH**) | Divergent horizon risk & stage `G4` vs eGFR band `G5` |
| **`PAT000017`** (`2025-10-13`) | `200 OK` (`eligible=false`) | `null` | `100.6` (`G1`) | *Withheld* | *Withheld* | Shows 3 clear eligibility reasons; `/predict` not called |
| **`HP00029`** (Phase 3 dev ID) | `404 PATIENT_NOT_FOUND` | — | — | — | — | Phase 3 development cohort strictly isolated from v1.1 API |
| **`PAT999999`** (Unknown ID) | `404 PATIENT_NOT_FOUND` | — | — | — | — | Clean JSON error payload returned |

---

## 6. Explanation Panel Review

The **What does this prediction mean?** panel in `frontend/src/components/CkdModelPredictionsSection.tsx` was upgraded to clearly state:
1. **90-day vs. 180-day meanings & difference:** Explains that the 90-day model estimates 3-month event risk while the 180-day model estimates 6-month risk using separate models, weights, and calibration curves over distinct cumulative windows.
2. **Provisional `LOW` / `MEDIUM` / `HIGH` mapping:** Plain-language breakdown anchored strictly to frozen Step 11.3 cutoffs (`90d`: `<12.33%`, `12.33%–24.02%`, `≥24.02%`; `180d`: `<39.19%`, `39.19%–43.28%`, `≥43.28%`).
3. **Non-diagnostic & non-guaranteed:** Clarifies that outputs do not measure current CKD presence or guarantee outcomes, and clinical monitoring must rely on overall clinical evaluation and labs.
4. **Module 11 vs. Module 13 Scope Note:** Explicitly states that Module 11 predicts outcome probability only and **does not** predict exact future numeric eGFR values or longitudinal kidney-function trajectories (deferred to Module 13).

---

## 7. Automated Verification & Browser Checks

All checks below ran **after final code edits**:

| Verification Check | Command | Exact Result |
|---|---|---|
| Full non-integration Python suite (API, Features, Timeline, Kafka, ML) | `.venv/bin/python -m pytest -v -m 'not integration'` | **`93 passed, 7 deselected`** (`75.72s`) |
| Multi-patient `TestClient` API verification | `.venv/bin/python` TestClient check across 7 IDs | **`7/7` cases verified (`200` / `404` / `eligible=false`)** |
| Frontend linter | `npm run lint` (`oxlint`) | **`0 warnings, 0 errors`** (`36` files) |
| Frontend Clinical Alerts / Risk tests | `npx vitest run src/test/MlPreview.test.tsx --pool=forks --no-file-parallelism` | **`4 passed (4)`** |
| Frontend Stage 1 regression tests | `npx vitest run src/test/Dashboard.test.tsx --pool=forks --no-file-parallelism` | **`4 passed (4)`** |
| Frontend Overview tests | `npx vitest run src/test/Overview.test.tsx --pool=forks --no-file-parallelism` | **`1 passed (1)`** |
| Frontend TypeScript + Vite build | `npm run build` (`tsc -b && vite build`) | **`PASSED`** (`0` errors) |
| Live Browser E2E Verification (`http://localhost:5173/alerts` & `/`) | Playwright headless browser against `uvicorn :8000` + `vite :5173` | **`PASSED`** (`0` console errors, `0` 4xx/5xx responses; `PAT000010`, `PAT000014`, `PAT000017`, `Overview` verified) |

---

## 8. Remaining Issues & Limitations

1. **Docker Integration Tests (`-m integration`):** The 7 Iceberg/MinIO/Spark/Kafka integration tests were deselected in the post-edit unit run; live connectivity to Iceberg (`5` tables connected) and `/patients` (`20` patients) was confirmed via live browser API traffic during this run, and `-m integration` last passed `7/7` in Step 11.6.
2. **Dataset Index Timestamp Default:** When a v1.1 patient has multiple historical evaluation dates, `V11FeatureStore.get_patient_features` defaults to the latest dual-horizon eligible index timestamp unless `?index_datetime=` is passed explicitly.
3. **Clinical Validation Boundary:** Predictions and provisional operational categories remain `SYNTHETIC_DATA_VALIDATION_ONLY`, `NOT_CLINICALLY_VALIDATED`, and `NOT_APPROVED_FOR_CLINICAL_USE`.

---

## 9. Module 12 Completion Status

**STATUS: MODULE 12 COMPLETE** (Dashboard & End-to-End Integration verified across Overview, Clinical Alerts v1.1 CKD Deterioration Assessment, CKD staging distinction, explanation panel, API endpoints, automated tests, and live browser execution — ready for Module 13 planning when authorized).

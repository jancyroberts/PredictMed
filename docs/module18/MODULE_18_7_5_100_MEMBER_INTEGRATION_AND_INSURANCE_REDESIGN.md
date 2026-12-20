# PredictMed — Module 18.7.5: 100-Member Integration & Insurance UI Redesign

**Project:** PredictMed – Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Milestone:** Module 18.7.5 — Canonical 100-Member Integration Across Kidney Health, Timeline & Insurance + Insurance UI Redesign  
**Report Date:** 2026-12-20  
**Scope:** End-to-end backend/frontend integration for the deterministic 100-member operational cohort, synthetic administrative insurance supplement for uninsured cohort members, Insurance UI refinement, scoped CSS animations, automated test suites, and live Chromium verification.

---

## 1. Executive Summary

- **Root Cause Fixed:** Legacy clinical/lab/insurance APIs (`/patients/{patient_id}`, `/kidney-observations`, `/timeline/clinical`, `/insurance`) previously queried only the 20-patient `HP...` Iceberg `predictmed` namespace, disconnecting the canonical 100-member `PAT...` operational cohort established in Module 18.5.
- **Canonical 100-Member Cohort Unification:** Added `OperationalV11PatientDataStore` (`src/predictmed/care_management/operational_data.py`), `GET /api/v1/care-management/cohort-patients`, and `GET /api/v1/care-management/cohort-mapping`, unifying Kidney Health, Patient Timeline, and Insurance on the exact same 100-member operational list (`cohort_sha256: 53ed5ac5c0210d10244a555e4eee1cac68782cd8c706b2c5174ded6e4c8c3391`; first: `PAT000274`, middle: `PAT000318`, last: `PAT000970`).
- **Dataset v1.1 Authentic Preservation + 33-Member Synthetic Administrative Supplement:** Preserved all 67 authentic insured operational members verbatim and generated deterministic administrative-only insurance records (`SYN-INM-{pid}`, `SYN-POL-{pid}-01/02`, `SYN-CLM-{pid}-01`) solely for the 33 operational members missing an `insurance_member_id` in Dataset v1.1, maintaining strict clinical/insurance domain separation and zero fabricated medical events.
- **Legacy Preservation:** Preserved `GET /patients` (`total: 20`, e.g. `HP00007` with `108` kidney observations) and `/patients/HP...` routes for backwards compatibility and existing Iceberg integration tests.
- **Insurance UI Refinement & Animations:** Removed technical telemetry badges and the `Domain Separation Enforced` notice; retained 4 summary cards, searchable 100-member selector, category filter, Refresh button, loading skeletons, honest empty/error states, and paginated 8-column `Chronological Insurance History` table with `.pm-ins-*` animations and `@media (prefers-reduced-motion: reduce)` support.
- **ML Integrity Preserved:** Zero changes to frozen Module 11 / Module 13 model artifacts, calibration, thresholds, or locked test partitions (all 4 test Parquet SHA-256 hashes verified bit-for-bit unchanged).

---

## 2. Backend 100-Member Architecture & Data Integration

### 2.1 Implemented Backend Modules
- [operational_data.py](file:///d:/PredictMed/src/predictmed/care_management/operational_data.py):
  - Loads the exact deterministic 100-member cohort (`data/care_management/operational_cohort_100.json`) and indexes Dataset v1.1 `Hospital/` (`patients.csv`, `encounters.csv`, `diagnoses.csv`, `vitals.csv`, `lab_reports.csv`, `lab_results.csv`, `prescriptions.csv`) and `Insurance/` (`insurance_members.csv`, `insurance_policies.csv`, `insurance_claims.csv`) tables for `< 2ms` cached lookups via `data/care_management/operational_100_patient_store.json.gz`.
  - Preserves all 67 authentic Dataset v1.1 insured members (`v1.1_authentic_source`) without mutation.
  - Generates deterministic synthetic administrative insurance records (`synthetic_admin_supplement`) only for the 33 uninsured operational members, persisted to `data/care_management/synthetic_insurance_supplement.json` with verified decimal invariant `approved + rejected <= billed`.
- [care_management.py](file:///d:/PredictMed/src/predictmed/api/routers/care_management.py):
  - Added `GET /api/v1/care-management/cohort-patients` returning `PatientListResponse` (`total: 100`, supporting `search`, `limit`, `offset`).
  - Added `GET /api/v1/care-management/cohort-mapping` exposing cohort provenance (`authentic_insurance_members: 67`, `synthetic_insurance_members: 33`, per-member counts, and `dataset_version`).
- [app.py](file:///d:/PredictMed/src/predictmed/api/app.py), [dependencies.py](file:///d:/PredictMed/src/predictmed/api/dependencies.py), [patients.py](file:///d:/PredictMed/src/predictmed/api/routers/patients.py), [kidney.py](file:///d:/PredictMed/src/predictmed/api/routers/kidney.py), [timelines.py](file:///d:/PredictMed/src/predictmed/api/routers/timelines.py), [insurance.py](file:///d:/PredictMed/src/predictmed/api/routers/insurance.py), [ml.py](file:///d:/PredictMed/src/predictmed/api/routers/ml.py):
  - Wired `operational_patient_store`, `get_operational_store`, and `resolve_patient_source` so patient detail, kidney observations, clinical timeline, and insurance endpoints resolve all 100 operational `PAT...` members while falling back cleanly to `PyIcebergRepository` for `HP...` patients and returning `404` for unknown IDs.

### 2.2 Live FastAPI Endpoint Spot-Check (`http://127.0.0.1:8000`)

| Member / Endpoint | Role / Origin | Kidney Obs | Timeline Events | Insurance Member / Provider | Insurance Events |
|---|---|---:|---:|---|---:|
| `PAT000274` | First member (`v1.1_authentic_source`) | 453 | 1069 | `INM00006057` / DemoCare General Insurance (`POL00032237`) | 12 |
| `PAT000318` | Middle member (`v1.1_authentic_source`) | 289 | 628 | `INM00000200` / DemoCare General Insurance (`POL00001054`) | 8 |
| `PAT000970` | Last member (`synthetic_admin_supplement`) | 126 | 256 | `SYN-INM-PAT000970` / Sampleline Assurance (`SYN-POL-PAT000970-02`) | 4 |
| `PAT000393` | Incomplete-record check (`0` prescriptions, `0` claims) | 149 | 269 (`Prescription`: `0`) | `INM00000246` / DemoCare General Insurance (`POL00001295`) | 7 (`Claim`: `0`) |
| `HP00007` (`/patients`) | Legacy Lakehouse backward-compat (`total: 20`) | 108 | — | — | — |

---

## 3. Frontend Shared Selector, Page Integration & Insurance UI Redesign

### 3.1 Canonical Cohort Context & Searchable Member Selector
- [operationalCohortService.ts](file:///d:/PredictMed/frontend/src/services/operationalCohortService.ts) & [patientService.ts](file:///d:/PredictMed/frontend/src/services/patientService.ts): Added `fetchOperationalCohortPatients` calling `GET /api/v1/care-management/cohort-patients`.
- [cohortContext.ts](file:///d:/PredictMed/frontend/src/hooks/cohortContext.ts) & [useCohort.tsx](file:///d:/PredictMed/frontend/src/hooks/useCohort.tsx): Added `operationalPatients`, `operationalLoading`, and `operationalError` to `CohortContextValue` so all clinical monitoring pages share synced 100-member selection without reverting to legacy `HP...` lists when the operational cohort is active.
- [SearchableMemberSelect.tsx](file:///d:/PredictMed/frontend/src/components/common/SearchableMemberSelect.tsx): Reusable filter input (`Search ID or name...`), live match counter badge, Clear button, Enter-to-select on single match, and dropdown selector.
- [SelectedMemberCard.tsx](file:///d:/PredictMed/frontend/src/components/kidney/SelectedMemberCard.tsx), [PatientSelectorBar.tsx](file:///d:/PredictMed/frontend/src/components/common/PatientSelectorBar.tsx), [KidneyMonitoring.tsx](file:///d:/PredictMed/frontend/src/pages/KidneyMonitoring.tsx), [PatientTimeline.tsx](file:///d:/PredictMed/frontend/src/pages/PatientTimeline.tsx): Integrated the canonical 100-member searchable selector (`selectorPatients`) and cross-page synced navigation across Kidney Health, Patient Timeline, and Insurance.

### 3.2 Refined Insurance Page (`Insurance.tsx`, `insurance.css`, `useInsuranceCountUp.ts`)
- [Insurance.tsx](file:///d:/PredictMed/frontend/src/pages/Insurance.tsx), [insurance.css](file:///d:/PredictMed/frontend/src/components/insurance/insurance.css), [useInsuranceCountUp.ts](file:///d:/PredictMed/frontend/src/components/insurance/useInsuranceCountUp.ts):
  - Removed technical telemetry badges (`Synthetic Data • Non-Clinical`, `Backend & Iceberg Online`) and the `Domain Separation Enforced` notice banner.
  - Preserved the 4 summary cards (`Member ID`, `Insurance Provider`, `Latest Policy Number`, `Total Insurance Events` with count-up), `All Categories` filter (`Insurance Membership`, `Policy`, `Claim`), `Refresh` action, loading skeletons, exact empty/error/Retry states (`"No insurance records available for this member."`, `"No insurance records match the selected category."`, `"Insurance information is temporarily unavailable."`), and 8-column paginated `Chronological Insurance History` table (`15` rows/page).
  - Scoped `.pm-ins-*` CSS animations (`pmInsFadeUp`, `pmInsRowEnter`, `pmInsBadgePop`, `pmInsShimmer`, `pmInsFloatOnce`) and full `@media (prefers-reduced-motion: reduce)` support.

---

## 4. Verification Summary

### 4.1 100-Member Integration Verification Matrix

| Page | Cohort Source | Member Count | Search/Selector Working | Real Patient Data Verified |
|---|---|---:|---|---|
| Kidney Health | `/api/v1/care-management/cohort-patients` (backed by `OperationalV11PatientDataStore`) | 100 | Verified (`Search ID or name...` + 100 `<option>`s + Enter/Clear + synced context) | Verified (`PAT000274`, `PAT000318`, `PAT000970`, `PAT000393` + full 100-member pytest) |
| Timeline | `/api/v1/care-management/cohort-patients` (backed by `OperationalV11PatientDataStore`) | 100 | Verified (`Search ID or name...` + 100 `<option>`s + synced route navigation) | Verified (`PAT000274`, `PAT000318` 628 events, `PAT000393` empty Prescription filter + full 100-member pytest) |
| Insurance | `/api/v1/care-management/cohort-patients` (67 authentic v1.1 + 33 synthetic admin supplement) | 100 | Verified (`Search ID or name...` + 100 `<option>`s + category filter + synced navigation) | Verified (`PAT000274`, `PAT000318`, `PAT000970`, `PAT000393` empty Claim filter + full 100-member pytest) |

### 4.2 Automated Test & Build Results
- **Backend pytest (`tests/api/test_operational_100_member_integration.py`, `test_clinical_kidney_insurance_api.py`, `test_patients_api.py`, `test_care_management_api.py`, `test_care_management_persistence_and_xai.py`):** **22 passed** in `33.87s` (`100/100` operational cohort members tested across Kidney Health, Timeline, Insurance, math invariants, unique IDs, zero cross-patient bleed, empty filters, `404`, and locked checksums).
- **Frontend Lint (`npm run lint` / `oxlint`):** **0 warnings, 0 errors** across **72 files**.
- **Frontend TypeScript & Production Build (`tsc -b && vite build`):** **Passed** (`✓ 2935 modules transformed`, `✓ built in 15.04s`).
- **Frontend Vitest Suite (`npm run test` / `vitest run`):** **11 test files passed, 40 tests passed** (including [Operational100IntegrationAndInsurance.test.tsx](file:///d:/PredictMed/frontend/src/test/Operational100IntegrationAndInsurance.test.tsx)).
- **Locked Test Partition Checksums (`sha256sum`):** All 4 verified unchanged vs [MODULE_14_STEP_1_MLFLOW_AUDIT.md](file:///d:/PredictMed/docs/module14/MODULE_14_STEP_1_MLFLOW_AUDIT.md):
  - `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`
  - `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`

### 4.3 Live Browser Verification (`http://localhost:5173`)
- **Host-Verified Origin Facts (`BROWSER_HOST_FACTS`):** `visited_origins: http://localhost:5173`, `blocked_origins: none`.
- **Console / Network:** `0` console errors and `0` HTTP `>= 400` responses reported across Desktop `1440x900`, Laptop `1280x800`, Tablet `768x1024`, and Mobile `390x844` on Kidney Health, Timeline, and Insurance (with occasional expected `net::ERR_ABORTED` cancellations on rapid route/filter transitions).
- **Capabilities Note:** Built-in webview browser does not support runtime `emulateMedia({ reducedMotion: 'reduce' })` toggling; reduced-motion media-query rules were verified both in loaded `<style>` stylesheets and under mocked `window.matchMedia('(prefers-reduced-motion: reduce)')` in Vitest. Also note an existing AppShell layout behavior when resizing a live desktop window down to `<1024px`: the sidebar state persists across viewport resize until reload (fresh mobile `390x844` load opens with the drawer closed and zero page-level horizontal overflow).

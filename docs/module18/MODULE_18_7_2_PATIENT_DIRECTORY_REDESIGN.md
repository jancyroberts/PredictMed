# PredictMed — Patient Directory Redesign & Scoped UI Animations (Module 18.7.2)

**Status:** COMPLETE (`100`-member operational cohort, payer-focused directory UI, zero regressions to other pages)  
**Repository:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Scope:** Redesign of the Patients Directory page (`/patients`) with the minimal backend query parameter required (`ckd_stage`) on the finalized Module 18.5 operational cohort API, preserving all underlying datasets (8,248 / 10,000 ML datasets, 20-patient development Lakehouse store), locked test partitions, models, and unrelated pages.

---

## 1. UI Changes & Removed Elements

### 1.1 Removed Elements (on `/patients` only)
- Removed the dual cohort switcher (`Dataset v1.1 ML & Forecast Cohort (8248)` and `Lakehouse Clinical Cohort (20)`).
- Removed `Synthetic Patient Directory`, `8248 Matching`, technical dataset explanatory descriptions, and the `ML Eligibility` filter dropdown.
- Removed UACR, `Index / Last Lab Date`, `Cohort Status`, and separate Kidney Health / Risk buttons from the directory table.
- Removed the large `<GovernanceNotice />` warning banner from `/patients` and suppressed the `Synthetic Data • Non-Clinical` / `Backend & Iceberg Online` Topbar pills on `/patients` via `<AppShell hideSystemTelemetry />` (default `false` across all other pages so shared disclosures remain intact on `/alerts`, `/about`, `/ai-insights`, etc.).

### 1.2 Redesigned Insurance-Facing Directory ([`frontend/src/pages/Patients.tsx`](file:///d:/PredictMed/frontend/src/pages/Patients.tsx))
- **Page Header:** Breadcrumb `Overview / Patients`, title `Patient Directory`, subtitle `"Search and view monitored members and their kidney-health information."`, and understated dynamic badge `{total} Monitored Members` (observed `100 Monitored Members`).
- **Member Summary Card:** Compact card titled **`Total Monitored Members`**, displaying the dynamic API total (`100`) and `"Current operational cohort"`, with a teal `Users` icon (no extra eligibility, dataset-size, or training cards).
- **Search & Filters Panel:** Search input (`"Search by patient ID or patient name..."` with debounced clear control), **CKD Stage** filter (`All Stages`, `G1`, `G2`, `G3a`, `G3b`, `G4`, `G5`, `Unconfirmed`), **Risk Level** filter (`All Levels`, `High`, `Medium`, `Low`), active-filter badge pills, animated matching-member counter, and **Reset Filters** control. Any search or filter change resets pagination cleanly to Page 1.
- **5-Column Patient Records Table & Responsive Mobile Cards:**
  - Desktop/Tablet table columns: **`PATIENT`** (Patient ID + patient name below), **`STAGE`** (confirmed CKD stage badge or `"Unconfirmed"`), **`eGFR`** (latest observed numeric value + `mL/min/1.73m²` unit, never forecasted eGFR), **`RISK`** (restrained red `High`, amber `Medium`, green `Low` badge directly from Module 11 prediction output), and **`ACTION`** (`View →` navigating to `/patients/{patient_id}`).
  - Mobile (`< 768px`) renders each member as an uncluttered responsive card instead of squeezing the 5-column table.

---

## 2. Operational Cohort API & Backend Changes

- **Source of Truth:** [`CareManagementService`](file:///d:/PredictMed/src/predictmed/care_management/service.py) operational 100-member cohort endpoints:
  - `GET /api/v1/care-management/summary` (`total_non_test_cohort_members = 100`)
  - `GET /api/v1/care-management/members` (server-side filtering, prioritization, and `limit=10` pagination)
- **Minimal Backend Addition ([`src/predictmed/care_management/service.py`](file:///d:/PredictMed/src/predictmed/care_management/service.py), [`src/predictmed/api/routers/care_management.py`](file:///d:/PredictMed/src/predictmed/api/routers/care_management.py), [`frontend/src/services/careManagementService.ts`](file:///d:/PredictMed/frontend/src/services/careManagementService.ts)):**
  - Added optional `ckd_stage` query parameter to `GET /api/v1/care-management/members` and `CareManagementService._filter_records(...)` supporting exact case-insensitive stage matches (`G1`–`G5`) and `UNCONFIRMED` (`confirmed_ckd_stage is None`), reflected in `applied_filters["ckd_stage"]` and tested alongside `risk_category` and `search`.
- Verified live operational cohort stage/risk composition: `total = 100` (`G1: 10`, `G2: 15`, `G3a: 23`, `G3b: 15`, `G4: 10`, `G5: 27`; `HIGH: 19`, `MEDIUM: 1`, `LOW: 80`). Zero fallback to the 8,248-member training/validation store or 20-member Lakehouse dataset is ever performed.

---

## 3. Search, Pagination, Animations & Accessibility

- **Server-Side Pagination:** Default `PAGE_SIZE = 10` (`limit=10`, `offset=pageIndex * 10`) rendering `Showing X–Y of Z members`, `Page N of M`, and disabled boundary controls (`Previous` / `Next`).
- **Scoped Animations ([`patients.css`](file:///d:/PredictMed/frontend/src/components/patients/patients.css) & [`usePatientCountUp.ts`](file:///d:/PredictMed/frontend/src/components/patients/usePatientCountUp.ts)):**
  - **Entrance & Scroll Reveal:** Staggered section fade-up (`pm-pt-section`, `pm-pt-stagger-1..3`) plus `IntersectionObserver` viewport reveal (`.pm-pt-reveal`) for the table container without scroll event listeners.
  - **Dynamic Count-Up:** `usePatientCountUp` smoothly eases `Total Monitored Members` and matching counts without restarting on unrelated renders.
  - **Search, Filter, Row & Action Micro-Interactions:** Focus-ring and search icon scale on focus, active filter chip pop-in (`pm-pt-filter-pill`), staggered row entrance keyed by `(search, stage, risk, pageIndex)`, subtle hover background transitions, risk badge pop-in, `View` button hover/press feedback with animated arrow slide, shimmering loading skeletons (zero fake rows), animated empty state (`"No members found"`), and Retry spinner error state (`"Patient information is temporarily unavailable."`).
- **Accessibility:** Keyboard focus rings preserved, `aria-label` on controls and table, `tabular-nums` alignment, and full `prefers-reduced-motion: reduce` support inside `patients.css` and `usePatientCountUp.ts`. Zero global animations were added to other pages.

---

## 4. Verification Results & Limitations

### 4.1 Automated Tests & Build (Verified Passing After Final Edits)
| Check | Scope / Suite | Measured Result |
|---|---|---|
| **Backend Care Management API** | `PYTHONPATH=. .venv/bin/pytest -q tests/api/test_care_management_api.py tests/api/test_care_management_persistence_and_xai.py` | **PASSED — `7 / 7` tests** (includes `ckd_stage`, `UNCONFIRMED`, and combined filter assertions) |
| **Frontend Lint (`oxlint`)** | `cd frontend && npm run lint` (62 files) | **PASSED — `0 warnings, 0 errors`** |
| **TypeScript & Vite Build** | `cd frontend && npm run build` (`tsc -b && vite build`) | **PASSED — exit 0** (`2926` modules, `dist/assets/index-BPs_XLVr.js`) |
| **Frontend Vitest Suite** | `cd frontend && npm run test` | **PASSED — `8` files, `29 / 29` tests passed** (includes [`PatientDirectoryRedesign.test.tsx`](file:///d:/PredictMed/frontend/src/test/PatientDirectoryRedesign.test.tsx) & updated [`PatientAndKidneyHealth.test.tsx`](file:///d:/PredictMed/frontend/src/test/PatientAndKidneyHealth.test.tsx)) |
| **Locked Test SHA-256 Checksums** | Module 11 (`horizon_90d/test.parquet`, `horizon_180d/test.parquet`) & Module 13 (`horizon_90d/test.parquet`, `horizon_180d/test.parquet`) | **Verified unchanged** (`30ed86a7...`, `b7eea1ef...`, `886c678c...`, `d13d1423...`) |

### 4.2 Live Browser Verification (`http://localhost:5173/patients`, backend `:8000`)
- Confirmed `100 Monitored Members`, `Total Monitored Members = 100`, 5 exact columns (`PATIENT`, `STAGE`, `eGFR`, `RISK`, `ACTION`), zero old 8,248 / 20 / `ML Eligibility` / developer badges, `0` console errors, and `0` HTTP `>= 400` errors on `/patients` and `/alerts`.
- Verified live pagination (`Page 1 of 10` -> `Page 2 of 10` -> `Page 1 of 10`), `Risk Level = High` (`19` members), combined `High` + `G5` (`15` members), name search (`Rohit` -> `4`, `Rohit N. Protovich` -> `1`), empty state (`ZZZZ_NOT_FOUND` -> `"No members found"`), `Reset Filters` (`100` restored), clicking `View` on `PAT000049` to open `/patients/PAT000049`, and unchanged `/alerts` UI.
- Verified responsive rendering across `1440x900` (Desktop), `1280x800` (Laptop), `768x1024` (Tablet), and `390x844` (Mobile card view) with zero horizontal overflow, plus loaded `.pm-pt-*` and `@media (prefers-reduced-motion: reduce)` CSS rules.

### 4.3 Limitations
- Topbar subtitle single-line truncation (`text-xs truncate`) clips long subtitles with ellipsis on `390px` mobile width across pages using `AppShell`.
- As with Module 18.7.1, the Chromium worker does not expose `page.emulateMedia()` directly, so `prefers-reduced-motion` runtime value clamping was verified in Vitest (`window.matchMedia` mock) and via CSS rule inspection in Chromium.

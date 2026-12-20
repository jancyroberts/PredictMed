# PredictMed — Unified CKD Risk & Insights Dashboard

**Project:** PredictMed – Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Milestone:** Module 18.7.5 — Unified CKD Risk & Insights Dashboard (`CKD Risk & Insights`)  
**Report Date:** 2026-12-20  

---

## 1. Pages & Navigation Combined

- **Unified Navigation (`Sidebar.tsx` & `Topbar.tsx`):**
  - Replaced separate **Risk Assessment** (`/risk-assessment`), **AI Insights** (`/ai-insights`), and **Agent Activity** (`/agent-activity`) sidebar entries with one insurance-facing destination: **`CKD Risk & Insights`** (`/ckd-risk-insights`).
  - Preserved all core monitoring/operations destinations: `Overview`, `Patients`, `Kidney Health`, `Timeline`, `Insurance`, `Alerts`, and `About PredictMed`.
  - Updated `Topbar.tsx` route breadcrumb mapping (`'ckd-risk-insights': 'CKD Risk & Insights'`).
- **Route Consolidation & Zero Broken Links (`App.tsx`, `PatientDetails.tsx`, `AgentActivity.tsx`):**
  - Mounted [CkdRiskAndInsights.tsx](file:///d:/PredictMed/frontend/src/pages/CkdRiskAndInsights.tsx) at `/ckd-risk-insights`.
  - Removed legacy duplicate pages `RiskAssessment.tsx` and `AiInsights.tsx`, adding `<RedirectToRiskInsights />` on `/risk-assessment` and `/ai-insights` (preserving `?patient=...` query parameters) so bookmarks and deep links never 404.
  - Updated internal navigation links in [PatientDetails.tsx](file:///d:/PredictMed/frontend/src/pages/PatientDetails.tsx) and [AgentActivity.tsx](file:///d:/PredictMed/frontend/src/pages/AgentActivity.tsx) to target `/ckd-risk-insights`.
  - Preserved all underlying backend APIs (`/api/v1/agents/...`, `/api/v1/ml/...`, `/api/v1/forecast/...`, `/api/v1/care-management/...`), `/alerts`, `/reviews`, and `/agent-activity` route compatibility without deleting backend governance or artifacts.

---

## 2. Components Reused & Created

### Reused
- [SearchableMemberSelect.tsx](file:///d:/PredictMed/frontend/src/components/common/SearchableMemberSelect.tsx): 100-member search input (`Search ID or name...`), match counter, clear action, Enter-to-select, and synced `CohortContext` member state (`useCohort.tsx`).
- [LongitudinalEgfrForecastChart.tsx](file:///d:/PredictMed/frontend/src/components/charts/LongitudinalEgfrForecastChart.tsx): Extended with optional backward-compatible `audience?: 'technical' | 'insurance'` and `disableAnimation?: boolean` props so the unified dashboard renders an insurance-friendly `eGFR Trajectory & 90% Prediction Interval` header while preserving `LongitudinalEgfrForecastSection.tsx` and `ForecastSection.test.tsx`.
- [riskMapping.ts](file:///d:/PredictMed/frontend/src/utils/riskMapping.ts), [forecastHelpers.ts](file:///d:/PredictMed/frontend/src/utils/forecastHelpers.ts), [formatters.ts](file:///d:/PredictMed/frontend/src/utils/formatters.ts): Reused exact tier mapping (`mapTierToUserRiskCategory`), probability formatting, signed delta formatting, and date formatting.
- Existing `/alerts` and `/reviews` components (`CkdModelPredictionsSection.tsx`, `LongitudinalEgfrForecastSection.tsx`, `ExplainableAiPanel.tsx`, `OperationalRiskAlertsPanel.tsx`) remain preserved cleanly.

### Created
- [CkdRiskAndInsights.tsx](file:///d:/PredictMed/frontend/src/pages/CkdRiskAndInsights.tsx): Unified 6-step insurance-facing page following the exact requested visual order.
- [DeteriorationRiskComparisonChart.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/DeteriorationRiskComparisonChart.tsx): Dedicated responsive chart (`CKD Deterioration Risk Comparison`) plotting independent 90-day and 180-day bars with percentage labels, legend, tooltips, and an explicit non-trajectory note.
- [UnderstandingPredictionSection.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/UnderstandingPredictionSection.tsx): Plain-English explanation section with Subsections A (`Current Kidney Health`), B (`Deterioration Risk`), and C (`Factors Influencing the Prediction` — expandable factor accordions separated into `Factors Increasing Estimated Risk` and `Factors Decreasing Estimated Risk` without raw log-odds, TreeSHAP, XGBoost, or Platt jargon).
- [RevealSection.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/RevealSection.tsx), [useRiskInsightsAnimations.ts](file:///d:/PredictMed/frontend/src/components/riskInsights/useRiskInsightsAnimations.ts), [riskInsights.css](file:///d:/PredictMed/frontend/src/components/riskInsights/riskInsights.css): Scoped `.pm-cri-*` animations, count-up risk percentages, loading skeletons, accordion transitions, scroll-reveal observer (`IntersectionObserver` + `requestAnimationFrame` viewport check + 550ms fallback timer), and full `@media (prefers-reduced-motion: reduce)` overrides.

---

## 3. Backend APIs Reused & 100-Member Cohort Verification

No backend model weights, thresholds, calibration pipelines, or locked datasets were modified. All live data is loaded from existing endpoints:

- **Canonical 100-Member Source:** `GET /api/v1/care-management/cohort-patients?limit=100` (backed by Module 18.5 deterministic cohort / `OperationalV11PatientDataStore`, synced with `GET /api/v1/care-management/members?limit=100`).
- **Current Kidney Health:** `GET /patients/{patient_id}/kidney-observations?limit=2000` + `GET /api/v1/ml/v1_1/patients/{patient_id}/features` (**100 / 100** operational members return HTTP `200 OK`).
- **Module 11 Deterioration Risk:** `GET /api/v1/ml/v1_1/patients/{patient_id}/features` + `POST /api/v1/ml/predict` (**100 / 100** operational members succeed with HTTP `200 OK`, returning frozen XGBoost + Platt calibrated 90-day and 180-day probabilities and screening tiers).
- **Module 13 Longitudinal eGFR Forecast:** `POST /api/v1/forecast/egfr` (`90d` and `180d`, `interval_level: 90`, `coverage_mode: 'patient_weighted_marginal'`) + `GET /api/v1/forecast/patients/{patient_id}/history` (**87 / 100** operational members return HTTP `200 OK`; the remaining **13 / 100** including `PAT000049` return HTTP `422 PATIENT_OUTSIDE_FORECASTING_COHORT`, which renders an explanatory empty state without fabricating data or blocking Module 11 / Explainable AI).
- **Explainable AI (Module 18.5 Native TreeSHAP Adapter):** `GET /api/v1/care-management/members/{patient_id}/explainability` (**100 / 100** operational members return HTTP `200 OK`).

---

## 4. UI Layout, Removed Elements & Scoped Animations

### Exact Page Order Implemented
1. **Page Header:** `CKD Risk & Insights` + `"Understand a member's current kidney health, estimated deterioration risk and future kidney function."` (`hideSystemTelemetry` enabled).
2. **Member Selection:** 100-member searchable dropdown, selected member summary strip (ID, name, confirmed CKD stage, latest observed eGFR & date), and `Run Prediction` button; stale results clear immediately when switching members.
3. **Current Kidney Health:** 4 staggered summary cards (`Latest Observed eGFR`, `Confirmed CKD Stage`, `Latest eGFR Category`, `Last Measurement Date`) + concise callout when confirmed stage differs from latest single-reading category.
4. **Future CKD Deterioration Risk:** Side-by-side `90-Day Risk` and `180-Day Risk` cards (count-up `%`, `Low`/`Medium`/`High` tier, plain-English copy) + `CKD Deterioration Risk Comparison` chart.
5. **Future Kidney Function Forecast:** `180 Days (Primary)` / `90 Days` selector, 4 summary tiles (`Latest Observed eGFR`, `Predicted Future eGFR`, `Predicted Future G Category`, `Forecast Target Date`), 90% prediction interval bounds & width, and `eGFR Trajectory & 90% Prediction Interval` chart (or clean empty state for excluded members).
6. **Understanding This Prediction:** Single unified explanation section with A (`Current Kidney Health`), B (`Deterioration Risk`), and C (`Factors Influencing the Prediction`).

### Removed User-Facing Elements
- Yellow synthetic-data banners, `Synthetic Data · Non-Clinical` top badge, and `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE` notices.
- Developer model readiness cards, MLflow run/registry displays, agent workflow execution metrics, feature-selection candidate rankings, and candidate experiment tables.
- Duplicate Explainable AI panels, raw log-odds values, TreeSHAP/XGBoost/Platt terminology, and both `"How to interpret these results"` and `"Important information"` sections.

---

## 5. Verification & Test Results

### Automated Checks (Post-Final Edit)
- **Backend `pytest` (`tests/api/test_operational_100_member_integration.py`, `test_ml_api.py`, `test_forecast_api.py`, `test_care_management_api.py`, `test_care_management_persistence_and_xai.py`):** **23 passed** in `66.19s`.
- **Frontend Lint (`npm run lint` / `oxlint`):** **0 warnings, 0 errors** across **76 files**.
- **Frontend TypeScript & Production Build (`tsc -b && vite build`):** **Passed** (`✓ 2939 modules transformed`, `✓ built in 9.29s`).
- **Frontend Vitest Suite (`npm run test` / `vitest run`):** **12 test files passed, 43 tests passed** (including [CkdRiskAndInsights.test.tsx](file:///d:/PredictMed/frontend/src/test/CkdRiskAndInsights.test.tsx), [Dashboard.test.tsx](file:///d:/PredictMed/frontend/src/test/Dashboard.test.tsx), [Operational100IntegrationAndInsurance.test.tsx](file:///d:/PredictMed/frontend/src/test/Operational100IntegrationAndInsurance.test.tsx), [ForecastSection.test.tsx](file:///d:/PredictMed/frontend/src/test/ForecastSection.test.tsx), [MlPreview.test.tsx](file:///d:/PredictMed/frontend/src/test/MlPreview.test.tsx)).
- **Locked Test Partition Checksums (`sha256sum`):** All 4 Module 11 & Module 13 `test.parquet` hashes verified unchanged:
  - `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`
  - `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`

### Live Browser Verification (`http://localhost:5173`, `BROWSER_HOST_FACTS`: `visited_origins: http://localhost:5173`, `blocked_origins: none`)
- **Navigation & Redirects:** Sidebar contains `CKD Risk & Insights` (`/ckd-risk-insights`); `Risk Assessment`, `AI Insights`, and `Agent Activity` are absent; `/risk-assessment?patient=PAT000318` and `/ai-insights` redirect cleanly to `/ckd-risk-insights`; `PatientDetails` links open `/ckd-risk-insights?patient=PAT000318`.
- **`PAT000318` End-to-End Run:**
  - All 3 `<RevealSection>` blocks transition visibly (`revealCount=3`, `revealVisibleCount=3`) in exact DOM order (`Current Kidney Health` -> `Future CKD Deterioration Risk` -> `Future Kidney Function Forecast` -> `Understanding This Prediction`).
  - `90-Day Risk`: `0.08%` (`Low`); `180-Day Risk`: `0.72%` (`Low`); `CKD Deterioration Risk Comparison` SVG rendered.
  - `Future Kidney Function Forecast`: `180d` (`30.0` observed -> `28.2` predicted, `G4`, `09 Jun 2026`, `90% PI: 19.1 to 37.2 mL/min/1.73 m²`, width `18.1`) and `90d` toggle (`28.9` predicted, `G4`, `11 Mar 2026`, `90% PI: 24.4 to 33.5 mL/min/1.73 m²`, width `9.1`) + trajectory SVG rendered.
  - `Understanding This Prediction`: A/B/C subsections and expandable accordions verified (`aria-expanded` toggled `true -> false -> true`); `0` occurrences of forbidden banners or `Raw Log-Odds` / `TreeSHAP` strings.
- **`PAT000049` Stale Clearing & Empty Forecast State:** Switching from `PAT000318` immediately cleared all previous results (`revealAfterSwitch=0`); running prediction rendered `73.79%` (`High`, 90d), `90.89%` (`High`, 180d), contributing factors, and `"Future kidney-function forecast is not available for this member"` (`422 PATIENT_OUTSIDE_FORECASTING_COHORT`, expected; `0` HTTP 5xx or unexpected console errors).
- **Responsive Check:** Zero page horizontal overflow across `1440x900`, `1280x800`, `768x1024`, and `390x844` on fresh loads; `.pm-cri-*` and `prefers-reduced-motion: reduce` CSS rules confirmed in loaded stylesheets.

---

## 6. Known Scope Boundaries & Limitations
- **Module 13 Eligibility Boundary:** **13 / 100** operational cohort members lack longitudinal baseline requirements for Module 13 eGFR trajectory forecasting (`422 PATIENT_OUTSIDE_FORECASTING_COHORT`) and therefore show an honest explanatory empty state in Section 5 while retaining Current Kidney Health, Module 11 Risk, and Explainable AI.
- **Browser Reduced-Motion Emulation:** The built-in webview browser does not support runtime `emulateMedia({ reducedMotion: 'reduce' })` toggling; reduced-motion behavior was verified via loaded `@media (prefers-reduced-motion: reduce)` CSS rules and Vitest `window.matchMedia` mocking in [CkdRiskAndInsights.test.tsx](file:///d:/PredictMed/frontend/src/test/CkdRiskAndInsights.test.tsx).

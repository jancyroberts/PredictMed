# PredictMed — Module 18, Step 1: Dashboard Audit and User-Centered Redesign Specification

**Module:** Module 18.1 — Dashboard Audit and User-Centered Redesign Plan  
**Status:** Design Specification Only (**No UI Code Modified Yet**)  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Governance Banner Required Everywhere:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. Current Frontend Audit

### 1.1 Tech Stack (`frontend/package.json`)
- **Framework:** React `19.3.1`, TypeScript `~7.0.2`, Vite `8.4.0`, React Router `7.18.7`.
- **Styling & Icons:** Tailwind CSS `4.3.5` (`@tailwindcss/vite`), `lucide-react 1.89.0`, tabular numerals (`font-variant-numeric: tabular-nums`), base theme `#f8fafc` slate canvas, `#0b1b34` deep navy sidebar (`frontend/src/index.css`, `Sidebar.tsx`).
- **Charts & HTTP:** Recharts `3.11.3`, Axios `1.22.0` (`VITE_API_BASE_URL` defaulting to `http://localhost:8000`).
- **Quality Tooling:** `oxlint 1.94.0` (`npm run lint`), `vitest 5.1.2` + `@testing-library/react 16.3.3` (`npm run test`), `tsc -b && vite build` (`npm run build`).

### 1.2 Current Routing & Pages (`frontend/src/App.tsx`, `Sidebar.tsx`)

| Current Nav Label | Route(s) | Page File | Audit Findings |
|---|---|---|---|
| Overview | `/` | `Overview.tsx` | Clean 4 KPI row + 5-row Patient Overview + Selected Patient Snapshot + Iceberg footer. Tied strictly to Phase 3 20-patient Iceberg cohort (`HP...`); lacks recent agent workflow activity, Dataset v1.1 cohort summary, and alerts preview. |
| Patient Directory | `/patients` | `Patients.tsx` | Search/pagination over `GET /patients`. Mixes raw phone/address fields prominently; only covers Phase 3 (`HP...`), not Dataset v1.1 (`PAT...`). |
| Patient Profile *(unlisted)* | `/patients/:patientId` | `PatientDetails.tsx` | Detailed demographics, diagnoses, vitals, prescriptions, labs, and `data_quality_warnings`. Clean drill-down preserved. |
| Patient Timeline | `/timeline`, `/patients/:patientId/timeline` | `PatientTimeline.tsx` | Detailed chronological Phase 3 events + source traceability; useful as secondary drill-down tab/route. |
| Kidney Monitoring | `/kidney`, `/patients/:patientId/kidney` | `KidneyMonitoring.tsx` | Plots `EGFR`, `CREAT`, `UACR`, and other tests cleanly with `KidneySeriesChart.tsx` (solid lines, zero interpolation, qualitative notice). Disconnected from Module 13 forecast overlay UI. |
| Clinical Alerts | `/alerts` | `ClinicalAlerts.tsx` | Overloaded catch-all: bundles Module 11 `CkdModelPredictionsSection`, Module 13 `LongitudinalEgfrForecastSection`, Phase 3 Data Quality Notices, AND an obsolete `"Planned Capabilities: Future Work • Not Implemented"` card for Agentic CKD Deterioration Detection. |
| Insurance | `/insurance`, `/patients/:patientId/insurance` | `Insurance.tsx` | Payer claim/policy view (secondary operational view; keep route alive for compatibility). |
| Care Manager Reviews | `/reviews` | `CareManagerReviews.tsx` | Still reads `"Workflow persistence not yet implemented"`; disconnected from Module 16.2 durable HIL review backend. |
| Settings | `/settings` | `Settings.tsx` | Developer-oriented catalog/CORS inspector. Needs merging/reframing or moving system metadata cleanly into **Agent Activity** / **About PredictMed** while keeping `/settings` compatible. |

### 1.3 Audit Summary of Reusable Components & UX Gaps
1. **Reusable High-Value Components (Preserve & Evolve):**
   - `CkdModelPredictionsSection.tsx` & `FutureRiskHorizonChart.tsx` & `utils/riskMapping.ts` (already separates `confirmed_ckd_stage` vs `latest_egfr_category`, renders `LOW`/`MEDIUM`/`HIGH` tiers, non-diagnostic explanations, and threshold descriptions cleanly).
   - `LongitudinalEgfrForecastSection.tsx` & `LongitudinalEgfrForecastChart.tsx` & `utils/forecastHelpers.ts` (already draws solid observed line, dashed predicted forecast, shaded conformal uncertainty band, and index vertical marker, with explicit warning codes).
   - `KidneySeriesChart.tsx`, `MetricCard.tsx`, `PatientSelectorBar.tsx`, `StatusBanner.tsx`, `AppShell.tsx`, `Topbar.tsx`, `useAsyncData.ts`, `useCohort.tsx`.
2. **Primary Structural Problems Found:**
   - **Disjointed Patient Cohorts:** Phase 3 Iceberg (`20` `HP...` patients) powers Overview/Patients/Kidney Monitoring, while Dataset v1.1 (`PAT...` non-test cohort) powers ML Risk Assessment & eGFR Forecasting. Users see no unified Cohort Switcher or explanation of both cohorts.
   - **Missing Historical Prior Points on Forecast Chart (`ClinicalAlerts.tsx`):** `LongitudinalEgfrForecastSection` is mounted without `historicalPoints`, forcing the chart to render only the single index anchor + target point for `PAT...` patients.
   - **Absent Agent & Experiment Surfaces:** Modules 15, 16, and 17.1 APIs (`/api/v1/agents/workflow/*`, `/api/v1/agents/experiments/*`) have zero frontend service or UI pages, while `/alerts` still displays a "Future Work • Not Implemented" notice.
   - **Developer-Heavy Jargon:** Raw terminology (`PyIceberg`, `REST Catalog`, `Platt-calibrated`, `bucket`, `stratum`) leaks directly into primary page subtitles and banners.

---

## 2. Preserved Existing Functionality & Routes

All existing capabilities and existing routes remain intact (legacy routes redirected cleanly or kept active so bookmarks and existing tests continue working):
- Zero modification to frozen Module 11 (`models/module11/`) or Module 13 (`models/module13/`) predictions, thresholds, or calibration logic.
- Phase 3 Iceberg read-only patient directory, profile (`/patients/:patientId`), timeline (`/patients/:patientId/timeline`), insurance (`/patients/:patientId/insurance`), raw kidney observations, and data-quality warnings remain accessible.
- All existing Vitest behavior invariants (`Overview.test.tsx`, `MlPreview.test.tsx`, `ForecastSection.test.tsx`, `Dashboard.test.tsx`) are respected when refactoring components.

---

## 3. New Navigation & Information Architecture

Primary sidebar reduced to **8 clean user-centered destinations**, grouped into *Clinical Monitoring*, *AI Intelligence & Governance*, and *Platform*:

| Order | Navigation Label | Target Route | Legacy Routes Preserved / Linked | Audience Focus |
|---:|---|---|---|---|
| **1** | **Overview** | `/` | `/` | Executive & care-manager landing summary |
| **2** | **Patients** | `/patients` | `/patients`, `/patients/:patientId`, `/patients/:patientId/timeline`, `/patients/:patientId/insurance` | Unified searchable cohort & Patient Overview |
| **3** | **Kidney Health** | `/kidney-health` | `/kidney`, `/patients/:patientId/kidney` (alias/redirect) | Longitudinal observed eGFR/UACR + forecast chart |
| **4** | **Risk Assessment** | `/risk-assessment` | Component promoted out of `/alerts` | 90d & 180d deterioration probabilities + drivers |
| **5** | **AI Insights** | `/ai-insights` | New page | Feature Selection candidate rankings & baseline-vs-experiment comparisons |
| **6** | **Agent Activity** | `/agent-activity` | Links/absorbs review queue from `/reviews` | Live workflow stages, events, HIL gate, MLflow links |
| **7** | **Alerts** | `/alerts` | `/alerts` *(focused exclusively on alerts)* | Risk review alerts, lab declines, quality notices, workflow failures, pending HIL |
| **8** | **About PredictMed** | `/about` | `/settings` (linked for technical diagnostics) | Purpose, methodology, synthetic limitations, disclaimers, system health |

Topbar displays: Page Title + Plain Subtitle + **Synthetic Data Badge** (`SYNTHETIC_DATA_VALIDATION_ONLY`) + **Compact System Health Pill** (aggregating `/health`, `/api/v1/ml/health`, `/api/v1/forecast/health`, `/api/v1/agents/workflow/health`).

---

## 4. Page-by-Page Redesign Specification

### 4.1 Overview (`/`)
- **Top Compliance Strip:** Subtle non-alarmist notice: *"Synthetic Research Prototype — Not Clinically Validated or Approved for Clinical Care."*
- **4 Primary KPI Summary Cards (Actual Data Only — Zero Fabricated Counts):**
  1. **Synthetic Patients Available:** Total Phase 3 cohort patients (`GET /patients` -> `total`) + non-test Dataset v1.1 cohort size (`GET /api/v1/ml/v1_1/patients` -> `total`). Clearly labeled as synthetic cohorts.
  2. **Patients Requiring Review:** Patients with data-quality notices (Phase 3) + workflows awaiting human review (`HUMAN_REVIEW_PENDING` count from `GET /api/v1/agents/workflows`).
  3. **High-Risk Assessments:** Shows count *only* when a persisted/queried risk-summary source is available; if assessments remain on-demand only without cohort pre-scoring, honestly displays `"On-Demand Only"` with a direct CTA `"Open Risk Assessment"`.
  4. **Overall System Health:** Live aggregated health across Data Lakehouse (`/health`), Risk Models (`/api/v1/ml/health`), Forecast Models (`/api/v1/forecast/health`), and Workflow Storage (`/api/v1/agents/workflow/health`).
- **Lower 2-Column Workspace:**
  - **Recent Workflow Activity (`GET /api/v1/agents/workflows?limit=5`):** Compact list showing workflow ID, module/horizon, state badge (`HUMAN_REVIEW_PENDING`, `WORKFLOW_COMPLETED`, `FAILED`), timestamp, and `"Inspect"` link to `/agent-activity`.
  - **Latest Alerts Preview:** Up to 5 actionable items combining pending HIL reviews, workflow failures, and Phase 3 data-quality notices, with `"View All Alerts"` link to `/alerts`.

### 4.2 Patients (`/patients` and Patient Overview `/patients/:patientId`)
- **Cohort Switcher Tab:** Explicit switch between **"Dataset v1.1 Cohort (ML Risk & Forecast)"** (`GET /api/v1/ml/v1_1/patients`) and **"Phase 3 Clinical Lakehouse Cohort"** (`GET /patients`) so users understand why IDs differ (`PAT...` vs `HP...`) without breaking backward compatibility.
- **Patient Overview Header & Summary Cards (`/patients/:patientId`):**
  - Patient Identifier (`patient_id` / pseudonymous `patient_ref`), optional name.
  - **Latest Observed eGFR** (`latest_egfr` + measurement timestamp `index_datetime` or `observed_at`).
  - **Latest Observed UACR** (`latest_uacr` where available in features/observations; explicit `"Not recorded"` when null).
  - **Confirmed CKD Stage** (`confirmed_ckd_stage` shown separately from `latest_egfr_category` and never substituted by a predicted stage).
  - **Latest Risk Assessment:** On-demand trigger or cached session result showing **90-day** and **180-day risk probabilities** (`horizon_90d_probability`, `horizon_180d_probability`).
  - **Data-Quality Warnings Banner:** Displays `data_quality_warnings` (Phase 3) or `ineligibility_reasons` / missing-lab flags (Dataset v1.1).
  - Clean sub-navigation tabs to **Timeline** (`/patients/:patientId/timeline`), **Kidney Health** (`/kidney-health?patient=...`), and **Risk Assessment** (`/risk-assessment?patient=...`).

### 4.3 Kidney Health (`/kidney-health`)
- **Patient Selector & Horizon Controls:** Segmented `180 Days (Primary)` / `90 Days (Secondary)` toggle + Confidence Interval selector (`80%`, `90%`, `95%`) + Coverage Mode selector (simplified plain labels: *Single-Visit Range* vs *Full-Period Trajectory Range*).
- **Unified Longitudinal eGFR Chart (`LongitudinalEgfrForecastChart` enhanced):**
  - **Historical Observed eGFR:** Solid dark teal line (`#0f766e`) plotting all verified historical outpatient observations chronologically with zero interpolation across missing dates.
  - **Forecast Start Marker:** Clear vertical reference line (`ReferenceLine`) labeled *"Forecast Start (Latest Lab)"* at `index_date`.
  - **Future Predicted eGFR:** Dashed navy/sky line (`#0369a1`) extending cleanly from observed index anchor to `forecast_target_date`.
  - **Prediction Interval Band:** Soft translucent teal/sky shaded band (`#bae6fd`, opacity `0.35`) showing `[lower_prediction_bound, upper_prediction_bound]`.
  - **Explicit Legend & Observed-vs-Forecast Cards:** Side-by-side cards comparing *Last Observed eGFR* (with `observed_at` date and *Confirmed Stage*) against *Predicted Future eGFR* (with `forecast_target_date`, signed ΔeGFR, *Predicted Trend*, and explicit disclaimer *"Derived category — NOT a confirmed diagnosis"*).
- **Plain-Language Uncertainty Explainer:** Concise callout explaining: *"The shaded band shows the statistically expected range where future eGFR typically falls based on historical model errors (e.g., 9 out of 10 synthetic test cases at 90%). Wider bands indicate greater uncertainty (such as limited early-CKD data or recent acute kidney injury)."*
- **Secondary Kidney Labs Panel:** Existing measured Creatinine, UACR, and qualitative dipstick/other tests preserved cleanly in collapsible or tabbed lower section (`KidneySeriesChart`).

### 4.4 Risk Assessment (`/risk-assessment`)
- **Dedicated Patient Risk Workspace** (promoted from `/alerts` using evolved `CkdModelPredictionsSection`):
  - **Non-Diagnostic Warning Banner** prominently placed above scores.
  - **Two Side-by-Side Horizon Cards:**
    - **90-Day Risk Probability** (`%`, `LOW` / `MEDIUM` / `HIGH` provisional operational badge, plain-language explanation vs screening threshold).
    - **180-Day Risk Probability** (`%`, `LOW` / `MEDIUM` / `HIGH` provisional badge, plain-language explanation vs screening threshold).
  - **Horizon Comparison Chart (`FutureRiskHorizonChart`):** Discrete bars (`Today Index` → `90 Days` → `180 Days`), keeping probabilities visually distinct from continuous eGFR forecasts.
  - **Patient Key Clinical Inputs / Signals Panel:** Displays actual retrieved baseline/trend indicators (`latest_egfr`, `egfr_slope_per_year_365d`, `latest_uacr`, `confirmed_ckd_stage`, `aki_history`, `missing_uacr_365d`, `days_since_latest_egfr`, medication flags) clearly labeled *"Observed Patient Signals Entering Model"* (plus SHAP contributions if backend adds attribution later; never fabricated importance percentages).
  - Cross-link CTA: `"View Kidney Health eGFR Forecast"` linking directly to `/kidney-health` for the same patient.

### 4.5 AI Insights (`/ai-insights`)
- **Feature Selection Agent Summary Panel:**
  - Latest/selected workflow (`GET /api/v1/agents/workflows`), target module (`module11` / `module13`), horizon (`90d` / `180d`), dataset/contract SHA-256 verification status, number of candidates evaluated (`candidate_count`), and selected candidate feature reduction (`recommended_candidate` count vs baseline 55f / 67f).
- **Candidate Ranking Table:**
  - Clean user-readable columns: Rank, Strategy (human-friendly name + ID), Features Kept (`19 / 55`), Primary CV Metric, Primary Validation Metric, Composite Score, Leakage Check (`PASS`/`FAIL`), Approval State (`VALIDATION_PENDING`, `APPROVED_FOR_EXPERIMENT`, `REJECTED`).
- **Baseline vs Candidate Experiment Comparison Panel (`GET /api/v1/agents/experiments`):**
  - Displays persisted Module 17.1 comparison cards/table: Experiment ID, Module & Horizon, Decision Badge (`EXPERIMENT_BETTER`, `EXPERIMENT_COMPARABLE`, `BASELINE_BETTER`, `INSUFFICIENT_EVIDENCE`, `EXPERIMENT_FAILED`), Baseline vs Candidate Metrics (`PR-AUC`, `ROC-AUC`, `Brier`, `ECE` for classification; `Patient-Balanced MAE`, `RMSE`, `90% PI Coverage` for regression), Feature Reduction (`-X features`), Human Reviewer provenance (`reviewer_id`, `approval_record_id`), and *"Not Deployed to Serving"* badge.
  - Compact **MLflow Lineage Reference Drawer/Badges**: Links `mlflow_run_id`, `mlflow_agent_workflow_run_id`, `mlflow_orchestration_run_id` and experiment names cleanly without dumping raw JSON logs on screen.

### 4.6 Agent Activity (`/agent-activity`)
- **Live Orchestration Health & Persistence Card (`GET /api/v1/agents/workflow/health`):** Shows active workflows, interrupted workflows needing attention, durable JSON storage health, and transparent single-host persistence limitation.
- **Workflow Execution History Table (`GET /api/v1/agents/workflows`):** Status filter (`All`, `HUMAN_REVIEW_PENDING`, `INTERRUPTED`, `WORKFLOW_COMPLETED`, `FAILED`), Module/Horizon, Execution Attempt, Current State, Human Review Status.
- **Selected Workflow Timeline & Stage Stepper (`GET /api/v1/agents/workflow/{id}/events`):**
  - Visual 8-stage progress stepper (`Created` → `Data Validation` → `Feature Selection` → `Evaluation` → `Ranking` → `Recommendation` → `Human Review Pending` → `Completed` / `Failed` / `Cancelled`).
  - Human-friendly chronological event feed (`timestamp_utc`, state transition, plain message) — raw JSON payloads hidden behind an optional `"Inspect Technical Details"` accordion.
  - **Human-in-the-Loop Controls Card:** Shows `HumanReviewRecord` (`review_status`, `candidate_approval_status`, `requires_explicit_human_approval=True`, `auto_promoted_to_serving=False`) and controlled resume button (`POST /api/v1/agents/workflow/{id}/resume`) ONLY when `resume_eligible === true`.

### 4.7 Alerts (`/alerts`)
- Focuses cleanly on actionable notifications organized into **5 categorized tabs / filters**, clearly distinguishing *Observed Measurements* from *Predicted Assessments* and *System/Data Notices*:
  1. **High-Risk Review Alerts:** On-demand high-risk patients identified via `/api/v1/ml/predict` (or future cohort risk summary endpoint) with clear *"Model Prediction — Not a Clinical Diagnosis"* badge.
  2. **Observed Kidney-Function Changes:** Significant observed historical drops/flags (e.g., Phase 3 abnormal kidney flags or eGFR decline indicators from observed lab records — never mixed with forecast drops).
  3. **Data-Quality Warnings:** Validated Phase 3 warnings (`data_quality_warnings`) + patient drill-down (`PatientSummary.data_quality_warnings_count`).
  4. **Workflow Failures & Interruptions:** Workflows in `FAILED` or `INTERRUPTED` state (`GET /api/v1/agents/workflows`), showing `failure_reason` or `resume_eligible` action link to `/agent-activity`.
  5. **Pending Human-Review Items:** Workflows in `HUMAN_REVIEW_PENDING` or `REVIEW_ACKNOWLEDGED_PENDING_APPROVAL` awaiting governance sign-off before Module 17 experiments.

### 4.8 About PredictMed (`/about`)
- Plain-language overview for evaluators and stakeholders:
  - What PredictMed does (payer/care-management CKD deterioration screening & eGFR trajectory forecasting prototype).
  - Distinction between **Risk Assessment** (Module 11 XGBoost + Platt probability), **Kidney Health Forecasting** (Module 13 HistGradientBoosting + conformal intervals), and **Agentic Governance** (Modules 15–17 feature discovery + human-in-the-loop gate).
  - **Governance & Clinical Boundaries:** Prominent `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE` statement, no automated clinical action, no automatic model serving promotion.
  - System Connectivity & Technical Diagnostics summary (`/settings` preserved as deep technical view).

---

## 5. Planned Frontend Component & Service Structure

- **Services (`frontend/src/services/`):**
  - `patientService.ts` *(existing — preserve)*
  - `mlService.ts` *(existing — preserve)*
  - `forecastService.ts` *(existing — add optional `fetchForecastPatientHistory` if backend endpoint added)*
  - `agentService.ts` *(new — calls `/api/v1/agents/workflow/health`, `/api/v1/agents/workflows`, `/api/v1/agents/workflow/{id}`, `/events`, `/run`, `/resume`, `/api/v1/agents/experiments`, `/experiments/{id}`, `/experiments/run`)*
- **Types (`frontend/src/types/`):**
  - Expand `api.ts` (or split `agents.ts` re-exported from `api.ts`) mirroring exact Pydantic schemas from Modules 16.2 and 17.1.
- **Components (`frontend/src/components/`):**
  - `layout/`: `AppShell.tsx`, `Sidebar.tsx` (updated 8 items), `Topbar.tsx` (updated health + synthetic pill)
  - `common/`: `MetricCard.tsx`, `StatusBanner.tsx`, `GovernanceDisclaimerBanner.tsx` *(new)*, `CohortSwitcherBar.tsx` *(new)*, `WorkflowStageStepper.tsx` *(new)*
  - `charts/`: `LongitudinalEgfrForecastChart.tsx`, `FutureRiskHorizonChart.tsx`, `KidneySeriesChart.tsx`, `ExperimentComparisonBarChart.tsx` *(new — clean baseline vs candidate bar comparison)*
  - Feature sections: `CkdModelPredictionsSection.tsx`, `LongitudinalEgfrForecastSection.tsx`, `CandidateRankingTable.tsx` *(new)*, `ExperimentComparisonList.tsx` *(new)*, `HumanReviewStatusCard.tsx` *(new)*

---

## 6. Visual Design System Specification

| Design Token / Rule | Specification |
|---|---|
| **Canvas & Surface Palette** | Background `#F8FAFC` (Slate 50), Card Surface `#FFFFFF` with `1px solid #E2E8F0` (Slate 200), subtle `shadow-xs`. |
| **Brand Navigation & Primary Accents** | Deep Clinical Navy `#0B1B34` (Sidebar & primary headers) paired with Clinical Teal `#0F766E` / `#0D9488` (observed trends, healthy connectivity) and Steel Sky `#0369A1` / `#0284C7` (interactive CTAs, forecasts). |
| **Semantic Status Colors (Restrained)** | *Low Risk / Verified Pass:* `#047857` text on `#ECFDF5` / `#CCFBF1`; *Moderate / Pending Review / Synthetic Notice:* `#92400E` on `#FEF3C7` (`amber-50/100`); *High Priority / Failure / Rejected:* `#9F1239` on `#FFF1F2` (`rose-50/100`). Zero saturated neon backgrounds. |
| **Typography** | `Inter`, `Plus Jakarta Sans`, system sans-serif stack; `font-variant-numeric: tabular-nums` on all KPI numbers, timestamps, probabilities, eGFR values, and metrics; `font-mono` reserved strictly for patient/workflow/experiment/SHA-256 IDs. |
| **Spacing & Density Rules** | Generous `24px` (`space-y-6`) vertical section rhythm, max `4` KPI cards per row, max `6` primary columns in summary tables, responsive CSS grid (`grid-cols-1 lg:grid-cols-2 / lg:grid-cols-3`), no nested cramped scrollboxes when avoidable. |
| **Contrast & Accessibility** | Minimum WCAG AA `4.5:1` text contrast (`#0F172A` primary, `#475569` secondary, `#334155` labels), `aria-label` on all selects/buttons, `role="alert"` on error banners, `aria-pressed` on horizon/interval toggles, keyboard-navigable sidebar/tabs. |

---

## 7. API & Data Mapping Matrix (Existing vs. Genuinely Missing Gaps)

### 7.1 Section-to-Endpoint Mapping Using Verified Existing APIs

| Dashboard Section | Endpoint | Required Response Fields | Loading / Empty / Error / Freshness States |
|---|---|---|---|
| **Overview — KPIs & Health** | `GET /health`, `GET /patients`, `GET /api/v1/ml/v1_1/patients`, `GET /api/v1/agents/workflows`, `GET /api/v1/agents/workflow/health`, `GET /api/v1/ml/health`, `GET /api/v1/forecast/health` | `total`, `data_quality_warnings_count`, `workflows[]`, `storage_healthy`, `models_ready`, `catalog_reachable` | Per-panel skeleton loaders; `"0 records"` empty states; retryable `ErrorState`; freshness timestamp from browser fetch time + latest `updated_at_utc` / `last_event_date`. |
| **Patients & Overview** | `GET /patients`, `GET /patients/{id}`, `GET /api/v1/ml/v1_1/patients`, `GET /api/v1/ml/v1_1/patients/{id}/features` | `patient_id`, `patient_ref`, `latest_egfr`, `confirmed_ckd_stage`, `latest_egfr_category`, `features.latest_uacr`, `index_datetime`, `data_quality_warnings` | Debounced search loading indicator; `"No matching patients"` empty card; HTTP 404/422 inline guidance; timestamp from `index_datetime` / `last_event_date`. |
| **Kidney Health Trends** | `POST /api/v1/forecast/egfr`, `GET /api/v1/forecast/health`, `GET /api/v1/forecast/models`, `GET /patients/{id}/kidney-observations` *(Phase 3)* | `latest_observed_egfr`, `index_date`, `predicted_future_egfr`, `predicted_egfr_change`, `forecast_target_date`, `lower_prediction_bound`, `upper_prediction_bound`, `forecast_trend`, `warning_codes`, `observations[]` | Forecast spinner; ineligible/dialysis `422` structured notice; `"Forecast unavailable"` on `503`; freshness from `forecast_generated_at` & `index_date`. |
| **Risk Assessment** | `GET /api/v1/ml/v1_1/patients/{id}/features`, `GET /api/v1/ml/patients/{id}/features`, `POST /api/v1/ml/predict`, `GET /api/v1/ml/models` | `horizon_90d.{deterioration_probability, operational_risk_tier, screening_threshold}`, `horizon_180d.*`, `prediction_timestamp`, `model_version`, `disclaimer` | Explicit action spinner; ineligible explanation card (`ineligibility_reasons`); network/model error banner; freshness from `prediction_timestamp`. |
| **AI Insights** | `GET /api/v1/agents/workflows`, `GET /api/v1/agents/experiments`, `GET /api/v1/agents/experiments/{id}` | `recommended_candidate_id`, `candidate_count`, `ranked_candidates[]`, `decision`, `baseline_results`, `experimental_results`, `metric_deltas`, `feature_reduction`, `authorization`, `mlflow_run_id` | Loading placeholder; `"No workflows or experiments recorded yet"` empty state; `503` storage alert; freshness from `completed_at_utc` / `updated_at_utc`. |
| **Agent Activity** | `GET /api/v1/agents/workflow/health`, `GET /api/v1/agents/workflows`, `GET /api/v1/agents/workflow/{id}`, `GET /api/v1/agents/workflow/{id}/events`, `POST /api/v1/agents/workflow/{id}/resume` | `current_state`, `execution_status`, `state_history[]`, `events[]`, `human_review`, `interrupted`, `resume_eligible`, `persistence_limitation` | Loading state; `"No active or historical workflows"` empty state; `409` resume-rejection banner / `503` degraded storage warning; freshness from `updated_at_utc`. |
| **Alerts** | `GET /patients`, `GET /patients/{id}`, `GET /api/v1/agents/workflows` *(plus on-demand `/api/v1/ml/predict` triage)* | `data_quality_warnings`, `current_state`, `execution_status`, `human_review.review_status`, `errors[]` | Loading spinner per feed; clean `"No active alerts in category"` cards; error retry; timestamps per event/workflow/observation. |

### 7.2 Genuinely Missing Endpoints (Identified Non-Duplicative Gaps)

1. **`GET /api/v1/forecast/patients/{patient_ref}/history`** *(Genuine Gap — High Value for Module 18.2)*:
   - Currently, Dataset v1.1 (`PAT...`) feature endpoints return only scalar summary snapshots (`latest_egfr`, `baseline_egfr`, `egfr_min_365d`), whereas `/patients/{id}/kidney-observations` covers only the 20 Phase 3 (`HP...`) Iceberg patients. Adding a read-only historical series endpoint backed by existing non-test forecasting audit/parquet data enables multi-point solid-line observed eGFR & UACR plotting alongside the Module 13 dashed forecast.
2. **Cohort-Wide Pre-Screened Risk Summary / Observed Decline Feed** *(Genuine Gap — Optional Backend Read Endpoint)*:
   - `/api/v1/ml/predict` runs per patient on demand; there is no batch pre-computed cohort risk-tier count or observed eGFR-drop (`>=30%`) alert feed across Dataset v1.1. Until added (or populated via explicit user scans), Overview *"High-Risk Assessments"* and Alerts *"High-Risk Review Alerts"* must report live scanned/available scope honestly without inventing cohort totals.
3. **Interactive Human-Review Endpoint (`POST /api/v1/agents/workflow/{workflow_id}/review`)** *(Optional Gap)*:
   - `WorkflowCoordinator.complete_human_review()` currently exists in Python (`workflow.py`), but no HTTP POST route wraps it. Adding it enables UI human-review submission in Agent Activity/Alerts with mandatory `reviewer_id` and non-serving warning; otherwise Agent Activity renders review status read-only.
4. **Per-Patient Feature Contribution Summary on `PredictionResponse`** *(Optional Gap)*:
   - `/api/v1/ml/predict` currently returns probabilities and operational tiers without local SHAP/`pred_contribs` weights. Without a backend attribution field, the UI must render actual observed patient clinical values (e.g. `latest_egfr`, `egfr_slope_per_year_365d`, `latest_uacr`) clearly as *"Patient Input Snapshot"* rather than inventing importance scores.

---

## 8. Phased Implementation Plan (For Module 18.2+)

1. **Phase A — Optional Minimal Backend Read Extensions (if authorized):** Add `GET /api/v1/forecast/patients/{patient_ref}/history` (non-test only) and optional `POST /api/v1/agents/workflow/{workflow_id}/review` wrapper.
2. **Phase B — Frontend Services, Types & Layout Shell:** Add `agentService.ts`, update `types/api.ts`, refactor `Sidebar.tsx` (8-item navigation) and `Topbar.tsx` (unified health + synthetic pill) while keeping legacy routes functional.
3. **Phase C — Core Monitoring Pages:** Update **Overview** (`/`), **Patients / Patient Overview** (`/patients`), **Kidney Health** (`/kidney-health`, passing historical observed series to `LongitudinalEgfrForecastChart`), and **Risk Assessment** (`/risk-assessment`, decoupling `CkdModelPredictionsSection` out of `/alerts`).
4. **Phase D — AI Governance & Alerts Pages:** Build **AI Insights** (`/ai-insights`), **Agent Activity** (`/agent-activity` linked to `/reviews`), refactored **Alerts** (`/alerts`), and **About PredictMed** (`/about`).
5. **Phase E — Verification:** Run `npm run lint`, `npm run test` (Vitest unit/UI tests with mocked API responses), `npm run build`, backend regression tests, and live browser visual inspection.

---

## 9. Known Limitations

1. **Dual-Cohort Separation:** Phase 3 (`20` Iceberg `HP...` patients) and Dataset v1.1 (`PAT...` synthetic cohort) serve distinct tables and cannot be merged silently without altering source provenance.
2. **Single-Host Ephemeral/JSON Agent Persistence:** Agent workflows and experiments live in local JSON storage (`data/orchestration/`) unless PostgreSQL or distributed storage is added later.
3. **Synthetic Research Data Only:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.

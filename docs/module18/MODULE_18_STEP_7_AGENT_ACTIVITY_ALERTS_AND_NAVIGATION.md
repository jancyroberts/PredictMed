# PredictMed — Module 18.7: Agent Activity, Insurance Risk Alerts & Clinical Monitoring Navigation

**Status:** COMPLETE (`SYNTHETIC_DATA_VALIDATION_ONLY` / Non-Clinical Hackathon Prototype)  
**Repository:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Scope:** Implementation and verification of Module 18.7 Parts A, B, and C while preserving all Module 1–18.6 functionality, the deterministic 100-member Care Management operational cohort, frozen Module 11/13 models and thresholds, and locked test-partition checksums.

---

## 1. Executive Summary

Module 18.7 completed three integrated enhancements across the PredictMed platform:

1. **Part A — Agent Activity & Governance Workspace (`/agent-activity`):** Transformed the orchestration status page into a 7-section Agent Execution, Autonomous Feature Selection (Module 15), Workflow Orchestration (Module 16), MLflow Experiment Telemetry (Module 14/15/17), Candidate Comparison (Module 17), and Human-in-the-Loop Governance workspace. Added minimal read-only/governance backend routes (`/api/v1/agents/strategies`, `/api/v1/agents/mlflow/overview`, and `/api/v1/agents/workflow/{workflow_id}/review`) without adding PostgreSQL or automatic model promotion.
2. **Part B — Insurance-Facing CKD Risk Alerts Dashboard (`/alerts`):** Transformed Alerts into an operational 100-member payer risk-management dashboard (`Total Members`, `HIGH`, `MEDIUM`, `LOW` Risk summary cards, visual risk-distribution bar, server-paginated **Members Requiring Attention** priority table, search/risk/review-status/care-manager filters, conservative care-management recommendations, integrated Module 18.5 review/assignment/follow-up actions, and TreeSHAP explainability), while preserving the secondary Individual Prediction (`Run Prediction`) and Module 13 Longitudinal eGFR Forecasting workbench plus Data Quality Notices and Planned Capabilities.
3. **Part C — Clinical Monitoring Sidebar Navigation:** Added **Timeline** and **Insurance** as separate top-level items directly under **Clinical Monitoring** in [`Sidebar.tsx`](file:///d:/PredictMed/frontend/src/components/layout/Sidebar.tsx) (`Overview`, `Patients`, `Kidney Health`, `Timeline`, `Insurance`), with context-aware selected patient routing, distinct active highlighting, and preserved direct-URL / browser-refresh support ([`PatientTimeline.tsx`](file:///d:/PredictMed/frontend/src/pages/PatientTimeline.tsx), [`Insurance.tsx`](file:///d:/PredictMed/frontend/src/pages/Insurance.tsx)).

---

## 2. Backend Integration & API Extensions

Existing Module 15–18.5 services and routers were inspected and reused; only minimal, additive extensions were made where required:

### 2.1 Agent Orchestration & MLflow Inspection ([`src/predictmed/api/routers/agents.py`](file:///d:/PredictMed/src/predictmed/api/routers/agents.py))
- **`GET /api/v1/agents/strategies`** — Exposes available Module 15 deterministic feature-selection strategies (`baseline_complete_contract`, `correlation_based_selection`, `missingness_based_filtering`, `redundancy_reduction`, `model_based_feature_importance`, `combined_feature_selection`) and allowed model families per target module (`module11`, `module13`).
- **`GET /api/v1/agents/mlflow/overview`** — Fail-open MLflow REST/tracking inspection returning experiments, registered models, recorded feature-selection runs (`PredictMed_Autonomous_Feature_Selection`), metrics, subset SHA-256 hashes, and governance tags without fabricating missing records. Configured via `ApiSettings.mlflow_tracking_uri` ([`src/predictmed/api/config.py`](file:///d:/PredictMed/src/predictmed/api/config.py), default `http://127.0.0.1:5000`).
- **`POST /api/v1/agents/workflow/{workflow_id}/review`** — Wires UI human-review submission directly to `WorkflowCoordinator.complete_human_review(...)`, enforcing state validation (`HUMAN_REVIEW_PENDING -> WORKFLOW_COMPLETED`) and `auto_promoted_to_serving = false`.
- **Reused existing routes:** `GET /api/v1/agents/workflow/health`, `GET /api/v1/agents/workflows`, `POST /api/v1/agents/workflow/run`, `GET /api/v1/agents/workflow/{workflow_id}/events`, `GET /api/v1/agents/experiments`, and `POST /api/v1/agents/experiments/run`.

### 2.2 Care Management Server-Side Filtering ([`care_management.py`](file:///d:/PredictMed/src/predictmed/api/routers/care_management.py), [`service.py`](file:///d:/PredictMed/src/predictmed/care_management/service.py))
- Extended `GET /api/v1/care-management/members` and `CareManagementService.list_members(...)` with optional `assigned_care_manager` query filtering (supporting `UNASSIGNED` and substring match against persisted `ASSIGNED` care-manager records).
- Reused all existing endpoints for operational cohort scope (`/cohort`), summary (`/summary`), prioritized pagination (`/members`), assignments (`/assignments`, `/members/{ref}/assignment`), review lifecycle & history (`/review/*`), timezone-aware follow-ups (`/follow-ups*`), and TreeSHAP explainability (`/members/{ref}/explainability`).

---

## 3. Frontend Implementation Details

### 3.1 Part A — Agent Activity Workspace ([`frontend/src/pages/AgentActivity.tsx`](file:///d:/PredictMed/frontend/src/pages/AgentActivity.tsx))
Organized cleanly into the 7 requested sections:
1. **Agent Execution Overview:** 6 summary KPI cards in a 3-column desktop grid (`Total Executions`, `Completed Workflows`, `Running Workflows`, `Failed / Interrupted`, `FS Experiments`, `Pending Approvals`) combining orchestrated workflow telemetry and live MLflow counts, plus Orchestrator Storage, MLflow Server Status, Supported Targets, and Human-Gated Governance cards.
2. **Feature Selection Agent Activity (Module 15):** Available deterministic strategies, an explicit on-demand **Run Feature-Selection Workflow** launcher (never auto-executed on mount), and a unified candidate table combining persisted Module 16 ranked candidates and live MLflow candidate runs (`PredictMed_Autonomous_Feature_Selection`) with selected/original feature counts, recorded validation metrics, and subset SHA-256 prefixes.
3. **Recent Workflow Executions (Module 16):** Interactive workflow table displaying workflow ID, type/model, target & horizon, execution state, created/completed timestamps, MLflow run ref, and review status — plus an honest empty state when zero Module 16 local workflows exist.
4. **MLflow Experiments & Registered Models:** Live inspection of MLflow experiments (`PredictMed_Autonomous_Feature_Selection`, `PredictMed_Module13_eGFR_Forecasting`, `PredictMed_Module11_CKD_Risk`, `Default`), frozen registered model version pills (`v1`), and recent recorded MLflow runs.
5. **Candidate Comparison vs Full-Feature Baseline (Module 17):** Displays Module 17 experimental baseline-vs-candidate cards alongside MLflow validation baseline summaries (`Validation Only (Not Promoted)`).
6. **Human Approval & Governance:** Separate counters for `Pending Approval`, `Approved Experiment`, `Rejected Experiment`, and `Completed (No Promotion)` (`auto_registered_for_serving: false`), with interactive human review submission and explicit approved-experiment trigger when an orchestrated workflow awaits review.
7. **Selected Workflow Details & Event History:** Execution stages, error diagnostics, and persisted chronological event log (`GET /api/v1/agents/workflow/{id}/events`).

### 3.2 Part B — Insurance CKD Risk Alerts Dashboard ([`OperationalRiskAlertsPanel.tsx`](file:///d:/PredictMed/frontend/src/components/alerts/OperationalRiskAlertsPanel.tsx), [`ClinicalAlerts.tsx`](file:///d:/PredictMed/frontend/src/pages/ClinicalAlerts.tsx))
- **Operational 100-Member Cohort Summary Cards & Distribution Bar:** Fetches live counts from `GET /api/v1/care-management/summary` (verified live on 2026-12-19: **`100` Total Members**, **`19` HIGH**, **`1` MEDIUM**, **`80` LOW**; zero hardcoded values).
- **Members Requiring Attention Table:** Server-paginated (`limit=15`, `offset=page*15`) priority list ordered HIGH → MEDIUM → LOW with search (`member_ref` / `patient_id` / `patient_name`), Risk Category filter, Review Status filter, and Care Manager filter (`All Care Managers`, `Unassigned Only`, plus active care managers). Displays 90d/180d probabilities, latest eGFR / Confirmed CKD Stage, Assigned CM, Review Status, next scheduled follow-up, and conservative non-autonomous guidance.
- **Selected Member Details & Actions:** Shows 90d/180d risk, observed kidney values, conservative recommendations via shared helpers in [`careManagement.ts`](file:///d:/PredictMed/frontend/src/utils/careManagement.ts), links to `Open Member Details` (`/patients/{ref}`) and `Care Workbench` (`/reviews`), inline Care Manager Assignment, Review Lifecycle (`Start Review` / `Save Notes` / `Complete Review` / `Reopen Review` + `View Review History`), timezone-aware Follow-Up Scheduling, and `<ExplainableAiPanel />` (`View Explanation` / `Hide Explanation`).
- **Preserved Secondary Individual Workbench:** Keeps Module 11 CKD Deterioration Risk Assessment (`Run Prediction`), Module 13 Longitudinal eGFR Forecast, Phase 3 `Data Quality Notices`, and `Planned Capabilities` below the operational alerts dashboard.

### 3.3 Part C — Sidebar Clinical Monitoring Navigation ([`Sidebar.tsx`](file:///d:/PredictMed/frontend/src/components/layout/Sidebar.tsx))
- Updated **Clinical Monitoring** links to exact order: **Overview**, **Patients**, **Kidney Health**, **Timeline**, **Insurance**.
- Routes `/timeline` and `/insurance` resolve cleanly with or without `:patientId`, using `selectedPatientId` from `useCohort()` when available (navigating to `/patients/{id}/timeline` or `/patients/{id}/insurance` while keeping `route === '/patients/...'` active state strictly isolated from **Patients** when ending in `/timeline`, `/insurance`, or `/kidney`).
- Updated [`PatientTimeline.tsx`](file:///d:/PredictMed/frontend/src/pages/PatientTimeline.tsx) to synchronize URL `:patientId` into `CohortContext` consistently with [`Insurance.tsx`](file:///d:/PredictMed/frontend/src/pages/Insurance.tsx).

---

## 4. Verification Results & Limitations

### 4.1 Automated Backend & Frontend Checks (Re-Run After Final Edits)
| Check | Scope / Command | Measured Result |
|---|---|---|
| **Frontend Lint** | `cd frontend && npm run lint` (`oxlint`, 59 files) | **PASSED — `0 warnings, 0 errors`** |
| **TypeScript & Vite Build** | `cd frontend && npm run build` (`tsc -b && vite build`) | **PASSED — exit 0** (`2922 modules`, `dist/assets/index-DAlhk37K.js`) |
| **Frontend Vitest Suite** | `cd frontend && npm run test` (`vitest run`) | **PASSED — `7` files, `25 / 25` tests passed** (includes new [`Module187AgentAndAlerts.test.tsx`](file:///d:/PredictMed/frontend/src/test/Module187AgentAndAlerts.test.tsx)) |
| **Backend API Pytest Suite** | `PYTHONPATH=. .venv/bin/pytest -q tests/api/test_forecast_api.py tests/api/test_ml_api.py tests/api/test_clinical_kidney_insurance_api.py tests/api/test_patients_api.py tests/api/test_care_management_api.py tests/api/test_agent_workflow_api.py tests/api/test_agent_experiments_api.py tests/api/test_care_management_persistence_and_xai.py` | **PASSED — `36 / 36` tests passed** (`82.33s`) |
| **Locked Test SHA-256 Hashes** | Module 11 (`horizon_90d/test.parquet`, `horizon_180d/test.parquet`) & Module 13 (`horizon_90d/test.parquet`, `horizon_180d/test.parquet`) | **Verified unchanged**: `30ed86a7...`, `b7eea1ef...`, `886c678c...`, `d13d1423...` |

*Note:* Non-API unit suites (`135` tests) and live Spark/Kafka/Iceberg Docker integration suites were not re-executed in Module 18.7 because no streaming, Spark, timeline-engine, or ML training pipeline modules were changed.

### 4.2 Live Browser Verification (`http://localhost:5173`, backend `:8000`, MLflow `:5000`)
- **Verified Passing in Live Chromium (`0` console errors, `0` HTTP >=400 responses):**
  - **Part C (Sidebar Navigation):** Confirmed all 5 Clinical Monitoring links visible (`Overview`, `Patients`, `Kidney Health`, `Timeline`, `Insurance`); clicking **Timeline** navigated to `/patients/HP00037/timeline` with active highlight (`Patients` inactive) and survived browser reload (`page.reload()`, HTTP 200); clicking **Insurance** navigated to `/patients/HP00037/insurance` (`IM00031`, `POL00103`, `5` events) with active highlight; direct URL navigation to `/insurance` succeeded cleanly.
  - **Part A (`/agent-activity`):** Confirmed all 7 sections rendered at `1280x800` with the updated 3-column KPI grid (`Total Executions: 2`, `Completed: 2`, `Running: 0`, `Failed: 0`, `FS Experiments: 12`, `Pending Approvals: 12`, no card label clipping), Orchestrator status (`json_file`), live MLflow connection (`4 experiments • 18 runs`, 14 feature-selection runs, 4 frozen registered models), 12 MLflow candidate rows with validation metrics, honest empty state for unexecuted Module 16 workflows (`0 Orchestrated`), and human-gated governance counters (`Pending Approval: 12`).
  - **Part B (`/alerts` initial render & API):** Confirmed top summary cards (`Total Members: 100`, `HIGH: 19`, `MEDIUM: 1`, `LOW: 80`), risk distribution bar, **Members Requiring Attention** priority table (`Page 1 of 7`, `#1 PM-2EFDBA467A48` -> `#15 PM-A9B75815F24C`), selected member TreeSHAP panel, secondary Module 11/13 Individual Workbench DOM render, and `GET /api/v1/care-management/members?risk_category=HIGH&limit=15&offset=0` HTTP 200 in backend logs.
- **Unverified / Blocked in Live Browser Only:**
  - Interactive browser UI clicks on `/alerts` (`Next`/`Previous` pagination button clicks, Care Manager dropdown click, clicking `View Review History` in Chromium, and scrolling to capture a bottom screenshot of `#individual-prediction-workbench`) timed out with Chromium `webview_browser` `OP_TIMEOUT` after `/alerts` mounted concurrent React StrictMode + PyIceberg catalog requests. Those exact client interactions (`assigned_care_manager` filter dispatch, `Next` pagination to `offset=15`, `Start Review` API mutation, error states) were exercised and verified in Vitest (`Module187AgentAndAlerts.test.tsx`) and backend pytest (`test_care_management_api.py`).

### 4.3 Reported Functional Boundaries
- **Orchestrated Local Workflows & M17 Runs:** Zero Module 16/17 local JSON workflow/experiment files exist until triggered via UI/API (`0 Orchestrated`, `0 M17 Runs`), so Sections 3 and 7 display honest empty states while Sections 2, 4, and 5 surface real historical feature-selection runs persisted in MLflow. Interactive workflow execution and review-gate submission on `/agent-activity` were tested in Vitest and pytest (`test_agent_workflow_api.py`), not triggered in the live Chromium session to avoid unrequested ML compute.
- **Clinical Governance:** All predictions, risk tiers, TreeSHAP contributions, forecasts, and agent candidate experiments remain strictly `SYNTHETIC_DATA_VALIDATION_ONLY` / `NOT_APPROVED_FOR_CLINICAL_USE`.

# Module 18.7.6 — Global Fixed Sidebar & CKD Risk Alerts Redesign

**Project:** PredictMed – Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Milestone:** Module 18.7.6 — Global Fixed Sidebar Refinement & Complete CKD Risk Alerts Redesign  
**Report Date:** 2026-12-20  

---

## 1. Summary of Global Sidebar Changes

- [AppShell.tsx](file:///d:/PredictMed/frontend/src/components/layout/AppShell.tsx):
  - Added `lg:pl-64` to the main right-hand content column (`flex min-w-0 flex-1 flex-col lg:pl-64`) and `overflow-x-clip` to the outer flex container (`flex min-h-screen overflow-x-clip bg-[#F8FAFC] text-slate-900`) so the sticky topbar remains intact, the main content scrolls cleanly without double scrollbars or horizontal overflow, and no content overlaps behind the sidebar.
- [Sidebar.tsx](file:///d:/PredictMed/frontend/src/components/layout/Sidebar.tsx):
  - Replaced `lg:static` with persistent viewport-fixed positioning across desktop and tablet/mobile (`fixed inset-y-0 left-0 z-40 flex h-dvh w-64 shrink-0 flex-col bg-[#0B1B34]`), keeping dark navy styling, branding, logo, icons, grouping, active-link styling, and mobile slide-out drawer behavior (`open ? 'translate-x-0' : '-translate-x-full'` + `lg:translate-x-0`).
  - Added smooth active navigation transitions (`transition-all duration-200 motion-reduce:transition-none`).

---

## 2. About PredictMed Removal

- Removed the `About PredictMed` link (`/about`) and unused `Info` icon import from `NAV_DESTINATIONS` in [Sidebar.tsx](file:///d:/PredictMed/frontend/src/components/layout/Sidebar.tsx).
- Retained only the 7 primary destinations in user-facing navigation: `Overview`, `Patients`, `Kidney Health`, `Timeline`, `Insurance`, `CKD Risk & Insights`, and `Alerts`.
- Preserved the direct `/about` route in [App.tsx](file:///d:/PredictMed/frontend/src/App.tsx) (`AboutPredictMed.tsx`) and existing documentation under `docs/` without breaking validation records or routes.

---

## 3. Alerts Page Sections Removed

Removed completely from [ClinicalAlerts.tsx](file:///d:/PredictMed/frontend/src/pages/ClinicalAlerts.tsx) and [OperationalRiskAlertsPanel.tsx](file:///d:/PredictMed/frontend/src/components/alerts/OperationalRiskAlertsPanel.tsx):
1. Header shortcuts (`Individual Prediction Workbench`, `Care Manager Priority Queue`) and system telemetry/warning badges (`Synthetic Data · Non-Clinical`, `Backend Degraded` header badge, `hideSystemTelemetry` enabled).
2. `GovernanceNotice` / synthetic-data validation warning banner.
3. `"Open Dedicated Care Workbench"` button and workbench metadata on the distribution section.
4. `"Members Requiring Attention"` developer triage header and care-management filter controls (`All Review Statuses`, `All Care Managers`).
5. Legacy care-management columns (`Assigned CM`, `Review Status`, `Next Follow-Up`, `Recommendation`) and side workbench panels (`Care Manager Assignment`, `Care-Manager Review`, `Follow-Up Scheduling`).
6. `Individual Prediction & Longitudinal eGFR Forecasting Workbench`, `CKD Deterioration Risk Assessment`, `Longitudinal eGFR Forecast`, forecast graphs/controls, and `Explainable AI — Contributing Factors & Evidence` (all consolidated in `CKD Risk & Insights`).
7. `Data Quality Notices` and `Planned Capabilities` panels.

---

## 4. New Alerts Page Layout

The redesigned `/alerts` page ([ClinicalAlerts.tsx](file:///d:/PredictMed/frontend/src/pages/ClinicalAlerts.tsx) + [OperationalRiskAlertsPanel.tsx](file:///d:/PredictMed/frontend/src/components/alerts/OperationalRiskAlertsPanel.tsx)) contains strictly four focused insurance-facing elements:
1. **Header (`CKD Risk Alerts`):** Title `"CKD Risk Alerts"` and subtitle `"Risk overview and member-level deterioration alerts across the 100-member operational cohort."`.
2. **Four Risk Summary Cards (`Operational Cohort Risk Summary`):** `Total Members`, `High Risk`, `Medium Risk`, and `Low Risk` cards populated dynamically from `GET /api/v1/care-management/summary` (`100` total, `19` High Risk `19%`, `1` Medium Risk `1%`, `80` Low Risk `80%`).
3. **Operational Risk Tier Distribution:** Horizontal stacked rounded bar with hover tooltips and interactive legend pills showing live category counts and dynamic percentages.
4. **Member Risk Overview:** Title `"Member Risk Overview"` and description `"View and identify members based on their CKD deterioration risk."`, featuring live search (`"Search by member ID or name..."`), risk filter (`All Risk Categories`, `High Risk`, `Medium Risk`, `Low Risk`), sort selector (`Risk Priority`, `90-Day Risk — Highest First`, `180-Day Risk — Highest First`, `Member Name — A to Z`), 5-column clickable table, and pagination (`15` members per page, `7` pages for `100` members).

---

## 5. Colour Palette & Animation Improvements

- **Colour Palette:** Deep navy sidebar (`#0B1B34`), refined blue/indigo for `Total Members`, coral/red (`rose`) for `High Risk`, amber/orange (`amber`) for `Medium Risk`, emerald/teal (`emerald` / `#0F766E`) for `Low Risk` and active states, on crisp `#F8FAFC` / white surfaces.
- **Scoped Animations ([alerts.css](file:///d:/PredictMed/frontend/src/components/alerts/alerts.css) & [useAlertsCountUp.ts](file:///d:/PredictMed/frontend/src/components/alerts/useAlertsCountUp.ts)):**
  - `.pm-al-page` entrance transition, `.pm-al-card-1..4` staggered summary card animations, `.pm-al-card` subtle hover lift/shadow, `.pm-al-icon` hover scale, `.pm-al-bar-segment` animated width fill, `.pm-al-legend-pill` hover transition, `.pm-al-row` staggered row entrance & hover feedback, `.pm-al-badge` scale-in, `.pm-al-control` / `.pm-al-btn` transitions, `.pm-al-skeleton` loading shimmer, and non-blocking `useAlertsCountUp` (`performance.now()` clock-aligned).
  - Full `@media (prefers-reduced-motion: reduce)` overrides disabling transforms/transitions cleanly.

---

## 6. Member Table & Navigation Changes

- **Exact 5 Columns:** `Member` (Member ID + Member Name), `Risk` (`High` / `Medium` / `Low` badge), `90-Day Risk` (probability `%`), `180-Day Risk` (probability `%`), and `eGFR / Stage` (latest observed eGFR in `mL/min/1.73 m²` + confirmed CKD stage).
- **Honest Missing-Value Handling:** Missing names, probabilities, eGFR values, or confirmed CKD stages render explicit `"Unavailable"` (e.g., `"Stage Unavailable"`) without fabricating data.
- **Default & Custom Sorting:** Default `Risk Priority` sorts `High Risk -> Medium Risk -> Low Risk` and descending by **180-day risk probability** within each tier across the full 100-member cohort; additional sorts cover `90-Day Risk — Highest First`, `180-Day Risk — Highest First`, and `Member Name — A to Z`.
- **Entire Row Clickable:** Clicking anywhere on a row (or pressing `Enter` / `Space` while keyboard-focused via `tabIndex={0}` and `role="link"`) calls `setSelectedPatientId(member.patient_id)` and navigates to `/patients/${encodeURIComponent(member.patient_id)}`, opening that member's existing Patient Profile.

---

## 7. Confirmation of 100-Member Operational Cohort Integration

- All **100** operational cohort members (`19 HIGH`, `1 MEDIUM`, `80 LOW`) are retrieved from the existing Module 18.5 operational care-management cohort API (`GET /api/v1/care-management/summary` and `GET /api/v1/care-management/members?limit=100&offset=0`), deduplicated cleanly by `patient_id`, and paginated across 7 pages (`15` per page).
- Legacy `20`-member `HP...` and `10,000`-member datasets are never mixed into Alerts.

---

## 8. APIs & Components Reused

- `GET /api/v1/care-management/summary` and `GET /api/v1/care-management/members` via [careManagementService.ts](file:///d:/PredictMed/frontend/src/services/careManagementService.ts).
- [useCohort.tsx](file:///d:/PredictMed/frontend/src/hooks/useCohort.tsx), [riskMapping.ts](file:///d:/PredictMed/frontend/src/utils/riskMapping.ts) (`formatProbabilityPercent`), and existing `/patients/:patientId` ([PatientDetails.tsx](file:///d:/PredictMed/frontend/src/pages/PatientDetails.tsx)).
- No new npm animation packages added.

---

## 9. Confirmation That Prediction Models & Backend Risk Logic Were Not Changed

- Zero backend files, prediction models (Module 11 & Module 13), calibration pipelines, screening thresholds, cohort definitions, or database stores were modified.

---

## 10. Tests & Verification Results

### Automated Checks (Post-Final Edit)
- **Frontend Lint (`npm run lint` / `oxlint`):** **0 warnings, 0 errors** across **78 files**.
- **Frontend TypeScript & Production Build (`tsc -b && vite build`):** **Passed** (`✓ 2938 modules transformed`, `✓ built in 10.17s`).
- **Frontend Vitest Suite (`npm run test` / `vitest run`):** **13 test files passed, 47 tests passed**, including [Module1876GlobalSidebarAndAlerts.test.tsx](file:///d:/PredictMed/frontend/src/test/Module1876GlobalSidebarAndAlerts.test.tsx), [Module187AgentAndAlerts.test.tsx](file:///d:/PredictMed/frontend/src/test/Module187AgentAndAlerts.test.tsx), [Dashboard.test.tsx](file:///d:/PredictMed/frontend/src/test/Dashboard.test.tsx), [ForecastSection.test.tsx](file:///d:/PredictMed/frontend/src/test/ForecastSection.test.tsx), and [CkdRiskAndInsights.test.tsx](file:///d:/PredictMed/frontend/src/test/CkdRiskAndInsights.test.tsx).

### Live Browser Verification (`http://localhost:5173`, `BROWSER_HOST_FACTS`: `visited_origins: http://localhost:5173`, `blocked_origins: none`)
- **Fixed Sidebar Across Routes:** Verified `aside[aria-label="Primary navigation"]` stays fixed at `x=0, y=0, width=256, height=900` before and after `mouse.wheel(0, 800)` scroll on `/alerts` and `/patients` while `<main>` (`x=256`) scrolls independently without overlap or double scrollbars; `About PredictMed` has `0` occurrences across `/alerts`, `/`, `/patients`, `/kidney-health`, and `/ckd-risk-insights`.
- **Alerts Redesign & 100-Member Cohort:** Verified `CKD Risk Alerts` heading/subtitle, 4 summary cards (`Total Members: 100`, `High Risk: 19`, `Medium Risk: 1`, `Low Risk: 80`), `Operational Risk Tier Distribution` bar + legend (`19%` / `1%` / `80%`), 5-column `Member Risk Overview` table (`Showing 1–15 of 100 matching members`, `Page 1 of 7`), and zero legacy workbench/forecast/XAI/data-quality sections.
- **Default 180-Day Sorting & Controls:** Verified Page 1 High Risk rows descend monotonically by `180-Day Risk` (`PAT000049` `90.89%` -> `PAT000520` `90.61%` -> ... -> `PAT000449` `62.34%`), transitioning on Page 2 cleanly through remaining High Risk (`PAT000207` `60.83%` -> `PAT000592` `27.11%`) -> Medium (`PAT000631` `39.89%`) -> Low (`PAT000526` `37.13%` ...); verified risk filtering, `90-Day Risk` / `180-Day Risk` / `Member Name A-Z` sorting, ID/name search (`PAT000318`, `Protovich`), and clicking row non-text space (`PAT000049`) opening `/patients/PAT000049`.
- **Responsive & Errors:** Zero horizontal overflow across `1440x900`, `1280x800`, `768x1024`, and `390x844` (with clean mobile drawer open/close at `390x844`), loaded `.pm-al-*` + `prefers-reduced-motion: reduce` CSS rules confirmed, `0` console errors, and `0` HTTP `>= 400` responses on `/alerts`.

---

## 11. Known Issues or Incomplete Items

- **None identified within scope.** Care-manager workflow actions remain available on `/reviews` without being exposed on the redesigned `CKD Risk Alerts` page, and direct navigation to `/about` remains intact while removed from user-facing sidebar navigation.

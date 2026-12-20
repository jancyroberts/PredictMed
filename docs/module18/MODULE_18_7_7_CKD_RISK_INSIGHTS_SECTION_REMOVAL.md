# Module 18.7.7 — CKD Risk & Insights: Section Removal Report

**Project:** PredictMed – Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Milestone:** Module 18.7.7 — Remove `C. Factors Influencing the Prediction` from `CKD Risk & Insights`  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Report Date:** 2026-12-20  

---

## 1. Exact Section Removed

Removed the complete **`C. Factors Influencing the Prediction`** section from [UnderstandingPredictionSection.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/UnderstandingPredictionSection.tsx) and its associated state/styling across the `CKD Risk & Insights` view:
- `C. Factors Influencing the Prediction` heading and explanatory subtitle.
- `180-Day Outlook — Key Contributing Factors` and `90-Day Outlook — Key Contributing Factors` accordions (`HorizonFactorsAccordion`).
- `Factors Increasing Estimated Risk` and `Factors Decreasing Estimated Risk` subsections (`FactorGroupList`).
- All individual factor cards, `Observed value:` labels, strength badges, progress bars, and expand/collapse controls.
- Explainability fetch (`fetchMemberExplainability`), state (`explainability`, `explainabilityError`), and extra C-section skeleton placeholder in [CkdRiskAndInsights.tsx](file:///d:/PredictMed/frontend/src/pages/CkdRiskAndInsights.tsx).
- Unused `.pm-cri-accordion*` and `.pm-cri-bar-fill` styles in [riskInsights.css](file:///d:/PredictMed/frontend/src/components/riskInsights/riskInsights.css).

---

## 2. Preservation of `Understanding This Prediction`

- Retained the full **`Understanding This Prediction`** card in [UnderstandingPredictionSection.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/UnderstandingPredictionSection.tsx), preserving both:
  - **`A. Current Kidney Health`**: Confirmed CKD stage, latest observed eGFR and date, UACR, 1-year eGFR slope (`egfr_slope_per_year_365d`), prior AKI episode indicator (`aki_history`), and confirmed-vs-latest-eGFR distinction note (sourced directly from `confirmedStage`, `latestObservedEgfr`, `latestEgfrCategory`, and `featuresInfo.features`).
  - **`B. Deterioration Risk`**: 90-day and 180-day calibrated deterioration probabilities, `Low`/`Medium`/`High` risk tiers, and plain-language explanation of independent horizons.
- Updated header subtitle and pre-run prompt wording cleanly so no stale text references removed contributing-factor panels.
- Confirmed the page ends naturally immediately after cards `A` and `B` with zero blank placeholders or extra vertical spacing.

---

## 3. Files Modified

1. [UnderstandingPredictionSection.tsx](file:///d:/PredictMed/frontend/src/components/riskInsights/UnderstandingPredictionSection.tsx) — Removed Section C, accordions, factor cards, and `explainability` props; sourced UACR/slope/AKI directly from `featuresInfo.features`.
2. [CkdRiskAndInsights.tsx](file:///d:/PredictMed/frontend/src/pages/CkdRiskAndInsights.tsx) — Removed `fetchMemberExplainability` call, unused `explainability`/`explainabilityError` state, C-section loading skeleton block, and updated pre-run instructional text.
3. [riskInsights.css](file:///d:/PredictMed/frontend/src/components/riskInsights/riskInsights.css) — Removed unused `.pm-cri-accordion*` and `.pm-cri-bar-fill` CSS rules.
4. [CkdRiskAndInsights.test.tsx](file:///d:/PredictMed/frontend/src/test/CkdRiskAndInsights.test.tsx) — Updated tests to assert `A` and `B` remain intact, Section C elements are absent, and `fetchMemberExplainability` is not called from `/ckd-risk-insights`.
5. [MODULE_18_7_7_CKD_RISK_INSIGHTS_SECTION_REMOVAL.md](file:///d:/PredictMed/docs/module18/MODULE_18_7_7_CKD_RISK_INSIGHTS_SECTION_REMOVAL.md) — This report.

---

## 4. Verification Results

| Check | Scope / Command | Outcome |
|---|---|---|
| Focused Frontend Unit Tests | `npx vitest run src/test/CkdRiskAndInsights.test.tsx src/test/Module1876GlobalSidebarAndAlerts.test.tsx` | `2 test files passed, 7 tests passed` (`18.78s`) |
| Frontend Linter | `npm run lint` (`oxlint`) | `0 warnings, 0 errors` across `78` files (`367ms`) |
| Production Build | `npm run build` (`tsc -b && vite build`) | Passed cleanly (`19.26s`, `dist/` built) |
| Live Browser Verification (Desktop `1440x900` & Mobile `390x844`) | `http://localhost:5173/ckd-risk-insights` (`PAT000318`) | `0` console errors; `0` `/explainability` requests; `A` & `B` rendered intact; all Section C elements confirmed absent; zero horizontal overflow at `390x844` |

---

## 5. Backend & ML Preservation Confirmation

- **Untouched:** Module 11 (`XGBoost + Platt`) and Module 13 (`HistGradientBoosting + Conformal`) models, weights, thresholds, calibration, locked test partitions, FastAPI routes, TreeSHAP backend endpoints, and [ExplainableAiPanel.tsx](file:///d:/PredictMed/frontend/src/components/ExplainableAiPanel.tsx) / [careManagementService.ts](file:///d:/PredictMed/frontend/src/services/careManagementService.ts) (`fetchMemberExplainability` preserved for care-manager workflows).

---

## 6. Git Branch, Commit, Push & Pull Request Status

| Item | Verified Status |
|---|---|
| Branch Sync Before Commit | `jancy` fast-forwarded to `origin/main` (`2529629`, PR #2 merge) via `git merge --ff-only origin/main` |
| UI Refinement Commit Hash | `429d0f53fa2475feea2b158292f5680b55d2320b` (`429d0f5`) |
| Commit Message | `Refine CKD risk insights presentation` |
| Staged Scope (`429d0f5`) | `4 files changed, 64 insertions(+), 516 deletions(-)` |
| Push Status (`origin/jancy`) | Pushed (`85648b9..429d0f5 jancy -> jancy`) |
| Original Pull Request (#2) | `https://github.com/jancyroberts/PredictMed/pull/2` — `closed` (`merged=True` into `main` at `2529629`) |
| Follow-Up Pull Request (#3) | `https://github.com/jancyroberts/PredictMed/pull/3` — `open` (`jancy` → `main`, unmerged for manual review) |

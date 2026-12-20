# MODULE 18.5 — Persistent Care-Manager Reviews, Assignments, Follow-Up Scheduling & Explainable AI

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Date:** 2026-12-19  
**Status:** COMPLETE (`SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`)

---

## 1. Summary

Module 18.5 builds on [Module 18.4](file:///D:/PredictMed/docs/module18/MODULE_18_STEP_4_RISK_BASED_CARE_MANAGEMENT_BACKEND.md) to enforce a deterministic **100-member operational care-management cohort**, implement **durable JSON persistence** for care-manager assignments, append-only review lifecycles, and timezone-explicit follow-up scheduling, and expose **exact TreeSHAP member-level Explainable AI (XAI)** over the frozen Module 11 models.

No frontend dashboard pages were redesigned, no frozen Module 11–17 models or thresholds were altered, no PostgreSQL database was added, and all four locked test partition SHA-256 checksums remain verified intact.

---

## 2. Deterministic 100-Member Operational Cohort & Verification

- **Selection Rule (`COHORT_100_SELECTION_RULE`):**
  `non_test_v1_1_eligible_validation_first_patient_id_asc_excluding_hp_limit_100`
  1. Excludes all sealed `split == "test"` rows and all Phase 3 `HP*` identifiers.
  2. Deduplicates canonically per `patient_id` (preferring `eligible_both == True` and latest `index_datetime`).
  3. Retains only eligible Dataset v1.1 records (`eligible_90d == True`, `eligible_180d == True`, non-null `confirmed_ckd_stage`, non-null `REQUIRED_BASELINE_COLUMNS`, and valid `FeatureInput`).
  4. Sorts deterministically by `(0 if split == "validation" else 1, patient_id)` ascending and takes the first `100` members (or fewer if fewer eligible members exist in an isolated fixture).
- **Cache Preservation Without Re-Running the 5,987 Batch:**
  - If `data/care_management/assessments_cache.json` already exists and matches version/manifest/TTL, [CareManagementService](file:///D:/PredictMed/src/predictmed/care_management/service.py) reads those cached predictions read-only without modifying or deleting `assessments_cache.json`.
  - Otherwise, the deterministic 100-member selection is performed **prior to inference**, Module 11 inference executes ONLY on those `100` rows, and the operational snapshot is persisted separately to `data/care_management/operational_cohort_100.json`.
- **Verified Live 100-Member Cohort Metrics (`GET /api/v1/care-management/cohort`, `/summary`):**
  - `cohort_size`: **`100`** (`cohort_sha256`: `53ed5ac5c0210d10244a555e4eee1cac68782cd8c706b2c5174ded6e4c8c3391`)
  - Risk category breakdown (`total_eligible_members_assessed = 100`, `ineligible = 0`): **`19` HIGH**, **`1` MEDIUM**, **`80` LOW**
  - Out-of-scope enforcement: locked test partition patients return `422 MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT`; eligible non-test members outside the deterministic 100 return `422 MEMBER_OUTSIDE_OPERATIONAL_COHORT`; unknown identifiers return `404 MEMBER_NOT_FOUND`.

---

## 3. Persistence Design (`CareManagementJsonStore`)

Implemented in [src/predictmed/care_management/store.py](file:///D:/PredictMed/src/predictmed/care_management/store.py) following Module 16.2 atomic JSON patterns (`threading.Lock`, `.tmp` write + `os.replace`, schema version `"1.1.0"`):
- `assignments.json` — current assignment state + immutable `reassignment_history[]`.
- `reviews.json` — current `ReviewStatusLiteral` state (`PENDING_REVIEW` / `IN_REVIEW` / `COMPLETED`), review notes, follow-up recommendations, and append-only `history[]`.
- `follow_ups.json` — scheduled/completed/cancelled follow-up calendar items keyed by `follow_up_id`.
- **PII Guardrail:** `_assert_no_sensitive_pii` blocks persisting `patient_name`, `phone_number`, `address`, `date_of_birth`, `insurance_member_id`, or `ssn` into workflow store files.

---

## 4. Assignment Workflow & Review Lifecycle

- **Care-Manager Assignments:** Supports configurable/caller-supplied `care_manager_id` and `assigned_by`, reassignment audit entries tracking `previous_care_manager` and `new_care_manager`, and duplicate-assignment idempotency when reassigning the same active care manager without a new reason.
- **Persistent Review Lifecycle:** Enforces `PENDING_REVIEW -> IN_REVIEW -> COMPLETED` and explicit `COMPLETED -> IN_REVIEW` reopening:
  - Actions: `START_REVIEW`, `UPDATE_NOTES`, `COMPLETE_REVIEW`, `REOPEN_REVIEW`.
  - Invalid transitions (such as completing directly from `PENDING_REVIEW` or reopening a non-completed review) return HTTP `409 INVALID_REVIEW_TRANSITION`.
  - Live review statuses feed `/summary` (`members_requiring_review_count`, `members_under_review_count`, `completed_reviews_count`) and `/members` priority sorting (`PENDING_REVIEW` / `IN_REVIEW` prioritized before `COMPLETED` within the same risk category).

---

## 5. Follow-Up Calendar Scheduling

- Rejects naive `scheduled_at` timestamps lacking explicit timezone offset or `'Z'` with HTTP `422 TIMEZONE_REQUIRED`.
- Stores both original offset `scheduled_at`, normalized `scheduled_at_utc`, and explicit `scheduled_timezone`.
- Enforces operational lifecycle guards (`SCHEDULED` -> `COMPLETED` or `CANCELLED`, HTTP `409` on invalid updates/cancellations after completion).
- Supports filtering by `member_ref`, `care_manager`, `status`, `upcoming_only`, `start_at`, `end_at`, and pagination (`limit`, `offset`).

---

## 6. Explainable AI (`src/predictmed/care_management/explainability.py`)

- Extracts exact native `TreeSHAP` log-odds feature contributions (`booster.predict(xgb.DMatrix(...), pred_contribs=True)`) from the frozen base 90-day and 180-day `XGBClassifier` pipelines (`xgboost_exact_treeshap_base_margin`) and aggregates transformed preprocessor columns back to the 55 canonical `MODEL_FEATURES`.
- Separates clearly in [MemberExplainabilityResponse](file:///D:/PredictMed/src/predictmed/care_management/schemas.py):
  1. `observed_measurements` (confirmed CKD stage, latest eGFR/UACR, slope, counts, AKI history)
  2. `horizon_90d_explanation` & `horizon_180d_explanation` (calibrated probability, thresholds, risk category, exact TreeSHAP top risk-increasing/reducing factors in raw log-odds, and explicit Platt calibration mapping explanation)
  3. `care_manager_guidance` (conservative non-autonomous operational prompts)
  4. `data_freshness` & `causal_and_clinical_caveat`
- **Non-Fabrication Fallback:** If an estimator lacks TreeSHAP support, returns `attribution_available=False`, `attribution_unavailable_reason`, and empty factor lists without ever inventing contributions.

---

## 7. API Endpoints (`/api/v1/care-management/`)

Implemented in [src/predictmed/api/routers/care_management.py](file:///D:/PredictMed/src/predictmed/api/routers/care_management.py):
- `GET /api/v1/care-management/cohort`
- `GET /api/v1/care-management/summary`
- `GET /api/v1/care-management/members`
- `GET /api/v1/care-management/members/{member_ref}`
- `GET /api/v1/care-management/members/{member_ref}/explainability`
- `GET /api/v1/care-management/assignments`
- `GET /api/v1/care-management/members/{member_ref}/assignment`
- `POST /api/v1/care-management/members/{member_ref}/assignment`
- `GET /api/v1/care-management/members/{member_ref}/review`
- `GET /api/v1/care-management/members/{member_ref}/review/history`
- `POST /api/v1/care-management/members/{member_ref}/review/start`
- `POST /api/v1/care-management/members/{member_ref}/review/notes`
- `POST /api/v1/care-management/members/{member_ref}/review/complete`
- `POST /api/v1/care-management/members/{member_ref}/review/reopen`
- `GET /api/v1/care-management/follow-ups`
- `POST /api/v1/care-management/follow-ups`
- `PATCH /api/v1/care-management/follow-ups/{follow_up_id}`
- `POST /api/v1/care-management/follow-ups/{follow_up_id}/complete`
- `POST /api/v1/care-management/follow-ups/{follow_up_id}/cancel`

---

## 8. Test Results

Executed inside WSL Ubuntu (`/mnt/d/PredictMed`) via:
`PYTHONPATH=. .venv/bin/pytest -v -s tests/api/test_care_management_api.py tests/api/test_care_management_persistence_and_xai.py tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/api/test_agent_workflow_api.py tests/api/test_agent_experiments_api.py`

- **24 passed (0 failed, 0 skipped):**
  - `tests/api/test_care_management_api.py`: `3 passed`
  - `tests/api/test_care_management_persistence_and_xai.py`: `4 passed` (100-member cohort scope + read-only `assessments_cache.json` preservation + outside-cohort blocking, assignment/review/notes/reopen/follow-up persistence across restarts + timezone validation, exact TreeSHAP explainability & unsupported-estimator non-fabrication fallback, locked test SHA-256 checksums intact)
  - `tests/api/test_ml_api.py`: `7 passed`
  - `tests/api/test_forecast_api.py`: `6 passed`
  - `tests/api/test_agent_workflow_api.py`: `3 passed`
  - `tests/api/test_agent_experiments_api.py`: `1 passed`

---

## 9. Known Limitations

1. **Single-Host JSON Persistence:** Local atomic JSON files (`assignments.json`, `reviews.json`, `follow_ups.json`, `operational_cohort_100.json`) support single-host restart durability without PostgreSQL, and do not provide distributed multi-host locking.
2. **Pre-Calibration Log-Odds Attribution:** TreeSHAP feature contributions explain the raw base XGBoost margin prior to monotonic Platt sigmoid probability calibration.
3. **Synthetic Scope:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.

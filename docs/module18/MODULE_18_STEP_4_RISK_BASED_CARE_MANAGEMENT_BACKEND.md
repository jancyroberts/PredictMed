# MODULE 18.4 — Risk-Based Member Prioritization and Care Management Backend

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Date:** 2026-12-19  
**Status:** COMPLETE (`SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`)

---

## 1. Architecture Overview

Module 18.4 implements the backend risk-management aggregation, member prioritization, evidence explanation, and care-management API layer in [src/predictmed/care_management/](file:///D:/PredictMed/src/predictmed/care_management/__init__.py) and [src/predictmed/api/routers/care_management.py](file:///D:/PredictMed/src/predictmed/api/routers/care_management.py), wired into [src/predictmed/api/app.py](file:///D:/PredictMed/src/predictmed/api/app.py).

No new CKD risk model, calibration rule, or PostgreSQL dependency was introduced. All risk probabilities and operational risk tiers come exclusively from the frozen Module 11 inference service ([src/predictmed/ml/inference.py](file:///D:/PredictMed/src/predictmed/ml/inference.py)).

---

## 2. Cohort Source & Prediction Retrieval

- **Source Partition:** Strictly non-test Dataset v1.1 records (`split in ["train", "validation"]`) loaded from `data/processed/v1.1/independent_features/independent_model_feature_candidates.parquet` and optional synthetic names from `Hospital/patients.csv`. Sealed `test` split records are filtered out immediately and blocked with HTTP `422` (`MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT`) on direct member lookup.
- **Canonical Member Selection & Eligibility:** One canonical latest row per unique non-test `patient_id` (preferring `eligible_both == True` and latest `index_datetime`) is evaluated against the Module 11 eligibility rules (`eligible_90d`, `eligible_180d`, non-null `confirmed_ckd_stage`, non-null `REQUIRED_BASELINE_COLUMNS`, and `FeatureInput` validation). Ineligible records remain explicitly labeled `prediction_available=False` with `ineligibility_reasons` and `"module11_prediction"` in `unavailable_fields`—never assigned synthetic predictions.
- **Verified Non-Test Cohort Counts (Executed Live on Dataset v1.1):**
  - Total non-test cohort members: **`8,248`**
  - Eligible members assessed with Module 11 predictions: **`5,987`**
  - Ineligible or missing baseline requirements: **`2,261`**
- **Prediction Execution:** Uses `CkdDeteriorationInferenceService.predict_batch_frame()` wrapping the exact same frozen 90-day and 180-day calibrated XGBoost pipelines (`module11-v1.1.0`), `prepare_feature_frame()`, and frozen `screening` / `max_f1` thresholds (plus single-row `predict()` fallback for custom/mocked test services). Exact probability & tier equality between `predict_batch_frame()` and `predict()` is verified by test.

---

## 3. Risk Aggregation & Verified Distribution

- Each horizon retains its independent probability and tier (`horizon_90d_probability`, `horizon_90d_risk_category`, `horizon_180d_probability`, `horizon_180d_risk_category`).
- For operational queue grouping (`risk_category`), the combined category takes the highest provisional tier across 90-day and 180-day outputs (`HIGH > MEDIUM > LOW`, where `HIGH >= max_f1`, `MEDIUM >= screening`, `LOW < screening`).
- **Verified Risk Category Counts across Eligible Non-Test Dataset v1.1 Members (`5,987` assessed):**
  - **HIGH risk:** **`1,248`**
  - **MEDIUM risk:** **`109`**
  - **LOW risk:** **`4,630`**
- **Review Status Boundary:** Because persistent care-manager review storage belongs to Module 18.5, `review_tracking_initialized` is `False`, `review_tracking_status` is `"NOT_YET_INITIALIZED"`, and `members_requiring_review_count`, `members_under_review_count`, and `completed_reviews_count` are returned explicitly as `null` (`None`) rather than fabricated zeros.

---

## 4. Operational Priority Rules

Defined in [src/predictmed/care_management/priority.py](file:///D:/PredictMed/src/predictmed/care_management/priority.py) (`priority_sort_key`), kept explicitly separate from model probability outputs:
1. Eligible assessed members (`prediction_available=True`) before ineligible members.
2. Risk category descending (`HIGH` → `MEDIUM` → `LOW`).
3. Review status descending once persistent reviews exist (`PENDING_REVIEW` → `IN_REVIEW` → `NOT_INITIALIZED` → `COMPLETED`).
4. Higher 90-day deterioration probability (`horizon_90d_probability` descending).
5. Higher 180-day deterioration probability (`horizon_180d_probability` descending).
6. Deterministic `patient_id` ascending tie-breaker.

---

## 5. Explanation Generation & Conservative Guidance

Every member response separates:
1. **`observed_measurements`:** Confirmed CKD stage, latest observed eGFR + eGFR category, latest UACR + category, 365-day eGFR slope/counts, AKI history, and index date.
2. **`model_predicted_risk`:** Independent 90d & 180d probabilities, operational tiers, screening flags, and `feature_attribution_note` stating clearly that packaged Module 11 models do not compute local SHAP/feature attributions and baseline inputs are non-causal.
3. **`care_manager_guidance`:** Conservative operational prompts by priority category (e.g., *"Priority care-manager review"* and *"Recommend appropriate clinician assessment"* for `HIGH`; *"Review available kidney-function trends"* for `MEDIUM`; *"Continue routine monitoring according to the care plan"* for `LOW`), accompanied by `non_autonomous_notice` explicitly prohibiting automated diagnosis, prescribing, hospitalization, or emergency intervention.
4. **`data_freshness_and_availability`:** `prediction_timestamp`, `model_version`, `dataset_version`, `calibration_method`, `cache_age_seconds`, `unavailable_fields`, and `missing_optional_labs`.

---

## 6. API Contracts

Implemented in [src/predictmed/api/routers/care_management.py](file:///D:/PredictMed/src/predictmed/api/routers/care_management.py) and [src/predictmed/care_management/schemas.py](file:///D:/PredictMed/src/predictmed/care_management/schemas.py):

- `GET /api/v1/care-management/summary` — Query params: `risk_category`, `review_status`. Returns cohort totals, risk counts, honest null review metrics, threshold provenance, and `CacheFreshnessMetadata`.
- `GET /api/v1/care-management/members` — Query params: `risk_category`, `review_status`, `search`, `include_unavailable` (default `false`), `limit` (1–500, default `25`), `offset` (`>= 0`). Returns prioritized, paginated `CareManagementMemberListResponse`.
- `GET /api/v1/care-management/members/{member_ref}` — Accepts pseudonymous `member_ref` (`PM-...`) or synthetic `patient_id` (`PAT...`). Returns full `CareManagementMemberDetailResponse`, HTTP `422` (`MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT`) for sealed test patients, HTTP `404` for unknown references, and HTTP `503` if frozen ML artifacts fail integrity checks.

---

## 7. Caching & Freshness

- [src/predictmed/care_management/service.py](file:///D:/PredictMed/src/predictmed/care_management/service.py) caches the cohort assessment snapshot in memory (`threading.Lock`) and persists an atomic JSON snapshot under `ApiSettings.care_management_cache_dir` (`data/care_management/assessments_cache.json` by default, TTL `3600`s configurable via `CARE_MANAGEMENT_CACHE_TTL`).
- Disk snapshot loading verifies `schema_version`, `model_version`, `feature_manifest_sha256`, `operating_mode`, and TTL age before reuse, preventing stale or cross-version mismatches.
- Every response includes `CacheFreshnessMetadata` (`cache_hit`, `assessment_source`, `generated_at_utc`, `cache_age_seconds`, `ttl_seconds`, `stale`, `storage_backend`, `cache_path`).

---

## 8. Verification Results

Executed inside WSL Ubuntu (`/mnt/d/PredictMed`) via:
`PYTHONPATH=. .venv/bin/pytest -v -s tests/api/test_care_management_api.py tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/api/test_agent_workflow_api.py tests/api/test_agent_experiments_api.py`

- **20 passed (0 failed, 0 skipped):**
  - `tests/api/test_care_management_api.py`: `3 passed` (priority ordering, isolated synthetic fixture + caching + restart persistence + test blocking + explanations + API endpoints, vectorized batch vs single-row prediction equivalence + live Dataset v1.1 API checks + OpenAPI preservation + all 4 locked test SHA-256 checksums intact).
  - `tests/api/test_ml_api.py`: `7 passed`.
  - `tests/api/test_forecast_api.py`: `6 passed`.
  - `tests/api/test_agent_workflow_api.py`: `3 passed`.
  - `tests/api/test_agent_experiments_api.py`: `1 passed`.

---

## 9. Known Limitations

1. **Module 18.5 Review Persistence Pending:** Member review status (`NOT_INITIALIZED`) and summary review counts (`null`) await the persistent care-manager review store in Module 18.5.
2. **Single-Host Cache Storage:** The JSON snapshot cache lives on local filesystem storage alongside Module 16/17 orchestration state without introducing PostgreSQL.
3. **Synthetic Research Data Only:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.

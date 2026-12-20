# PredictMed — Module 13, Step 7: FastAPI Integration for Longitudinal eGFR Forecasting

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Packaged Model Version:** `module13-egfr-v1.1.0` | **Inference Schema Version:** `1.0.0`  
**Status:** `SYNTHETIC_DATA_VALIDATION_ONLY` | **Clinical Validation:** `NOT_CLINICALLY_VALIDATED` | **Deployment:** `NOT_APPROVED_FOR_CLINICAL_USE`  
**Scope:** Backend FastAPI integration only; frontend React dashboard changes are intentionally deferred to Module 13.8.

---

## 1. Existing Backend Architecture & Integration Point

- The existing PredictMed backend in `src/predictmed/api/app.py` registers modular routers (`health`, `patients`, `timelines`, `kidney`, `insurance`, `ml`) with unified exception handling (`register_exception_handlers`), CORS configuration, and lazy service singletons on `app.state`.
- Module 13 forecasting is integrated cleanly into this same application via a dedicated router (`src/predictmed/api/routers/forecast.py`) and optional singleton dependencies on `create_app()` (`forecast_service: EgfrForecastingService`, `forecast_cohort_store: ForecastingCohortStore`), preserving backward compatibility for all callers and existing endpoints.

---

## 2. API Routes Created (`/api/v1/forecast/*`)

1. **`GET /api/v1/forecast/health`** → `ForecastHealthResponse` (`HTTP 200` / `HTTP 503`): verifies that both `90d` and `180d` `HistGradientBoosting` artifacts, feature manifests, and `conformal_calibrator.json` bundles are loaded and SHA-256 verified.
2. **`GET /api/v1/forecast/models`** → `ForecastModelsResponse` (`HTTP 200` / `HTTP 503`): lists packaged model descriptors, exact SHA-256 digests, calibration strategies, supported interval levels (`80`, `90`, `95`), and the locked `67`-feature causal manifest (`feature_list_sha256: ad5b446032fced13d652a8d5df4dbffa5ff962fb0370ff1f734e34ed7a303ac1`).
3. **`POST /api/v1/forecast/egfr`** → `ForecastResponse` (`HTTP 200` / `404` / `422` / `500` / `503`): accepts `{patient_ref, horizon ("90d" | "180d"), interval_level (80 | 90 | 95), coverage_mode, index_datetime?}` and invokes `ForecastingCohortStore` + `EgfrForecastingService`.

---

## 3. Executed Request & Response Examples (Non-Test Patient `PAT000005` → `PM-FA780AEC015A`)

### Request
```json
{
  "patient_ref": "PAT000005",
  "horizon": "180d",
  "interval_level": 90
}
```

### Actual 180-Day Response (`POST /api/v1/forecast/egfr`)
- `patient_ref`: `"PM-FA780AEC015A"`
- `index_date`: `"2023-01-10T16:04:00"` | `forecast_target_date`: `"2023-07-09T16:04:00"`
- `horizon`: `"180d"` (`horizon_days = 180`) | `model_name`: `"predictmed_egfr_forecast_180d_hist_gradient_boosting"`
- `latest_observed_egfr`: `28.6` | `confirmed_persistent_ckd_stage`: `"G4"`
- `predicted_future_egfr`: `28.1106` (`predicted_egfr_change`: `-0.4894`) | `predicted_ckd_g_category`: `"G4"` (`"Derived strictly from predicted future eGFR; NOT a confirmed persistent CKD diagnosis."`)
- `forecast_trend`: `"stable"` (within provisional band `±2.5 mL/min/1.73m²`)
- `lower_prediction_bound`: `25.4332` | `upper_prediction_bound`: `30.788` (`prediction_interval_width`: `5.3548`)
- `data_quality_and_eligibility_status`: `"ELIGIBLE_WITH_WARNINGS"` | `warning_codes`: `["PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY"]`
- `status`: `"SYNTHETIC_DATA_VALIDATION_ONLY"` | `clinical_approval_status`: `"NOT_APPROVED_FOR_CLINICAL_USE"`

### Actual 90-Day Response (`POST /api/v1/forecast/egfr`, same patient)
- `horizon`: `"90d"` | `forecast_target_date`: `"2023-04-10T16:04:00"`
- `predicted_future_egfr`: `28.8749` (`predicted_egfr_change`: `+0.2749`, `forecast_trend`: `"stable"` within `±1.5`)
- `lower_prediction_bound`: `26.8187` | `upper_prediction_bound`: `30.9311` (`prediction_interval_width`: `4.1124`)

---

## 4. Patient Feature Retrieval Flow (`cohort_store.py`)

Why a dedicated non-test cohort store (`ForecastingCohortStore`) rather than calling `V11FeatureStore`: Module 11's `V11FeatureStore` only contains `55` Module 11 features under Module 11 split assignments, whereas Module 13 models require the exact **`67`-feature causal contract** (`FORECASTING_MODEL_FEATURES`) and Module 13's independent `split != 'test'` isolation.
1. `ForecastingCohortStore` loads `data/processed/v1.1/forecasting_datasets/horizon_180d/all_index_events_audit.parquet` once via thread-safe lazy initialization, **projecting exclusively `AUDIT_INPUT_COLUMNS`** (zero target columns `target_egfr`/`target_*` are read into RAM) and discarding all `split == "test"` rows immediately.
2. Queries accept either synthetic `patient_id` (`PAT...`) or pseudonymized `patient_ref` (`PM-...`), returning `patient_ref` only in outputs (`0` PII returned).
3. Defaults to the patient's latest eligible pre-dialysis outpatient index visit (or matches explicit historical `index_datetime`), validates `ForecastFeatureInput` (`67` causal features), and invokes `EgfrForecastingService.predict()`.

---

## 5. Model Loading, Integrity Verification & Concurrency

- `ForecastModelRegistry` & `ForecastingCohortStore` load lazily once onto `app.state` guarded by `threading.Lock()`, preventing per-request model deserialization overhead while remaining concurrency-safe.
- Before loading either `.joblib` or `conformal_calibrator.json`, `ForecastModelRegistry` verifies SHA-256 checksums against `MODULE_13_FORECAST_MODEL_MANIFEST.json`, raising `ForecastRegistryError` (`HTTP 503`) if any file is tampered or missing.

---

## 6. Sanitized Error Handling & HTTP Status Codes

| Condition | HTTP Status | Error Code | Behavior |
|---|---:|---|---|
| Unknown `patient_ref` | `404` | `PATIENT_NOT_FOUND` | Sanitized `ErrorResponse` |
| Sealed `test` split patient | `422` | `PATIENT_OUTSIDE_FORECASTING_COHORT` | Blocked without exposing split details or test data |
| Active / post-dialysis (`N18.6`) | `422` | `ACTIVE_OR_POST_DIALYSIS_PATIENT` / `DIALYSIS_FORECAST_PROHIBITED` | Hard block; no post-dialysis eGFR fabricated |
| Insufficient history (`<2` obs / `<60d`) | `422` | `INSUFFICIENT_HISTORICAL_OBSERVATIONS` | Clear eligibility rejection |
| Invalid horizon / interval / PII / timestamp | `422` | `VALIDATION_ERROR` / `FUTURE_FEATURE_TIMESTAMP_LEAKAGE` | Strict Pydantic & guardrail rejection |
| Unsupported calibration stratum | `200` | Warning `UNSUPPORTED_CALIBRATION_STRATUM` | `lower_prediction_bound=None, upper_prediction_bound=None` |
| Missing/corrupted model registry | `503` | `FORECAST_MODEL_UNAVAILABLE` | No filesystem paths or stack traces leaked |
| Unexpected internal exception | `500` | `INTERNAL_FORECAST_ERROR` | Sanitized generic error without raw features/traces |

---

## 7 & 8. Module 11 & Module 12 Backward Compatibility & Test Verification

- OpenAPI (`/openapi.json`) exposes `/api/v1/forecast/{health,models,egfr}` alongside untouched `/api/v1/ml/*`, `/patients`, `/health`, and related lakehouse routes.
- Module 11 `ml_datasets/horizon_{90,180}d/test.parquet` SHA-256 checksums (`30ed86a7...`, `b7eea1ef...`), Module 13.2–13.6 artifacts/checksums (`d13d1423...`, `886c678c...`), and frontend files remain untouched.
- **Automated Test Execution:**
  - `PYTHONPATH=.:src .venv/bin/pytest -v tests/api/test_forecast_api.py tests/api/test_ml_api.py tests/forecasting/`: **32 passed** in `35.07s` (`5` Module 13.7 API tests + `7` Module 11 API tests + `20` Module 13.2–13.6 tests).
  - `PYTHONPATH=.:src .venv/bin/pytest -v -m "not integration"`: **118 passed, 7 deselected** (`integration`-marked tests excluded) in `246.96s` across all non-integration API, ML, feature engineering, timeline, Kafka, and forecasting suites.

---

## 9. Files Created & Modified

- **Created:**
  - `src/predictmed/forecasting/cohort_store.py`
  - `src/predictmed/api/routers/forecast.py`
  - `tests/api/test_forecast_api.py`
  - `docs/module13/MODULE_13_STEP_7_FASTAPI_INTEGRATION.md`
- **Modified:**
  - `src/predictmed/forecasting/schemas.py` (added `EgfrForecastApiRequest`, `ForecastHealthResponse`, `ForecastModelDescriptor`, `ForecastModelsResponse`)
  - `src/predictmed/forecasting/inference.py` (added `check_health()`, `list_models()`)
  - `src/predictmed/api/errors.py` (added `ForecastModelUnavailableError`, `ForecastEligibilityError`)
  - `src/predictmed/api/app.py` (registered `forecast.router` and `app.state` forecast dependencies)

---

## 10. Known Limitations & Module 13.8 Readiness

- **Limitations:** Synthetic Dataset `v1.1` only (`NOT_APPROVED_FOR_CLINICAL_USE`); live cohort excludes sealed `test` split patients; `90d G1-G2` predictions include explicit wide-interval warnings.
- **Dashboard Readiness (Module 13.8):** **Confirmed Ready** — REST endpoints, OpenAPI schemas, sanitized error contracts, and non-test patient lookup are verified and ready for React dashboard integration.

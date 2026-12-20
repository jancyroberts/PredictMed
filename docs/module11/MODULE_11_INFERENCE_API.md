# PredictMed — Module 11 Inference API Specification

> [!CAUTION]
> **Status:** `SYNTHETIC_DATA_VALIDATION_ONLY` | `NOT_CLINICALLY_VALIDATED` | `NOT_APPROVED_FOR_CLINICAL_USE`
> All models served by these endpoints were trained, calibrated, and locked-test evaluated exclusively on synthetic Dataset v1.1 (`PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1`). Predictions reflect operational payer/care-management screening tiers, never clinical diagnoses or treatment recommendations.

## 1. Architecture & Isolation

- **Service implementation:** `src/predictmed/ml/inference.py` (`CkdDeteriorationInferenceService`)
- **Registry & SHA-256 verification:** `src/predictmed/ml/model_registry.py` (`ModelRegistry`, `build_model_manifest`)
- **Pydantic schemas:** `src/predictmed/ml/prediction_schema.py`
- **FastAPI router:** `src/predictmed/api/routers/ml.py` mounted on `src/predictmed/api/app.py` (`create_app`)
- **Fault isolation:** `ModelRegistry` lazy-loads frozen `90d` and `180d` calibrated pipelines upon first ML endpoint invocation and verifies SHA-256 checksums against `docs/module11/MODULE_11_MODEL_MANIFEST.json`. If ML artifacts or checksums fail validation, ML endpoints return sanitized HTTP `503` (`ML_MODEL_UNAVAILABLE`) while core lakehouse routes (`/health`, `/patients`, `/timelines`, `/kidney`, `/insurance`) remain unaffected.
- **CORS:** `create_app()` allows `GET`, `POST`, and `OPTIONS` for configured Vite dashboard origins (`http://localhost:5173`, `http://127.0.0.1:5173`).

---

## 2. Endpoints

### `GET /api/v1/ml/health`
Verifies both frozen model artifacts and manifest integrity without exposing filesystem secrets.

- **200 OK (`MlHealthResponse`)** when both `90d` and `180d` calibrated models load and pass SHA-256 checks:
  - `status`: `"ok"`
  - `models_ready`: `true`
  - `model_version`: `"module11-v1.1.0"`
  - `horizons_available`: `[90, 180]`
  - `cold_load_ms`: elapsed registry load duration in milliseconds
  - `artifact_integrity_verified`: `true`
  - `clinical_validation_status`: `"NOT_CLINICALLY_VALIDATED"`
  - `deployment_status`: `"NOT_APPROVED_FOR_CLINICAL_USE"`
- **503 Service Unavailable (`MlHealthResponse`)** when manifest or artifacts are missing or checksum-corrupted (`status="degraded"`, `models_ready=false`, `artifact_integrity_verified=false`).

### `GET /api/v1/ml/models`
Returns manifest metadata, the exact ordered `55` feature names (`feature_manifest_sha256`: `92136fb7ac9fcf7f52d3b98358bf766dab10268af309dbfb09d295778b384410`), SHA-256 checksums of frozen `.joblib` models, and frozen Step 11.3 operating thresholds:

| Horizon | Artifact Path | Calibration | Screening Threshold | Max-F1 Threshold |
|---|---|---|---:|---:|
| 90-day | `models/module11/horizon_90d/calibrated_xgboost.joblib` | Platt (`platt`) | `0.123298` (`0.1233`) | `0.240188` (`0.2402`) |
| 180-day | `models/module11/horizon_180d/calibrated_xgboost.joblib` | Platt (`platt`) | `0.391906` (`0.3919`) | `0.432791` (`0.4328`) |

Returns HTTP `503` with `{"error": {"code": "ML_MODEL_UNAVAILABLE", ...}}` if artifact integrity fails.

### `POST /api/v1/ml/predict`
Evaluates both frozen horizons concurrently in-process from a validated 55-feature payload.

- **Privacy & Input Validation (`PredictionRequest`):**
  - `patient_ref`: required pseudonymous string (`1..64` chars, rejects blank values and email addresses containing `@`; zero patient names, phone numbers, addresses, or insurance member IDs accepted or echoed).
  - `operating_mode`: `"screening"` (default) or `"max_f1"`.
  - `features` (`FeatureInput`): `extra="forbid"`, validates all 55 columns strictly (physiologic bounds on eGFR, creatinine, BP `latest_diastolic_bp < latest_systolic_bp`, binary `0|1` indicators, categorical `sex`, `confirmed_ckd_stage`, `latest_egfr_category`, `latest_uacr_category`), preserving exact `MODEL_FEATURES` ordering and missingness handling via the frozen Step 11.2 preprocessors.
- **Response (`PredictionResponse`, 200 OK):**
  - `patient_ref`, `prediction_timestamp` (UTC ISO-8601)
  - `horizon_90d_probability`, `horizon_180d_probability` (strictly `[0.0, 1.0]`)
  - `horizon_90d_screening_flag`, `horizon_180d_screening_flag`, `horizon_90d_threshold`, `horizon_180d_threshold`
  - Nested `horizon_90d` and `horizon_180d` details (`screening_flag`, `max_f1_flag`, `operational_risk_tier`)
  - `model_version`, `calibration_method`
  - Explicit `status="SYNTHETIC_DATA_VALIDATION_ONLY"`, `clinical_validation_status="NOT_CLINICALLY_VALIDATED"`, `deployment_status="NOT_APPROVED_FOR_CLINICAL_USE"`, and full `disclaimer`.
- **Errors:** `422 Unprocessable Entity` on invalid/missing/extra feature fields, out-of-range values, wrong types, or disallowed email-formatted `patient_ref`; `503 Service Unavailable` (`ML_MODEL_UNAVAILABLE`) on missing/corrupted artifacts.

---

## 3. Observed Local Latency & Memory Measurements

Measured in a fresh `.venv` Python 3.12.3 process on WSL2 (`/mnt/d/PredictMed`) against synthetic validation feature rows:

| Measurement | Observed Value |
|---|---:|
| Cold registry load (both 90d + 180d `.joblib` + SHA-256 verification) | `192.04 ms` (`registry_cold_load_ms = 191.812 ms`) |
| First warm single prediction | `633.66 ms` |
| Warm single prediction (100 sequential calls) mean | `36.00 ms` |
| Warm single prediction p50 / p95 / max | `32.13 ms` / `60.35 ms` / `95.51 ms` |
| 40 concurrent predictions across 8 threads | `1832.10 ms` total (`0` errors, bit-exact outputs) |
| Process RSS before model load -> after load -> after benchmark | `215.34 MB` -> `223.11 MB` -> `232.20 MB` |

> [!NOTE]
> These figures reflect single-process WSL development measurements only and do not constitute production load testing or clinical SLA guarantees.

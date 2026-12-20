# PredictMed — Module 13, Step 6: Forecast Model Packaging and Inference Engine

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Packaged Model Version:** `module13-egfr-v1.1.0` | **Inference Schema Version:** `1.0.0`  
**Status:** `SYNTHETIC_DATA_VALIDATION_ONLY` | **Clinical Validation:** `NOT_CLINICALLY_VALIDATED` | **Deployment:** `NOT_APPROVED_FOR_CLINICAL_USE`  
**Scope:** Backend model packaging, SHA-256 registry, residual-delta inference engine, conformal intervals, guardrails, and CLI runner. API/dashboard integration is deferred to the next module.

---

## 1. Model Artifact Audit Results

Pre-packaging verification confirmed complete checksum and schema integrity across Module 13.4, Module 13.5, and Module 11 artifacts:
- Both `180d` (primary) and `90d` (secondary) packaged estimators correspond strictly to frozen Module 13.4 `HistGradientBoostingRegressor` models with `target_mode="residual_delta"` and output bounds `[1.0, 150.0]`.
- Exact `67`-feature causal contract (`FORECASTING_MODEL_FEATURES`) matches across both `feature_manifest.json` files (`feature_list_sha256`: `ad5b446032fced13d652a8d5df4dbffa5ff962fb0370ff1f734e34ed7a303ac1`).
- Module 11 locked test SHA-256 checksums (`30ed86a7...`, `b7eea1ef...`), Module 13.2 sealed test partitions (`d13d1423...`, `886c678c...`), Module 13.3 baselines, and Module 13.5 evaluation artifacts remain untouched.

---

## 2. Inference Package Architecture (`src/predictmed/forecasting/`)

- `schemas.py` — Versioned Pydantic contracts (`ForecastFeatureInput`, `ForecastRequest`, `PredictionIntervalMetadata`, `ForecastResponse`).
- `registry.py` — `build_forecast_model_manifest`, thread-safe lazy `ForecastModelRegistry` validating SHA-256 checksums of every `.joblib`, `feature_manifest.json`, and `conformal_calibrator.json` before deserialization (`ForecastRegistryError` on corruption/tampering).
- `inference.py` — Stateless `EgfrForecastingService` implementing strict pre-inference guardrails, residual-delta scoring, Mondrian conformal bounds, provisional trend classification, and non-clinical warnings.
- `cli.py` — Command-line runner (`python -m predictmed.forecasting.cli`) accepting `ForecastRequest` JSON inputs and emitting validated `ForecastResponse` JSON outputs.

---

## 3. Packaged Artifacts & Verified SHA-256 Checksums (`MODULE_13_FORECAST_MODEL_MANIFEST.json`)

| Artifact | 180-Day (Primary) | 90-Day (Secondary) |
|---|---|---|
| **Model Name** | `predictmed_egfr_forecast_180d_hist_gradient_boosting` | `predictmed_egfr_forecast_90d_hist_gradient_boosting` |
| **Estimator `.joblib`** | `models/module13/step4_advanced/horizon_180d/hist_gradient_boosting.joblib` (`225b0642f3927340c1aabcd7ee03a041799c5122379ad7d980d372913359aa77`) | `models/module13/step4_advanced/horizon_90d/hist_gradient_boosting.joblib` (`383fcc8dd386ff0b9c9961a758d10261b3ae93e7c30adf943fe1f42a6812fecd`) |
| **Feature Manifest SHA-256** | `948b43d69ed1fd4a67774dc2a152e841cb7a2b92fd97882e3cf9322ab6abbb47` | `98431c0069e856fc2b4db30a9e35d24e0a6f03a46e29456b0741b0b263072de5` |
| **Conformal Calibrator SHA-256** | `7b806faa3054310bb321eb13837479862517fee818441f154f1b3f7b60a7ea55` | `0f9a5aaad6d5587d4121485fb497b1d55e3050bbcfa739c3cbba30c24f20bc16` |
| **Validation Report Ref** | `models/module13/step4_advanced/horizon_180d/validation_evaluation_report.json` | `models/module13/step4_advanced/horizon_90d/validation_evaluation_report.json` |
| **Locked Test Report Ref** | `models/module13/step5_final_evaluation/horizon_180d/locked_test_evaluation_report.json` | `models/module13/step5_final_evaluation/horizon_90d/locked_test_evaluation_report.json` |

---

## 4. Input & Output Contracts (`schemas.py`)

- **`ForecastRequest` (`extra="forbid"`):** Requires pseudonymous `patient_ref`, `index_date`, optional `latest_source_report_datetime <= index_date`, `horizon_days ∈ {90, 180}`, `interval_level ∈ {80, 90, 95}`, `coverage_mode ∈ {"patient_weighted_marginal", "patient_max_simultaneous"}`, guardrail context flags (`dialysis_status`, `dialysis_initiation_date`, `is_outpatient_index`, `index_in_aki_window`, `extreme_change_flag`, history counts/spans), and `features: ForecastFeatureInput` (67 exact causal features, zero PII allowed).
- **`ForecastResponse`:** Separates observed inputs (`latest_observed_egfr`, `confirmed_persistent_ckd_stage`) from model outputs (`predicted_future_egfr`, `predicted_egfr_change`, `predicted_ckd_g_category` explicitly labeled *derived strictly from predicted future eGFR; NOT a confirmed persistent CKD diagnosis*), includes `forecast_trend` (`worsening`/`stable`/`improving` on provisional bands `±2.5` [`180d`] / `±1.5` [`90d`]), prediction bounds + calibration metadata, `warning_codes`, `limitation_notes`, and mandatory synthetic-only disclaimers.

---

## 5. Residual-Delta Inference Logic & Conformal Uncertainty

1. **Ordered Preprocessing:** `ForecastFeatureInput.to_ordered_dict()` enforces exact `FORECASTING_MODEL_FEATURES` ordering before passing into the frozen `HistGradientBoosting` preprocessor (`SimpleImputer` + `OneHotEncoder`).
2. **Residual-Delta Scoring:** `raw_pred = latest_egfr + delta_hat(X)`, constrained cleanly to `[1.0, 150.0]` (`predictmed.forecasting.baselines.EGFR_MIN_PLAUSIBLE` / `EGFR_MAX_PLAUSIBLE`).
3. **Conformal Prediction Intervals:** Loads frozen training-OOF `conformal_calibrator.json` (never recomputes on test/runtime data) and applies Mondrian stage-band half-width `q_{level, band}` supporting both:
   - `patient_weighted_marginal`: single-visit exchangeable patient marginal coverage (`80%`, `90%`, `95%`).
   - `patient_max_simultaneous`: simultaneous trajectory coverage across repeated outpatient visits.
   - Physiological bounds `[1.0, 150.0]` preserve non-crossing (`lower <= predicted_future_egfr <= upper`) and emit `PREDICTION_INTERVAL_PHYSIOLOGICAL_CLIPPED` whenever boundary clipping triggers.

---

## 6. Guardrails & Warning Codes

| Code | Trigger | Action |
|---|---|---|
| `DIALYSIS_FORECAST_PROHIBITED` | `dialysis_status == 1` or `dialysis_initiation_date <= index_date` | Hard reject (`ForecastGuardrailError`) |
| `NON_OUTPATIENT_INDEX_REJECTED` | `is_outpatient_index == False` | Hard reject (`ForecastGuardrailError`) |
| `FUTURE_FEATURE_TIMESTAMP_LEAKAGE` | `latest_source_report_datetime > index_date` | Hard reject (`ValidationError` / `ForecastGuardrailError`) |
| `INSUFFICIENT_HISTORICAL_OBSERVATIONS` | `obs_count < 2` or `span_days < 60.0` | Hard reject (`ForecastGuardrailError`) |
| `EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL` | `horizon_days == 90` and `latest_egfr >= 60.0` (`G1-G2`) | Forecast + explicit warning |
| `ACTIVE_AKI_WINDOW_INPUT` | `index_in_aki_window == True` | Forecast + explicit warning |
| `PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY` | `aki_history == 1` or `egfr_prior_drop_with_recovery_flag == 1` | Forecast + explicit warning |
| `EXTREME_EGFR_TRAJECTORY_OR_CHANGE` | `extreme_change_flag` or `|delta_pred| > 30` or `|abs_change_last| > 25` | Forecast + explicit warning |
| `UNSUPPORTED_CALIBRATION_STRATUM` | Stratum absent in loaded calibrator | Forecast with `lower=None, upper=None` + warning |

---

## 7. Local CLI Execution & Real Synthetic Example Output

Example input extracted from non-test validation patient `PM-FA780AEC015A` (`latest_observed_egfr = 34.7`, `confirmed_persistent_ckd_stage = "G3b"`, `index_date = 2021-05-22T20:16:00`, stored in `docs/module13/examples/sample_forecast_input.json`):

```bash
# 180-day forecast (primary horizon, 90% prediction interval)
PYTHONPATH=.:src .venv/bin/python -m predictmed.forecasting.cli \
  --input docs/module13/examples/sample_forecast_input.json \
  --horizon 180 --interval 90 \
  --output docs/module13/examples/sample_forecast_output_180d.json

# 90-day forecast (secondary horizon, 90% prediction interval)
PYTHONPATH=.:src .venv/bin/python -m predictmed.forecasting.cli \
  --input docs/module13/examples/sample_forecast_input.json \
  --horizon 90 --interval 90 \
  --output docs/module13/examples/sample_forecast_output_90d.json
```

Actual executed outputs (`sample_forecast_output_180d.json` & `sample_forecast_output_90d.json`):
- **180d:** `predicted_future_egfr = 32.9295` (`predicted_egfr_change = -1.7705`, `forecast_trend = "stable"` within `±2.5`, `predicted_ckd_g_category = "G3b"`), `90%` PI = `[23.8931, 41.9659]` (`width = 18.0728`), `status = "ELIGIBLE"`, `warning_codes = []`.
- **90d:** `predicted_future_egfr = 33.6264` (`predicted_egfr_change = -1.0736`, `forecast_trend = "stable"` within `±1.5`, `predicted_ckd_g_category = "G3b"`), `90%` PI = `[29.0780, 38.1748]` (`width = 9.0968`), `status = "ELIGIBLE"`, `warning_codes = []`.

---

## 8. Files Created, Automated Verification & API Integration Readiness

- **Files Created:**
  - Code: `src/predictmed/forecasting/{schemas.py,registry.py,inference.py,cli.py}`
  - Registry & Examples: `models/module13/step6_packaging/MODULE_13_FORECAST_MODEL_MANIFEST.json`, `docs/module13/examples/{sample_forecast_input.json,sample_forecast_output_180d.json,sample_forecast_output_90d.json}`
  - Tests & Docs: `tests/forecasting/test_step13_6_packaging_and_inference.py`, `docs/module13/MODULE_13_STEP_6_MODEL_PACKAGING_AND_INFERENCE.md`
- **Automated Tests Executed:**
  - `PYTHONPATH=.:src .venv/bin/pytest -v tests/forecasting/`: **20 passed** in `25.80s` (`8` Module 13.2 + `3` Module 13.3 + `2` Module 13.4 + `2` Module 13.5 + `5` Module 13.6 packaging/registry/guardrail/CLI tests).
  - `PYTHONPATH=.:src .venv/bin/pytest -v -m "not integration"`: **113 passed, 7 deselected** (`integration`-marked tests excluded) in `115.20s` across all non-integration API, ML, feature engineering, timeline, Kafka, and forecasting suites.
- **Known Limitations:** Synthetic Dataset `v1.1` only (`NOT_APPROVED_FOR_CLINICAL_USE`); conformal intervals rely on exchangeability with the synthetic training distribution; `90d` `G1-G2` produces wide bounds with modest empirical under-coverage and triggers explicit warning flags.
- **API Integration Readiness:** **Confirmed Ready** — stateless `EgfrForecastingService`, strict Pydantic `ForecastRequest`/`ForecastResponse` contracts, thread-safe checksum-verified `ForecastModelRegistry`, and explicit warning/rejection guardrails can now be wired cleanly into FastAPI endpoints in Module 13.7+.

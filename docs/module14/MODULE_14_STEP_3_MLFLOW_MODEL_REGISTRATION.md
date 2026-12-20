# PredictMed — Module 14.3: Existing Frozen ML Model Registration in MLflow

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Tracking Server:** `http://127.0.0.1:5000` (`predictmed-mlflow:3.18.2`, SQLite backend + MinIO artifact store)  
**Date:** 2026-12-18  
**Milestone:** Provenance-honest registration of frozen Module 11 (`module11-v1.1.0`) and Module 13 (`module13-egfr-v1.1.0`) model artifacts without retraining, recalibrating, altering thresholds, modifying feature contracts, or touching FastAPI runtime serving.

---

## 1. Implementation Summary (Distinct from Verification)

### Code Implemented
- [`src/predictmed/mlops/__init__.py`](../../src/predictmed/mlops/__init__.py): Exports the frozen registration API, constants, and verification helpers.
- [`src/predictmed/mlops/frozen_registration.py`](../../src/predictmed/mlops/frozen_registration.py): Implements:
  - Pre-registration checksum verification (`verify_frozen_artifacts_integrity`) across all Module 11 and Module 13 frozen artifacts, manifests, runtime registries (`ModelRegistry`, `ForecastModelRegistry`), and locked test partitions.
  - Schema-only `ModelSignature` builders derived from `MODEL_FEATURES` (`55` inputs) and `FORECASTING_MODEL_FEATURES` (`67` inputs) without fabricating synthetic `input_example` rows.
  - Thin `mlflow.pyfunc.PythonModel` wrappers (`FrozenModule11PyfuncModel`, `FrozenModule13PyfuncModel`) storing the exact frozen `.joblib` binaries untouched via `artifacts={...}` alongside original configs, calibration/threshold files, feature manifests, saved evaluation reports, and `.svg` visualizations.
  - Idempotent `register_all_frozen_models` execution that checks existing `source_artifact_sha256` and `predictmed_model_version` registry tags before registering to prevent duplicate versions.
- [`tests/mlops/test_frozen_registration.py`](../../tests/mlops/test_frozen_registration.py): Automated verification tests covering artifact inventory completeness, manifest SHA-256 verification, signature column counts, and provenance/naming contracts.

FastAPI serving (`ModelRegistry` and `ForecastModelRegistry`) remains strictly local-file-backed and completely decoupled from MLflow uptime.

---

## 2. Registered Models, Versions, & Experiments

### MLflow Experiments Created
- **Module 11 (`experiment_id=1`):** `PredictMed_Module11_CKD_Risk`
- **Module 13 (`experiment_id=2`):** `PredictMed_Module13_eGFR_Forecasting`

### Registered Models Summary

| Registered Model Name | Version & Alias | Experiment (ID) | Run ID | Model URI | Source Artifact Path | Source Artifact SHA-256 |
|---|---|---|---|---|---|---|
| `predictmed-module11-ckd-risk-90d` | `v1` (`frozen_v1_1`) | `PredictMed_Module11_CKD_Risk` (`1`) | `325a64da29cf4e08897dca1abdcd3eb7` | `models:/m-fab670a5067648f0abd57f69dcff1b9c` | `models/module11/horizon_90d/calibrated_xgboost.joblib` | `8a77bfa1572c3d1fc6be7126bd321152181d1db53012edb447b9d8478f797146` |
| `predictmed-module11-ckd-risk-180d` | `v1` (`frozen_v1_1`) | `PredictMed_Module11_CKD_Risk` (`1`) | `59961468b6924dc4b78911fa65899917` | `models:/m-c71a729d412c4376ab1c72ce1b5c2fdb` | `models/module11/horizon_180d/calibrated_xgboost.joblib` | `f2f1a87a7977d2f85ac05702eb2f92caa3e95264aaad7bb5310d6c1bae227d24` |
| `predictmed-module13-egfr-forecast-90d` | `v1` (`frozen_v1_1`) | `PredictMed_Module13_eGFR_Forecasting` (`2`) | `2805606effa84d67b32989fbd8ccfd77` | `models:/m-e3709ae9ce3f40109a82c9c4f616f14b` | `models/module13/step4_advanced/horizon_90d/hist_gradient_boosting.joblib` | `383fcc8dd386ff0b9c9961a758d10261b3ae93e7c30adf943fe1f42a6812fecd` |
| `predictmed-module13-egfr-forecast-180d` | `v1` (`frozen_v1_1`) | `PredictMed_Module13_eGFR_Forecasting` (`2`) | `499da46f9f524ed6b010df8f2e8a715a` | `models:/m-9a08062769fb4ccea23d55217524fc0a` | `models/module13/step4_advanced/horizon_180d/hist_gradient_boosting.joblib` | `225b0642f3927340c1aabcd7ee03a041799c5122379ad7d980d372913359aa77` |

---

## 3. Historical Provenance & Governance Tags

All experiments, MLflow runs, registered models, and registered model versions carry identical explicit provenance tags clarifying that historical metrics and parameters were backfilled from saved reports rather than recorded during live MLflow training:

- `provenance_origin = "reconstructed_from_saved_reports"`
- `artifact_origin = "backfilled_frozen_artifact"`
- `mlflow_live_tracked = "false"`
- `governance_status = "SYNTHETIC_DATA_VALIDATION_ONLY"`
- `clinical_validation = "NOT_CLINICALLY_VALIDATED"`
- `approved_for_clinical_use = "false"`

Original creation timestamps (`original_created_at` / `original_trained_at_utc` / `original_evaluated_at_utc`) are preserved in run parameters and tags rather than being conflated with the backfill registration timestamp (`registered_at_utc`).

---

## 4. Source Artifact Inventory & SHA-256 Integrity Verification

Before and after MLflow registration, all 20 checksum checks in `verify_frozen_artifacts_integrity()` passed and matched canonical manifests:

### Module 11 Artifacts Registered per Horizon (`module11-v1.1.0`)
- Frozen calibrated model (`pyfunc` artifact + verified hash):
  - `90d`: `models/module11/horizon_90d/calibrated_xgboost.joblib` (`8a77bfa1572c3d1fc6be7126bd321152181d1db53012edb447b9d8478f797146`)
  - `180d`: `models/module11/horizon_180d/calibrated_xgboost.joblib` (`f2f1a87a7977d2f85ac05702eb2f92caa3e95264aaad7bb5310d6c1bae227d24`)
- Base model (`base_model/`): `models/module11/horizon_{90d,180d}/xgboost.joblib` (`74a9aa15...` for 90d, `15d888c1...` for 180d)
- Configs (`configs/`): `training_config.json`, `calibration_config.json`, `thresholds.json` (plus verified SHA-256s matching `MODULE_11_MODEL_MANIFEST.json`)
- Manifests & Reports (`manifests/`, `reports/`): `MODULE_11_MODEL_MANIFEST.json`, `MODULE_11_STEP_1_DATASET_VERIFICATION.json`, `MODULE_11_STEP_2_TRAINING_METRICS.json`, `MODULE_11_STEP_3_CALIBRATION_METRICS.json`, `MODULE_11_STEP_4_FINAL_TEST_METRICS.json`, `MODULE_11_STEP_4_MODEL_COMPARISON.csv`, `MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md`, `MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json`, `MODULE_11_STEP_5_COMPLETE_METRICS.csv`, `MODULE_11_STEP_6_MODEL_PACKAGING_REPORT.md`
- Plots (`plots/`): 12 horizon-relevant `.svg` figures from `docs/plots/` and `docs/plots/module11/` (26 supporting artifacts total per horizon run + `provenance/artifact_inventory.json`).

### Module 13 Artifacts Registered per Horizon (`module13-egfr-v1.1.0`)
- Frozen residual-delta HGB model (`pyfunc` artifact + verified hash):
  - `90d` (`SECONDARY`): `models/module13/step4_advanced/horizon_90d/hist_gradient_boosting.joblib` (`383fcc8dd386ff0b9c9961a758d10261b3ae93e7c30adf943fe1f42a6812fecd`)
  - `180d` (`PRIMARY`): `models/module13/step4_advanced/horizon_180d/hist_gradient_boosting.joblib` (`225b0642f3927340c1aabcd7ee03a041799c5122379ad7d980d372913359aa77`)
- Conformal Uncertainty Calibrator (`pyfunc` artifact + `calibration/`): `models/module13/step5_final_evaluation/horizon_{90d,180d}/conformal_calibrator.json` (`0f9a5aaad...` for 90d, `7b806faa...` for 180d)
- Configs & Metadata (`configs/`, `manifests/`): `feature_manifest.json`, `model_metadata.json`, `hyperparameter_search_results.json`, `evaluation_metadata.json`, `MODULE_13_FORECAST_MODEL_MANIFEST.json`
- Reports & Plots (`reports/`, `plots/`): validation & locked test JSON/CSV/MD reports plus 7 horizon `.svg` figures under `docs/plots/module13/` (23 supporting artifacts total per horizon run + `provenance/artifact_inventory.json`).

### Post-Registration Download Parity & Locked Test Hash Verification
- Downloaded `models:/<registered_model_name>@frozen_v1_1` for all four registered models from MinIO via MLflow tracking server; extracted `.joblib` files matched disk SHA-256 checksums **byte-for-byte** (`sha256_match: true` for all 4).
- Verified all four locked `test.parquet` partition SHA-256 checksums before and after registration:
  - Module 11 `90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - Module 11 `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - Module 13 `180d`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - Module 13 `90d`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

---

## 5. Reconstructed Historical Metrics & Parameters (Strictly from Saved Reports)

Validation and CV metrics (`cv.*`, `val.*`) are stored separately from locked test metrics (`locked_test.*`). Zero metrics were recomputed from raw test data.

### Module 11 — Logged Metrics (`28` metrics & `34` parameters per run)
Selected params preserved verbatim: `xgb_n_estimators=250`, `xgb_max_depth=6`, `xgb_learning_rate=0.03`, `xgb_subsample=0.8`, `xgb_colsample_bytree=0.7`, `xgb_min_child_weight=15`, `xgb_reg_lambda=10.0`, `calibration_method="platt"`, `feature_count=55`.

| Horizon | `cv.pr_auc_mean` | `val.pr_auc` | `val.roc_auc` | `val.cal_brier` / `val.cal_ece` | `locked_test.pr_auc` | `locked_test.roc_auc` | `locked_test.brier_score` / `locked_test.ece` | `locked_test.max_f1` | `locked_test.screening_recall` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **90d** | `0.547384` | `0.573782` | `0.968875` | `0.020090` / `0.003602` | `0.550309` | `0.971025` | `0.017558` / `0.004322` | `0.542936` | `0.789809` |
| **180d** | `0.803011` | `0.816260` | `0.966129` | `0.044958` / `0.008096` | `0.792988` | `0.967626` | `0.040430` / `0.010308` | `0.726631` | `0.783486` |

### Module 13 — Logged Metrics (`28` metrics & `40` parameters per run)
Selected params preserved verbatim: `hgb_target_mode="residual_delta"`, `hgb_loss="absolute_error"`, `hgb_learning_rate=0.05`, `hgb_max_iter=300`, `hgb_max_leaf_nodes=31`, `hgb_min_samples_leaf=20`, `hgb_l2_regularization=1.0`, `conformal_strategy="mondrian_patient_weighted_marginal"`, `feature_count=67`.

| Horizon (Role) | `cv.mae_patient_balanced` | `val.mae_patient_balanced` | `val.rmse_patient_balanced` | `locked_test.mae_patient_balanced` | `locked_test.rmse_patient_balanced` | `locked_test.r2_patient_balanced` | `locked_test.interval_80_coverage_pat_bal` | `locked_test.interval_90_coverage_pat_bal` | `locked_test.interval_95_coverage_pat_bal` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **90d (SECONDARY)** | `1.5511` | `1.5507` | `2.6474` | `1.5925` | `3.0625` | `0.9713` | `0.8059` | `0.9083` | `0.9566` |
| **180d (PRIMARY)** | `2.7493` | `2.7528` | `4.7321` | `2.7011` | `4.6691` | `0.9800` | `0.8144` | `0.9124` | `0.9589` |

---

## 6. Verification & Regression Test Results

1. **Idempotency Verification:** Re-running `register_all_frozen_models` detected existing `source_artifact_sha256` and `predictmed_model_version` tags and returned `action="already_registered"` (`version="1"`) for all four models without creating duplicate versions.
2. **Existing Registry Isolation Verification:** `ModelRegistry.ensure_loaded()` (`module11-v1.1.0`) and `ForecastModelRegistry.ensure_loaded()` (`module13-egfr-v1.1.0`) both loaded cleanly before and after MLflow registration.
3. **Focused Regression Test Suite:**
   `python -m pytest -q tests/mlops/test_frozen_registration.py tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/ml/test_step11_6_inference_and_packaging.py tests/forecasting/test_step13_6_packaging_and_inference.py`
   - Result: **`28 passed, 1 warning`** in `50.10s`.
4. **Server Health After Registration:** `predictmed-mlflow` container remained `healthy` with `restart=0` (`1.826GiB / 2GiB` RAM).

---

## 7. Known Limitations & Next Steps

- **Synthetic Evaluation Scope:** Registered models carry `SYNTHETIC_DATA_VALIDATION_ONLY` and `NOT_CLINICALLY_VALIDATED`; metrics reflect synthetic Dataset v1.1 only.
- **No `input_example` Included:** Model signatures were derived deterministically from the 55-feature and 67-feature schemas without inventing synthetic input rows (`mlflow.pyfunc.log_model` logged an expected informational warning about omitting `input_example`).
- **Offline Backfill vs Live Tracking:** Existing v1.1 artifacts are recorded as backfilled frozen records (`mlflow_live_tracked=false`); live training pipeline instrumentation is deferred to **Module 14.4**, followed by autonomous feature-selection agent tracking in **Module 14.5**.

# PredictMed — Module 14.4: Live MLflow Experiment Tracking Integration

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Tracking Server:** `http://127.0.0.1:5000` (`predictmed-mlflow:3.18.2`, SQLite backend + MinIO artifact store)  
**Date:** 2026-12-18  
**Milestone:** Reusable, fail-open MLflow experiment tracking instrumentation for future Module 11 and Module 13 training/calibration/evaluation runs, verified via synthetic toy smoke tests without retraining or mutating frozen models.

---

## 1. Tracking Helper Architecture

### Modules Added
- [`src/predictmed/mlops/tracking.py`](../../src/predictmed/mlops/tracking.py): Core MLflow live-tracking abstraction:
  - **Lazy, non-invasive resolution (`resolve_tracking_config`):** Tracking remains disabled by default when `track_mlflow=None` and neither `MLFLOW_TRACKING_URI` nor `PREDICTMED_MLFLOW_ENABLED=true` is configured, keeping offline runs and unit tests zero-side-effect. Explicit `enabled=False` always disables tracking.
  - **Fast TCP fail-open probe (`_is_http_endpoint_reachable`):** Checks `http(s)` server reachability before calling MLflow APIs (default timeout `2.0s`) and wraps every `MlflowClient` / `mlflow` call in `_safe_call` so an unreachable or failing tracking server degrades cleanly to no-op (`available=False`, `degraded_reason` recorded) without raising or blocking pipeline outputs.
  - **Parent & nested child run lifecycle (`MlflowTracker.start_run` / `TrackingRunHandle`):** Supports `log_params`, `log_metrics`, `set_tags`, `log_artifact`, and `log_dict_artifact` with automatic parameter serialization/truncation (`<=500` chars) and non-finite NaN/Inf filtering.
  - **Provenance & leakage safeguards (`build_live_run_tags`, `validate_metric_names`):**
    - Restricts live runs to `PROVENANCE_LIVE_TRAINING = "live_training_run"` or `PROVENANCE_LIVE_EVALUATION = "live_evaluation_run"` alongside `governance_status = "synthetic_data_validation_only"`, `mlflow_live_tracked = "true"`, `clinical_validation = "NOT_CLINICALLY_VALIDATED"`, `approved_for_clinical_use = "false"`, `feature_contract_count`, and `feature_contract_sha256`.
    - Forbids `reconstructed_from_saved_reports` on live runs.
    - Blocks `locked_test.*` / `test.*` metric names whenever `allow_locked_test=False` (training, tuning, calibration, and threshold selection) so locked test metrics cannot leak into tuning decisions.
- [`src/predictmed/mlops/pipeline_tracking.py`](../../src/predictmed/mlops/pipeline_tracking.py): Shared pipeline adapters separating horizon-specific live experiment names from frozen Model Registry entries:
  - Module 11 experiments: `PredictMed_Module11_CKD_Risk_90d`, `PredictMed_Module11_CKD_Risk_180d`
  - Module 13 experiments: `PredictMed_Module13_eGFR_Forecast_90d`, `PredictMed_Module13_eGFR_Forecast_180d`
  - Artifacts are logged strictly as run-scoped artifacts (`candidate_model/`, `calibrated_model/`, `configs/`, `calibration/`, `reports/`, `plots/`) — existing frozen Model Registry entries (`predictmed-module11-ckd-risk-{90d,180d}`, `predictmed-module13-egfr-forecast-{90d,180d}` at `v1`) are never overwritten.

---

## 2. Module 11 Instrumentation

Added backward-compatible keyword options (`track_mlflow: bool | None = None`, `mlflow_tracking_uri: str | None = None`, `mlflow_experiment_name: str | None = None`) without changing existing default outputs or serving behavior:

- [`src/predictmed/ml/training.py`](../../src/predictmed/ml/training.py) (`train_and_validate_horizon`, `run_step11_2_training` -> `track_module11_training`):
  - Logs parent run (`live_train_module11_{horizon}d`) with CV strategy, seed, split counts, 55-feature contract SHA-256, selected model metrics (`cv.*`, `val.*`), and `training_config.json`.
  - Logs nested child runs per model (`logistic_regression`, `random_forest`, `xgboost`) with class/scale weights, `hp_*` best hyperparameters, per-trial `cv_trial.pr_auc_mean` / `cv_trial.pr_auc_std` series, `val.*` metrics, run-scoped `.joblib` artifact, and `*_top_features.json`.
- [`src/predictmed/ml/calibration.py`](../../src/predictmed/ml/calibration.py) (`calibrate_and_select_horizon`, `run_step11_3_calibration_and_thresholds` -> `track_module11_calibration`):
  - Logs parent run (`live_calibration_thresholds_{horizon}d`) with calibration fit strategy, `calibration_config.json`, `thresholds.json`, and reliability/probability-distribution `.svg` plots.
  - Logs nested child runs per model with raw vs selected calibrated validation metrics (`val.raw_brier`, `val.raw_ece`, `val.cal_brier`, `val.cal_ece`, `val.cal_pr_auc`), `max_f1` & `high_sensitivity_screening` thresholds and validation metrics, and calibrated `.joblib` artifact.
- [`src/predictmed/ml/evaluation.py`](../../src/predictmed/ml/evaluation.py) (`evaluate_locked_test_horizon`, `run_step11_4_final_test_evaluation` -> `track_module11_evaluation`):
  - Logs evaluation runs with `provenance_origin="live_evaluation_run"` and `allow_locked_test=True`, recording locked test partition SHA-256, `locked_test.*` metrics, evaluation `.svg` plots, and full evaluation JSON reports.

---

## 3. Module 13 Instrumentation

Added equivalent optional tracking hooks (`track_mlflow`, `mlflow_tracking_uri`, `mlflow_experiment_name`):

- [`src/predictmed/forecasting/train_baselines.py`](../../src/predictmed/forecasting/train_baselines.py) (`train_and_evaluate_baseline_horizon`, `run_step13_3_baseline_training` -> `track_module13_training`):
  - Tracks `90d` and `180d` separately, logging `model_metadata.json`, `feature_manifest.json`, `validation_evaluation_report.json`, baseline `.svg` plots, and nested child runs per baseline model (`model_type`, `target_mode`, `sample_weight_mode`, hyperparameters, `GroupKFold` `cv.mae_patient_balanced`, `val.*` metrics, and `.joblib` artifact).
- [`src/predictmed/forecasting/train_advanced.py`](../../src/predictmed/forecasting/train_advanced.py) (`train_and_evaluate_advanced_horizon`, `run_step13_4_advanced_training` -> `track_module13_training`):
  - Logs parent + nested child runs for `random_forest`, `hist_gradient_boosting`, and `xgboost` including residual-delta `target_mode`, hyperparameters, `cv.mae_patient_balanced`, `val.*` patient-balanced/visit-weighted regression & direction metrics, `val.train_val_mae_gap`, `hyperparameter_search_results.json`, validation report, `.joblib` artifacts, and `.svg` plots.
- [`src/predictmed/forecasting/final_evaluation.py`](../../src/predictmed/forecasting/final_evaluation.py) (`run_locked_test_evaluation_horizon`, `run_step13_5_final_evaluation` -> `track_module13_evaluation`):
  - Logs `provenance_origin="live_evaluation_run"` (`allow_locked_test=True`), recording conformal uncertainty metadata (`conformal_strategy`, `conformal_oof_examples`, `conformal_oof_patients`), `conformal_calibrator.json`, `evaluation_metadata.json`, `locked_test_evaluation_report.json`, `locked_test.*` point-forecast and 80%/90%/95% coverage metrics, and test `.svg` plots.

---

## 4. Logged Metadata & Provenance Summary

| Field / Safeguard | Live Training (`training.py`, `calibration.py`, `train_baselines.py`, `train_advanced.py`) | Live Evaluation (`evaluation.py`, `final_evaluation.py`) |
|---|---|---|
| `provenance_origin` | `live_training_run` | `live_evaluation_run` |
| `artifact_origin` | `live_pipeline_output` | `live_pipeline_output` |
| `mlflow_live_tracked` | `true` | `true` |
| `governance_status` | `synthetic_data_validation_only` | `synthetic_data_validation_only` |
| `feature_contract_count` | `55` (M11) / `67` (M13) | `55` (M11) / `67` (M13) |
| `locked_test.*` / `test.*` guard | Blocked (`ValueError` if attempted) | Allowed (`allow_locked_test=True`) |
| Frozen Model Registry Impact | Zero writes; frozen `v1` unchanged | Zero writes; frozen `v1` unchanged |

---

## 5. Verification Results (No Full Model Retraining Performed)

### Offline Unit & Safeguard Suite (`tests/mlops/test_live_tracking.py`)
Executed `python -m pytest -v tests/mlops/test_live_tracking.py` -> **`4 passed` in `30.09s`**:
- `test_resolve_tracking_config_precedence`: verified default-disabled behavior and explicit env/arg precedence.
- `test_provenance_tags_and_experiment_separation`: verified 90d vs 180d experiment isolation, live provenance tags, and rejection of `reconstructed_from_saved_reports` on live runs.
- `test_locked_test_metric_guard_prevents_tuning_leakage`: verified `ValueError` enforcement when `locked_test.*` / `test.*` metrics are passed with `allow_locked_test=False`.
- `test_graceful_fallback_when_tracking_server_unavailable`: verified fail-open behavior against dead port `http://127.0.0.1:59999` for `MlflowTracker`, `track_module11_training`, `track_module11_calibration`, and `track_module13_training` using a synthetic `DummyClassifier` toy artifact.

### Isolated Live Smoke Test Against `http://127.0.0.1:5000`
Executed synthetic toy estimator (`DummyClassifier` + `DummyRegressor`) tracking into temporary isolated experiments (`exp_id=3`, `exp_id=4`):
- Verified parent + nested child run creation (`mlflow.parentRunId` linkage verified):
  - M11 training parent `93d2dcd9b54e42049c0dbaab33f1c3e0` -> child `d397090b55594d38addc0987c0067a6d`
  - M11 calibration parent `690e282635524a13a803e65778a8c3bf` -> child `13520253c2884d49ac9a52879d97e09e`
  - M13 advanced parent `4247dd36f27e41bd8df3307850ad9740` -> child `df4ddfeaf2a44b74b48082fc99e9ef18`
- Verified parameter logging, metric logging, provenance tags (`live_training_run`, `synthetic_data_validation_only`), and artifact download parity for `candidate_model/toy_dummy_clf.joblib` and `candidate_model/toy_dummy_reg.joblib`.
- Verified all four frozen Model Registry versions remained untouched at `["1"]` and all `20` disk/manifest integrity checks passed.
- Cleaned up temporary smoke experiments cleanly via `mlflow gc --experiment-ids 3,4`; confirmed active experiments returned strictly to `[('2', 'PredictMed_Module13_eGFR_Forecasting'), ('1', 'PredictMed_Module11_CKD_Risk'), ('0', 'Default')]`.

### Regression & Preservation Verification
- Executed `python -m pytest -q tests/mlops tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/ml/test_step11_2_training.py tests/ml/test_step11_3_calibration_thresholds.py tests/ml/test_step11_6_inference_and_packaging.py tests/forecasting/test_step13_3_baselines.py tests/forecasting/test_step13_4_advanced.py tests/forecasting/test_step13_6_packaging_and_inference.py` -> **`46 passed, 1 warning`** in `53.20s`.
- Verified all four locked `test.parquet` SHA-256 hashes unchanged:
  - Module 11 `90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - Module 11 `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - Module 13 `180d`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - Module 13 `90d`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

---

## 6. Remaining Work for Step 14.5

- Define and integrate the **Autonomous Feature-Selection Agent MLflow tracking contract** (parent agent-session run + nested child runs per candidate feature subset logging `subset_feature_count`, `feature_list_sha256`, leakage-audit pass/fail flags, grouped CV selection metrics without touching locked test sets, and selection/rejection decision tags).

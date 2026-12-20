# PredictMed — Module 17, Step 1: Candidate-Based ML Experiment Evaluation Pipeline

**Module:** Module 17.1 — Candidate-Based ML Experiment Evaluation Pipeline  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Governance Status:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. Architecture Overview

Module 17.1 connects Module 15's autonomous candidate feature subsets and Module 16's durable orchestration & human-review records with a strictly approval-gated experimental evaluation pipeline under `src/predictmed/agents/experiments/`.

Frozen Module 11 (`module11-v1.1.0`) and Module 13 (`module13-egfr-v1.1.0`) model artifacts, thresholds, calibration pipelines, serving registries, and production aliases are never modified, overwritten, or accessed for retraining.

### 1.1 Implemented Modules

| File | Responsibility |
|---|---|
| `src/predictmed/agents/experiments/schemas.py` | Typed `CandidateExperimentRunRequest`, `ApprovalAuthorizationProvenance`, `ModelRunMetricsBundle`, `CandidateExperimentResult`, `ExperimentListResponse`, and `ExperimentDecision`. |
| `src/predictmed/agents/experiments/approval_gate.py` | Fail-closed `authorize_candidate_experiment()` (`ApprovalGateError`) enforcing all 7 human-approval, hash, leakage, contract, and non-rejection gates. |
| `src/predictmed/agents/experiments/runner.py` | `CandidateExperimentRunner` executing matched baseline vs experimental evaluations reusing existing Module 11 (`XGBClassifier`, `evaluate_probabilities`) and Module 13 (`HistGradientBoostingRegressor`, residual-delta, `compute_regression_metrics`, `uncertainty` conformal OOF intervals) utilities. |
| `src/predictmed/agents/experiments/store.py` | `ExperimentStore`, `JsonFileExperimentStore` (atomic JSON under `data/orchestration/experiments/`), `InMemoryExperimentStore`, and `build_experiment_store()`. |
| `src/predictmed/agents/experiments/service.py` | `CandidateExperimentService` coordinating authorization, baseline vs candidate execution, persistence, and MLflow logging without registering serving models or aliases. |
| `src/predictmed/api/routers/experiments.py` | FastAPI endpoints mounted under `/api/v1/agents/experiments` in `src/predictmed/api/app.py`. |

---

## 2. Approval-Gate Requirements

Before any experimental training executes, `authorize_candidate_experiment()` enforces:

1. **Workflow Status Check:** Workflow must not be in terminal `FAILED` or `CANCELLED` states and must have a passed `DataValidationResult`.
2. **Candidate Existence:** Candidate record must exist on the workflow and match `request.candidate_id`.
3. **Module, Horizon & Contract Compatibility:** Optional `target_module` (`module11` / `module13`) and `target_horizon_days` (`90` / `180`) must match the workflow; `task_type` must match module; all selected candidate features must belong to frozen `MODEL_FEATURES` (55f) or `FORECASTING_MODEL_FEATURES` (67f).
4. **Feature-Subset Hash Verification:** Recomputes `compute_feature_subset_sha256(selected_features)` to detect corruption and verifies `expected_feature_subset_sha256` if provided (`409` on mismatch).
5. **Leakage Audit Check:** `leakage_audit.passed` must be `True` with zero `flagged_features` and zero forbidden future features.
6. **Validation & Non-Rejection:** Candidate must contain recorded CV/validation evaluation metrics and must not have `CandidateStatus.REJECTED` or `review_status="REJECTED"`.
7. **Explicit Human Authorization:** `human_review.review_status` must equal `"APPROVED_FOR_EXPERIMENT"`, candidate status must be `APPROVED_FOR_EXPERIMENT` (or `FINAL_EVALUATION_PENDING`), and a non-empty `reviewer_id` must be recorded (`403` otherwise). A workflow merely in `HUMAN_REVIEW_PENDING` or `REVIEW_ACKNOWLEDGED_PENDING_APPROVAL` is rejected.

---

## 3. Execution Workflow, Metrics & Decision Rules

After authorization passes, `CandidateExperimentRunner.run()` re-validates inputs via `validate_workflow_inputs()` (confirming manifests, partition SHA-256 checksums, zero locked-test rows, and exact zero `patient_id` overlap) and runs **matched baseline vs candidate-subset benchmarks** on identical patient-grouped splits:

- **Module 11 (`classification`, `90d` / `180d`, `XGBClassifier`):**
  - Reuses frozen Module 11 hyperparameters (`n_estimators=250, max_depth=6, learning_rate=0.03, subsample=0.8, colsample_bytree=0.7, min_child_weight=15, reg_lambda=10.0`) with `StratifiedGroupKFold` (`group=patient_id`) and `scale_pos_weight = n_neg / n_pos`.
  - Records CV and validation `pr_auc`, `roc_auc`, `brier_score`, and `ece` via `predictmed.ml.metrics.evaluate_probabilities()`.
  - Decision criterion (`CLASSIFICATION_PR_AUC_COMPARABILITY_BAND = 0.002`): `EXPERIMENT_BETTER`, `EXPERIMENT_COMPARABLE`, `BASELINE_BETTER`, `INSUFFICIENT_EVIDENCE`, or `EXPERIMENT_FAILED`.
- **Module 13 (`regression`, `90d` / `180d`, `HistGradientBoostingRegressor`):**
  - Reuses frozen Module 13 hyperparameters (`loss="absolute_error", learning_rate=0.05, max_iter=300, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=1.0`), `GroupKFold` (`group=patient_id`), `patient_balanced` sample weights, and persistence-anchored `residual_delta` mode when `latest_egfr` is included in the candidate subset (explicitly emitting a warning and falling back to direct fitting if `latest_egfr` was pruned).
  - Records CV and validation `mae_patient_balanced`, `rmse_patient_balanced`, `r2_patient_balanced`, `mae_visit_weighted`, `rmse_visit_weighted`, `median_abs_error`, `p95_abs_error`, plus leak-free training-OOF conformal 90% prediction interval coverage (`coverage_patient_balanced`, `coverage_visit_weighted`, `mean_width_egfr`).
  - Decision criterion (`REGRESSION_MAE_COMPARABILITY_BAND = 0.02`): `EXPERIMENT_BETTER`, `EXPERIMENT_COMPARABLE`, `BASELINE_BETTER`, `INSUFFICIENT_EVIDENCE`, or `EXPERIMENT_FAILED`.

Every `CandidateExperimentResult` enforces `auto_approved = False` and `auto_registered_for_serving = False`.

---

## 4. MLflow Records & FastAPI Endpoints

### 4.1 MLflow Experiment Integration
- Uses existing server experiments (`PredictMed_Module11_CKD_Risk` for Module 11; `PredictMed_Module13_eGFR_Forecasting` for Module 13) without modifying any of the 14 canonical runs in `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`).
- Creates an experimental parent run (`exp_eval_<experiment_id>_<module>_<horizon>d`) with nested `baseline_full` and `candidate_experimental` child runs tagged with `experiment_id`, `workflow_id`, `candidate_id`, `approval_record_id`, `reviewer_id`, `feature_subset_sha256`, `dataset_manifest_sha256`, `split_manifest_sha256`, `experimental_only="true"`, `serving_model_registered="false"`, `auto_promotion="DISABLED"`, and `SYNTHETIC_DATA_VALIDATION_ONLY`.

### 4.2 FastAPI Routes (`src/predictmed/api/routers/experiments.py`)
- `POST /api/v1/agents/experiments/run` (`200`, `403` approval/rejection/leakage gate, `404` missing workflow/candidate, `409` duplicate `experiment_id` or hash/module/horizon mismatch, `503` persistent storage error).
- `GET /api/v1/agents/experiments` (paginated `ExperimentListResponse` with optional `workflow_id` filter).
- `GET /api/v1/agents/experiments/{experiment_id}` (`200`, `404`, `503`).

---

## 5. Verification & Integrity Results

### 5.1 Focused Module 17.1 Pipeline & API Tests
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -v tests/agents/test_candidate_experiment_pipeline.py tests/api/test_agent_experiments_api.py`
- **Result:** **`4 passed, 1 warning in 36.70s`** (Starlette `TestClient` `httpx` deprecation warning only; 0 failed, 0 skipped).

### 5.2 Broad Non-Integration Regression Suite (`agents`, `mlops`, `api`)
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -q tests/agents tests/mlops/test_feature_selection_contract.py tests/mlops/test_live_tracking.py tests/api --ignore=tests/api/test_iceberg_integration.py`
- **Result:** **`54 passed, 1 warning in 113.72s (0:01:53)`** (`tests/api/test_iceberg_integration.py` excluded as live-Iceberg integration suite; 0 failed, 0 skipped).

### 5.3 Locked Test SHA-256 & Frozen MLflow Verification
- `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ED86A78A2703146CAF112D281FE8E6321D6F71BEF27B49096234E6C704FD2F` (unchanged)
- `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `B7EEA1EF34A6A181A08825208FF33AD625EDBD38A95F97A78CF1E1DBF44B6FF4` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `D13D1423011999D51C7C2AA78174CB629C4C86DC91B75A02D4AAE163613A8340` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886C678CEFF1C3B6893A02AFA14BB1EF599C007EAB60DB7B637C3B293D3C8385` (unchanged)
- MLflow Experiment 3 (`PredictMed_Autonomous_Feature_Selection`): **14** canonical Module 15.2 runs untouched.
- Frozen registered models (`predictmed-module11-ckd-risk-90d`, `predictmed-module11-ckd-risk-180d`, `predictmed-module13-egfr-forecast-90d`, `predictmed-module13-egfr-forecast-180d`): all untouched at version `1` with `frozen_v1_1` alias.

---

## 6. Known Limitations

1. **Synthetic Evaluation Scope Only:** Automated validation executed bounded experiments on isolated synthetic panels (`use_frozen_model_hyperparams=False` for fast unit verification); running against full Dataset v1.1 train/validation parquets still yields `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.
2. **No Automatic Probability Calibration Refitting (Module 11):** Module 17.1 compares raw validation `pr_auc`, `roc_auc`, `brier_score`, and `ece` on matched `XGBClassifier` fits rather than altering Module 11 frozen Platt calibrators or thresholds.
3. **No PostgreSQL / No Serving Registration:** Durable JSON files store experiment comparisons locally; experimental runs never register models or production aliases in MLflow Model Registry.

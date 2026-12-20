# PredictMed — Module 14.5: Autonomous Feature Selection MLflow Experiment Contract

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Tracking Server:** `http://127.0.0.1:5000` (`predictmed-mlflow:3.18.2`, SQLite backend + MinIO artifact store)  
**Canonical Experiment:** `PredictMed_Autonomous_Feature_Selection` (`experiment_id=3`)  
**Date:** 2026-12-18  
**Milestone:** Typed MLflow experiment contract, schemas, safety gates, and human approval workflow preparing **Module 15 (Autonomous Feature-Selection Agent)**. The agent itself is intentionally not implemented in this step.

---

## 1. Contract Architecture

[`src/predictmed/mlops/feature_selection_contract.py`](../../src/predictmed/mlops/feature_selection_contract.py) builds directly on [`src/predictmed/mlops/tracking.py`](../../src/predictmed/mlops/tracking.py) (`MlflowTracker`, `TrackingRunHandle`, `build_live_run_tags`, `PROVENANCE_FEATURE_SELECTION`, `PROVENANCE_LIVE_EVALUATION`) without duplicating MLflow connection, fail-open, or artifact logging logic.

- **Contract Schema Version:** `CONTRACT_SCHEMA_VERSION = "1.0.0"`
- **Dedicated MLflow Experiment:** `PredictMed_Autonomous_Feature_Selection` (verified created at `experiment_id="3"` with governance tag `SYNTHETIC_DATA_VALIDATION_ONLY`).
- **Frozen Contract Reference Integrity:** Validates `WorkflowSessionConfig.base_feature_contract_sha256` against live canonical `MODEL_FEATURES` (Module 11, 55 features) and `FORECASTING_MODEL_FEATURES` (Module 13, 67 features) via `compute_frozen_contract_sha256()`.

---

## 2. Typed Candidate & Workflow Schemas

All models use Pydantic `ConfigDict(extra="forbid")` with fail-closed validation:

### `WorkflowSessionConfig` (Parent Workflow Run)
- Identifiers & Target: `workflow_id`, `target_module` (`"module11"` | `"module13"`), `target_horizon_days` (`90` | `180`), `model_family`, `task_type` (`"classification"` | `"regression"`, enforced against `target_module`).
- Provenance & Contract: `feature_contract_version`, `base_feature_contract_sha256` (checksum verified), `dataset_version`, `split_manifest_sha256`.
- Validation Protocol: `cv_strategy`, `group_column` (literal `"patient_id"`), `selection_split` (blocks `test` / `locked_test` / `holdout_test`), `search_strategy`, `max_candidates`.
- Governance: `governance_status = "SYNTHETIC_DATA_VALIDATION_ONLY"`.

### `CandidateFeatureSetMetadata` (Child Candidate Run)
- Identity & Subset Hash: `candidate_id`, `candidate_version`, `selected_features` (non-empty, deduplicated), `feature_count` (`== len(selected_features)`), `feature_subset_sha256` (verified via deterministic order-invariant `compute_feature_subset_sha256`), `excluded_features` (`{feature: reason}` disjoint from `selected_features`), `selection_method`.
- Diagnostic Assessments (optional; never fabricated):
  - `CorrelationRedundancySummary`: `max_abs_correlation`, `mean_abs_correlation`, `redundant_pairs_removed`, `correlation_threshold`.
  - `MissingnessAssessment`: `max_missing_rate_pct`, `mean_missing_rate_pct`, `features_exceeding_threshold`, `missingness_threshold_pct`.
  - `FeatureStabilitySummary`: `cv_folds_evaluated`, `mean_jaccard_similarity`, `min_bootstrap_selection_freq`.
- Leakage & Split Verification:
  - `LeakageAuditResult`: `passed`, `checked_against_index_cutoff`, `checked_against_patient_overlap`, `checked_against_locked_test`, `flagged_features`, `audit_notes` (`passed=True` enforces all 3 checks `True` and `0` flagged features).
  - `PatientGroupedValidationConfig`: `cv_strategy`, `n_splits`, `group_column="patient_id"`, `patient_overlap_count == 0` enforced.

---

## 3. MLflow Run Hierarchy, Metadata & Metrics Structure

```
PredictMed_Autonomous_Feature_Selection
├── Parent Run: fs_workflow_<workflow_id>_<target_module>_<horizon>d
│   ├── Tags: provenance_origin=autonomous_feature_selection_run, governance_status=SYNTHETIC_DATA_VALIDATION_ONLY, locked_test_access=FORBIDDEN, auto_promotion=DISABLED
│   ├── Params: workflow_id, target_module, model_family, task_type, base_feature_contract_sha256, cv_strategy, group_column, selection_split, search_strategy
│   └── Artifact: contract/workflow_config.json
│   │
│   └── Nested Child Run (per candidate): cand_<candidate_id>_<candidate_version>
│       ├── Tags: mlflow.parentRunId, candidate_id, feature_subset_sha256, leakage_audit_passed, approval_status, reviewer_decision
│       ├── Params: feature_count, excluded_feature_count, selection_method, cv_n_splits, patient_overlap_count, optional diagnostics
│       ├── Metrics (task-gated): cv.<metric>, val.<metric>  (locked_test.* forbidden)
│       └── Artifacts: candidate/selected_features.json, candidate/excluded_features.json, governance/leakage_audit.json, governance/approval_state.json
│
└── Separate Authorized Evaluation Run (human gate required): authorized_final_eval_<candidate_id>
    ├── Trigger: authorize_and_log_final_evaluation(..., authorized_final_eval=True) only when status == FINAL_EVALUATION_PENDING
    ├── Tags: provenance_origin=live_evaluation_run, authorized_by_reviewer
    └── Metrics: locked_test.<metric>
```

### Task-Scoped Evaluation Metric Isolation (`CandidateEvaluationMetrics`)
- **Classification (`module11`):** permits `pr_auc`, `roc_auc`, `brier_score`, `ece`, `calibration_error`, `f1`, `precision`, `recall`, `specificity`, `log_loss`.
- **Regression (`module13`):** permits `mae`, `mae_patient_balanced`, `mae_visit_weighted`, `rmse`, `rmse_patient_balanced`, `rmse_visit_weighted`, `r2`, `r2_patient_balanced`, `r2_visit_weighted`, `median_abs_error`, `p95_abs_error`, `bias_patient_balanced`, `dir_accuracy_patient_balanced`, `dir_macro_f1`, `worsen_recall`.
- Logging cross-task metrics raises `ValidationError`. Logging `locked_test_metrics` inside `log_candidate()` or before `FINAL_EVALUATION_PENDING` raises an error.

---

## 4. Human-in-the-Loop Approval Workflow

Implemented via `CandidateStatus`, `ALLOWED_STATUS_TRANSITIONS`, `ApprovalDecisionRecord`, and `transition_approval_status()` / `record_approval_update()`:

| Status | Allowed Next States | Required Gates / Invariants |
|---|---|---|
| `GENERATED` | `VALIDATION_PENDING`, `REJECTED` | Initial state produced by selection workflow (`auto_promoted_to_serving=False`) |
| `VALIDATION_PENDING` | `VALIDATED`, `REJECTED` | Queued for grouped validation & leakage audit |
| `VALIDATED` | `APPROVED_FOR_EXPERIMENT`, `REJECTED` | Requires `leakage_audit.passed == True` and `patient_overlap_count == 0` |
| `APPROVED_FOR_EXPERIMENT` | `FINAL_EVALUATION_PENDING`, `REJECTED` | Human approval recorded (`reviewer_decision`, `decision_timestamp_utc`, `approval_reason`, `candidate_version`, `reviewer_id`) |
| `FINAL_EVALUATION_PENDING` | `REJECTED` | Required gate before `authorize_and_log_final_evaluation(..., authorized_final_eval=True)` |
| `REJECTED` | *(terminal)* | Candidate permanently excluded from progression |

Updated review states persist back onto the child MLflow run's tags via `record_approval_update(..., candidate_run_id=...)`.

---

## 5. Safety Guarantees Implemented

1. **Frozen Contract & Serving Protection:** Module 11 (`55` features) and Module 13 (`67` features) frozen contracts and registered production models (`predictmed-module11-*`, `predictmed-module13-*` at `v1`) remain untouched; `auto_promoted_to_serving` is fixed to `False`.
2. **Future/Post-Index Feature Blocking:** `FORBIDDEN_FUTURE_FEATURE_PATTERNS` automatically blocks candidate subsets containing `target_*`, `future_*`, `post_index_*`, `outcome_*`, `label`, `dialysis_date`, `censored_*`, or `lost_to_followup`.
3. **Patient-Grouped CV Enforcement:** `PatientGroupedValidationConfig` requires `group_column="patient_id"` and `patient_overlap_count == 0`.
4. **Locked Test Isolation:** `WorkflowSessionConfig.selection_split` blocks `test` / `locked_test`; `log_candidate()` and `MlflowTracker.start_run(..., allow_locked_test=False)` forbid `locked_test.*` metrics; final evaluation requires explicit `authorized_final_eval=True` and `FINAL_EVALUATION_PENDING`.
5. **Graceful Offline Fallback:** `MlflowTracker` fails open when MLflow is stopped/unreachable while keeping all validation & state transitions functional.

---

## 6. Verification & Test Results

### Unit & Contract Safeguard Suite (`tests/mlops/test_feature_selection_contract.py`)
Executed `python -m pytest -v tests/mlops/test_feature_selection_contract.py` -> **`5 passed` in `34.58s`**:
- `test_frozen_contracts_preserved_and_subset_hash_consistent`: verified 55f / 67f contracts, order-invariant subset SHA-256 consistency, and duplicate rejection.
- `test_workflow_locked_test_and_contract_hash_safeguards`: verified rejection of `selection_split="locked_test"` and mismatched frozen contract SHA-256.
- `test_leakage_future_feature_and_task_metric_guards`: verified future/post-index pattern detection, classification vs regression metric gating, and `patient_overlap_count=0` enforcement.
- `test_human_approval_state_transitions_and_final_eval_gating`: verified valid/invalid status transitions, leakage-audit gate on `VALIDATED`, and `PermissionError` / `ValueError` gates on `authorize_and_log_final_evaluation`.
- `test_offline_fallback_when_tracking_server_unavailable`: verified clean no-op behavior on unreachable port `59999`.

### Isolated Live MLflow Contract Smoke Test (`http://127.0.0.1:5000`)
- Verified parent workflow run (`fs_workflow_wf-smoke-72c689_module11_90d`) + nested candidate child run (`cand_cand-smoke-01_cand-v1`), `mlflow.parentRunId` linkage, JSON artifacts (`selected_features.json` downloaded & hash verified), approval transitions (`GENERATED -> VALIDATION_PENDING -> VALIDATED`), and locked-test absence during selection.
- Verified frozen registered models untouched at `["1"]`, purged temporary smoke experiment cleanly via `mlflow gc`, and initialized canonical experiment `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`).

### Full MLOps, API, Module 11 & Module 13 Regression Suite
- Executed `python -m pytest -q tests/mlops tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/ml/test_step11_2_training.py tests/ml/test_step11_3_calibration_thresholds.py tests/ml/test_step11_6_inference_and_packaging.py tests/forecasting/test_step13_3_baselines.py tests/forecasting/test_step13_4_advanced.py tests/forecasting/test_step13_6_packaging_and_inference.py` -> **`51 passed, 1 warning`** in `73.10s`.
- Verified all four locked `test.parquet` SHA-256 checksums unchanged:
  - Module 11 `90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - Module 11 `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - Module 13 `180d`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - Module 13 `90d`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

---

## 7. Integration Instructions for Module 15 (Autonomous Feature-Selection Agent)

1. Build a `WorkflowSessionConfig` anchored to `compute_frozen_contract_sha256("module11" | "module13")` and `selection_split="train_cv+validation"` (never test data).
2. Open `with FeatureSelectionExperimentContract(track_mlflow=True).start_workflow(config) as session:`.
3. For each candidate subset generated on train/validation folds, validate `selected_features` against leakage & future-cutoff checks, populate `CandidateExperimentRecord` with grouped CV + validation metrics only, and call `session.log_candidate(record)`.
4. Advance candidate lifecycle strictly through `contract.record_approval_update(..., candidate_run_id=...)` with explicit human reviewer rationale (`VALIDATION_PENDING` -> `VALIDATED` -> `APPROVED_FOR_EXPERIMENT` -> `FINAL_EVALUATION_PENDING`).
5. Never touch frozen serving manifests or `test.parquet` inside the autonomous search loop; only run `authorize_and_log_final_evaluation(..., authorized_final_eval=True)` after explicit human sign-off on a candidate in `FINAL_EVALUATION_PENDING`.

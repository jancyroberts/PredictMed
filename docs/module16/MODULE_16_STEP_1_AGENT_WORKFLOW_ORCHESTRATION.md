# PredictMed — Module 16, Step 1: Agent Workflow Orchestration Foundation

**Module:** Module 16.1 — Agent Workflow Orchestration Foundation  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Governance Status:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`  
**MLflow Experiment:** `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`)

---

## 1. Architecture Overview

Module 16.1 introduces a typed, safety-gated workflow orchestration layer under `src/predictmed/agents/orchestration/` that coordinates PredictMed's Module 15.1 `FeatureSelectionAgent`, Module 14.5 MLflow experiment contract, existing dataset/patient-split manifests, and frozen Module 11 / Module 13 feature contracts without duplicating feature-selection or MLflow logic.

### 1.1 Implemented Modules

| File | Responsibility |
|---|---|
| `src/predictmed/agents/orchestration/workflow_state.py` | Typed `WorkflowState` enum, `WORKFLOW_STAGE_ORDER`, `TERMINAL_WORKFLOW_STATES`, `ALLOWED_WORKFLOW_TRANSITIONS`, and strict `validate_workflow_transition()` guard (`InvalidWorkflowTransitionError`). |
| `src/predictmed/agents/orchestration/workflow_events.py` | Immutable `WorkflowEvent` records, `WorkflowEventType` enum, and `create_workflow_event()` helper. |
| `src/predictmed/agents/orchestration/schemas.py` | Typed `WorkflowRunRequest` (explicit single-module, single-horizon, task-compatible model validation), `DataValidationResult`, `HumanReviewRecord`, `RankedCandidateSnapshot`, `StateTransitionEntry`, `WorkflowStatusResponse`, `WorkflowEventsResponse`, and `WorkflowHealthResponse`. |
| `src/predictmed/agents/orchestration/workflow_context.py` | `resolve_default_module_paths()`, `validate_workflow_inputs()` (manifest, hash, contract, locked-test, future-feature, patient-overlap checks), `WorkflowExecutionContext`, and thread-safe `InMemoryWorkflowStore`. |
| `src/predictmed/agents/orchestration/workflow_executor.py` | `WorkflowExecutor` executing validated stages sequentially, handling mid-flight cancellation/failures, and logging orchestration parent MLflow runs linked to downstream agent MLflow run IDs. |
| `src/predictmed/agents/orchestration/workflow.py` | Public `WorkflowCoordinator` coordinating run creation/execution, HIL review completion (`complete_human_review()`), cancellation (`cancel_workflow()`), status/event inspection, and health checks. |
| `src/predictmed/agents/orchestration/__init__.py` | Public package exports. |
| `src/predictmed/api/routers/agents.py` | FastAPI router mounted at `/api/v1/agents/workflow` in `src/predictmed/api/app.py`. |

---

## 2. Workflow Stages & State Machine

Every orchestrated run enforces strict sequential transitions and refuses to skip mandatory validation or human-review stages:

```text
WORKFLOW_CREATED
   └─> DATA_VALIDATION              (mandatory; validates manifests, contracts, splits)
         └─> FEATURE_SELECTION      (invokes Module 15.1 FeatureSelectionAgent)
               └─> CANDIDATE_EVALUATION
                     └─> CANDIDATE_RANKING
                           └─> RECOMMENDATION_GENERATED
                                 └─> HUMAN_REVIEW_PENDING    (mandatory HIL gate)
                                       └─> WORKFLOW_COMPLETED
```

- **Terminal Failure / Cancellation States:** Any non-terminal state may transition explicitly to `FAILED` (with error details and validation failure report) or `CANCELLED`.
- **Forbidden Skips:** `WORKFLOW_CREATED -> FEATURE_SELECTION`, `RECOMMENDATION_GENERATED -> WORKFLOW_COMPLETED`, and any transition out of terminal states (`WORKFLOW_COMPLETED`, `FAILED`, `CANCELLED`) raise `InvalidWorkflowTransitionError`.

---

## 3. Module & Task Separation

`WorkflowRunRequest` enforces explicit single-module, single-horizon execution (`target_horizon_days: 90 | 180`) and prohibits combining classification and regression model families:

| Target Module | Task Type | Supported Horizons | Frozen Feature Contract | Allowed `model_family` Values |
|---|---|---|---|---|
| `module11` | `classification` | `90`, `180` | 55 features (`MODEL_FEATURES`) | `logistic_regression`, `random_forest`, `xgboost` (default) |
| `module13` | `regression` | `90`, `180` | 67 features (`FORECASTING_MODEL_FEATURES`) | `ridge`, `random_forest`, `hist_gradient_boosting` (default) |

---

## 4. Data & Safety Validation Guardrails

Before invoking `FeatureSelectionAgent`, `validate_workflow_inputs()` enforces fail-closed checks during `DATA_VALIDATION`:

1. **Locked Test Exclusion:** Rejects `"test"`, `"locked_test"`, or `"holdout_test"` in `selection_split` (HTTP 422 via Pydantic) and rejects `test.parquet` or `_test` filenames in `train_path`/`validation_path` and rows with `split='test'` (`locked_test_rejected=True`, transitions to `FAILED`).
2. **Feature Contract Verification:** Verifies `expected_feature_contract_sha256` against `compute_frozen_contract_sha256(target_module)` and ensures all 55 or 67 frozen columns exist in train and validation partitions.
3. **Manifest & Partition SHA-256 Verification:** Verifies dataset manifests, split manifests, `horizon_days` alignment (Module 11), `zero_patient_overlap_verified` (Module 13), and partition SHA-256 hashes when reading files from disk.
4. **Future / Post-Index Feature Rejection:** Rejects forbidden future patterns (`detect_forbidden_future_features`) and any `future_*` or `post_index_*` columns detected in input partitions.
5. **Patient-Grouped Evaluation Verification:** Verifies `patient_id` column presence, at least 2 unique training patients, and exact zero patient overlap between training and validation partitions.

---

## 5. Human-in-the-Loop Controls

- Upon `RECOMMENDATION_GENERATED`, the coordinator automatically creates a `HumanReviewRecord` with `review_status="HUMAN_REVIEW_PENDING"`, preserves each candidate's `VALIDATION_PENDING` status (`auto_promoted_to_serving=False`, `requires_explicit_human_approval=True`), and transitions the workflow to `HUMAN_REVIEW_PENDING`.
- Completing a workflow via `WorkflowCoordinator.complete_human_review()` validates `HUMAN_REVIEW_PENDING -> WORKFLOW_COMPLETED`:
  - `decision="acknowledged_pending"` transitions the workflow to `WORKFLOW_COMPLETED` while keeping candidate approval status strictly at `VALIDATION_PENDING` and `auto_promoted_to_serving=False`.
  - `decision="approved_for_experiment"` delegates through Module 14.5 `transition_approval_status` (`VALIDATION_PENDING -> VALIDATED -> APPROVED_FOR_EXPERIMENT`), still keeping `auto_promoted_to_serving=False` and leaving locked-test authorization separately gated.
  - **A completed workflow never means a candidate is approved for clinical use or serving deployment.**

---

## 6. MLflow Integration

- **Target Experiment:** `PredictMed_Autonomous_Feature_Selection` (no duplicate experiments created).
- **Avoidance of Active-Run Collision & Preservation of Module 15.2 Runs:** Because `FeatureSelectionAgent.run()` opens a `nested=False` Module 14.5 workflow run (`mlflow_workflow_run_id`) with nested candidate runs, `WorkflowExecutor.log_orchestration_mlflow()` logs an orchestration-level parent run (`orch_workflow_<workflow_id>_<module>_<horizon>d`) after the agent run closes, linking `agent_workflow_run_id` and `mlflow_candidate_run_ids` via tags, parameters, `linked_runs.json`, and bi-directional `orchestration_parent_run_id` tagging on the newly created agent run.
- **Recorded Artifacts:** `state_transitions.json`, `workflow_events.json`, `data_validation.json`, `orchestration_summary.json`, `human_review_record.json`, and `linked_runs.json` (`allow_locked_test=False`).
- **Verification of Module 15.2 Canonical Runs:** Existing `experiment_id="3"` runs remain untouched at **14 runs** (verified via MLflow REST API `/api/2.0/mlflow/runs/search`).

---

## 7. FastAPI Endpoints

Mounted cleanly on the existing `create_app()` FastAPI application (`src/predictmed/api/app.py`) without altering Module 11 (`/api/v1/ml/*`) or Module 13 (`/api/v1/forecast/*`) endpoints:

| Method & Path | Response Schema | Status Codes | Behavior |
|---|---|---|---|
| `GET /api/v1/agents/workflow/health` | `WorkflowHealthResponse` | `200` | Reports orchestrator readiness, MLflow connectivity, supported modules/horizons, and persistence limitation. |
| `POST /api/v1/agents/workflow/run` | `WorkflowStatusResponse` | `200`, `409`, `422` | Validates request schema (`422` on invalid split/module mix, `409` on duplicate ID), executes stages `WORKFLOW_CREATED -> ... -> HUMAN_REVIEW_PENDING` (or records `FAILED` state cleanly with failure reason). |
| `GET /api/v1/agents/workflow/{workflow_id}` | `WorkflowStatusResponse` | `200`, `404` | Returns workflow state, transition history, validation report, candidate rankings, MLflow run links, and HIL review state. |
| `GET /api/v1/agents/workflow/{workflow_id}/events` | `WorkflowEventsResponse` | `200`, `404` | Returns ordered immutable `WorkflowEvent` audit stream for the workflow. |

---

## 8. Persistence Limitations & Known Constraints

1. **In-Memory Workflow Store (Non-Durable):** `InMemoryWorkflowStore` (`persistence_mode="in_memory_process_local"`) retains workflow state and events only within the active Python process memory. This limitation is exposed explicitly in `/health`, status, and events payloads; no PostgreSQL or new database was introduced. When `track_mlflow=True`, orchestration metadata and artifacts are mirrored to MLflow.
2. **Synchronous Execution:** `POST /api/v1/agents/workflow/run` executes synchronously within the request lifecycle using `FeatureSelectionAgent`; background job queuing is outside Module 16.1 scope.
3. **Synthetic Validation Only:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`.

---

## 9. Verification & Integrity Results

### 9.1 Focused Module 16.1 Orchestration & API Tests
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -v tests/agents/test_workflow_orchestration.py tests/api/test_agent_workflow_api.py`
- **Result:** **`8 passed, 1 warning in 12.62s`** (Starlette `TestClient` `httpx` deprecation warning only; 0 failures, 0 skips).

### 9.2 Broad Non-Integration Regression Suite (`agents`, `mlops`, `api`)
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -q tests/agents tests/mlops/test_feature_selection_contract.py tests/mlops/test_live_tracking.py tests/api --ignore=tests/api/test_iceberg_integration.py`
- **Result:** **`44 passed, 1 warning in 55.94s`** (`tests/api/test_iceberg_integration.py` excluded as live-Iceberg integration suite; 0 failures, 0 skips).

### 9.3 Locked Test SHA-256 & Canonical MLflow Run Check
- `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ED86A78A2703146CAF112D281FE8E6321D6F71BEF27B49096234E6C704FD2F` (unchanged)
- `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `B7EEA1EF34A6A181A08825208FF33AD625EDBD38A95F97A78CF1E1DBF44B6FF4` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `D13D1423011999D51C7C2AA78174CB629C4C86DC91B75A02D4AAE163613A8340` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886C678CEFF1C3B6893A02AFA14BB1EF599C007EAB60DB7B637C3B293D3C8385` (unchanged)
- MLflow `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`): **14** canonical Module 15.2 runs intact.

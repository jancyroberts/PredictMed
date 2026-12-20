# PredictMed — Module 17, Step 2: End-to-End Agent and ML Experiment Integration Verification

**Module:** Module 17.2 — End-to-End Agent and ML Experiment Integration Verification  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Governance Status:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. End-to-End Architecture

Module 17.2 verifies the complete controlled pipeline integrating existing PredictMed agent, orchestration, durable storage, ML experiment, FastAPI, and MLflow components without rebuilding modules or adding unnecessary endpoints:

```text
POST /api/v1/agents/workflow/run (module11, 180d, 55f)
  │
  ├─► Module 16: WorkflowCoordinator + JsonFileWorkflowStore
  │     1. WORKFLOW_CREATED
  │     2. DATA_VALIDATION (manifests, SHA-256, 55f contract, zero overlap, locked-test exclusion)
  │     3. FEATURE_SELECTION ──► Module 15: FeatureSelectionAgent (StratifiedGroupKFold)
  │     4. CANDIDATE_EVALUATION
  │     5. CANDIDATE_RANKING
  │     6. RECOMMENDATION_GENERATED
  │     7. HUMAN_REVIEW_PENDING (auto_promoted_to_serving=False; candidate=VALIDATION_PENDING)
  │
  ├─► [Attempted Experiment Before Approval] ──► HTTP 403 EXPERIMENT_HUMAN_APPROVAL_REQUIRED
  ├─► [Rejected Sibling Candidate]            ──► HTTP 403 EXPERIMENT_CANDIDATE_REJECTED
  ├─► [Backend Restart & Store Reload]        ──► Durable workflow & review preserved
  │
  ├─► Human Governance Review: complete_human_review(decision="approved_for_experiment")
  │     └─► 8. WORKFLOW_COMPLETED (human_review=APPROVED_FOR_EXPERIMENT; still not promoted)
  │
  └─► POST /api/v1/agents/experiments/run
        └─► Module 17.1: authorize_candidate_experiment() -> CandidateExperimentRunner
              ├─► Baseline Full (55/55 XGBClassifier)
              ├─► Experimental Subset (<55 features XGBClassifier)
              ├─► Decision & Metric Deltas persisted in JsonFileExperimentStore
              └─► Retrieved via GET /api/v1/agents/experiments/{experiment_id} & /experiments
```

A minor surgical link enhancement was also added to `src/predictmed/agents/experiments/service.py` so `CandidateExperimentService` logs `linked_orchestration_run_id` alongside `linked_agent_workflow_run_id` in MLflow tags and parameters.

---

## 2. Verified 12-Step Execution Sequence

Verified in `tests/agents/test_end_to_end_agent_integration.py::test_module_17_2_end_to_end_controlled_m11_180d_lifecycle` using an isolated synthetic Module 11 (`180d`, 55-feature contract) parquet fixture, durable temporary JSON stores (`JsonFileWorkflowStore`, `JsonFileExperimentStore`), simulated restarts across 3 `TestClient` instances, and a shared mocked MLflow tracker (`_SharedSeqTracker`):

1. **Workflow Creation:** `POST /api/v1/agents/workflow/run` created `e2e-m11-180d-01` with `idempotency_key="e2e-idem-m11-180d"`.
2. **Data & Contract Validation:** `DATA_VALIDATION` verified manifest hashes, 55-feature frozen contract, zero patient overlap (`0`), and locked-test exclusion (`locked_test_rejected=False`).
3. **Feature Selection:** Executed `FeatureSelectionAgent` with bounded `REDUNDANCY_REDUCTION` strategy on patient-grouped `StratifiedGroupKFold`.
4. **Candidate Evaluation & Ranking:** Recorded CV and validation metrics cleanly without touching test data.
5. **Recommendation Persisted:** Stored `StoredWorkflowRecord` and `CandidateExperimentRecord` atomically in `JsonFileWorkflowStore`.
6. **HIL Gate Preserved:** Workflow halted at `HUMAN_REVIEW_PENDING` (`review_status="HUMAN_REVIEW_PENDING"`, `candidate_approval_status="VALIDATION_PENDING"`, `auto_promoted_to_serving=False`), persisting identically across a simulated backend restart.
7. **Human Approval Decision:** Explicit `complete_human_review(..., reviewer_id="clinical_board_chair_01", decision="approved_for_experiment")` transitioned `HUMAN_REVIEW_PENDING -> WORKFLOW_COMPLETED` while emitting `HUMAN_REVIEW_DECISION_RECORDED` (`GET /api/v1/agents/workflow/{id}/events`) and keeping `auto_promoted_to_serving=False`.
8. **Authorization Gate Verification:** `authorize_candidate_experiment()` verified candidate existence, matching `expected_feature_subset_sha256`, `module11`/`180d` match, leakage audit pass, and explicit `APPROVED_FOR_EXPERIMENT` reviewer provenance.
9. **Baseline vs Experimental Execution:** `POST /api/v1/agents/experiments/run` (`experiment_id="e2e-exp-m11-180d-01"`) executed matched `XGBClassifier` fits for full baseline (`55/55` features) and approved candidate (`< 55` features).
10. **Comparison Metrics:** Recorded validation `pr_auc`, `roc_auc`, `brier_score`, `ece`, `metric_deltas`, `feature_reduction`, unbiased `ExperimentDecision`, `locked_test_accessed=False`, and `patient_overlap_count=0`.
11. **Result Persistence & Retrieval:** Verified durable storage and API retrieval via `GET /api/v1/agents/experiments/e2e-exp-m11-180d-01` and `GET /api/v1/agents/experiments?workflow_id=e2e-m11-180d-01` after another fresh restart.
12. **MLflow Run Linkage:** Verified unified parent/child linkage across Module 15, 16, and 17.1 runs.

---

## 3. Human Approval & Rejection Blocking Evidence

- **Pending / Unapproved Block:** Calling `POST /api/v1/agents/experiments/run` while `e2e-m11-180d-01` was in `HUMAN_REVIEW_PENDING` (both before and after store reload) returned HTTP **`403`** (`EXPERIMENT_HUMAN_APPROVAL_REQUIRED`).
- **Rejected Candidate Block:** Calling `POST /api/v1/agents/experiments/run` on rejected sibling workflow `e2e-m11-rejected` returned HTTP **`403`** (`EXPERIMENT_CANDIDATE_REJECTED`).
- **Locked Test Path Block:** Submitting `train_path=".../test.parquet"` to `/api/v1/agents/workflow/run` terminated in `FAILED` with `data_validation.locked_test_rejected == True`.
- **No Serving Auto-Promotion:** `auto_promoted_to_serving == False`, `auto_approved == False`, and `auto_registered_for_serving == False` held at every stage.

---

## 4. MLflow Run Relationship Evidence

Verified inside the isolated end-to-end integration test (`_SharedSeqTracker`, sequential unique IDs across all 3 stages) and confirmed against the live MLflow server:

- **Isolated E2E Graph Verified:**
  - **Module 15 Agent Run (`mlflow_agent_workflow_run_id`):** Logged in `PredictMed_Autonomous_Feature_Selection` + nested candidate child run, tagged bi-directionally with `orchestration_parent_run_id = mlflow_orchestration_run_id`.
  - **Module 16 Orchestration Parent Run (`mlflow_orchestration_run_id`):** Logged in `PredictMed_Autonomous_Feature_Selection` with `linked_agent_workflow_run_id` tag and `linked_runs.json` artifact.
  - **Module 17 Experimental Parent Run (`mlflow_run_id`):** Logged in `PredictMed_Module11_CKD_Risk` with `workflow_id`, `experiment_id`, `linked_orchestration_run_id`, `linked_agent_workflow_run_id`, `serving_model_registered="false"`, plus nested `baseline_full` (`mlflow_baseline_run_id`) and `candidate_experimental` (`mlflow_experimental_run_id`) child runs.
- **Live MLflow Server Preservation (`http://127.0.0.1:5000`):**
  - `PredictMed_Module11_CKD_Risk` (`experiment_id="1"`): **2** runs (unchanged).
  - `PredictMed_Module13_eGFR_Forecasting` (`experiment_id="2"`): **2** runs (unchanged).
  - `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`): **14** canonical Module 15.2 runs (unchanged).
  - Registered serving models (`predictmed-module11-ckd-risk-90d`, `predictmed-module11-ckd-risk-180d`, `predictmed-module13-egfr-forecast-90d`, `predictmed-module13-egfr-forecast-180d`): all untouched at version **`1`** with alias **`frozen_v1_1`**.

---

## 5. Test & Integrity Verification Results

### 5.1 Bounded End-to-End Integration Test
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -v tests/agents/test_end_to_end_agent_integration.py`
- **Result:** **`1 passed, 1 warning in 32.54s`** (Starlette `TestClient` `httpx` deprecation warning only; 0 failed, 0 skipped).

### 5.2 Complete Non-Integration Suite (`agents`, `mlops`, `api`)
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -q tests/agents tests/mlops/test_feature_selection_contract.py tests/mlops/test_live_tracking.py tests/api --ignore=tests/api/test_iceberg_integration.py`
- **Result:** **`55 passed, 1 warning in 133.33s (0:02:13)`** (`tests/api/test_iceberg_integration.py` excluded as live-Iceberg integration suite; 0 failed, 0 skipped).

### 5.3 Frozen Artifact & Locked Test SHA-256 Verification
- `CkdDeteriorationInferenceService().check_health()`: `models_ready=True`, `artifact_integrity_verified=True`.
- `EgfrForecastingService().check_health()`: `models_ready=True`, `artifact_integrity_verified=True`.
- `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ED86A78A2703146CAF112D281FE8E6321D6F71BEF27B49096234E6C704FD2F` (unchanged)
- `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `B7EEA1EF34A6A181A08825208FF33AD625EDBD38A95F97A78CF1E1DBF44B6FF4` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `D13D1423011999D51C7C2AA78174CB629C4C86DC91B75A02D4AAE163613A8340` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886C678CEFF1C3B6893A02AFA14BB1EF599C007EAB60DB7B637C3B293D3C8385` (unchanged)

---

## 6. Limitations

1. **Isolated Synthetic Fixture & Mocked MLflow in E2E Test:** The Module 17.2 integration test exercised an isolated synthetic 180-day Module 11 dataset with bounded strategies (`REDUNDANCY_REDUCTION`) and a sequence-tracked MLflow mock (`_SharedSeqTracker`) to avoid creating temporary runs in the canonical MLflow store.
2. **Governance Boundary:** Outputs remain `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`; experimental runs never trigger automated serving promotion or test-partition evaluation.
3. **Persistence Scope:** Durable JSON persistence operates single-host (`JsonFileWorkflowStore` and `JsonFileExperimentStore`) without PostgreSQL.

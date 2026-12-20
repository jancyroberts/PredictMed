# PredictMed — Module 16, Step 2: Persistent Workflow State and Execution Reliability

**Module:** Module 16.2 — Persistent Workflow State and Execution Reliability  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Governance Status:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. Storage Architecture

Module 16.2 separates durable workflow execution state from MLflow experiment tracking by introducing a typed storage abstraction (`WorkflowStore`) in `src/predictmed/agents/orchestration/workflow_store.py`, backed by either:

1. **`JsonFileWorkflowStore` (`backend_type="json_file"`, default application store):**
   - Stores versioned JSON records (`storage_schema_version = "1.0.0"`) under `data/orchestration/workflows/` (gitignored via `/data/`):
     - `workflows/<workflow_id>.json`: `StoredWorkflowRecord` snapshots (`execution_id`, `execution_attempt`, `execution_status`, `current_state`, `state_history`, `data_validation`, `ranked_candidates`, `recommended_candidate_record`, `human_review`, MLflow link IDs, recovery flags).
     - `events/<workflow_id>.events.json`: chronologically sorted immutable `WorkflowEvent` audit stream with `execution_id`, `event_type`, `from_state`, `to_state`, `timestamp_utc`, and error/review details.
     - `idempotency/<sha256_key>.json`: atomic idempotency-key index storing `{idempotency_key, workflow_id, request_fingerprint}`.
   - **Atomic Writes:** All JSON writes use `tempfile.mkstemp` in the target directory + `flush()` + `os.fsync()` + `os.replace(tmp, target)`. Failed writes remove temporary files without corrupting or truncating the previously committed file.
   - **Zero Patient-Identifiable Metadata:** `_assert_no_pii_payload()` rejects forbidden PII keys (`patient_name`, `phone_number`, `address`, `date_of_birth`, `insurance_member_id`, `patient_ids`, `patient_id_list`) before writing.
   - **Incremental Checkpointing:** Every `WorkflowExecutionContext.transition()` and `record_event()` atomically persists updated state and events immediately so an unexpected crash preserves exact last-known execution progress.
2. **`InMemoryWorkflowStore` (`backend_type="in_memory"`):**
   - Thread-safe process-local store preserved cleanly for lightweight unit tests and ephemeral dev usage.

MLflow remains strictly responsible for experiment and artifact tracking in `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`) rather than serving as the primary transactional workflow database.

---

## 2. Persistence Configuration & Zero Silent Fallback

- **Settings (`src/predictmed/api/config.py`):**
  - `workflow_store_backend: Literal["json", "memory"] = "json"` (`PREDICTMED_WORKFLOW_STORE_BACKEND` / `WORKFLOW_STORE_BACKEND`)
  - `workflow_storage_dir: str = "data/orchestration/workflows"` (`PREDICTMED_WORKFLOW_STORAGE_DIR` / `WORKFLOW_STORAGE_DIR`)
- **Explicit Store Factory (`build_workflow_store()`):** Instantiates the configured backend without silently falling back from persistent storage to in-memory storage when directory creation, disk writes, or JSON parsing fail.
- **Health & Failure Reporting:** Failures raise `WorkflowStorageIOError` or `WorkflowRecordCorruptedError` (mapped to HTTP `503 WORKFLOW_STORAGE_UNAVAILABLE`). `GET /api/v1/agents/workflow/health` runs an active write probe and returns `status="degraded"`, `storage_healthy=False`, and HTTP `503` whenever durable storage is unhealthy.

---

## 3. Execution Reliability: Identifiers, Idempotency & Recovery

### 3.1 Execution Identifiers & Idempotency Keys
- Each execution run receives a unique `execution_id` (`exec-<12 hex>`), stored on the workflow record and every emitted `WorkflowEvent`.
- `WorkflowRunRequest.idempotency_key` binds to `(workflow_id, request_fingerprint)` via `compute_request_fingerprint()`.
  - Re-submitting an identical request with the same `idempotency_key` (even after backend restart) returns the persisted workflow cleanly (`deduplicated_from_idempotency_key=True`) and emits an `IDEMPOTENT_REPLAY` event without re-executing `FeatureSelectionAgent`.
  - Reusing the same `idempotency_key` with altered workflow parameters raises `WorkflowIdempotencyConflictError` (HTTP `409 WORKFLOW_IDEMPOTENCY_CONFLICT`).

### 3.2 Interrupted Execution Detection & Startup Recovery
- On `WorkflowCoordinator` initialization (`recover_on_init=True`), `recover_interrupted_workflows()` scans durable records:
  - **Terminal (`WORKFLOW_COMPLETED`, `FAILED`, `CANCELLED`):** Untouched.
  - **`HUMAN_REVIEW_PENDING`:** Preserved cleanly (`AWAITING_HUMAN_REVIEW`, `candidate_approval_status` unchanged, `auto_promoted_to_serving=False`); never marked interrupted and never auto-approved.
  - **Interrupted Active Executions (`WORKFLOW_CREATED`, `DATA_VALIDATION`, `FEATURE_SELECTION`, `CANDIDATE_EVALUATION`, `CANDIDATE_RANKING`, `RECOMMENDATION_GENERATED` still `ACTIVE`):**
    - Marked `execution_status="INTERRUPTED"`, `interrupted=True`, `interrupted_from_state=<last state>`, with an appended `WORKFLOW_INTERRUPTION_DETECTED` event.
    - No stages are fabricated or automatically restarted without validation.

### 3.3 Controlled Resume & Safety Restrictions
`WorkflowCoordinator.resume_workflow(workflow_id)` enforces strict `evaluate_resume_eligibility()` rules before proceeding:
- **Eligible:** Only `INTERRUPTED` workflows stopped in `WORKFLOW_CREATED`, `DATA_VALIDATION`, or `FEATURE_SELECTION`. Resuming always allocates a fresh `execution_id`, increments `execution_attempt`, emits `WORKFLOW_RESUMED`, **re-executes full `validate_workflow_inputs()` checks** (manifests, SHA-256 checksums, contract hashes, locked-test exclusion, zero patient overlap), and then runs downstream stages through `HUMAN_REVIEW_PENDING`.
- **Rejected (`WorkflowResumeError` / HTTP `409 WORKFLOW_RESUME_REJECTED`):**
  - Terminal states (`WORKFLOW_COMPLETED`, `FAILED`, `CANCELLED`).
  - Workflows already awaiting HIL review (`HUMAN_REVIEW_PENDING`) or currently `ACTIVE`.
  - Workflows interrupted mid-aggregation (`CANDIDATE_EVALUATION`, `CANDIDATE_RANKING`, `RECOMMENDATION_GENERATED`) where intermediate candidate artifacts are absent — preventing stage fabrication.

---

## 4. API Changes

All existing Module 11, Module 13, and Module 16.1 routes and response contracts are preserved (`src/predictmed/api/routers/agents.py`, `src/predictmed/api/app.py`):

- **`GET /api/v1/agents/workflow/health`**: Added `storage_backend`, `storage_healthy`, `storage_location`, `storage_error`, `interrupted_workflows`, `recovered_workflows_count`; returns HTTP `503` when `storage_healthy=False`.
- **`POST /api/v1/agents/workflow/run`**: Added `idempotency_key` deduplication (`409` on parameter mismatch) and explicit `503 WORKFLOW_STORAGE_UNAVAILABLE` on persistent I/O failure.
- **`GET /api/v1/agents/workflows`**: Added paginated workflow listing (`state`, `limit`, `offset`) backed by `WorkflowStore.list_workflows()`.
- **`POST /api/v1/agents/workflow/{workflow_id}/resume`**: Added controlled resume endpoint (`404` missing, `409 WORKFLOW_RESUME_REJECTED` on ineligible workflows, `503` on storage error).
- **`GET /api/v1/agents/workflow/{workflow_id}` & `/events`**: Include `execution_id`, `execution_attempt`, `execution_status`, recovery metadata, and storage backend metadata.

---

## 5. Known Limitations

1. **Single-Host Concurrency Model:** Atomic JSON files rely on per-process `threading.RLock()` and atomic POSIX/NTFS `os.replace()`; multi-process / multi-host concurrent writes against the same `workflow_storage_dir` are not supported without a distributed lock.
2. **In-Flight Resume Boundary:** Resuming after interruption at `FEATURE_SELECTION` re-runs `FeatureSelectionAgent.run()` cleanly from validated inputs rather than checkpointing individual cross-validation folds inside Module 15.1.
3. **Human Review Scope:** Restart recovery and durable persistence preserve unapproved candidate status (`VALIDATION_PENDING`); completed workflows never approve or promote candidates to serving.
4. **No PostgreSQL:** No PostgreSQL instance or external RDBMS was introduced.

---

## 6. Verification & Integrity Results

### 6.1 Focused Module 16.2 Persistence, Orchestration & API Tests
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -v tests/agents/test_persistent_workflow_state.py tests/agents/test_workflow_orchestration.py tests/api/test_agent_workflow_api.py`
- **Result:** **`14 passed, 1 warning in 31.19s`** (Starlette `TestClient` `httpx` deprecation warning only; 0 failed, 0 skipped).

### 6.2 Broad Non-Integration Regression Suite (`agents`, `mlops`, `api`)
- **Command:** `/mnt/d/PredictMed/.venv/bin/python -m pytest -q tests/agents tests/mlops/test_feature_selection_contract.py tests/mlops/test_live_tracking.py tests/api --ignore=tests/api/test_iceberg_integration.py`
- **Result:** **`50 passed, 1 warning in 74.58s (0:01:14)`** (`tests/api/test_iceberg_integration.py` excluded as live-Iceberg integration suite; 0 failed, 0 skipped).

### 6.3 Locked Test SHA-256 & Canonical MLflow Verification
- `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ED86A78A2703146CAF112D281FE8E6321D6F71BEF27B49096234E6C704FD2F` (unchanged)
- `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `B7EEA1EF34A6A181A08825208FF33AD625EDBD38A95F97A78CF1E1DBF44B6FF4` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `D13D1423011999D51C7C2AA78174CB629C4C86DC91B75A02D4AAE163613A8340` (unchanged)
- `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886C678CEFF1C3B6893A02AFA14BB1EF599C007EAB60DB7B637C3B293D3C8385` (unchanged)
- MLflow `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`): **14** canonical Module 15.2 runs untouched.

# PredictMed — Step 2C: Apache Airflow Batch Orchestration

**Date:** 2026-12-17  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Implementation Status:** **IMPLEMENTED & VERIFIED IN ISOLATED DRY-RUN MODE** (Opt-in `airflow` Docker Compose profile created, DAG import & discovery verified, both DAGs executed end-to-end in isolated `dry_run` / read-only `airflow dags test` mode; persistent Airflow webserver/scheduler daemons NOT auto-started and write-enabled historical ingestion NOT triggered)

---

## 1. Airflow Architecture & Design Choice

PredictMed integrates Apache Airflow (`apache/airflow:2.10.5-python3.11`, Python `3.11.11`) strictly as an **opt-in Compose profile (`airflow`)** alongside existing infrastructure without introducing PostgreSQL:

- **Executor & Metadata Store (Local Development Configuration)**:
  - `AIRFLOW__CORE__EXECUTOR: SequentialExecutor`
  - `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN: sqlite:////opt/airflow/metadata/airflow.db`
  - Explicitly a **single-host local development configuration** (NOT highly available production Airflow).
- **Network & Execution Wiring**:
  - Attached to `phase5_default` Docker network (`http://minio:9000`, `http://iceberg-rest:8181`, `predictmed-spark`).
  - Read-only repository mounts: `../airflow/dags:/opt/airflow/dags:ro`, `../../src:/opt/predictmed/src:ro`, `../../data:/opt/predictmed/data:ro`.
  - Mounts `/var/run/docker.sock` cleanly (image user `uid=50000(airflow), gid=0(root)` has socket access and `/usr/bin/docker` preinstalled) so Airflow batch tasks execute existing host-style modules (`python -m predictmed.lakehouse.pipeline`, `feature_pipeline`, `v1_1_pipeline`), which stage data into `predictmed-spark` and run `spark-submit`.
  - `pydantic`, `pandas`, `pyarrow`, `requests`, `/usr/bin/docker`, `curl`, and `sqlite3` are verified present in `apache/airflow:2.10.5-python3.11`.

---

## 2. Compose Services & Volumes (`infra/phase5/compose.yaml`)

| Service | Container | Profile | Purpose & Healthcheck |
|---|---|---|---|
| `airflow-init` | `predictmed-airflow-init` | `airflow` | Runs `airflow db migrate` and creates admin user cleanly (`restart: "no"`). |
| `airflow-webserver` | `predictmed-airflow-webserver` | `airflow` | Serves UI on port `8080` (`expose_config=false`); healthcheck: `curl --fail http://localhost:8080/health`. |
| `airflow-scheduler` | `predictmed-airflow-scheduler` | `airflow` | Schedules/executes DAG tasks via `SequentialExecutor`; healthcheck: `airflow jobs check --job-type SchedulerJob`. |

- Persistent named volumes:
  - `airflow_metadata` (`predictmed_airflow_metadata:/opt/airflow/metadata`)
  - `airflow_logs` (`predictmed_airflow_logs:/opt/airflow/logs`)
- Env configuration (`infra/phase5/.env.example`): documents `AIRFLOW_FERNET_KEY`, `AIRFLOW_WEBSERVER_SECRET_KEY`, `AIRFLOW_ADMIN_USER`, `AIRFLOW_ADMIN_PASSWORD` with safe local-dev defaults so Compose interpolation succeeds out of the box without modifying `infra/phase5/.env`.

---

## 3. DAG Definitions & Dependencies (`infra/airflow/dags/`)

| File | Purpose |
|---|---|
| `infra/airflow/dags/common_tasks.py` | Shared Python task callables (free of top-level `DAG` objects to prevent `AirflowDagDuplicatedIdException`). |
| `infra/airflow/dags/predictmed_historical_batch_dag.py` | Safeguarded historical batch orchestration DAG (`predictmed_historical_batch_ingestion`, `schedule=None`, `is_paused_upon_creation=True`). |
| `infra/airflow/dags/predictmed_data_quality_audit_dag.py` | Scheduled read-only data quality & Iceberg verification DAG (`predictmed_scheduled_data_quality_audit`, `schedule="@daily"`, `is_paused_upon_creation=True`). |

### Task Dependency Graph (`predictmed_historical_batch_ingestion`)

```text
check_infrastructure_readiness
  └─► validate_source_datasets
        └─► validate_source_schemas
              └─► evaluate_execution_mode (BranchPythonOperator)
                    ├── (default safe path) dry_run_plan_summary ─────────────────────────┐
                    ├── (confirm=True) run_dev20_historical_ingestion ─► run_dev20_feature_ingestion ─┼─► verify_iceberg_tables ─► run_data_quality_checks ─► record_execution_summary
                    └── (confirm=True & v1_1_overwrite=True) run_v1_1_batch_ingestion ────┘
```

### Existing PredictMed Modules Orchestrated
- Schema validation: `predictmed.data.loader.load_predictmed_dataset` and optional `predictmed.data.v1_1_validator.validate_v1_1_dataset`
- Dev-20 historical batch: `python -m predictmed.lakehouse.pipeline`
- Dev-20 lab trend feature store: `python -m predictmed.lakehouse.feature_pipeline`
- Dataset v1.1 canonical + feature ingestion: `python -m predictmed.lakehouse.v1_1_pipeline`
- Table & row verification: Iceberg REST `/v1/namespaces/{ns}/tables` + read-only `spark-sql` row count checks (`patient_timeline >= 20`, `v11_patients >= 10000`).

---

## 4. Safety, Idempotency & Batch/Streaming Separation

1. **No Auto-Execution on Startup**: `AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION: "true"`, `catchup=False`, and `predictmed_historical_batch_ingestion` uses `schedule=None` (manual trigger only).
2. **Multi-Layer Write Safeguards (`evaluate_execution_mode`)**:
   - Defaults to `execution_mode="dry_run"` and `confirm_historical_write=False` — accidental triggers execute only validation & read-only checks (`write_executed: false`).
   - `v1_1_ingest` / `all_ingest` additionally require `enable_v1_1_canonical_overwrite=True` because `v1_1_spark_ingest.py` uses `createOrReplace()` on the 10 canonical v1.1 tables.
3. **Retries, Timeouts & Concurrency**: `max_active_runs=1`, `retries=1`, `retry_delay=30s`, task timeouts (`30m` default, `90m` for v1.1 ingestion).
4. **Streaming Separation**: Batch DAGs never touch `streaming-lab-ingest`, `predictmed-streaming`, `predictmed_streaming_checkpoints`, Kafka `lab.results.*`, or `lakehouse.predictmed.streaming_lab_events`.

---

## 5. Operational Commands (`infra/phase5/`)

- **Validate Compose configuration**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow config --quiet
  ```
- **Initialize Airflow metadata & admin user**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow up airflow-init
  ```
- **Start Airflow webserver & scheduler (explicit opt-in)**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow up -d --no-recreate airflow-webserver airflow-scheduler
  ```
- **Check webserver & scheduler status**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow ps
  docker inspect predictmed-airflow-webserver predictmed-airflow-scheduler --format "{{.Name}}: {{.State.Status}} / {{.State.Health.Status}}"
  ```
- **List discovered DAGs & inspect task structure**:
  ```bash
  docker exec predictmed-airflow-scheduler airflow dags list-import-errors
  docker exec predictmed-airflow-scheduler airflow dags list
  docker exec predictmed-airflow-scheduler airflow tasks list predictmed_historical_batch_ingestion
  ```
- **View Airflow logs**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow logs -f --tail 100 airflow-webserver airflow-scheduler
  ```
- **Stop Airflow cleanly (preserves `airflow_metadata` and `airflow_logs` volumes)**:
  ```bash
  docker compose -f D:\PredictMed\infra\phase5\compose.yaml --profile airflow stop airflow-webserver airflow-scheduler
  ```

---

## 6. Test Results & Verification Evidence

| Check | Command / Scope | Result |
|---|---|---|
| Image & Packages Check | `docker run --rm apache/airflow:2.10.5-python3.11 ...` | Airflow `2.10.5`, Python `3.11.11`, `/usr/bin/docker`, `pandas`, `pydantic`, `pyarrow`, `requests`, `sqlite3` verified (`exit 0`). |
| Compose Validation | `docker compose -f compose.yaml config --quiet` & `--profile airflow config --quiet` | `BASE_COMPOSE=0`, `AIRFLOW_COMPOSE=0`. |
| Isolated DB Init, DAG Discovery & Dry-Run Execution | `docker run --rm --network phase5_default ... apache/airflow:2.10.5-python3.11 bash -c "airflow db migrate && airflow db check && airflow dags list-import-errors && airflow dags list && airflow dags test predictmed_historical_batch_ingestion 2026-12-17 && ... && airflow dags test predictmed_scheduled_data_quality_audit 2026-12-17"` | **EXIT 0**: `No data found` for import errors; both DAGs discovered; `predictmed_historical_batch_ingestion` (`dry_run`) marked **success** (`write_executed: false`, `dev_patients: 20`, 5 `predictmed` tables, 10 `predictmed_v1_1` tables, `patient_timeline=20`, `clinical_events=3366`, `insurance_events=80`, `kidney_observations=2134`, `patient_lab_features=49977`, `v11_patients=10000`); `predictmed_scheduled_data_quality_audit` marked **success**. |
| Orchestration Safeguard Unit Tests | `.venv/bin/python -m pytest -v tests/orchestration/test_airflow_dags.py` | **3/3 passed (`6.18s`)**: dry-run default gating, `enable_v1_1_canonical_overwrite` exception, source validation, schedule/streaming isolation AST check. |
| Full Non-Integration Suite | `.venv/bin/python -m pytest -m "not integration" -v` | **132 passed, 8 deselected (`1m45s`, exit 0)**. |
| Preservation & Locked Checksums | `docker ps -a`, `Get-FileHash -Algorithm SHA256 ...` | Persistent `airflow-webserver` / `airflow-scheduler` containers NOT started; `predictmed-streaming` NOT started; Kafka, Iceberg historical/v1.1 tables, Module 11/13 models, and all 4 locked `test.parquet` SHA-256 hashes verified unchanged. |

---

## 7. Known Limitations & Production Considerations

1. **Persistent Webserver & Scheduler Daemons Not Started**: Because Step 2C prohibits auto-starting Airflow, live runtime HTTP `/health` of `airflow-webserver` and continuous heartbeat of `airflow-scheduler` were not kept running (DAG initialization, DagBag loading, and sequential `airflow dags test` execution were verified inside an ephemeral `apache/airflow:2.10.5-python3.11` container). Scheduled execution is not yet enabled until the user starts the `airflow` profile and unpauses `predictmed_scheduled_data_quality_audit`.
2. **Local-Dev Executor & SQLite Limit**: `SequentialExecutor` + SQLite executes one task at a time and does not support multi-worker parallelism or high availability; production deployments should migrate to `LocalExecutor`/`CeleryExecutor`/`KubernetesExecutor` backed by a managed metadata DB and remote Secrets/Connections backend.
3. **Docker Socket Access Scope**: Mounting `/var/run/docker.sock` gives Airflow container orchestration control to execute `predictmed-spark` jobs in local development; production should isolate Spark submission via Spark Operator, Livy, or scoped service credentials.

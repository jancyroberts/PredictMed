# PredictMed — Step 2: End-to-End Data Pipeline Verification

**Verification Date:** 2026-12-17  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Mode:** Read-Only Verification & Isolated Temp-Topic Kafka Test (zero modifications to datasets, models, locked test splits, Iceberg production tables, or `lab.results.raw` / `lab.results.dlq`)

---

## 1. Actual Architecture and Execution Sequence (`VERIFIED` via Code & Runtime Inspection)

PredictMed implements two distinct data ingestion paths plus an independent feature store:

1. **Streaming Laboratory Ingress Path (Phase 4 — Schema & DLQ Validation)**
   - **Producer (`src/predictmed/kafka/producer.py`)**: `LabEventProducer.publish()` validates payloads strictly against Pydantic `LabEvent` (`src/predictmed/schemas/lab_event.py`, `ConfigDict(extra="forbid")`, finite `value`, non-empty strings, explicit point-in-time `observed_at` / `collection_datetime` / `report_datetime` semantics via `resolve_point_in_time_timestamps()`), keys records by `patient_id`, and writes JSON to `lab.results.raw` on `localhost:9092`.
   - **Consumer & DLQ (`src/predictmed/kafka/consumer.py`)**: `LabEventConsumer` subscribes to `lab.results.raw` (`group_id="predictmed-validation-group"`, `enable_auto_commit=False`). Each record passes through `parse_and_validate_record()`:
     - Valid `LabEvent`: invokes optional `on_valid_event(event, record)` callback (defaults to structured logging when `None`) and commits `(partition, offset + 1)` manually (`at-least-once` semantics).
     - Invalid UTF-8, malformed JSON, or Pydantic `ValidationError`: wraps raw bytes (`original_payload_base64`, `original_payload_text`, `original_message`, `error_type`, `error_message`, `failed_at`) via `build_dlq_message()` and awaits Kafka ACK on `lab.results.dlq` before committing offset (`DLQPublishError` aborts commit on delivery failure).
   - **Current Scope Gap (`PARTIALLY VERIFIED` / Not Deployed as Daemon)**: No long-running `LabEventConsumer` daemon or Kafka-to-Iceberg Spark Structured Streaming job exists in Compose or `src/predictmed/lakehouse/`. Kafka integration is verified for schema validation and DLQ routing, not streaming persistence into Iceberg.

2. **Development 20-Patient Historical Batch & Feature Pipeline (Phase 5 Stages 4A/4B + Phase 6)**
   - **Load & Timeline (`predictmed.data.loader`, `predictmed.timeline.builder`, `predictmed.timeline.kidney`)**: Reads 10 CSV files (`data/raw/PredictMed_Initial_Development_Dataset/data/*.csv`), preserves literal `"NA"` sodium codes (`na_filter` safe loading), keeps phone numbers as strings, flags invalid dates without silent row drops, builds chronological patient timelines, and extracts kidney observations (`report_datetime` preserved).
   - **Export (`src/predictmed/lakehouse/exporter.py`)**: `export_phase3_to_jsonl()` writes `patient_timeline.jsonl`, `clinical_events.jsonl`, `insurance_events.jsonl`, and `kidney_observations.jsonl`; `export_patient_lab_features_to_jsonl()` computes point-in-time historical lab trend features.
   - **Spark / Iceberg Ingest (`pipeline.py` -> `spark_ingest.py`; `feature_pipeline.py` -> `feature_spark_ingest.py`)**: Stages JSONL files inside `predictmed-spark` (`/opt/spark/work-dir/staging` and `feature_staging`), executes `spark-submit`, creates Iceberg v2 tables if missing, runs `_assert_no_conflicts()` against existing keys, and executes idempotent `MERGE INTO lakehouse.predictmed.*`.

3. **Dataset v1.1 Batch & Isolated Feature Pipeline (`v1_1_pipeline.py` -> `v1_1_spark_ingest.py`)**
   - **Validation & Features (`predictmed.data.v1_1_validator`, `predictmed.features.v1_1_pipeline`)**: Independently validates 10 canonical Hospital & Insurance CSV tables (`4,911,883` rows, `145/145` checks passed in `docs/v1_1_validation_results.json`) and generates point-in-time features (`data/processed/v1.1/independent_features/patient_lab_features_v1_1.jsonl`, `49,843` rows; `independent_model_feature_candidates.parquet`, non-test cohort `8,248` patients served via `V11FeatureStore`).
   - **Iceberg Ingest (`v1_1_spark_ingest.py`)**: Writes all 10 canonical tables to `lakehouse.predictmed_v1_1.*` via `df.writeTo(...).using("iceberg").createOrReplace()` and merges v1.1 features into `lakehouse.predictmed.patient_lab_features` isolated by `ingestion_source = 'v1.1_independent_pipeline'`.

---

## 2. Kafka Verification (`VERIFIED`)

| Check | Observed Result |
|---|---|
| Broker & Cluster (`KafkaAdminClient`) | Cluster ID `5L6g3nShT-eMCtK--X86sw`, Broker `1` (`localhost:9092`, Controller `1`, `is_fenced: False`) |
| `lab.results.raw` | Topic ID `Cu1a3WLhRM2o4CQzi3_nQA`, `PartitionCount: 3`, `RF: 1`, `min.insync.replicas=1`; Partition offsets: `0: (0, 42)`, `1: (0, 33)`, `2: (0, 44)` (**119** historical messages) |
| `lab.results.dlq` | Topic ID `yYncddLKSaK5aNhrd5LChA`, `PartitionCount: 3`, `RF: 1`, `min.insync.replicas=1`; Partition offsets: `0: (0, 24)`, `1: (0, 22)`, `2: (0, 24)` (**70** historical messages) |
| Consumer Groups (`kafka-consumer-groups.sh`) | 6 historical test groups (`predictmed-inttest-11d55623`, `abb762ee`, `ac059bdf`, `b8ec63fc`, `e05e3cda`, `f24cc34b`); no live active consumers attached (`CONSUMER-ID: -`); `lab.results.raw` and `lab.results.dlq` were NOT modified. |
| Isolated Temp-Topic E2E Test | Created `predictmed.verify.temp.raw.baa11d1c` and `predictmed.verify.temp.dlq.baa11d1c`; published 1 valid `LabEvent` (`EVT-baa11d1c`), 1 schema-invalid JSON payload, and 1 malformed JSON payload (`{broken_json`); `LabEventConsumer.run(max_records=3)` processed `3` records, matched `valid_seen=['EVT-baa11d1c']`, routed `2` errors to temp DLQ (`['ValidationError', 'JSONDecodeError']`), and deleted both temp topics (`KafkaTopicsAfterCleanup: ['lab.results.dlq', 'lab.results.raw']`). |

---

## 3. Producer and Consumer Verification (`VERIFIED`)

- `tests/test_lab_event.py`: **3/3 passed** (valid `LabEvent`, empty `patient_id` rejection, `extra="forbid"` rejection).
- `tests/test_kafka_ingestion.py`: **13/13 passed** (valid processing, `ValidationError` / missing fields / unexpected fields / malformed JSON / invalid UTF-8 routing to DLQ preserving raw bytes, manual offset commit ordering on valid handler & DLQ ACK/failure, clean shutdown without autocommit, producer keying by `patient_id` & failure handling).

---

## 4. Historical Batch Ingestion Verification (`VERIFIED` read-only; full re-run skipped per rules)

- **Schema & Export Verification**: `test_export_phase3_to_jsonl_exact_counts_and_preservation` (**PASSED**) exported dev-20 dataset cleanly to `tmp_path`: `patient_timeline: 20`, `clinical_events: 3,366`, `insurance_events: 80`, `kidney_observations: 2,134` (preserving 10-char leading-zero phone numbers, `5` uninsured patients, `6` unlinked lab reports, `127` literal `NA` sodium records, `61` qualitative `UPROT_DS` rows, and `134` `EGFR` measurements in `mL/min/1.73 m2`).
- **Idempotency & Reprocessing Protection (Inspected in Source)**:
  - `spark_ingest.py`: Runs `_assert_no_conflicts()` before `MERGE INTO ... WHEN NOT MATCHED THEN INSERT *`, failing loudly on differing `original_values_json`, `source_traceability_json`, or kidney measurement values (`kidney_observations` updates only when `t.report_datetime IS NULL AND s.report_datetime IS NOT NULL`).
  - `feature_spark_ingest.py`: Merges on `(patient_id, index_date, lookback_days)`, updating only if `feature_schema_version` differs.
  - `v1_1_spark_ingest.py`: Canonical v1.1 ingestion uses `writeTo(...).createOrReplace()` (table replacement — full rerun intentionally NOT executed in Step 2); feature ingestion merges idempotently on `(patient_id, index_date, lookback_days, ingestion_source)`.

---

## 5. Spark Verification (`VERIFIED`)

- **Container & Runtime**: `predictmed-spark` (`apache/spark:3.5.7-java17-python3`, `healthy`), Spark `3.5.7`, Scala `2.12.18`, OpenJDK `17.0.16`, Python `3.10.12`.
- **Dependencies (`infra/phase5/spark/spark-defaults.conf` & Ivy cache)**: `org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.10.0`, `org.apache.iceberg:iceberg-aws-bundle:1.10.0`, `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.7` (`0 artifacts copied, 13 already retrieved`).
- **Read-Only Spark SQL Execution**: Succeeded against both `lakehouse.predictmed.*` and `lakehouse.predictmed_v1_1.*` (see reconciliation table below).
- **Concurrency Note**: Running two `spark-sql` invocations simultaneously inside `predictmed-spark` contended on the local embedded Derby `metastore_db` lock; execute Spark CLI commands sequentially.

---

## 6. Iceberg Namespace & Table Verification (`VERIFIED`)

### Namespace 1: `lakehouse.predictmed` (Dev-20 + Shared Feature Store)

| Table | Source / Expected Count | Iceberg Spark Count | Distinct PK Count | Snapshots | Current Snapshot ID | MinIO Warehouse Location |
|---|---:|---:|---:|---:|---:|---|
| `patient_timeline` | 20 (`patients.csv`) | 20 | 20 (`patient_id`) | 7 | `5436529394274701898` | `s3://predictmed-warehouse/predictmed/patient_timeline` |
| `clinical_events` | 3,366 | 3,366 | 3,366 (`event_id`) | 7 | `526022250387921040` | `s3://predictmed-warehouse/predictmed/clinical_events` |
| `insurance_events` | 80 | 80 | 80 (`event_id`) | 7 | `6548676314027572750` | `s3://predictmed-warehouse/predictmed/insurance_events` |
| `kidney_observations` | 2,134 | 2,134 | 2,134 (`result_id`) | 7 | `5018412513263845719` | `s3://predictmed-warehouse/predictmed/kidney_observations` |
| `patient_lab_features` | 134 (dev) + 49,843 (v1.1) = 49,977 | 49,977 | Isolated by `ingestion_source` (`134` vs `49,843` verified via PyIceberg) | 18 | `2396229657343643321` | `s3://predictmed-warehouse/predictmed/patient_lab_features` |

### Namespace 2: `lakehouse.predictmed_v1_1` (Isolated Canonical v1.1 Cohort — 10 Tables)

| Table | CSV Lines (excl. Header) | Iceberg Spark Count | Snapshots | Current Snapshot ID | MinIO Warehouse Location |
|---|---:|---:|---:|---:|---|
| `patients` | 10,000 | 10,000 (`10,000` distinct PK) | 1 | `3041866948859032539` | `s3://predictmed-warehouse/predictmed_v1_1/patients` |
| `encounters` | 138,134 | 138,134 | 1 | `8110489953447795634` | `s3://predictmed-warehouse/predictmed_v1_1/encounters` |
| `diagnoses` | 56,831 | 56,831 | 1 | `6291482846920976240` | `s3://predictmed-warehouse/predictmed_v1_1/diagnoses` |
| `vitals` | 139,522 | 139,522 | 1 | `7537988358369846309` | `s3://predictmed-warehouse/predictmed_v1_1/vitals` |
| `lab_reports` | 447,795 | 447,795 | 1 | `167844728745940059` | `s3://predictmed-warehouse/predictmed_v1_1/lab_reports` |
| `lab_results` | 3,793,908 | 3,793,908 (`3,793,908` distinct PK) | 1 | `8004008147392844561` | `s3://predictmed-warehouse/predictmed_v1_1/lab_results` |
| `prescriptions` | 282,502 | 282,502 | 1 | `5636691209229995549` | `s3://predictmed-warehouse/predictmed_v1_1/prescriptions` |
| `insurance_members` | 6,030 | 6,030 | 1 | `5528410867998523091` | `s3://predictmed-warehouse/predictmed_v1_1/insurance_members` |
| `insurance_policies` | 32,091 | 32,091 | 1 | `8478471135792163337` | `s3://predictmed-warehouse/predictmed_v1_1/insurance_policies` |
| `insurance_claims` | 5,070 | 5,070 | 1 | `2963228196955679035` | `s3://predictmed-warehouse/predictmed_v1_1/insurance_claims` |

- **Cohort Separation Verified**: `predictmed.patient_timeline` contains exclusively the `20` `HP*` development patients (`test_v1_1_canonical_and_isolated_feature_store_iceberg` + `test_live_health_and_all_20_patients`), completely isolated from the `10,000` `PAT*` v1.1 patients in `predictmed_v1_1.patients` (`8,248` non-test cohort patients exposed via `V11FeatureStore`).

---

## 7. MinIO Storage Verification (`VERIFIED`)

Verified inside `predictmed-minio` `/data/predictmed-warehouse` (`predictmed` and `predictmed_v1_1` prefixes), confirming persisted `.parquet` data files (`xl.meta` object dirs) across all 15 Iceberg tables:
- `predictmed`: `clinical_events` (`94`), `insurance_events` (`49`), `kidney_observations` (`272`), `patient_lab_features` (`3,711`), `patient_timeline` (`36`).
- `predictmed_v1_1`: `diagnoses` (`38`), `encounters` (`46`), `insurance_claims` (`32`), `insurance_members` (`10`), `insurance_policies` (`12`), `lab_reports` (`376`), `lab_results` (`88`), `patients` (`12`), `prescriptions` (`44`), `vitals` (`44`).

---

## 8. Data Consistency & Test Results (`VERIFIED` data/Iceberg; `FAILED` circular import in timeline tests)

- **Key Uniqueness & Timestamp Checks**:
  - Zero duplicate primary keys across `patient_timeline` (`20/20`), `clinical_events` (`3,366/3,366`), `insurance_events` (`80/80`), `kidney_observations` (`2,134/2,134`), `predictmed_v1_1.patients` (`10,000/10,000`), and `predictmed_v1_1.lab_results` (`3,793,908/3,793,908`).
  - `kidney_observations.report_datetime` is `100%` backfilled (`2,134/2,134` non-null).
  - Source CSV counts match Iceberg counts identically across all 10 `predictmed_v1_1` tables (`4,911,883` total rows; `145/145` validation checks passed in `docs/v1_1_validation_results.json`) and dev-20 exports (`3,466` canonical records -> `3,366` clinical + `80` insurance + `20` timeline rows).

- **Executed Test Suites**:

| Command | Outcome | Scope / Notes |
|---|---|---|
| `.venv/bin/python -m pytest -v tests/test_lab_event.py tests/test_kafka_ingestion.py tests/features/test_lab_trend_engine.py tests/features/test_v1_1_pipeline.py tests/lakehouse/test_historical_ingestion.py tests/lakehouse/test_v1_1_iceberg_integration.py tests/timeline/test_data_loader.py` | **37 passed (exit 0)** | Schema validation, Kafka unit + DLQ handling, feature trend engine, v1.1 pipeline, JSONL exporter, and read-only Iceberg reconciliation. |
| `.venv/bin/python -m pytest -v tests/api/test_iceberg_integration.py` | **3 passed (exit 0)** | Live read-only FastAPI + PyIceberg + MinIO integration (`HP00037`, `HP00048`, all 20 patients). |
| `.venv/bin/python -m pytest -v tests/timeline/test_timeline_engine.py` | **1 collection error (`FAILED`, exit 1)** | Circular import when `predictmed.timeline` is imported before `predictmed.features`. |

- **Intentionally Skipped Mutating Tests**:
  - `tests/test_kafka_integration.py`: Skipped because it publishes test records directly to `lab.results.raw` and `lab.results.dlq` (replaced with an isolated temporary-topic test that cleaned up after itself).
  - `tests/features/test_feature_store_integration.py`: Skipped because it runs `run_historical_ingestion()` and `run_feature_store_ingestion()` (`spark-submit` writes against Iceberg production tables).

---

## 9. Airflow Gap Assessment (`NOT CONFIGURED`)

- **Repository Check**: No Airflow containers, Compose services (`infra/kafka/compose.yaml`, `infra/phase5/compose.yaml`), `dags/` directories, `airflow.cfg`, or `apache-airflow` dependencies exist anywhere in `D:\PredictMed`.
- **Current Execution Mode**: Historical batch ingestion (`predictmed.lakehouse.pipeline`, `feature_pipeline`, `v1_1_pipeline`) runs manually/on-demand via Python modules invoking `docker exec predictmed-spark spark-submit ...`.
- **Requirements to Add Airflow Later**:
  1. Add Airflow Compose services (metadata DB/init, webserver, scheduler) or local WSL Airflow setup wired cleanly onto `infra/phase5` network / Docker socket or SparkSubmitOperator.
  2. Author versioned DAGs under an explicit `dags/` directory wrapping `v1_1_validator`, `run_historical_ingestion()`, `run_feature_store_ingestion()`, and `run_v1_1_iceberg_ingestion()` with idempotent execution locks and SLA alerts.

---

## 10. Errors and Recommended Fixes (No Changes Applied)

1. **`FAILED` — Circular Import in `tests/timeline/test_timeline_engine.py` (`ImportError`)**:
   - **Exact Error**: `ImportError: cannot import name 'RENAL_PANEL_TEST_CODES' from partially initialized module 'predictmed.timeline.kidney' (most likely due to a circular import)` triggered by `predictmed.timeline.__init__` -> `predictmed.timeline.kidney:11` (`from predictmed.features.units import normalize_unit_text`) -> `predictmed.features.__init__` -> `predictmed.features.generator:28` (`from predictmed.timeline.kidney import RENAL_PANEL_TEST_CODES`).
   - **Recommended Fix**: Move `RENAL_PANEL_TEST_CODES` / shared renal panel constants into a neutral constants module (or lazily import inside `features/generator.py` / avoid eager re-exports in `__init__.py`) so `predictmed.timeline` and `predictmed.features` can be imported in any order.
2. **`PARTIALLY VERIFIED` / Architectural Gap — No Streaming Kafka-to-Iceberg Sink Daemon**:
   - `LabEventConsumer` logs valid `LabEvent` payloads when started with `on_valid_event=None`; no Spark Structured Streaming job or background consumer daemon currently persists `lab.results.raw` events into Iceberg.
   - **Recommended Fix**: Define whether `lab.results.raw` events should stream into `kidney_observations` / `clinical_events` via Spark Structured Streaming or an explicit consumer sink service.
3. **`NOT CONFIGURED` — Airflow Orchestration**:
   - Batch pipelines run manually; add Airflow Compose + DAGs only when scheduled orchestration is desired.

---

## 11. Overall Pipeline Readiness

| Pipeline Stage | Status |
|---|---|
| Kafka Broker, Topics (`lab.results.raw`, `lab.results.dlq`), & DLQ Flow | **VERIFIED** (isolated temp-topic E2E verified; no active consumer daemon running) |
| Streaming Kafka-to-Iceberg Persistence | **NOT CONFIGURED** (validation/DLQ implemented; Iceberg sink not wired) |
| Historical Batch Ingestion & Feature Store (Dev-20 & Dataset v1.1) | **VERIFIED** (100% source-to-Iceberg reconciliation across all 15 tables) |
| Timeline Engine Test Suite (`tests/timeline/test_timeline_engine.py`) | **FAILED** (circular import during test collection) |
| Apache Spark & Iceberg REST Catalog & MinIO Storage | **VERIFIED** |
| Apache Airflow Orchestration | **NOT CONFIGURED** |

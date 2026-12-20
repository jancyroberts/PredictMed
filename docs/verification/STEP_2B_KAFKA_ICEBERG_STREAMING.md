# PredictMed — Step 2B: Kafka-to-Iceberg Real-Time Streaming Persistence

**Date:** 2026-12-17  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Implementation Status:** **COMPLETE** (Opt-in `streaming` Docker Compose service implemented and verified with isolated temporary Kafka topics and temporary Iceberg tables; production `lab.results.raw` consumption intentionally NOT auto-started)

---

## 1. Architecture & Event Flow

```text
Kafka Topic (`lab.results.raw`)
  │
  ▼  Spark Structured Streaming (`format("kafka")`, `groupIdPrefix`)
PySpark Micro-Batch (`foreachBatch(batch_df, batch_id)`)
  │  RDD partition validation via Python 3.10 stdlib (`predictmed.streaming.validation`)
  ├──► Valid `LabEvent` payloads
  │      ├── Intra-batch dedup (`row_number` by earliest `(kafka_partition, kafka_offset)` per `event_id`)
  │      └── Idempotent Iceberg `MERGE INTO lakehouse.predictmed.streaming_lab_events ON t.event_id = s.event_id WHEN NOT MATCHED THEN INSERT *`
  │
  └──► Invalid JSON / Invalid UTF-8 / `LabValidationError`
         └── Lossless DLQ envelope (`build_dlq_envelope`) -> Kafka DLQ Topic (`lab.results.dlq`) via `write.format("kafka")`
```

---

## 2. Files Created & Modified

| File | Role |
|---|---|
| `src/predictmed/streaming/__init__.py` | Host-safe package root exporting `StreamingConfig`, DDL/retry helpers, and validation utilities without importing `pyspark` eagerly. |
| `src/predictmed/streaming/config.py` | `StreamingConfig` dataclass and `from_env()` loader (Kafka bootstrap, topics, Iceberg target table, checkpoint dir, consumer group prefix, trigger interval, bounded retry config). |
| `src/predictmed/streaming/common.py` | Dependency-light DDL (`build_streaming_table_ddl`, `STREAMING_LAB_EVENTS_TABLE`, `STREAMING_INGESTION_SOURCE`) and exponential backoff retry helper (`retry_with_backoff`). |
| `src/predictmed/streaming/validation.py` | Python 3.10 stdlib-only validator mirroring `predictmed.schemas.lab_event.LabEvent` (`extra="forbid"`, finite float check, ISO-8601 + `"Z"` UTC handling, `resolve_point_in_time_timestamps()` semantics, `normalize_unit_text_stdlib`) and lossless DLQ envelope builder (`build_dlq_envelope`) matching `predictmed.kafka.consumer.build_dlq_message`. |
| `src/predictmed/streaming/iceberg_sink.py` | `ensure_streaming_table()`, `deduplicate_intra_batch()`, and `merge_valid_events_to_iceberg()` (`MERGE INTO ... WHEN NOT MATCHED THEN INSERT *` with `retry_with_backoff`). |
| `src/predictmed/streaming/job.py` | `spark-submit` Structured Streaming driver (`parse_args`, `process_micro_batch`, `run_streaming_job`, structured JSON logging, `--available-now` finite test mode). |
| `infra/phase5/compose.yaml` | Added opt-in `streaming-lab-ingest` service (`container_name: predictmed-streaming`, `profiles: ["streaming"]`), persistent volume `predictmed_streaming_checkpoints:/opt/spark/checkpoints`, Spark Derby isolation (`-Dderby.system.home=/tmp`), and driver healthcheck. |
| `infra/phase5/.env.example` | Added optional default environment variables for the streaming service. |
| `tests/streaming/test_streaming_validation_unit.py` | 11 unit tests validating `LabEvent` parity, DLQ encoding, retry/backoff behavior, config, and DDL. |
| `tests/streaming/test_streaming_iceberg_integration.py` | Isolated live Kafka -> Spark Structured Streaming -> Iceberg + MinIO E2E integration test with temp resources and full cleanup. |

---

## 3. Kafka Topic & Validation Design

- **Default Production Topics**:
  - Input: `lab.results.raw` (3 partitions, RF=1)
  - DLQ: `lab.results.dlq` (3 partitions, RF=1)
  - Default group prefix: `predictmed-streaming-iceberg` (`groupIdPrefix` option in Spark Structured Streaming Kafka source).
- **Validation Parity (`predictmed.streaming.validation`)**:
  - Inside `apache/spark:3.5.7-java17-python3` (Python `3.10.12`), neither `pydantic` nor `kafka-python` is installed.
  - `validate_kafka_lab_record()` implements exact parity with `LabEvent` (`extra="forbid"`, finite float validation, required non-empty strings, ISO-8601 timestamps including `"Z"` UTC conversion, `timestamp_semantics` resolution into `collection_datetime`, `report_datetime`, and `report_timestamp_missing`).
- **DLQ Behavior**:
  - Malformed UTF-8, invalid JSON, non-object JSON, empty values, extra keys, non-finite floats (`NaN`/`Inf`), and missing/invalid fields produce the lossless `build_dlq_envelope()` JSON containing `original_topic`, `original_partition`, `original_offset`, `original_key`, `original_payload_base64`, `original_payload_text`, `original_message`, `error_type`, `error_message`, and `failed_at`, written to the configured `dlq_topic`.

---

## 4. Iceberg Target Table Schema (`lakehouse.predictmed.streaming_lab_events`)

- **Isolation**: Append-only streaming table inside `lakehouse.predictmed` separate from `patient_timeline`, `clinical_events`, `insurance_events`, `kidney_observations`, `patient_lab_features`, and all 10 `lakehouse.predictmed_v1_1.*` tables.
- **Columns (`Iceberg v2`, `PARTITIONED BY (months(observed_at))`)**:
  - Clinical event fields: `event_id STRING NOT NULL`, `patient_id STRING NOT NULL`, `test_code STRING NOT NULL`, `test_name STRING NOT NULL`, `result_value DOUBLE NOT NULL`, `unit STRING NOT NULL`, `unit_normalized STRING`
  - Point-in-time timestamps: `observed_at TIMESTAMP_NTZ NOT NULL`, `observed_at_raw STRING NOT NULL`, `collection_datetime TIMESTAMP_NTZ`, `report_datetime TIMESTAMP_NTZ`, `report_timestamp_missing BOOLEAN NOT NULL`, `timestamp_semantics STRING`, `event_source STRING NOT NULL`
  - Kafka traceability & audit: `kafka_topic STRING NOT NULL`, `kafka_partition INT NOT NULL`, `kafka_offset BIGINT NOT NULL`, `kafka_key STRING`, `kafka_timestamp TIMESTAMP`, `ingestion_source STRING NOT NULL` (`kafka_structured_streaming`), `batch_id BIGINT NOT NULL`, `ingested_at TIMESTAMP NOT NULL`

---

## 5. Checkpoint, Recovery, Retries & Idempotency

- **Persistent Checkpoint Storage**: Docker named volume `predictmed_streaming_checkpoints` mounted at `/opt/spark/checkpoints` (`checkpoint_location=/opt/spark/checkpoints/streaming_lab_events`).
- **Delivery & Deduplication Semantics (Honest Scope)**:
  - Spark Structured Streaming `foreachBatch` provides **at-least-once** micro-batch execution: if a failure occurs after writes complete but before Spark commits the batch offset log, Spark replays that batch.
  - **Iceberg target persistence** is **idempotent / effectively-once** by `event_id` due to:
    1. Intra-batch deduplication (`deduplicate_intra_batch()` keeps the lowest `(kafka_partition, kafka_offset)` per `event_id`), and
    2. Cross-batch `MERGE INTO {target_table} AS t USING {staging} AS s ON t.event_id = s.event_id WHEN NOT MATCHED THEN INSERT *`.
  - **DLQ Kafka delivery** inside `foreachBatch` remains **at-least-once**: if DLQ send succeeds and the container crashes before Spark commits the checkpoint offset, the invalid record would be re-sent to `lab.results.dlq` on restart.
- **Transient Error Handling**: `retry_with_backoff` retries Iceberg DDL, DLQ Kafka writes, and `MERGE INTO` operations up to `max_transient_retries=3` with exponential backoff (`2.0s`, `4.0s`, `8.0s`) before failing loudly to preserve Spark's uncommitted checkpoint offset.

---

## 6. Operational Controls (Docker Compose `--profile streaming`)

Run from `D:\PredictMed\infra\phase5` (or `/mnt/d/PredictMed/infra/phase5`):

- **Start streaming service (resumes automatically if checkpoint exists)**:
  ```bash
  docker compose --profile streaming up -d --no-recreate streaming-lab-ingest
  ```
- **Check service status & healthcheck**:
  ```bash
  docker compose --profile streaming ps streaming-lab-ingest
  docker inspect predictmed-streaming --format "Status={{.State.Status}} Health={{.State.Health.Status}}"
  ```
- **View structured streaming logs**:
  ```bash
  docker compose --profile streaming logs -f --tail 100 streaming-lab-ingest
  ```
- **Stop streaming service (preserves checkpoint volume)**:
  ```bash
  docker compose --profile streaming stop streaming-lab-ingest
  ```
- **Resume from existing checkpoint**:
  ```bash
  docker compose --profile streaming start streaming-lab-ingest
  ```
- **Controlled checkpoint reset (USE WITH CAUTION)**:
  > **WARNING:** Resetting the Spark checkpoint discards processed Kafka offset metadata and causes replay from `KAFKA_STARTING_OFFSETS` (`earliest` by default). While `MERGE INTO ... ON t.event_id = s.event_id` deduplicates valid Iceberg rows, invalid messages replayed from Kafka will be re-emitted to `lab.results.dlq` unless `startingOffsets` is adjusted or DLQ consumers handle duplicate envelopes.
  ```bash
  docker compose --profile streaming stop streaming-lab-ingest
  docker compose --profile streaming rm -f streaming-lab-ingest
  docker volume rm predictmed_streaming_checkpoints
  docker compose --profile streaming up -d --no-recreate streaming-lab-ingest
  ```

---

## 7. Test Results & Verification Evidence

| Verification Check | Command | Outcome | Scope / Notes |
|---|---|---|---|
| Compose Profile Config | `docker compose -f infra/phase5/compose.yaml --profile streaming config --quiet` | **EXIT 0** | Validated `streaming-lab-ingest` YAML & volume definitions. |
| Streaming Unit Suite | `.venv/bin/python -m pytest -v tests/streaming/test_streaming_validation_unit.py` | **11 passed (exit 0)** | Schema parity with `LabEvent`, lossless DLQ envelopes, `NaN`/malformed rejection, backoff retries, DDL check. |
| Isolated E2E Streaming Integration | `.venv/bin/python -m pytest -v tests/streaming/test_streaming_iceberg_integration.py` | **1 passed (exit 0, `2m46s`)** | Temp topics (`predictmed.streaming.test.*`) + temp Iceberg table + temp checkpoint: valid ingestion, intra-batch dedup, invalid JSON + schema DLQ routing, restart + checkpoint resume + cross-batch duplicate replay rejection, Iceberg REST failure (`nonexistent-rest:8181`) + clean recovery, zero historical table impact, and full cleanup. |
| Full Non-Integration Regression | `.venv/bin/python -m pytest -m "not integration" -v` | **129 passed, 8 deselected (exit 0, `2m04s`)** | Covers API, Module 11, Module 12, Module 13, features, timeline, Kafka unit, and streaming unit suites. |
| Read-Only Lakehouse & API Integration | `.venv/bin/python -m pytest -v tests/lakehouse/test_historical_ingestion.py tests/lakehouse/test_v1_1_iceberg_integration.py tests/api/test_iceberg_integration.py` | **6 passed (exit 0, `2m23s`)** | Confirmed dev-20 (`20`), v1.1 (`10` canonical tables), and `patient_lab_features` (`134` + `49,843`) intact. |
| Frontend Regression | `cd frontend && npm run lint && npm test` | **0 lint warnings/errors; 14/14 Vitest passed** | Confirmed zero dashboard regressions. |
| Resource Cleanup & Topic Isolation | `KafkaAdminClient.list_topics()`, REST `/v1/namespaces/predictmed/tables` | **Verified** | Only `lab.results.raw`, `lab.results.dlq`, `__consumer_offsets`, and the 5 pre-existing `predictmed` tables remain. |
| Locked Test-Partition SHA-256 Hashes | `Get-FileHash -Algorithm SHA256 ...` | **4/4 MATCH** | Module 11 `90d` (`30ed86a7...`), `180d` (`b7eea1ef...`); Module 13 `180d` (`d13d1423...`), `90d` (`886c678c...`). |

*(Operational note discovered during testing: `predictmed-iceberg-rest` logged `[SQLITE_BUSY]` against `/home/iceberg/iceberg_catalog.db` after an earlier host container restart, resolved by restarting `predictmed-iceberg-rest`; also `ensure_streaming_table()` was updated to check existing namespaces/tables before executing DDL.)*

---

## 8. Known Limitations & Deployment Distinction

1. **Production-Topic Consumer Intentionally Not Auto-Started**: Per Step 2B instructions, `streaming-lab-ingest` uses Compose `profiles: ["streaming"]` and was NOT started against `lab.results.raw` (which still holds the 119 historical integration-test records). Before enabling it against `lab.results.raw`, decide whether `KAFKA_STARTING_OFFSETS` should be `"latest"` (only new events) or `"earliest"` (backfill existing `lab.results.raw` messages into `streaming_lab_events`).
2. **At-Least-Once DLQ Delivery**: While Iceberg persistence is idempotent by `event_id` via `MERGE INTO`, a crash right after DLQ send and before Spark checkpoint commit can emit duplicate DLQ envelopes on retry.
3. **Standalone SQLite Iceberg Catalog Fixture**: `apache/iceberg-rest-fixture:1.10.0` uses SQLite (`JdbcCatalog`); concurrent catalog DDL operations across separate Spark drivers can trigger `[SQLITE_BUSY]` contention, mitigated in `streaming-lab-ingest` by `-Dderby.system.home=/tmp`, `retry_with_backoff`, and checking table/namespace existence prior to DDL.

# PredictMed — Phase 5: Infrastructure Assessment & Architecture Proposal

## 1. Current Environment Findings

### Git & Repository State
- **Branch / Tree:** `master`, `nothing to commit, working tree clean`.
- **Recent Commits:**
  - `4d97307` — `Complete Phase 3 longitudinal patient timeline engine`
  - `f4ca5c4` — `Complete Phase 4 Kafka ingestion pipeline`
  - `6904af7` — `Baseline before Phase 4 Kafka ingestion completion`
- **Project Structure:**
  - `src/predictmed/data/` — Read-only 10-table CSV loader (`loader.py`)
  - `src/predictmed/timeline/` — Unified `TimelineEvent`/`PatientTimeline` models (`schema.py`), chronological builder (`builder.py`), and kidney observation extractor (`kidney.py`)
  - `src/predictmed/schemas/` — Kafka `LabEvent` schema (`lab_event.py`)
  - `src/predictmed/kafka/` — Reusable `LabEventProducer` (`producer.py`) and manual-commit DLQ-aware `LabEventConsumer` (`consumer.py`)
  - `infra/kafka/compose.yaml` — Standalone Apache Kafka 4.4.0 Compose stack
  - `tests/` — 32 passing tests (17 Phase 4 Kafka/schema tests + 15 Phase 3 loader/timeline tests)
  - `docs/` — `DATASET_PHASE2_AUDIT.md`, `TIMELINE_ENGINE_PHASE3.md`, `KAFKA_PHASE4.md`
  - `data/raw/` — Extracted 20-patient verified synthetic development dataset (ignored via `/data/` in `.gitignore`)

### Python & Host Tooling
- **Virtual Environment (`.venv`):** Python `3.12.3` with `pydantic==2.14.4`, `pandas==3.1.2`, `numpy==2.5.5`, `pandera==0.36.0`, `kafka-python==3.0.13`, `pytest==9.2.0`. Neither `pyspark` nor `pyiceberg` is installed yet.
- **Java Runtime in WSL2:** `java: command not found` on the Ubuntu 24.04 host. Running Spark inside a dedicated Java 17 Docker container avoids modifying the host OS and keeps runtime dependencies isolated.

---

## 2. Docker & Kafka Status

- **Docker Engine / Desktop:** Docker Engine `29.10.1` (`API 1.57`, `Docker Desktop 4.102.0`), Docker Compose `v5.8.1`.
- **Running Containers:**
  - `predictmed-kafka` (`apache/kafka:4.4.0`, up ~3 hours, `650.3 MiB` RAM / `3.77%` CPU, no Docker `HEALTHCHECK` configured).
  - Exited leftover container: `sweet_goodall` (`hello-world`, exited 3 hours ago).
- **Docker Networks:** `bridge`, `host`, `none`, and `kafka_default` (`172.18.0.0/16`). `predictmed-kafka` is attached to `kafka_default` at `172.18.0.2` with DNS aliases `predictmed-kafka` and `kafka`.
- **Docker Volumes:** `kafka_kafka_data` (persistent `/var/lib/kafka/data`) plus two anonymous Kafka container volumes (`de7c9ecd...` for `/etc/kafka/secrets` and `3d2ab6d6...` for `/mnt/shared/config`).
- **Kafka Listeners & Topics (`infra/kafka/compose.yaml`):**
  - Mode: Single-node KRaft (`broker,controller`), `KAFKA_NUM_PARTITIONS=3`, replication factor `1`.
  - Listeners: `INTERNAL://kafka:29092` (for containers on `kafka_default`) and `EXTERNAL://localhost:9092` (host access).
  - Existing topics:
    - `lab.results.raw` — 3 partitions, RF=1, `min.insync.replicas=1`, leader/ISR=1
    - `lab.results.dlq` — 3 partitions, RF=1, `min.insync.replicas=1`, leader/ISR=1
    - `__consumer_offsets` — 50 partitions

---

## 3. Hardware & Resource Constraints

- **Physical Host:** 16 GiB RAM (`16,786,780,160` bytes), 13th Gen Intel Core i5-13420H (12 logical CPUs), no `.wslconfig` override present.
- **WSL2 & Docker Desktop Effective Budget:** Because WSL2 defaults to 50% of physical host RAM, both Ubuntu 24.04 and Docker Desktop share **7.6 GiB (`7.575 GiB`) RAM** and `2.0 GiB` swap.
  - Current usage: `1.5 GiB` used (including `650.3 MiB` for `predictmed-kafka`), leaving **`6.1 GiB` available RAM**.
- **Disk Space:**
  - WSL2 root (`/`): `1007 GB` total, **`954 GB` available** (1% used).
  - Windows `C:\` (`/mnt/c`, where Docker Desktop's `ext4.vhdx` lives): `324 GB` total, **`48 GB` available** (86% used).
- **Sizing Implication:** A multi-worker Spark cluster (`master` + multiple `workers` + Jupyter + Hive Metastore + Postgres) would exceed the `6.1 GiB` free WSL2 RAM and consume excessive `C:\` disk space. A **single-node Spark container running in `local[2]` mode** (or on-demand `docker compose run --rm` batch/micro-batch jobs) plus lightweight `minio` and `iceberg-rest` containers keeps total Phase 5 memory footprint comfortably under ~3.0–3.5 GiB alongside Kafka.

---

## 4. Recommended Component Versions & Kafka Compatibility

| Component | Recommended Image / Artifact | Compatibility & Rationale |
| --- | --- | --- |
| **Kafka Broker** | `apache/kafka:4.4.0` *(keep untouched)* | Already running in KRaft mode; exposes `kafka:29092` on `kafka_default`. |
| **Apache Spark** | `apache/spark:3.5.7-java17-python3` | Spark `3.5.x` (Scala `2.12`, Java `17`, Python `3`) is mature LTS and avoids Spark 4.0 Iceberg runtime fragmentation. Java 17 satisfies modern Kafka client & Iceberg requirements. |
| **Spark-Kafka Connector** | `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.7` | Bundles Kafka 3.x `kafka-clients`; Apache Kafka `4.4.0` brokers maintain backward wire-protocol compatibility with 3.x fetch/produce/offset APIs. Connects internally via `kafka:29092`. |
| **Apache Iceberg Runtime** | `org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.10.0` | Matches Spark `3.5` and Scala `2.12`; supports Iceberg v2 tables, `MERGE INTO`, schema evolution, and hidden partitioning. |
| **Iceberg S3 Bundle** | `org.apache.iceberg:iceberg-aws-bundle:1.10.0` | Provides `S3FileIO` + AWS SDK v2 required by Spark and Iceberg REST catalog to talk to MinIO without fragile `hadoop-aws` S3A classpath conflicts. |
| **Iceberg Catalog** | `apache/iceberg-rest-fixture:1.10.0` *(or pinned latest matching tag)* | Lightweight official OpenAPI REST catalog container with `S3FileIO` support (`http://iceberg-rest:8181`). |
| **Object Storage** | `minio/minio` (pinned release tag) + `minio/mc` | Standard lightweight local S3-compatible object store (`9000` S3 API, `9001` Console) with path-style access (`s3.path-style-access=true`). |

---

## 5. Proposed Architecture & Catalog Choice

### End-to-End Data Flow

```text
  Verified Phase 3 Dataset (20 patients)        Live Kafka Stream (lab.results.raw)
  load_predictmed_dataset() + builder.py        key=patient_id, validated / DLQ-guarded
                 │                                             │
                 │ (Batch bootstrap /                          │ (Structured Streaming /
                 │  JSONL or Parquet staging)                  │  micro-batch Trigger(availableNow=True))
                 ▼                                             ▼
          ┌──────────────────────────────────────────────────────────┐
          │        PySpark 3.5.7 + Iceberg 1.10.0 (local[2])         │
          │  • Parse & validate payloads; route malformed -> DLQ     │
          │  • Preserve raw values, units, nullability & provenance  │
          │  • Deduplicate & upsert via Iceberg MERGE INTO (event_id)│
          └──────────────────────────┬───────────────────────────────┘
                                     │ S3FileIO (path-style) + REST Catalog
                    ┌────────────────┴────────────────┐
                    ▼                                 ▼
      Iceberg REST Catalog                     MinIO Object Storage
      (http://iceberg-rest:8181)               (s3://predictmed-warehouse/)
      Metadata / table pointers                Parquet data files, manifests,
                                               snapshots & Spark checkpoints
```

### Catalog Comparison

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **Iceberg REST Catalog (`iceberg-rest-fixture`)** | OpenAPI standard; single lightweight container; works identically across Spark, PyIceberg, Trino, and future Airflow without shared filesystem locks. | Requires one extra ~250–350 MiB container. *(Note: default in-memory/SQLite fixture catalog state should be backed by a persistent volume/JDBC URI for restarts.)* | **Recommended** |
| **Hadoop Catalog (`s3a://` path-based)** | Zero extra service container. | Weak atomic commit guarantees on object stores; deprecated/discouraged for concurrent writers and multi-engine access. | Not recommended |
| **Hive Metastore + Postgres** | Traditional Spark/Airflow integration. | Heavyweight (2+ containers, JVM HMS + Postgres, ~1+ GiB extra RAM, complex S3A configuration). | Too heavy for 7.6 GiB WSL2 RAM |
| **Project Nessie / Apache Polaris** | Git-like branching / enterprise RBAC. | Unnecessary operational complexity for single-laptop Phase 5 development. | Overkill for local dev |

### Pipeline Reliability & Data Integrity Rules
- **Idempotency & Deduplication:** All writes into Iceberg use `MERGE INTO` keyed on `event_id` (and `patient_id` where partitioned), eliminating duplicates from Phase 4 at-least-once Kafka delivery or batch replays.
- **Historical Preservation Policy:** Existing records are **never overwritten silently**. Corrections/updates use deterministic merge rules (insert new `event_id`s; for matching `event_id`s, skip identical records or update only when `ingested_at` / source revision explicitly supersedes, preserving Iceberg snapshot history for time-travel audit).
- **Late-Arriving Events:** Streaming queries use `event_time` (`event_date`) for Iceberg table partitioning while Iceberg `MERGE INTO` handles late arrivals without rejecting older partitions (`ingested_at` tracks arrival time separately from clinical `event_date`).
- **Clinical vs. Insurance Separation:** Clinical events and insurance events land in separate Iceberg tables (`clinical_events` and `insurance_events`) matching Phase 3's strict `event_type` boundary.
- **DLQ Isolation:** Invalid Kafka payloads continue routing to `lab.results.dlq` (`lab.results.dlq` stays the dead-letter sink; Spark streaming rejects any unparseable record into a dead-letter path/topic rather than polluting Iceberg tables).

---

## 6. Storage Design Proposal (Apache Iceberg v2)

All tables live under namespace `predictmed` in catalog `lakehouse` (`s3://predictmed-warehouse/`), initialized from the 20 verified patients (`HP00007`–`HP00054`) and Phase 3 timeline output (`3,446` total events: `3,366` clinical + `80` insurance):

### 1. `predictmed.clinical_events`
- **Granularity:** One row per clinical `TimelineEvent` (`Encounter`, `Diagnosis`, `Vital`, `Laboratory Report`, `Laboratory Result`, `Prescription`).
- **Dedup / Primary Key:** `(patient_id, event_id)` (globally unique `event_id` e.g. `labres:RES000607`, or Kafka `event_id`).
- **Partitioning:** `months(event_date)` (lightweight for a ~19-month, 3,366-row development dataset while keeping partition count small; optional `bucket(4, patient_id)` only at larger scale).
- **Schema:**
  - `event_id` (`STRING`, non-null)
  - `patient_id` (`STRING`, non-null)
  - `event_type` (`STRING`, constant `'clinical'`)
  - `event_category` (`STRING` — 6 allowed clinical categories)
  - `event_date` (`TIMESTAMP_NTZ` — naive source timestamp; `DATE` values stored at `00:00:00` with `date_precision='date'`)
  - `event_date_raw` (`STRING`, nullable — exact original CSV string)
  - `date_precision` (`STRING` — `'date'` or `'datetime'`)
  - `source_table` (`STRING`), `source_record_id` (`STRING`), `encounter_id` (`STRING`, nullable)
  - `title` (`STRING`), `description` (`STRING`)
  - `structured_data_json` (`STRING` — full typed payload JSON preserving nulls)
  - `original_values_json` (`STRING` — exact verbatim CSV strings & units)
  - `ingestion_source` (`STRING` — `'phase3_batch'` or `'kafka_stream'`)
  - `ingested_at` (`TIMESTAMP_NTZ` / `TIMESTAMP`)

### 2. `predictmed.insurance_events`
- **Granularity:** One row per insurance `TimelineEvent` (`Insurance Membership`, `Policy`, `Claim`), linked strictly via verified `patients.insurance_member_id` (15 linked patients, 5 unlinked).
- **Dedup / Primary Key:** `(patient_id, event_id)`.
- **Partitioning:** `years(event_date)` (covers `2022`–`2026`, 80 rows).
- **Schema:** Mirrors `clinical_events` (`event_type='insurance'`, `encounter_id` always `NULL`), plus extracted nullable indexed columns (`insurance_member_id`, `policy_id`, `claim_id`, `claim_status`, `currency='INR'`, `bill_amount`, `approved_amount`, `rejected_amount` as `DECIMAL(12,2)`).

### 3. `predictmed.kidney_observations`
- **Granularity:** One row per kidney-related `Laboratory Result` (`2,134` renal-panel rows across 19 analytes, including `769` core-7 rows and `127` Sodium `'NA'` rows).
- **Dedup / Primary Key:** `(patient_id, result_id)` (links back to `clinical_events` via `event_id = concat('labres:', result_id)` and `lab_report_id`).
- **Partitioning:** `months(observed_at)`.
- **Schema:**
  - `result_id` (`STRING`), `event_id` (`STRING`), `patient_id` (`STRING`), `lab_report_id` (`STRING`), `encounter_id` (`STRING`, nullable)
  - `observed_at` (`TIMESTAMP_NTZ`, nullable), `observed_at_raw` (`STRING`, nullable)
  - `test_code` (`STRING` — preserves literal `'NA'`), `test_name` (`STRING`)
  - `result_value` (`DOUBLE`, nullable — `NULL` for qualitative dipstick `UPROT_DS`)
  - `result_text` (`STRING`, nullable — preserves `'1+'`, `'Trace'`, etc.)
  - `unit` (`STRING`, nullable — preserves `'mL/min/1.73 m2'` verbatim)
  - `unit_normalized` (`STRING`, nullable — helper comparison field `'ml/min/1.73 m2'`)
  - `reference_range` (`STRING`, nullable), `result_flag` (`STRING`, nullable), `test_method` (`STRING`, nullable)
  - `ingested_at` (`TIMESTAMP`)

### 4. `predictmed.patient_timeline`
- **Granularity:** Patient-level summary / curated longitudinal index (1 row per verified patient = 20 rows, plus snapshot/version tracking via Iceberg snapshots).
- **Dedup / Primary Key:** `patient_id` (`^HP\d{5}$`).
- **Partitioning:** Unpartitioned (`20` rows).
- **Schema:**
  - `patient_id` (`STRING`), `insurance_member_id` (`STRING`, nullable)
  - `date_of_birth` (`DATE`), `gender` (`STRING`), `registration_date` (`DATE`), `blood_group` (`STRING`)
  - `demographics_json` (`STRING` — preserves leading-zero `phone_number` and coarse synthetic metadata)
  - `clinical_event_count` (`INT`), `insurance_event_count` (`INT`), `undated_event_count` (`INT`)
  - `first_event_date` (`TIMESTAMP_NTZ`), `last_event_date` (`TIMESTAMP_NTZ`)
  - `data_quality_warnings` (`ARRAY<STRING>`)
  - `source_traceability_json` (`STRING`)
  - `updated_at` (`TIMESTAMP`)

**Undated Events Handling:** Any record with `event_date IS NULL` goes to `clinical_events` / `insurance_events` with `event_date = NULL` (Iceberg places null partition keys cleanly into a null partition without fabricating dates) and is counted in `patient_timeline.undated_event_count`.

---

## 7. Docker Compose Design Proposal (`infra/phase5/`)

To leave `infra/kafka/compose.yaml` untouched, Phase 5 services belong in a separate Compose file:
- `infra/phase5/compose.yaml`
- `infra/phase5/.env.example` (committed template with placeholders only; real `infra/phase5/.env` ignored by `.gitignore`)

### Services & Resource Budget (Target <= 3.2 GiB RAM for Phase 5 + 0.65 GiB Kafka)

| Service | Image | Ports | Memory Limit | Purpose & Healthcheck |
| --- | --- | --- | --- | --- |
| `minio` | `minio/minio` | `9000:9000` (S3), `9001:9001` (UI) | `512m` | Local S3 storage (`minio_data` volume); healthcheck `curl -f http://localhost:9000/minio/health/live`. |
| `minio-init` | `minio/mc` | — | `128m` | One-shot init (`depends_on: minio` healthy) creating `predictmed-warehouse` and `predictmed-checkpoints` buckets, then exits. |
| `iceberg-rest` | `apache/iceberg-rest-fixture` | `8181:8181` | `512m` | Iceberg REST catalog backed by `S3FileIO` (`http://minio:9000`) + local SQLite/metadata volume (`iceberg_catalog_data`) so table registrations survive restarts. |
| `spark` | `apache/spark:3.5.7-java17-python3` | `4040:4040` (UI) | `2048m` | Lightweight PySpark runner (`local[2]`, driver memory `1536m`), mounting repo `src/` and `data/` read-only plus cached Ivy/Maven JAR volume (`spark_ivy_cache`) so `--packages` downloads once. |

### Networking & Credentials
- Attach Phase 5 services to the existing external `kafka_default` network (`networks: kafka_default: external: true`) plus an internal `phase5_net` bridge, allowing `spark` to consume Kafka internally via `kafka:29092` while reaching `minio:9000` and `iceberg-rest:8181`.
- Store `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_REGION` exclusively in `infra/phase5/.env` (gitignored via existing `.env` rule in `.gitignore`).

---

## 8. Phased Implementation Plan

1. **MinIO Setup & Validation:** Add `infra/phase5/compose.yaml` + `.env.example`, start `minio` + `minio-init`, verify buckets `predictmed-warehouse` and `predictmed-checkpoints` and health endpoint.
2. **Iceberg Catalog Setup:** Start `iceberg-rest` configured with `S3FileIO` and path-style MinIO access; verify `/v1/config` and `/v1/namespaces` endpoints.
3. **Spark Configuration:** Configure Spark session helper (`spark.sql.extensions=IcebergSparkSessionExtensions`, catalog `lakehouse`, S3 endpoint/credentials, Ivy JAR cache for Iceberg `1.10.0` + `spark-sql-kafka-0-10_2.12:3.5.7`).
4. **Spark Connection to Kafka:** Verify read connectivity from `spark` container to `kafka:29092` (`lab.results.raw`) in batch (`startingOffsets="earliest"`) without disrupting Phase 4 consumers.
5. **Iceberg Table Creation:** Define DDL / PySpark table creation scripts for `clinical_events`, `insurance_events`, `kidney_observations`, and `patient_timeline`.
6. **Initial Batch Ingestion (20 Verified Patients):** Export/load Phase 3 `build_all_patient_timelines()` + `extract_all_kidney_observations()` outputs into the 4 Iceberg tables via Spark, reconciling exact counts (`3,366` clinical, `80` insurance, `2,134` kidney observations, `20` patient timelines).
7. **Incremental Kafka Event Ingestion:** Implement Spark micro-batch consumer (`Trigger(availableNow=True)` / Structured Streaming) mapping validated `lab.results.raw` events into `clinical_events` and `kidney_observations`, routing malformed/invalid records to DLQ.
8. **Deduplication & Late-Event Handling:** Implement Spark `foreachBatch` + `MERGE INTO` on `(patient_id, event_id)` / `(patient_id, result_id)` and test duplicate replay + late-arriving historical `observed_at` events.
9. **Data Validation & Automated Tests:** Add Phase 5 unit/integration tests verifying MinIO persistence, Iceberg row reconciliation, deduplication idempotency, unit preservation (`mL/min/1.73 m2`), literal `'NA'` Sodium preservation, and Phase 3/4 non-regression.

### Inspecting Iceberg Data Before Airflow Is Introduced
- **Spark SQL / PySpark CLI (`docker compose exec spark /opt/spark/bin/spark-sql`):** Run `SELECT COUNT(*)`, `SELECT * FROM lakehouse.predictmed.kidney_observations`, and inspect Iceberg metadata tables directly:
  - `SELECT * FROM lakehouse.predictmed.clinical_events.snapshots;`
  - `SELECT * FROM lakehouse.predictmed.clinical_events.history;`
  - `SELECT * FROM lakehouse.predictmed.clinical_events.files;`
  - `SELECT * FROM lakehouse.predictmed.clinical_events.partitions;`
- **MinIO Console (`http://localhost:9001`):** Browse Parquet data files, manifest lists, and `metadata/*.metadata.json` under `predictmed-warehouse/`.
- **Optional Lightweight Python Inspection (`pyiceberg`):** Can be queried directly from `.venv` via REST URI `http://localhost:8181` without starting a JVM Spark driver.

---

## 9. Risks & Unresolved Decisions

1. **WSL2 7.6 GiB RAM Ceiling:** Without a `.wslconfig` increase (or with heavy Spark driver settings), running Kafka + MinIO + REST Catalog + Spark concurrently can hit OOM if `spark.driver.memory` exceeds ~`1.5 GiB` or multiple executors are spawned. Strict container `mem_limit`s and `local[2]` execution are required.
2. **Windows `C:\` Disk Headroom (48 GB free):** Docker image layers (`apache/spark` + Iceberg/Kafka Maven JARs + MinIO) must be cached cleanly and pruned of unused containers/images so `C:\` does not fill up.
3. **REST Fixture Metadata Persistence:** Default `apache/iceberg-rest-fixture` uses an embedded/in-memory or container-local SQLite catalog DB unless `CATALOG_URI=jdbc:sqlite:file:/catalog/iceberg_catalog.db` is mounted on a persistent Docker volume; this must be configured so catalog tables survive container restarts.
4. **Kafka `LabEvent` vs. Qualitative `UPROT_DS` & Unit Mismatch:** Phase 4 `LabEvent` (`value: float`, `unit: str`, `mL/min/1.73m2` in demo) differs from CSV `lab_results.csv` (qualitative `UPROT_DS` with `value=NULL`, `unit=NULL`; eGFR `'mL/min/1.73 m2'`). Phase 5 streaming ingestion must handle how Kafka-ingested labs reconcile with qualitative/batch timeline rows without altering Phase 4 unless approved.
5. **Kafka 4.4.0 vs. Spark 3.5.7 Client Integration Testing:** Wire-protocol compatibility between `spark-sql-kafka-0-10_2.12:3.5.7` and `apache/kafka:4.4.0` (especially `AdminClient` / offset listing) must be verified empirically in Stage 4 before building streaming jobs on top of it.
6. **Airflow & Downstream Consumers:** `infra/phase5/compose.yaml` should use explicit network and catalog names so Phase 6/Airflow can trigger Spark jobs against the same `lakehouse` REST catalog later without re-architecting storage.

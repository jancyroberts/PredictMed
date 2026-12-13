# PREDICTMED — COMPLETE TECHNICAL PROJECT DOCUMENTATION

**Subtitle:** Agentic AI for CKD Deterioration Detection  
**Hackathon:** Virtusa Season 6 | **Team:** VCSE_SIT | **Use Case:** HIL Use Case 2 – Payer Context  
**Repository Root:** `/home/jancy/predictmed` | **Generated Date:** 2026-12-09  

> **Audit & Implementation Scope Notice:** This report was generated strictly from direct inspection of `/home/jancy/predictmed`, its source files, Docker Compose configurations, running containers, Iceberg schemas, and non-destructive test outputs. Every module is explicitly classified as **Completed & Verified**, **Implemented (Unverified Live/Requires Caution)**, **Partially Implemented**, or **Planned / Not Yet Implemented**. PredictMed currently operates on a **20-patient synthetic software-test dataset** and is **not** a clinically validated diagnostic or coverage-decision system.

---

## Table of Contents

1. Executive Summary
2. Project Overview, Problem Statement & Objectives
3. Project Directory & File Structure Audit
4. Complete Technology Stack
5. Architecture Diagrams (Implemented vs. Planned)
6. Module-Wise Technical Documentation
7. End-to-End System Workflows
8. Database & Iceberg Lakehouse Storage Design
9. FastAPI Backend API Documentation
10. React Dashboard Documentation
11. Infrastructure & Docker Topology
12. Testing & Validation Evidence
13. Project Completion Matrix & Future Development Roadmap
14. Security, Data Quality & Clinical Safety
15. Conclusion
16. Glossary of Technologies

---

## 1. Executive Summary

PredictMed is a full-stack healthcare data engineering and clinical decision-support prototype built for **Virtusa Season 6 (Team VCSE_SIT — HIL Use Case 2: Payer Context)**. The implemented platform ingests longitudinal hospital and payer datasets for **20 synthetic patients**, validates and stores historical clinical, kidney-observation, and insurance records inside **Apache Iceberg v2 tables on MinIO object storage**, exposes strictly read-only patient and timeline APIs via **FastAPI + PyIceberg + PyArrow**, and presents interactive clinical visualizations through a **React + TypeScript + Vite + Recharts** dashboard.

Across the end-to-end architecture audit conducted on `2026-12-09`:
- **Phases 2–3 (Dataset Audit & Patient Timeline Engine):** Completed and verified across all **10 CSV tables** (`3,446` source clinical + insurance events, `20` patients, `2,134` renal-panel observations).
- **Phase 4 (Apache Kafka Real-Time Ingestion):** Implemented and unit-tested (`LabEvent` validation, `patient_id` key routing, base64 raw-byte Dead Letter Queue on `lab.results.dlq`, manual offset commit, at-least-once semantics). Continuous Spark Structured Streaming ingestion from `lab.results.raw` into Iceberg has **not** yet been implemented (connector read connectivity is verified).
- **Phase 5 (MinIO + Iceberg REST Catalog + Apache Spark Historical Ingestion):** Completed and verified (`20` `patient_timeline`, `3,366` `clinical_events`, `80` `insurance_events`, `2,134` `kidney_observations` rows stored across `70` MinIO objects with idempotent insert-only `MERGE INTO` verification).
- **Backend Stages 1–2 (FastAPI + PyIceberg):** Completed and verified (`6` HTTP `GET` routes, `404`/`422`/`503` sanitized handlers, explicit Vite CORS policy).
- **Frontend Stage 1 (React Clinical Dashboard):** Completed and verified via Vitest, TypeScript build, `oxlint`, and live browser inspection across all screens.
- **Unimplemented Future Scope:** **Apache Airflow orchestration**, **CKD progression/eGFR slope ML risk models**, **Agentic AI multi-step clinical reasoning**, **real-time threshold clinical alert generation**, and **persisted Care Manager review workflows** are **not yet implemented** and are clearly marked as planned or read-only UI shells.

---

## 2. Project Overview, Problem Statement & Objectives

### Problem Statement
In payer-clinical care management for Chronic Kidney Disease (CKD), patient telemetry arrives fragmented across hospital encounters, vital signs, outpatient/inpatient laboratory panels, medications, and payer membership/policy/claim systems. Common operational pitfalls include:
1. Silent corruption of lab codes (e.g., Sodium `"NA"` coerced to `NULL` by CSV parsers) and patient phone leading zeros.
2. Premature imputation of missing tests, qualitative dipstick values (`UPROT_DS`), or missing reference ranges as `"Normal"`.
3. Invalid mixing of payer claim events into clinical timelines without verified hospital encounter foreign keys.
4. Lack of snapshot isolation, deterministic deduplication, and source-row auditability across batch and streaming pipelines.

### Project Objectives
- **Lossless Longitudinal Timeline:** Unify 10 heterogeneous clinical and payer CSV tables for 20 selected patients without fabricating timestamps, encounter joins, or clinical diagnoses.
- **Reliable Real-Time Event Ingress:** Validate streaming `LabEvent` JSON payloads over Apache Kafka with manual offset commits and raw-byte Dead Letter Queue isolation.
- **Open Lakehouse Storage:** Persist versioned, partition-pruned Apache Iceberg v2 tables over S3-compatible MinIO storage via an OpenAPI Iceberg REST Catalog.
- **Read-Only Clinical API & Interactive UI:** Expose schema-validated FastAPI endpoints backed by PyIceberg/PyArrow and render chronological timelines, non-interpolated Recharts kidney trends, and isolated payer records in React.
- **Human-in-the-Loop (HIL) Transparency:** Clearly separate verified backend observations/data-quality notices from future AI/risk scoring modules.

---

## 3. Project Directory & File Structure Audit

Inspection of `/home/jancy/predictmed` confirms the active workspace structure below. **Note:** No root `scripts/` directory or `airflow/` directory exists in the repository; dataset builder scripts reside inside `data/raw/PredictMed_Initial_Development_Dataset/documentation/build_scripts/` and were not executed.

### 3.1 Top-Level Directory & Configuration Files

| Path | Responsibility & Functionality | Connected Modules | Status |
|---|---|---|---|
| `.gitignore` | Ignores `.venv/`, `__pycache__/`, `.env`, `.env.*` (preserving `!.env.example`), `/data/`, `node_modules/`, `dist/`, `.egg-info/`, logs | Git, `infra/phase5/`, `frontend/` | Completed & Verified |
| `pyproject.toml` | Package metadata (`predictmed 0.1.0`, `requires-python >=3.12`), setuptools `src/` discovery, pinned runtime/dev dependencies, pytest config (`pythonpath=["src"]`, `integration` marker) | Python `.venv`, `src/predictmed/`, `tests/` | Completed & Verified |
| `data/` | Immutable raw synthetic dataset archive (`PredictMed_Initial_Development_Dataset.zip`) and extracted CSV/Excel/report files (Git-ignored) | `src/predictmed/data/loader.py` | Completed & Verified |
| `docs/` | Phase-by-phase technical design, audits, runbooks, and this consolidated technical report (`12` markdown docs + PDF) | Human audit & review | Completed & Verified |
| `infra/` | Containerized local infrastructure definitions (`infra/kafka/` and `infra/phase5/`) | Docker Compose, Spark, Iceberg, MinIO, Kafka | Completed & Verified |
| `src/predictmed/` | Core Python codebase (`data`, `timeline`, `schemas`, `kafka`, `lakehouse`, `api`) | Datasets, Docker stack, tests | Completed & Verified |
| `tests/` | Automated unit and live integration test suites (`48` collected Python tests across `10` test files) | `src/predictmed/`, Docker services | Completed & Verified |
| `frontend/` | React + TypeScript + Vite 8 + Tailwind CSS v4 clinical dashboard (`30` source/test files) | FastAPI backend (`:8000`) | Completed & Verified |

### 3.2 Dataset & Documentation Directory (`data/raw/PredictMed_Initial_Development_Dataset/`)

- `data/` (`10` CSVs): `patients.csv`, `encounters.csv`, `diagnoses.csv`, `vitals.csv`, `lab_reports.csv`, `lab_results.csv`, `prescriptions.csv`, `insurance_members.csv`, `insurance_policies.csv`, `insurance_claims.csv`.
- `documentation/`: `README.md`, `relationship_summary.md`, `data_dictionary.xlsx`, and original `build_scripts/` (not executed during project builds).
- `reports/`: `dataset_inventory.xlsx`, `patient_selection_summary.xlsx`, `schema_comparison.xlsx`, `validation_report.xlsx`, `selected_patient_ids.csv`, `selected_patient_ids.txt`, and `source_integrity_check.json`.

### 3.3 Infrastructure Files (`infra/`)

| File Path | Responsibility & Functionality | Connected Modules | Status |
|---|---|---|---|
| `infra/kafka/compose.yaml` | Defines `predictmed-kafka` (`apache/kafka:4.4.0`) in single-node KRaft mode (`INTERNAL://kafka:29092`, `EXTERNAL://localhost:9092`, `CONTROLLER://kafka:9093`, 3 default partitions, persistent `kafka_data` volume) | `src/predictmed/kafka/`, `infra/phase5/compose.yaml` (`kafka_default`) | Completed & Verified |
| `infra/phase5/compose.yaml` | Defines `minio` (`coollabsio/minio:latest`), `minio-init` (creates `predictmed-warehouse`), `iceberg-rest` (`apache/iceberg-rest-fixture:1.10.0` + SQLite JDBC), and `spark` (`apache/spark:3.5.7-java17-python3`) bridging `default` + external `kafka_default` | `src/predictmed/lakehouse/`, `src/predictmed/api/` | Completed & Verified |
| `infra/phase5/spark/spark-defaults.conf` | Configures `local[2]`, `1024m` memory, Ivy cache, Maven artifacts (`iceberg-spark-runtime-3.5_2.12:1.10.0`, `iceberg-aws-bundle:1.10.0`, `spark-sql-kafka-0-10_2.12:3.5.7`), catalog `lakehouse` REST URI + path-style `S3FileIO` | `predictmed-spark`, `predictmed-iceberg-rest`, `predictmed-minio` | Completed & Verified |
| `infra/phase5/.env.example` / `.env` | Template and gitignored secret store for `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_WAREHOUSE_BUCKET`, `AWS_REGION`, `ICEBERG_JDBC_USER`, `ICEBERG_JDBC_PASSWORD` | `infra/phase5/compose.yaml`, `src/predictmed/api/config.py` | Completed & Verified |

### 3.4 Python Source Files (`src/predictmed/`)

| File Path | Responsibility & Functionality | Communicates With | Status |
|---|---|---|---|
| `src/predictmed/__init__.py` | Package marker (`predictmed`) | All subpackages | Completed & Verified |
| `src/predictmed/data/loader.py` | Defines `TABLE_SPECS`, `DatasetBundle`, `DateValidationIssue`, `DatasetLoadError`; loads all 10 CSVs safely (`dtype=str`, `keep_default_na=False`, `na_values=[""]`) preserving `"NA"` and leading zeros | Raw CSVs → `timeline/builder.py`, `lakehouse/exporter.py` | Completed & Verified |
| `src/predictmed/timeline/schema.py` | Strict Pydantic v2 models (`TimelineEvent`, `PatientTimeline`) enforcing `extra="forbid"`, `clinical`/`insurance` category alignment, and finite float checks | `timeline/builder.py`, `timeline/kidney.py`, `lakehouse/exporter.py` | Completed & Verified |
| `src/predictmed/timeline/builder.py` | Transforms all 10 source tables into chronological `clinical_events`, `insurance_events`, and separate `undated_events`, attaching `data_quality_warnings` & `source_traceability` | `data/loader.py`, `timeline/schema.py`, `lakehouse/exporter.py` | Completed & Verified |
| `src/predictmed/timeline/kidney.py` | Extracts `CORE_KIDNEY_TEST_CODES` (7) and `RENAL_PANEL_TEST_CODES` (19 total), computes `missing_core_tests`, flags unit discrepancies without conversion, retains qualitative results | `timeline/schema.py`, `lakehouse/exporter.py` | Completed & Verified |
| `src/predictmed/schemas/lab_event.py` | Pydantic `LabEvent` schema (`extra="forbid"`, non-blank strings, finite numeric value) for real-time Kafka lab ingestion | `kafka/producer.py`, `kafka/consumer.py` | Completed & Verified |
| `src/predictmed/kafka/producer.py` | `LabEventProducer`, `create_producer()`, `publish_lab_event()`; validates `LabEvent`, keys Kafka messages by `patient_id`, waits for ack, raises `ProducerDeliveryError` on failure | `schemas/lab_event.py`, `predictmed-kafka:9092` | Completed & Verified |
| `src/predictmed/kafka/consumer.py` | `LabEventConsumer`, `parse_and_validate_record()`, `build_dlq_message()`; polls raw bytes (`value_deserializer=None`), disables auto-commit, routes malformed UTF-8/JSON/schema payloads to `lab.results.dlq` with base64 payload, manually commits only after ack | `schemas/lab_event.py`, `lab.results.raw`, `lab.results.dlq` | Completed & Verified |
| `src/predictmed/lakehouse/exporter.py` | Calls Phase 3 loader/builder/kidney modules (`export_phase3_to_jsonl()`), computes 1-based CSV `source_row_number`, formats `timestamp_ntz`/`DECIMAL(12,2)`/JSON columns into 4 JSONL files | `data/loader.py`, `timeline/*.py`, `lakehouse/pipeline.py` | Completed & Verified |
| `src/predictmed/lakehouse/spark_ingest.py` | PySpark (`3.5.7`) job run via `spark-submit`; executes Iceberg v2 DDLs, `_assert_no_conflicts()`, and idempotent insert-only `MERGE INTO` into all 4 tables | `predictmed-spark`, `iceberg-rest:8181`, `minio:9000` | Completed & Verified |
| `src/predictmed/lakehouse/pipeline.py` | Host-side runner (`run_historical_ingestion()`); exports temporary JSONL, copies to `predictmed-spark`, executes `spark-submit`, cleans staging dir | `lakehouse/exporter.py`, Docker `predictmed-spark` | Completed & Verified |
| `src/predictmed/api/__init__.py` & `app.py` | FastAPI `create_app()` factory + module-level `app`, lifespan repository wiring, `CORSMiddleware` (Vite origins), exception handler & 5 router registrations | `routers/*`, `repository.py`, `errors.py`, `config.py` | Completed & Verified |
| `src/predictmed/api/config.py` | `ApiSettings(BaseSettings)` loading non-secret defaults & `SecretStr` S3 credentials from env / `.env` / `infra/phase5/.env` (`to_pyiceberg_catalog_properties()`) | `app.py`, `repository.py` | Completed & Verified |
| `src/predictmed/api/errors.py` | `PredictMedApiError`, `PatientNotFoundError` (`404`), `InvalidQueryParameterError` (`422`), `LakehouseUnavailableError` (`503`), sanitized `ErrorResponse` handlers | `app.py`, `dependencies.py`, `repository.py` | Completed & Verified |
| `src/predictmed/api/schemas.py` | Pydantic v2 response models (`HealthResponse`, `PatientSummary/List/Detail`, `ClinicalEventItem`, `KidneyObservationItem`, `InsuranceEventItem` with `DecimalTwoPlaces`, `ErrorResponse`) | `routers/*` | Completed & Verified |
| `src/predictmed/api/repository.py` | `PatientLakehouseRepository` protocol + thread-safe read-only `PyIcebergRepository` (`load_catalog`, `EqualTo("patient_id")`, Arrow `to_pylist()`, chronological sort) | `config.py`, `errors.py`, Iceberg REST `:8181`, MinIO `:9000` | Completed & Verified |
| `src/predictmed/api/dependencies.py` | FastAPI `get_repository()`, `require_existing_patient()`, UTC naive normalization (`validate_date_range`), `matches_date_window()`, `paginate_items()` | `routers/*`, `errors.py`, `schemas.py` | Completed & Verified |
| `src/predictmed/api/routers/*.py` | `health.py`, `patients.py`, `timelines.py`, `kidney.py`, `insurance.py` implementing the 6 GET endpoints | `dependencies.py`, `repository.py`, `schemas.py` | Completed & Verified |

### 3.5 Frontend Files (`frontend/`)

| File Path | Responsibility & Functionality | Communicates With | Status |
|---|---|---|---|
| `frontend/package.json`, `vite.config.ts`, `vitest.config.ts`, `tsconfig*.json`, `.env*` | Vite 8 + React 19 + TS 7 + Tailwind CSS v4 + Vitest setup; sets `VITE_API_BASE_URL=http://localhost:8000` | FastAPI `:8000` | Completed & Verified |
| `frontend/src/types/api.ts` | Exact TypeScript interfaces mirroring FastAPI JSON responses | `services/`, `pages/`, `components/` | Completed & Verified |
| `frontend/src/services/api.ts` & `patientService.ts` | Axios client (`timeout: 20000`) + `ApiClientError` + typed calls for all 6 FastAPI GET endpoints | FastAPI `:8000` | Completed & Verified |
| `frontend/src/hooks/cohortContext.ts`, `useCohort.tsx`, `useAsyncData.ts`, `utils/formatters.ts` | Shared cohort/health context (`HP00037` default focus), abortable async fetch reducer, safe date/INR/null formatters | `patientService.ts`, all pages | Completed & Verified |
| `frontend/src/components/layout/{Sidebar,Topbar,AppShell}.tsx` | Dark navy sidebar (`PREDICTMED` branding, 8 nav links), mobile drawer, live catalog status badge | `cohortContext.ts`, all pages | Completed & Verified |
| `frontend/src/components/common/{MetricCard,PatientSelectorBar,StatusBanner}.tsx` | Reusable KPI cards, active-patient switcher bar, loading/error/empty banners | All pages | Completed & Verified |
| `frontend/src/components/charts/KidneySeriesChart.tsx` | Recharts `LineChart` with `connectNulls={false}`, verbatim unit & reference-range tooltips, mixed-unit warnings | `KidneyMonitoring.tsx` | Completed & Verified |
| `frontend/src/pages/*.tsx` | `Overview`, `Patients`, `PatientDetails`, `PatientTimeline`, `KidneyMonitoring`, `Insurance`, `Settings`, `NotFound` (live API); `ClinicalAlerts` (live notices + future AI placeholder); `CareManagerReviews` (UI shell) | `patientService.ts`, `App.tsx` | Completed & Verified *(see Sec. 10 for placeholders)* |

---

## 4. Complete Technology Stack

### 4.1 Detailed Component Breakdown

#### Data & Processing
1. **Python (`3.12.3` host `.venv`; `3.10.12` inside Spark container):** Core programming runtime; selected for data engineering, Pydantic typing, PyIceberg, and FastAPI ecosystem; powers `src/predictmed/` and `.venv` tests; **Completed & Verified**.
2. **Pandas (`3.1.2`):** Tabular CSV ingestion (`dtype=str`, `keep_default_na=False`) preventing silent corruption of `"NA"` and leading zeros; drives `data/loader.py` and `timeline/builder.py`; **Completed & Verified**.
3. **PyArrow (`20.0.0`):** Columnar in-memory Arrow execution powering `PyIceberg`'s `PyArrowFileIO` Parquet scans into Python dicts (`src/predictmed/api/repository.py`); **Completed & Verified**.
4. **Apache Spark (`3.5.7` via `apache/spark:3.5.7-java17-python3`, Java `17.0.16`, Scala `2.12.18`):** Distributed batch/streaming SQL engine running locally (`local[2]`); selected for native Iceberg `MERGE INTO`, schema evolution, and Kafka connectivity (`spark-sql-kafka-0-10_2.12:3.5.7`) without rewriting table-format concurrency code manually; executes `spark_ingest.py` against Iceberg/MinIO; batch historical ingestion **Completed & Verified**; streaming Kafka-to-Iceberg **Partially Implemented (connector verified read-only, streaming job pending)**.
5. **Apache Kafka (`4.4.0` KRaft image + `kafka-python==3.0.13`):** Event streaming broker (`predictmed-kafka`); selected for durable partitioned event transport keyed by `patient_id` with DLQ replay safety; used by `producer.py` and `consumer.py` (`lab.results.raw`, `lab.results.dlq`); **Completed & Verified** for Phase 4 producer/consumer validation.
6. **PyIceberg (`0.12.0`):** Pure-Python Iceberg REST + Parquet reader; selected over per-request Spark calls (~100–200 MiB RAM vs. >1 GiB JVM overhead); drives FastAPI `PyIcebergRepository`; **Completed & Verified**.

#### Storage & Lakehouse
1. **MinIO (`coollabsio/minio:latest`):** S3-compatible local object store (`predictmed-minio` on `:9000` API / `:9001` Console); stores bucket `predictmed-warehouse` (`70` objects: `46` Parquet, `24` metadata/Avro); written by Spark & Iceberg REST (`S3FileIO`), read by PyIceberg; **Completed & Verified**.
2. **Apache Iceberg (`format-version=2`, Spark runtime `1.10.0`):** Open table format providing ACID snapshots, hidden partitioning (`months(...)`, `years(...)`), and insert-only `MERGE INTO`; manages `patient_timeline`, `clinical_events`, `insurance_events`, `kidney_observations`; **Completed & Verified**.
3. **Iceberg REST Catalog (`apache/iceberg-rest-fixture:1.10.0`) + SQLite JDBC (`JdbcCatalog`):** OpenAPI table catalog (`:8181`) backed by persistent SQLite (`predictmed_iceberg_catalog_data`); decouples Spark writers and FastAPI PyIceberg readers from local filesystem locks; **Completed & Verified**.
4. **Apache Parquet:** Columnar storage format for Iceberg table data files in MinIO; written by Spark `spark_ingest.py` and pruned/read by PyIceberg/PyArrow; **Completed & Verified**.

#### Backend
1. **FastAPI (`0.165.2`):** Async/sync Python API framework generating OpenAPI (`http://localhost:8000/docs`) with scoped `CORSMiddleware` and typed exception handlers; powers `src/predictmed/api/`; **Completed & Verified**.
2. **Pydantic (`2.14.4`) & Pydantic Settings (`2.16.4`):** Runtime data validation (`LabEvent`, `TimelineEvent`, `PatientTimeline`, FastAPI response schemas, `DECIMAL(12,2)` formatting, `SecretStr` `.env` settings); **Completed & Verified**.
3. **Uvicorn (`0.56.0` with `[standard]` extras):** ASGI server serving `predictmed.api.app:app` on port `8000`; **Completed & Verified**.
4. **HTTPX (`0.29.0`):** HTTP client backing FastAPI `TestClient` across `tests/api/`; **Completed & Verified**.
5. **Additional installed `.venv` libraries:** `pandera==0.36.0` (installed in environment), `pytest==9.2.0` (unit/integration runner), `weasyprint==70.0` (installed solely in `.venv` for generating this A4 PDF report without modifying `pyproject.toml` or runtime deps).

#### Frontend
1. **React (`19.3.1`) & TypeScript (`~7.0.2`):** Component UI and static typing (`verbatimModuleSyntax`, `erasableSyntaxOnly`) under `frontend/src/`; **Completed & Verified**.
2. **Vite (`8.4.2`):** Fast ESM dev server (`:5173`) and Rollup/Rolldown production bundler; **Completed & Verified**.
3. **Tailwind CSS (`4.3.5` + `@tailwindcss/vite`):** Utility-first responsive styling implementing the light clinical theme & dark navy sidebar; **Completed & Verified**.
4. **React Router DOM (`7.18.7`):** Client-side routing across all 9 clinical/administrative routes + 404 fallback; **Completed & Verified**.
5. **Axios (`1.22.0`):** Typed HTTP client (`frontend/src/services/api.ts`) targeting `VITE_API_BASE_URL` with normalized error codes; **Completed & Verified**.
6. **Recharts (`3.11.3`) & Lucide React (`1.89.0`):** Responsive non-interpolated biomarker line charts (`KidneySeriesChart.tsx`) and crisp clinical navigation icons (`Sidebar.tsx`, pages); **Completed & Verified**.
7. **Frontend QA Tooling:** `vitest` (`5.1.2`), `@testing-library/react` (`16.3.3`), `jsdom` (`31.0.1`), `oxlint` (`1.94.0`); **Completed & Verified**.

#### Infrastructure, OS & Workflow Orchestration
1. **Docker & Docker Compose:** Isolates Kafka, MinIO, Iceberg REST, and Spark cleanly across `kafka_default` and `phase5_default`; **Completed & Verified**.
2. **Ubuntu 24.04 on WSL2 & Git (`2.43.0`):** Local Linux runtime hosting `.venv`, Node `v26.14.0`, and version control (`master` branch); **Completed & Verified**.
3. **Apache Airflow:** **Planned / Not Yet Implemented.** Zero Airflow containers, compose entries, Python packages, or DAG files exist in the repository.

### 4.2 Technology Stack Summary Table

| Layer | Technology | Version / Image | Role in PredictMed | Status |
|---|---|---|---|---|
| Ingestion Stream | Apache Kafka (KRaft) | `apache/kafka:4.4.0` | Raw/DLQ topics (`lab.results.raw`, `lab.results.dlq`) | Completed & Verified |
| Processing | Python / Pandas / PySpark | `3.12.3` / `3.1.2` / `3.5.7` | CSV loader, timeline engine, Spark Iceberg MERGE | Completed & Verified |
| Table Format & Catalog | Apache Iceberg + REST Catalog | Runtime `1.10.0` / `apache/iceberg-rest-fixture:1.10.0` | Acidic Iceberg v2 metadata, SQLite `JdbcCatalog` | Completed & Verified |
| Object Storage | MinIO + Parquet | `coollabsio/minio:latest` | S3 bucket `predictmed-warehouse` (`70` objects) | Completed & Verified |
| Query & Backend API | PyIceberg + PyArrow + FastAPI + Uvicorn | `0.12.0` / `20.0.0` / `0.165.2` / `0.56.0` | Read-only Lakehouse REST endpoints (`:8000`) | Completed & Verified |
| Frontend Dashboard | React + TS + Vite + Tailwind + Recharts | `19.3.1` / `7.0.2` / `8.4.2` / `4.3.5` / `3.11.3` | Interactive clinical UI (`:5173`) | Completed & Verified |
| Orchestration & AI/ML | Apache Airflow / CKD ML / Agentic AI | — | Scheduled DAGs, eGFR slope alerts, review workflow | **Planned / Not Implemented** |

---

## 5. Architecture Diagrams (Implemented vs. Planned)

### 5.1 Overall PredictMed Architecture

```mermaid
flowchart LR
  subgraph S["Sources & Ingestion"]
    CSV["10 Source CSVs\n20 patients, 3,446 events\nloader.py + timeline/*.py"]
    KAF["Apache Kafka 4.4.0\nlab.results.raw / lab.results.dlq\nproducer.py + consumer.py"]
  end
  subgraph P["Processing & Storage"]
    EXP["exporter.py + pipeline.py\nApache Spark 3.5.7 (local[2])\nspark_ingest.py MERGE INTO"]
    LAKE["Iceberg REST Catalog (:8181)\nSQLite JdbcCatalog\nMinIO S3 (:9000) 4 Iceberg v2 tables"]
  end
  subgraph A["Serving & UI"]
    API["FastAPI (:8000)\nPyIceberg 0.12 + PyArrow 20\n6 GET routes + CORS (:5173)"]
    UI["React + TS + Vite (:5173)\nTailwind + Recharts\n9 screens"]
  end
  subgraph F["Planned / Not Implemented"]
    PLAN["Apache Airflow DAGs | CKD Risk ML | Agentic AI Alerts | HIL Care Review Write API"]
  end
  CSV -->|"Phase 3 JSONL"| EXP
  KAF -.->|"kafka:29092 (connector verified; streaming job planned)"| EXP
  EXP -->|"S3FileIO"| LAKE
  LAKE -->|"Read-only REST + Arrow"| API
  API -->|"JSON HTTP"| UI
  LAKE -.->|"Future"| PLAN
```

### 5.2 Historical Data Pipeline

```mermaid
flowchart LR
  C["10 CSV Files\ndata/raw/.../data/"] --> L["data/loader.py\ndtype=str, keep_default_na=False"]
  L --> T["timeline/builder.py & kidney.py\n3,366 clinical + 80 ins + 2,134 renal"]
  T --> E["exporter.py + pipeline.py\n4 JSONLs + 1-based row numbers"]
  E --> SP["spark_ingest.py (Spark 3.5.7)\n_assert_no_conflicts() + MERGE INTO"]
  SP --> MN["Iceberg REST (:8181) + MinIO (:9000)\n46 Parquet + 24 Metadata/Avro files"]
  MN --> PY["PyIceberg + FastAPI (:8000)\nEqualTo(patient_id)"]
  PY --> RC["React Dashboard (:5173)"]
```

### 5.3 Real-Time Kafka Pipeline

```mermaid
flowchart LR
  PR["LabEventProducer\nLabEvent Pydantic check\nKey = patient_id"] --> RAW["lab.results.raw\n3 partitions, RF=1"]
  RAW --> CON["LabEventConsumer\nvalue_deserializer=None\nenable_auto_commit=False"]
  CON -->|"Valid UTF-8 + JSON + LabEvent"| VAL["on_valid_event()\nManual offset commit"]
  CON -->|"Invalid payload"| DLQ["lab.results.dlq\nbase64 raw bytes + error\nWait ack -> commit"]
  RAW -.->|"Planned Streaming"| ST["Spark Structured Streaming\nkafka:29092 -> Iceberg MERGE"]
```

### 5.4 Iceberg & MinIO Storage Architecture

```mermaid
flowchart TB
  WR["Spark 3.5.7 Writer\nhttp://iceberg-rest:8181 & minio:9000"] --> CAT["Iceberg REST (:8181)\nJdbcCatalog SQLite\npredictmed_iceberg_catalog_data"]
  RD["FastAPI PyIceberg Reader\nhttp://localhost:8181 & :9000"] --> CAT
  CAT -->|"S3FileIO Metadata & Pointers"| MIN["MinIO (:9000/:9001)\ns3://predictmed-warehouse/predictmed/"]
  MIN --> T1["patient_timeline (Unpartitioned, 20 rows)"]
  MIN --> T2["clinical_events (months(event_date), 3,366 rows)"]
  MIN --> T3["insurance_events (years(event_date), 80 rows)"]
  MIN --> T4["kidney_observations (months(observed_at), 2,134 rows)"]
```

### 5.5 FastAPI Backend Architecture

```mermaid
flowchart LR
  MW["app.py Middleware\nCORSMiddleware (:5173)\nerrors.py (404/422/503)"] --> RT["5 Routers\nhealth, patients, timelines,\nkidney, insurance"]
  RT --> DEP["dependencies.py\nrequire_existing_patient\ndate & pagination helpers"]
  DEP --> REPO["PyIcebergRepository\nRead-only load_table + scan"]
  CFG["config.py ApiSettings\ninfra/phase5/.env SecretStr"] --> REPO
  REPO --> ICE["Iceberg REST (:8181)\n+ MinIO (:9000)"]
```

### 5.6 React Dashboard Architecture

```mermaid
flowchart TB
  APP["App.tsx (BrowserRouter + CohortProvider)"] --> SHELL["AppShell (Dark Navy Sidebar 8 Links + Topbar)"]
  SHELL --> LIVE["Live API Screens: Overview, Patients, PatientDetails,\nPatientTimeline, KidneyMonitoring, Insurance, Settings"]
  SHELL --> HYBRID["Hybrid / Shell Screens: ClinicalAlerts (Live Notices + Disabled AI),\nCareManagerReviews (Pending Workflow UI Shell)"]
  LIVE --> SVC["patientService.ts + Axios (VITE_API_BASE_URL=:8000)"]
  LIVE --> VIZ["KidneySeriesChart.tsx (Recharts connectNulls=false)"]
```

### 5.7 Patient Profile API Request Sequence

```mermaid
sequenceDiagram
  actor U as User / Browser
  participant R as React (PatientDetails)
  participant F as FastAPI Routers
  participant P as PyIcebergRepository
  participant I as Iceberg REST + MinIO
  U->>R: Open /patients/HP00037
  R->>F: 4x GET (detail, timeline, kidney, insurance)
  F->>P: require_existing_patient() + table scans
  P->>I: REST table metadata (:8181) + Parquet read (:9000)
  I-->>P: PyArrow RecordBatches (EqualTo patient_id)
  P-->>F: Chronological dicts -> Pydantic v2 validation
  F-->>R: HTTP 200 JSON (nulls, units, Decimal preserved)
  R-->>U: Render Demographics, Dx, Vitals, Rx, Kidney, Insurance
```

---

## 6. Module-Wise Technical Documentation

### Module 1 – Dataset Collection and Audit (Phase 2)
- **Source Provenance:** Extracted read-only from `data/raw/PredictMed_Initial_Development_Dataset.zip` (`194,156` bytes, SHA-256 `3c516587...9ca0e40e`) into `data/raw/PredictMed_Initial_Development_Dataset/`. Built `2026-12-08` as a 20-patient development subset from a 60-patient synthetic v1 dataset (`files.zip`).
- **Artifacts:** **10 UTF-8 CSV tables** (`data/*.csv`) and **5 Excel reports** (`reports/dataset_inventory.xlsx`, `reports/patient_selection_summary.xlsx`, `reports/schema_comparison.xlsx`, `reports/validation_report.xlsx`, `documentation/data_dictionary.xlsx`), plus `selected_patient_ids.csv/.txt` and `source_integrity_check.json`.
- **Exact Record Counts (Verified):**

| CSV Table | Rows | Columns | Primary Key | Key Nuances Preserved |
|---|---:|---:|---|---|
| `patients.csv` | 20 | 11 | `patient_id` | Leading-zero 10-digit `phone_number`; 5 patients unlinked (`insurance_member_id` NULL) |
| `encounters.csv` | 156 | 9 | `encounter_id` | `OP`: 148, `Emergency`: 6, `IP`: 2; `discharge_date` null on 148 OP visits |
| `diagnoses.csv` | 64 | 11 | `diagnosis_id` | `Confirmed` (45), `Suspected` (18), `Ruled Out` (1); non-monotonic `ckd_stage`; `HP00040` & `HP00048` have 0 rows |
| `vitals.csv` | 156 | 13 | `vital_id` | 1:1 with encounters; nullable `respiratory_rate` (15), `temperature` (6), `spo2` (7), `weight_kg`/`bmi` (5) |
| `lab_reports.csv` | 284 | 12 | `lab_report_id` | `Blood`: 174, `Spot urine`: 110; **6 standalone reports** have `encounter_id = NULL` |
| `lab_results.csv` | 2,294 | 10 | `result_id` | **127** literal `'NA'` Sodium rows; **61** `UPROT_DS` text-only rows; **431** null `reference_range`/`result_flag`; `'mL/min/1.73 m2'` unit |
| `prescriptions.csv` | 412 | 11 | `prescription_id` | `HP00040` & `HP00048` have 0 rows |
| `insurance_members.csv` | 15 | 7 | `insurance_member_id` | Only 15/20 patients have payer links |
| `insurance_policies.csv` | 49 | 8 | `policy_id` | `Expired`: 35, `Active`: 13, `Cancelled`: 1 |
| `insurance_claims.csv` | 16 | 19 | `claim_id` | `Settled`: 12, `Approved`: 3, `Rejected`: 1; no `encounter_id` FK |

- **Data Quality Checks:** 0 orphan foreign keys, 0 chronological inconsistencies across 18 date columns, 0 arithmetic mismatches (`approved_amount + rejected_amount == bill_amount`), 0 errors across 305 workbook rules in `validation_report.xlsx`.

### Module 2 – Patient Timeline Engine (Phase 3)
- **`src/predictmed/data/loader.py`:** Validates directory and column headers (`TABLE_SPECS`), loads every CSV with `pd.read_csv(..., dtype=str, keep_default_na=False, na_values=[""])` so literal `"NA"` and leading zeros remain strings, and parses dates into `DatasetBundle.parsed_dates` while collecting malformed values in `DateValidationIssue` without discarding rows.
- **`src/predictmed/timeline/schema.py`:** Defines `TimelineEvent` and `PatientTimeline` with `ConfigDict(extra="forbid")`, enforces 6 `CLINICAL_CATEGORIES` (`Encounter`, `Diagnosis`, `Vital`, `Laboratory Report`, `Laboratory Result`, `Prescription`) vs. 3 `INSURANCE_CATEGORIES` (`Insurance Membership`, `Policy`, `Claim`), and rejects non-finite floats.
- **`src/predictmed/timeline/builder.py`:** Groups records strictly per `patient_id` (`build_patient_timeline`, `build_all_patient_timelines`). Joins `lab_results` to `lab_reports` with `LEFT JOIN` semantics so standalone reports retain `encounter_id=None`. Separates dated `clinical_events` (`3,366`) from dated `insurance_events` (`80`, always `encounter_id=None`) and retains missing-date rows separately in `undated_events` (`0` in the clean 20-patient dataset). Emits patient-level `data_quality_warnings` and `source_traceability`.
- **`src/predictmed/timeline/kidney.py`:** Projects `Laboratory Result` rows matching `CORE_KIDNEY_TEST_CODES` (7 tests: `EGFR`, `CREAT`, `UACR`, `UALB`, `UCREAT`, `UPROT`, `UPROT_DS` = `769` rows) and extended `RENAL_PANEL_TEST_CODES` (19 tests = `2,134` rows). Reports absent core tests in `missing_core_tests` rather than as normal, preserves qualitative results, and detects mixed/incompatible units per `test_code` in `unit_warnings` without converting values.

### Module 3 – Real-Time Data Ingestion Using Kafka (Phase 4)
- **Broker Topology:** `predictmed-kafka` (`apache/kafka:4.4.0` KRaft) on `localhost:9092` (`kafka:29092` internally on `kafka_default`), provisioning `lab.results.raw` (3 partitions, RF=1) and `lab.results.dlq` (3 partitions, RF=1).
- **Flow of a New Lab Result:**
  1. `LabEventProducer` (`src/predictmed/kafka/producer.py`) validates the dict/object against `LabEvent` (`extra="forbid"`, finite `value`), serializes JSON, and publishes to `lab.results.raw` using `patient_id` as default partition key (preserving per-patient ordering within Kafka partitions).
  2. `LabEventConsumer` (`src/predictmed/kafka/consumer.py`) subscribes with `value_deserializer=None` and `enable_auto_commit=False` so malformed binary or non-UTF-8 frames never crash the polling loop.
  3. `parse_and_validate_record()` decodes UTF-8 → parses JSON → validates `LabEvent`.
  4. **Valid events** pass to `on_valid_event` (or default INFO logging) followed by `_commit_record()` (`offset + 1`).
  5. **Invalid events** (`UnicodeDecodeError`, `JSONDecodeError`, `ValidationError`, `ValueError`, `TypeError`) are wrapped by `build_dlq_message()` storing `original_payload_base64`, `original_payload_text`, `error_type`, `error_message`, `original_topic`/`partition`/`offset`, `original_key`, and `failed_at`, published synchronously (`future.get(...)`) to `lab.results.dlq`. If DLQ delivery fails, `DLQPublishError` raises **before** committing the offset.
- **Delivery Semantics & Deduplication:** Provides **at-least-once** delivery (explicitly documented as *not* exactly-once); therefore downstream Iceberg sinks use `event_id` deduplication (`MERGE INTO`).

### Module 4 – Data Processing Using Apache Spark (Phase 5 Stages 3–4B)
- **Execution Architecture:** Containerized `apache/spark:3.5.7-java17-python3` (`predictmed-spark`, `local[2]`, `1024m` driver/executor, `2048m` container memory limit). Bundled Maven packages in `spark-defaults.conf`: `iceberg-spark-runtime-3.5_2.12:1.10.0`, `iceberg-aws-bundle:1.10.0`, and `spark-sql-kafka-0-10_2.12:3.5.7`.
- **Why Spark is Used:** Instead of manually writing Parquet files, managing multi-file Iceberg manifest/snapshot JSON commits, casting decimals/dates across partitions, and re-implementing atomic `MERGE INTO` conflict detection in custom Python scripts, Spark provides native `IcebergSparkSessionExtensions`, SQL DDL/DML, and future Kafka Structured Streaming capability.
- **Historical Pipeline (`exporter.py` → `pipeline.py` → `spark_ingest.py`):**
  1. Host `.venv` (`Python 3.12.3`) runs `export_phase3_to_jsonl()` reusing Phase 3 loader/builder/kidney logic verbatim (avoiding a second transform implementation because `predictmed-spark` runs Python `3.10.12` without `pandas`/`pydantic`).
  2. `pipeline.py` stages the 4 JSONL files inside `predictmed-spark` and runs `spark-submit spark_ingest.py`.
  3. `spark_ingest.py` creates tables if missing (`DDL_STATEMENTS`), parses JSONL with strict `StructType` schemas, runs `_assert_no_conflicts()` to abort if an existing key reappears with different payload values, executes idempotent `MERGE INTO ... WHEN NOT MATCHED THEN INSERT *`, and prints reconciled counts.

### Module 5 – Lakehouse Storage Using Apache Iceberg and MinIO
- **Apache Iceberg (`1.10.0`):** Open table format providing Iceberg v2 snapshots, schema tracking, and hidden partitioning. Registered in `predictmed-iceberg-rest` (`:8181`) via `org.apache.iceberg.jdbc.JdbcCatalog` backed by persistent SQLite (`/home/iceberg/iceberg_catalog.db` on `predictmed_iceberg_catalog_data`).
- **MinIO (`coollabsio/minio:latest`):** Local S3-compatible object store (`:9000` API, `:9001` Console) holding bucket `predictmed-warehouse` on `predictmed_minio_data`. Stores Parquet data files (`data/*.parquet`) and Iceberg metadata/manifest/snapshot files (`metadata/*.metadata.json`, `*.avro`).
- **Why Both Are Required:** MinIO supplies durable object storage, whereas raw Parquet objects on S3 alone lack atomic transactions, ACID commits, hidden partitioning, and multi-engine schema coordination—which Iceberg + REST Catalog provide cleanly.

*(Exact schemas and counts for all 4 Iceberg tables are detailed in Section 8.)*

### Module 6 – FastAPI Backend (Backend Stages 1–2)
- **Architecture:** `src/predictmed/api/` layers FastAPI routers (`health`, `patients`, `timelines`, `kidney`, `insurance`) over `dependencies.py` and a `PatientLakehouseRepository` protocol implemented by thread-safe read-only `PyIcebergRepository`. `PyIcebergRepository` initializes `pyiceberg.catalog.load_catalog("lakehouse", ...)` lazily using `ApiSettings` (`infra/phase5/.env`, `SecretStr`), applies `EqualTo("patient_id", ...)` row filters, reads Arrow batches via `PyArrowFileIO` (`http://localhost:9000`), and sorts deterministically in Python. CORS is scoped strictly to Vite dev origins (`http://localhost:5173`, `http://127.0.0.1:5173`).

*(Full endpoint contracts are documented in Section 9.)*

### Module 7 – React Frontend Dashboard (Frontend Stage 1)
- **Architecture:** Built in `frontend/src/` using React 19, TypeScript 7 (`verbatimModuleSyntax`), Vite 8, Tailwind CSS v4, React Router 7, Axios (`patientService.ts`), Recharts, and Lucide icons. `CohortProvider` caches `/health` and the 20-patient directory across views and preserves `selectedPatientId`. `AppShell` provides the dark navy `#0b1b34` sidebar (`PREDICTMED` — *Agentic AI for CKD Deterioration Detection*, 8 nav items), mobile slide-over drawer, and live Iceberg status pill.

*(Page-by-page real vs. placeholder inventory is documented in Section 10.)*

---

## 7. End-to-End System Workflows

### A. Historical Data Pipeline (Completed & Verified)
1. **Source Read:** `loader.py` reads the 10 immutable CSVs preserving `"NA"`, leading-zero phones, and empty `NULL` strings.
2. **Timeline Assembly:** `builder.py` and `kidney.py` build 20 chronological `PatientTimeline` objects (`3,366` clinical, `80` insurance) and 20 `KidneyObservationReport` objects (`2,134` renal rows).
3. **JSONL Staging:** `exporter.py` attaches `source_file` and 1-based `source_row_number`, writing 4 JSONL files staged by `pipeline.py` inside `predictmed-spark`.
4. **Spark Merge:** `spark_ingest.py` validates non-conflict invariants and runs insert-only `MERGE INTO` via Iceberg REST (`:8181`), writing Parquet + metadata into MinIO (`s3://predictmed-warehouse/`).
5. **Serving & UI:** FastAPI reads Iceberg snapshots on demand through PyIceberg/PyArrow; React renders the JSON responses interactively.

### B. Real-Time Data Pipeline (Producer/Consumer Verified; Spark-to-Iceberg Streaming Planned)
1. **Completed (`Phase 4`):** A hospital lab generator publishes JSON to `LabEventProducer` → Pydantic `LabEvent` check → keyed by `patient_id` → `lab.results.raw` (`3` partitions). `LabEventConsumer` polls raw bytes manually, routes valid events to `on_valid_event` and invalid UTF-8/JSON/schema messages to `lab.results.dlq` with lossless base64 raw payloads, committing Kafka offsets only after ack.
2. **Connectivity Verified (`Phase 5 Stage 3`):** Spark's `spark-sql-kafka-0-10_2.12:3.5.7` connector successfully reads `kafka:29092` schema/offsets without consuming data.
3. **Future Work:** Writing a continuous Spark Structured Streaming job + `MERGE INTO` pipeline bridging `lab.results.raw` into `clinical_events` and `kidney_observations`.

### C. Patient Profile Dashboard Request Workflow (Completed & Verified)
1. User clicks patient `HP00037` in React Directory/Overview (`Patients.tsx` / `Overview.tsx`).
2. `PatientDetails.tsx` dispatches 4 concurrent Axios `GET` calls to `http://localhost:8000`: `/patients/HP00037`, `/patients/HP00037/timeline/clinical`, `/patients/HP00037/kidney-observations`, and `/patients/HP00037/insurance`.
3. FastAPI validates query params, checks CORS origin (`http://localhost:5173`), and invokes `require_existing_patient()` (`404` if missing).
4. `PyIcebergRepository` queries `http://localhost:8181` for snapshot metadata and scans matching Parquet partitions from MinIO (`http://localhost:9000`) via `PyArrowFileIO`.
5. Rows convert via `.to_arrow().to_pylist()`, validate through Pydantic v2 schemas (preserving `null`, literal `"NA"`, `DECIMAL(12,2)` strings, verbatim units), and return HTTP `200`.
6. React renders demographics, diagnoses, vitals, prescriptions, latest kidney labs, and isolated insurance status.

---

## 8. Database & Iceberg Lakehouse Storage Design

All 4 Apache Iceberg v2 tables reside under `lakehouse.predictmed` in MinIO (`s3://predictmed-warehouse/predictmed/` — `70` total objects: `46` Parquet files + `24` metadata/Avro files). Verified exact counts and zero duplicates:

| Iceberg Table | Partitioning | Key Columns | Deduplication Key | Verified Rows | Patients |
|---|---|---|---|---:|---:|
| `patient_timeline` | Unpartitioned | `patient_id`, `insurance_member_id` (null), `patient_name`, `date_of_birth` (`DATE`), `phone_number`, `clinical_event_count`, `insurance_event_count`, `undated_event_count`, `first_event_date`/`last_event_date` (`TIMESTAMP_NTZ`), `data_quality_warnings` (`ARRAY<STRING>`), `source_traceability_json`, `source_file`, `source_row_number`, `updated_at` (`TIMESTAMP`) | `patient_id` | **20** | **20** |
| `clinical_events` | `months(event_date)` | `event_id`, `patient_id`, `event_type` (`'clinical'`), `event_category` (6 categories), `event_date` (`TIMESTAMP_NTZ`), `event_date_raw`, `date_precision`, `source_table`, `source_record_id`, `source_file`, `source_row_number`, `encounter_id` (nullable), `title`, `description`, `structured_data_json`, `original_values_json`, `ingestion_source`, `ingested_at` | `(patient_id, event_id)` | **3,366** | **20** |
| `insurance_events` | `years(event_date)` | `event_id`, `patient_id`, `event_type` (`'insurance'`), `event_category` (3 categories), `event_date` (`TIMESTAMP_NTZ`), `encounter_id` (always `NULL`), `insurance_member_id`, `policy_id`, `claim_id`, `claim_status`, `currency` (`INR`), `bill_amount`/`approved_amount`/`rejected_amount` (`DECIMAL(12,2)`), `structured_data_json`, `original_values_json`, `source_file`, `source_row_number`, `ingested_at` | `(patient_id, event_id)` | **80** | **15** |
| `kidney_observations` | `months(observed_at)` | `result_id`, `event_id` (`labres:<id>`), `patient_id`, `lab_report_id`, `encounter_id` (nullable), `observed_at` (`TIMESTAMP_NTZ`), `observed_at_raw`, `test_code` (`'NA'` preserved), `test_name`, `result_value` (`DOUBLE`, null for `UPROT_DS`), `result_text`, `unit`, `unit_normalized`, `reference_range` (null preserved), `result_flag` (null preserved), `test_method`, `source_file`, `source_row_number`, `ingested_at` | `(patient_id, result_id)` | **2,134** | **20** |

**Data Lineage & Source Traceability:** Every record carries `source_table`, `source_record_id` (or `result_id`), `source_file`, `source_row_number` (1-based CSV row index), `ingestion_source` (`phase3_batch`), and lossless `original_values_json` / `source_traceability_json` maps enabling direct CSV row audit.

---

## 9. FastAPI Backend API Documentation

| Method & Path | Purpose | Query Parameters | Response Schema | Source Table(s) | Error Handling | Verification Status |
|---|---|---|---|---|---|---|
| `GET /health` | Service liveness & Iceberg table readiness (no secrets) | — | `HealthResponse` (`status`, `catalog_reachable`, `namespace`, `tables_available`) | REST Catalog `list_tables("predictmed")` | `503` degraded `HealthResponse` on catalog error | Verified live & unit tested |
| `GET /patients` | Paginated directory of cohort patients | `has_insurance`, `gender`, `search`, `limit` (`1..500`, def `100`), `offset` (`>=0`) | `PatientListResponse` (`total`, `pagination`, `patients: PatientSummary[]`) | `patient_timeline` | `422` validation; `503` on lakehouse error | Verified live (`20` patients) & unit tested |
| `GET /patients/{patient_id}` | Demographics, summary counts, warnings & parsed `source_traceability` | — | `PatientDetailResponse` | `patient_timeline` | `404` `PATIENT_NOT_FOUND`; `503` lakehouse error | Verified live (`HP00037`, `HP00048`) & unit tested |
| `GET /patients/{patient_id}/timeline/clinical` | Chronological clinical events strictly separated from insurance | `event_type`, `event_category`, `source_table`, `encounter_id`, `standalone_only`, `from_date`, `to_date`, `include_undated`, `limit` (`1..1000`, def `200`), `offset` | `ClinicalTimelineResponse` (`patient_id`, `pagination`, `events: ClinicalEventItem[]`) | `patient_timeline` (404 check) + `clinical_events` | `404` unknown patient; `422` inverted dates; `503` storage error | Verified live (`178` for `HP00037`; `131` for `HP00048`) & unit tested |
| `GET /patients/{patient_id}/kidney-observations` | Typed renal lab trends preserving `"NA"`, qualitative text, units & nulls | `test_code`, `lab_report_id`, `encounter_id`, `result_flag`, `from_date`, `to_date`, `limit` (`1..2000`, def `500`), `offset` | `KidneyObservationsResponse` (`patient_id`, `summary`, `pagination`, `observations`) | `patient_timeline` (404 check) + `kidney_observations` | `404` unknown patient; `422` inverted dates; `503` storage error | Verified live (`NA` x5, `UPROT_DS` x4, `EGFR` units for `HP00037`) & unit tested |
| `GET /patients/{patient_id}/insurance` | Patient payer linkage + chronological insurance events (`encounter_id=null`) | `event_type`, `event_category`, `source_table`, `claim_status`, `from_date`, `to_date`, `limit` (`1..1000`, def `200`), `offset` | `InsuranceResponse` (`has_insurance`, `insurance_member_id`, `insurance_provider`, `policy_number`, `pagination`, `events`) | `patient_timeline` + `insurance_events` | `200` empty for unlinked (`HP00048`); `404` unknown patient; `422`/`503` | Verified live (`HP00037` `8300.00` INR; `HP00048` unlinked) & unit tested |

---

## 10. React Dashboard Documentation

| Screen / Route | Purpose | Key Components Used | API Endpoints Connected | Data Origin Classification |
|---|---|---|---|---|
| **Overview** (`/`) | Cohort KPIs, recent clinical & lab feeds, 20-patient summary table | `AppShell`, `MetricCard`, `LoadingState`, `ErrorState` | `GET /health`, `GET /patients`, `GET /patients/{id}/timeline/clinical`, `/kidney-observations` | **100% Real API Data** *(Review KPI counts Phase 3 `data_quality_warnings_count > 0` only)* |
| **Patient Directory** (`/patients`) | Search by ID/name, filter linked/unlinked insurance, paginate (`10`/page) | `AppShell`, `EmptyState`, `ErrorState` | `GET /patients` | **100% Real API Data** (`20` cohort patients) |
| **Patient Profile** (`/patients/:patientId`) | Demographics, diagnoses, latest vitals, latest labs, prescriptions, separate insurance summary | `PatientSelectorBar`, `EmptyState`, `ErrorState` | `GET /patients/{id}`, `/timeline/clinical`, `/kidney-observations`, `/insurance` | **100% Real API Data** *(Explicit empty states for `HP00048` missing dx/rx)* |
| **Patient Timeline** (`/timeline`, `/patients/:patientId/timeline`) | Vertical chronological medical timeline with category/date/standalone/undated filters & raw JSON traceability | `PatientSelectorBar`, `EmptyState` | `GET /patients/{id}/timeline/clinical` | **100% Real API Data** *(Zero insurance records)* |
| **Kidney Monitoring** (`/kidney`, `/patients/:patientId/kidney`) | Recharts non-interpolated trend charts (`EGFR`, `CREAT`, `UACR`, `NA` etc.) + qualitative `UPROT_DS` & full table | `PatientSelectorBar`, `KidneySeriesChart` | `GET /patients/{id}/kidney-observations` | **100% Real API Data** *(Zero interpolation or single-point CKD staging)* |
| **Clinical Alerts** (`/alerts`) | Shows validated backend data-quality warnings separately from unimplemented AI/streaming alerts | `AppShell`, `LoadingState` | `GET /patients`, `GET /patients/{id}` | **Hybrid:** Live `data_quality_warnings` + **Planned Placeholder** for AI (`0` active alerts) |
| **Insurance** (`/insurance`, `/patients/:patientId/insurance`) | Payer membership, policy & claim ledger (`DECIMAL(12,2)` INR) decoupled from clinical encounters | `PatientSelectorBar`, `EmptyState` | `GET /patients/{id}/insurance` | **100% Real API Data** *(Graceful empty state for 5 unlinked patients)* |
| **Care Manager Reviews** (`/reviews`) | Structured care coordination UI layout (status, notes, assignee, history) | `AppShell`, `EmptyState` | `GET /patients` (real patient queue only) | **Real Cohort List + Unimplemented Workflow UI Shell** *(Unassigned / 0 notes)* |
| **Settings** (`/settings`) | Displays non-secret `VITE_API_BASE_URL` and live catalog `/health` status | `AppShell` | `GET /health` | **Real Runtime Config & Live Health Status** |

---

## 11. Infrastructure & Docker Topology

Observed running containers (`docker ps -a` & `docker stats --no-stream` on `2026-12-09`) within the **7.575 GiB** WSL2/Docker RAM ceiling:

| Container Name | Image | Compose File | Ports | Memory Limit / Live Usage | Healthcheck / Current State |
|---|---|---|---|---|---|
| `predictmed-kafka` | `apache/kafka:4.4.0` | `infra/kafka/compose.yaml` | `9092` (ext), `29092` (int), `9093` (ctrl) | Unbounded / `799.8 MiB` | Running (`Up`, no Docker `HEALTHCHECK` defined) |
| `predictmed-minio` | `coollabsio/minio:latest` | `infra/phase5/compose.yaml` | `9000` (API), `9001` (UI) | `512m` / `169.2 MiB` | `Up (healthy)` (`mc ready local`) |
| `predictmed-minio-init` | `coollabsio/minio:latest` | `infra/phase5/compose.yaml` | — | `128m` / — | `Exited (0)` (one-shot bucket init `predictmed-warehouse`) |
| `predictmed-iceberg-rest` | `apache/iceberg-rest-fixture:1.10.0` | `infra/phase5/compose.yaml` | `8181` | `512m` / `175.8 MiB` | `Up (healthy)` (`curl --fail http://localhost:8181/v1/config`) |
| `predictmed-spark` | `apache/spark:3.5.7-java17-python3` | `infra/phase5/compose.yaml` | `4040` | `2048m` / `236.9 MiB` | `Up (healthy)` (`spark-submit --version`) |
| `sweet_goodall` | `hello-world` | — *(leftover non-project)* | — | — | `Exited (0)` *(historical Docker test artifact, unused)* |

- **Docker Networks:** `kafka_default` (bridge `66fbca24d72b`) and `phase5_default` (bridge `2c60299629f`). `predictmed-spark` connects to both, enabling internal `kafka:29092`, `minio:9000`, and `iceberg-rest:8181` resolution without exposing credentials.
- **Docker Volumes:** `kafka_kafka_data`, `predictmed_minio_data`, `predictmed_iceberg_catalog_data`, `predictmed_spark_ivy_cache`.
- **Host Dev Processes (Non-Dockerized):** Uvicorn FastAPI (`:8000`) and Vite React Dev Server (`:5173`) execute natively from `.venv` and `frontend/` on WSL2 (note: background dev processes stop on server restarts and are started manually via `uvicorn` and `npm run dev`).

---

## 12. Testing & Validation Evidence

All Python tests (`48` collected across `10` test files) and frontend checks executed against real source/configs without altering project datasets or Iceberg snapshots:

| Suite / File | Scope & Verified Assertions | Expected Behavior | Execution Result & Timing Evidence |
|---|---|---|---|
| `tests/timeline/test_data_loader.py` (5 tests) | 10-CSV row counts, literal `'NA'` Sodium (`127`), leading-zero phones (`20`/`15`), missing/bad schema errors, invalid date retention | Exact counts, zero `"NA"` coercion, non-destructive `date_issues` | **5 passed** (`2026-12-09`, `.venv/bin/pytest -v -m "not integration"`) |
| `tests/timeline/test_timeline_engine.py` (10 tests) | All 20 patients, temporal sorting, 6 standalone labs, 61 qualitative `UPROT_DS`, `None` preservation (`HP00040`/`HP00048`), clinical vs. insurance guard, `Suspected`/`Ruled Out` & non-monotonic CKD (`HP00013`), missing-date split, 3,446-row traceability, `CREAT` unit-conflict warning | Zero fabricated values/links, exact reconciliation (`3,446`), unit mismatch flagged | **10 passed** (`2026-12-09`) |
| `tests/test_lab_event.py` (3 tests) | Valid `LabEvent`, reject blank `patient_id`, reject `extra="forbid"` keys | Strict Pydantic schema enforcement | **3 passed** (`2026-12-09`) |
| `tests/test_kafka_ingestion.py` (13 tests) | Valid processing, blank/missing/extra fields, broken JSON/UTF-8 → base64 DLQ, ack-before-commit, failure-before-commit safety, graceful close, producer keying/close | Manual offset commits only after valid handler or DLQ ack | **13 passed** (`2026-12-09`) |
| `tests/lakehouse/test_historical_ingestion.py` (1 unit + 1 live Spark integration) | `export_phase3_to_jsonl` exact counts/preservation + `test_iceberg_historical_tables_reconciled` live Spark SQL count/category check (`20`/`3,366`/`80`/`2,134`) | Exact Iceberg table & category reconciliation | **2 passed** (`2026-12-09`, read-only unit + live integration runs) |
| `tests/api/test_patients_api.py` & `test_clinical_kidney_insurance_api.py` (11 unit tests) | Mocked/failing repo: `/health` (`200`/`503`), `/patients` filters/pagination/leading-zeros, `/timeline/clinical` filters/`422`, `/kidney-observations` (`NA`/`UPROT_DS`/`EGFR`), `/insurance` (`DECIMAL` `"8300.00"`/unlinked), `404` unknown patient, `503` zero secret leakage, Vite CORS allow/block | Sanitized `404`/`422`/`503`, zero leakage, exact serialization | **11 passed** (`2026-12-09`, `.venv/bin/pytest -v -m "not integration"`) |
| `tests/api/test_iceberg_integration.py` (3 live integration tests) | Live read-only FastAPI `TestClient` against `:8181`/`:9000`: 20 patients, `HP00037` (`178` clinical, `5` `NA`, `4` `UPROT_DS`, `EGFR` unit, `5` insurance), `HP00048` (`131` clinical, 0 dx/rx, 2 standalone labs, unlinked insurance), `404` | Full end-to-end query integrity against live Iceberg | **3 passed** (`2026-12-09`) |
| `tests/test_kafka_integration.py` (1 live Kafka E2E test) | Real Kafka `:9092` produce/consume + DLQ routing (`lab.results.raw` → `lab.results.dlq`) | Live broker validation with manual commit | **1 passed** in Backend Stage 2 (`2026-12-08`; intentionally excluded from re-run on `2026-12-09` to keep broker topics untouched) |
| Backend Bytecode Compile | `.venv/bin/python -m compileall -q src tests` | Zero syntax/import compile errors | **Exit code 0** (`2026-12-08`, post-final code edit) |
| Frontend QA (`frontend/`) | `oxlint` (`npm run lint`), `vitest run` (`Dashboard.test.tsx`, 4 tests), `tsc -b && vite build` | Zero lint warnings/errors, passing component unit tests, clean TypeScript/Vite build | **0 lint errors** (`30` files), **4 Vitest passed**, **Build 1.18s** (`2026-12-08`) |
| Live Browser Verification (`http://localhost:5173`) | Desktop (`1440x900`), tablet (`768x1024`), mobile (`390x844`): verified 20 patients, `HP00037` search/timeline/kidney charts/insurance, `HP00048` missing dx/rx, `ClinicalAlerts`/`CareManagerReviews` honest states | 0 console errors, 0 CORS/4xx/5xx API failures | **10/10 UI checks passed** (`2026-12-08`) |

---

## 13. Project Completion Matrix & Future Development Roadmap

### 13.1 Completion Status Matrix

| Module | Technology | Status | Verification Evidence | Remaining Work |
|---|---|---|---|---|
| **Dataset Audit** | Pandas, CSV/XLSX reports | **Completed & Verified** | `docs/DATASET_PHASE2_AUDIT.md`, `305` rules 0 failures | Expand beyond 20-patient dev slice when full dataset approved |
| **Timeline Engine** | Python 3.12, Pandas, Pydantic | **Completed & Verified** | `15` Phase 3 pytest checks passing (`3,446` events reconciled) | None for 20-patient batch scope |
| **Kafka Ingestion** | Kafka 4.4.0, `kafka-python` | **Completed & Verified** *(Batch/Broker)* | `16` unit tests + live broker integration test (`lab.results.dlq`) | Add authentication/TLS & Schema Registry for production |
| **Spark Processing** | Apache Spark 3.5.7 (PySpark) | **Partially Implemented** *(Batch complete; Streaming pending)* | Stage 3 smoke + Stage 4B idempotent `MERGE` (`2` runs verified) | Implement continuous Kafka Structured Streaming → Iceberg MERGE |
| **Iceberg & MinIO** | Iceberg 1.10.0 REST, SQLite, MinIO | **Completed & Verified** | 4 tables (`20`/`3,366`/`80`/`2,134`), `70` MinIO S3 objects | Migrate SQLite `JdbcCatalog` to PostgreSQL for concurrent writers |
| **Historical Ingestion** | `exporter.py`, `pipeline.py`, `spark_ingest.py` | **Completed & Verified** | `test_iceberg_historical_tables_reconciled` passing (`2026-12-09`) | Define non-silent versioned revision policy for deliberate updates |
| **FastAPI Backend** | FastAPI, PyIceberg, PyArrow, Uvicorn | **Completed & Verified** | `11` unit tests + `3` live Iceberg integration tests passing | Provision read-only MinIO IAM policy & containerize API service |
| **React Frontend** | React 19, TS, Vite 8, Tailwind, Recharts | **Completed & Verified** *(Stage 1)* | `oxlint` 0 errs, Vitest 4 passed, `vite build`, 10 browser checks | Route-level `React.lazy()` splitting for chunk size optimization |
| **Airflow Orchestration** | Apache Airflow | **Planned / Not Yet Implemented** | No DAGs, containers, or dependencies in repository | Add Airflow Compose/DAGs scheduling Spark batch & streaming runs |
| **CKD Risk Analysis** | Clinical/ML Pipeline | **Planned / Not Yet Implemented** | Explicitly excluded in Phases 2–5 & Frontend Stage 1 | Define clinical target, index dates, validated eGFR slope / KDIGO rules |
| **Agentic AI Functionality** | Agentic Reasoning Layer | **Planned / Not Yet Implemented** | `ClinicalAlerts.tsx` shows explicit `"Disabled in Stage 1"` notice | Build multi-step agent orchestrating timeline/lab evidence review |
| **Clinical Alert Generation** | Rule / Streaming Thresholds | **Planned / Not Yet Implemented** | `0` synthetic risk alerts emitted; only Phase 3 quality notices | Connect validated alert persistence to Spark/FastAPI `/alerts` API |
| **HIL Care Review** | Care Manager Workflow API + UI | **Partially Implemented** *(UI Shell Only)* | `CareManagerReviews.tsx` shows real patient queue, `Unassigned` status | Build write-enabled review API, DB/Iceberg persistence & RBAC |

### 13.2 Future Integration Plan
1. **Continuous Kafka → Spark → Iceberg Streaming:** Deploy a Structured Streaming micro-batch pipeline reading `lab.results.raw` from `kafka:29092`, writing validated rows into `clinical_events` and `kidney_observations` via `MERGE INTO`, and forwarding unparseable payloads to `lab.results.dlq`.
2. **Apache Airflow Orchestration:** Introduce scheduled DAGs for periodic reconciliation, Iceberg snapshot compaction (`rewrite_data_files`), and triggering downstream risk evaluation workflows.
3. **CKD Deterioration Analysis & Agentic AI:** After clinical subject-matter sign-off on cohort endpoints and index dates, compute longitudinal eGFR slopes, albuminuria trends, and explainable multi-step agent summaries surfaced to `/alerts`.
4. **HIL Care Manager Persistence:** Add authenticated review endpoints (`POST`/`PATCH`) storing nurse/care-manager review status, notes, and timestamps alongside immutable clinical events.

---

## 14. Security, Data Quality & Clinical Safety

1. **Environment Variables & Secret Protection:** MinIO and Iceberg JDBC credentials live exclusively in gitignored `infra/phase5/.env` (`.env.example` holds non-secret placeholders only). `ApiSettings` stores keys as Pydantic `SecretStr`; structured `503` error handlers omit URIs, keys, and tracebacks, and zero secrets are bundled into `frontend/`.
2. **Scoped CORS & Read-Only Enforcement:** FastAPI restricts `CORSMiddleware` strictly to explicit Vite origins (`localhost:5173`, `127.0.0.1:5173`) and read-only HTTP methods (`GET`, `OPTIONS`); `PyIcebergRepository` exposes scan-only operations with zero write/delete methods.
3. **Data Lineage & Immutable Preservation:** Every Iceberg row carries `source_file`, `source_row_number`, `source_record_id`, and `original_values_json`. Loader/API/UI pipelines preserve literal `"NA"` Sodium codes, 10-digit leading-zero phone numbers, qualitative `UPROT_DS` strings (`1+`, `Negative`, `Trace`), verbatim `'mL/min/1.73 m2'` eGFR units, null `reference_range`/`result_flag` fields, and `DECIMAL(12,2)` claim amounts without rounding or imputation.
4. **Clinical & Payer Separation:** `clinical_events` and `insurance_events` are stored in separate Iceberg tables, queried via separate FastAPI routes (`/timeline/clinical` vs. `/insurance`), and rendered on separate dashboard views with `encounter_id=null` enforced on all payer records.
5. **Invalid Event Isolation:** Kafka consumers keep `enable_auto_commit=False` and route corrupt messages losslessly (base64 raw bytes) to `lab.results.dlq` prior to offset commit.
6. **Synthetic Prototype & HIL Disclaimer:** **This system is a software-engineering prototype populated exclusively with 20 synthetic test patients.** It is not clinically validated, makes no diagnostic or treatment recommendations, never classifies CKD from a single measurement, never interpolates missing lab points, and enforces Human-in-the-Loop (HIL) boundaries between observed data and planned AI/review workflows.

---

## 15. Conclusion

PredictMed has progressed systematically from a verified 10-table synthetic clinical and payer dataset through deterministic longitudinal timeline construction, DLQ-protected Apache Kafka event ingestion, Spark + Apache Iceberg v2 + MinIO lakehouse persistence, a read-only PyIceberg/PyArrow FastAPI service, and a responsive React clinical dashboard. All implemented data, backend, storage, and UI layers are verified with reproducible automated tests and live execution checks, establishing a clean, auditable foundation for future Airflow orchestration, CKD progression analytics, Agentic AI reasoning, and persisted Human-in-the-Loop Care Manager workflows.

---

## 16. Glossary of Technologies

- **Apache Iceberg:** High-performance open table format for analytic datasets supporting ACID snapshots, hidden partitioning, and schema evolution.
- **Apache Kafka (KRaft Mode):** Distributed event streaming platform using built-in Raft consensus metadata management without ZooKeeper.
- **Apache Parquet:** Columnar binary file format optimized for compressed analytical reads.
- **Apache Spark (PySpark):** Distributed SQL/dataframe processing engine used for Iceberg DDL, `MERGE INTO`, and future streaming ingestion.
- **Axios:** Promise-based HTTP client for browser API requests.
- **FastAPI:** Modern Python web framework leveraging type hints and Pydantic v2 for OpenAPI documentation and response validation.
- **Iceberg REST Catalog:** Vendor-neutral OpenAPI catalog service coordinating table metadata pointers across multiple engines.
- **Lucide React:** Open-source SVG icon library for React applications.
- **MinIO:** S3-compatible object storage server storing Iceberg Parquet data files and metadata locally.
- **PyArrow:** Python bindings for Apache Arrow enabling zero-copy/fast columnar deserialization from Parquet.
- **Pydantic / BaseSettings:** Data validation and typed environment-configuration framework for Python.
- **PyIceberg:** Pure-Python Iceberg client reading REST catalog tables and Parquet splits via PyArrow without JVM startup overhead.
- **Recharts:** Composable React charting library built on D3 primitives for biomarker time-series graphs.
- **Tailwind CSS & Vite:** Utility-first CSS framework and modern frontend build/dev server toolchain.
- **Uvicorn:** Fast ASGI server running FastAPI applications in Python.

# PredictMed

**Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection**  
Virtusa Season 6 Hackathon · Team `ANONYMOUS` · HIL Use Case 2 – Payer Context

> **Prototype & Clinical Disclaimer:** PredictMed is a software-engineering prototype populated with a **1000-patient synthetic development dataset**. It is **not** a clinically validated diagnostic, prognostic, or coverage-decision system. Missing laboratory values are never imputed or interpreted as normal, and payer/insurance records are strictly separated from clinical timelines.

---

## Overview

PredictMed ingests longitudinal clinical and payer records, preserves exact source values and audit lineage, persists versioned tables in an Apache Iceberg lakehouse over MinIO, exposes strictly read-only REST endpoints via FastAPI and PyIceberg, and presents interactive timelines, kidney biomarker charts, and isolated payer views in a React clinical dashboard.

### Data Flow

```text
10 Synthetic CSVs ──► Safe CSV Loader & Timeline Engine (Phase 3)
                            │
                            ├──► JSONL Export ──► Spark 3.5.7 MERGE INTO ──► Iceberg REST (:8181) + MinIO S3 (:9000)
                            │                                                        │
Kafka (lab.results.raw / .dlq)                                               PyIceberg + PyArrow
  └─ LabEventProducer / LabEventConsumer (Phase 4)                                   ▼
     (Spark Structured Streaming planned)                              FastAPI Read-Only API (:8000)
                                                                                     ▼
                                                                       React + Vite Dashboard (:5173)
```

---

## Project Status

### Implemented & Verified
- **Dataset & Audit (Phase 2):** 10-table synthetic cohort (`20` patients, `3,366` clinical events, `80` insurance events, `2,134` renal-panel observations), preserving literal Sodium test code `"NA"` (`127` rows), 10-digit leading-zero phone numbers, qualitative dipstick values (`UPROT_DS`), and null reference ranges/flags.
- **Longitudinal Timeline & Kidney Engine (Phase 3):** `src/predictmed/data/loader.py`, `src/predictmed/timeline/{schema,builder,kidney}.py` enforcing clinical vs. insurance domain separation, standalone lab report retention (`encounter_id=None`), undated event isolation, and unit-mismatch warnings without automatic conversion.
- **Kafka Ingestion (Phase 4):** `src/predictmed/schemas/lab_event.py` and `src/predictmed/kafka/{producer,consumer}.py` supporting `patient_id` partition keying, manual offset commits, at-least-once semantics, and lossless base64 Dead-Letter Queue routing (`lab.results.raw` → `lab.results.dlq`).
- **Lakehouse Storage & Historical Ingestion (Phase 5 Stages 1–4B):** MinIO S3 (`predictmed-warehouse`), Iceberg REST Catalog (`1.10.0`, SQLite JDBC), and Apache Spark (`3.5.7`) idempotent insert-only `MERGE INTO` (`src/predictmed/lakehouse/{exporter,pipeline,spark_ingest}.py`) managing `patient_timeline`, `clinical_events`, `insurance_events`, and `kidney_observations`.
- **FastAPI Backend (Backend Stages 1–2):** Read-only `PyIcebergRepository` + 6 `GET` endpoints (`/health`, `/patients`, `/patients/{patient_id}`, `/patients/{patient_id}/timeline/clinical`, `/patients/{patient_id}/kidney-observations`, `/patients/{patient_id}/insurance`) with scoped CORS and sanitized `404`/`422`/`503` error handling.
- **React Dashboard (Frontend Stage 1):** 9 views (`Overview`, `Patients`, `PatientDetails`, `PatientTimeline`, `KidneyMonitoring`, `ClinicalAlerts`, `Insurance`, `CareManagerReviews`, `Settings`, plus `NotFound`) with non-interpolated Recharts trends (`connectNulls={false}`).

### Planned / Not Yet Implemented
- Continuous Kafka → Spark Structured Streaming → Iceberg `MERGE INTO` pipeline.
- Apache Airflow orchestration DAGs and scheduled compaction.
- CKD progression / eGFR slope ML risk models and Agentic AI clinical reasoning.
- Real-time clinical alert threshold generation (`ClinicalAlerts` currently separates live Phase 3 data-quality notices from a disabled Stage 1 AI placeholder).
- Write-enabled Care Manager review persistence (`CareManagerReviews` is currently a read-only UI shell backed by the live patient list).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Python Core & Validation** | Python `>=3.12`, Pandas, PyArrow (`>=18.0,<21.0`), Pydantic v2, `pydantic-settings` |
| **Streaming** | Apache Kafka `4.4.0` (KRaft mode), `kafka-python` |
| **Lakehouse & Processing** | Apache Spark `3.5.7`, Apache Iceberg `1.10.0` (REST Catalog + SQLite JDBC), MinIO S3, PyIceberg (`>=0.8.0,<1.0`) |
| **Backend API** | FastAPI (`>=0.115,<1.0`), Uvicorn |
| **Frontend Dashboard** | React `19`, TypeScript `~7.0`, Vite `8`, Tailwind CSS `4`, React Router `7`, Axios, Recharts, Lucide React |
| **Testing & Linting** | `pytest`, `httpx`, `vitest`, `@testing-library/react`, `jsdom`, `oxlint` |

---

## Repository Structure

```text
.
├── docs/                       # Phase 2–5, Backend, and Frontend technical documentation
├── frontend/                   # React + TypeScript + Vite clinical dashboard
│   ├── src/
│   │   ├── components/         # Layout shell, metric cards, patient selector, Recharts charts
│   │   ├── hooks/              # Cohort context & abortable async fetch hooks
│   │   ├── pages/              # 9 dashboard routes + 404 page
│   │   ├── services/           # Axios client & typed FastAPI wrappers
│   │   ├── test/               # Vitest component tests
│   │   └── types/              # TypeScript API response contracts
│   └── .env.example            # Frontend API base URL template
├── infra/
│   ├── kafka/compose.yaml      # Single-node Apache Kafka 4.4.0 (KRaft)
│   └── phase5/
│       ├── compose.yaml        # MinIO, minio-init, Iceberg REST Catalog, and Spark 3.5.7
│       ├── spark/spark-defaults.conf
│       └── .env.example        # Placeholder environment variables for MinIO & Iceberg JDBC
├── src/predictmed/
│   ├── api/                    # FastAPI app, config, PyIceberg repository, schemas & routers
│   ├── data/                   # Safe CSV loader (preserving "NA" and leading zeros)
│   ├── kafka/                  # Validated LabEvent producer & DLQ consumer
│   ├── lakehouse/              # Phase 3 JSONL exporter, pipeline runner & Spark MERGE job
│   ├── schemas/                # Kafka LabEvent Pydantic schema
│   └── timeline/               # Longitudinal timeline & kidney observation builders
├── tests/                      # Unit & live integration test suites (48 tests)
├── pyproject.toml              # Python package & pytest configuration
└── README.md
```

---

## Local Setup & Run Instructions

### 1. Prerequisites
- **Python 3.12+**
- **Node.js 20+** and **npm** (tested with Node.js `v26.14.0` and `npm 11.21.3`)
- **Docker** and **Docker Compose** (required for Kafka, MinIO, Iceberg REST Catalog, and Spark)
- Local synthetic dataset placed under `data/raw/PredictMed_Initial_Development_Dataset/data/` (ignored by Git via `/data/`)

### 2. Environment Configuration
Create untracked local `.env` files from the provided templates (never commit `.env` files):

```bash
cp infra/phase5/.env.example infra/phase5/.env
cp frontend/.env.example frontend/.env
```

Edit `infra/phase5/.env` to replace the placeholder `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `ICEBERG_JDBC_USER`, and `ICEBERG_JDBC_PASSWORD` values with local credentials.

### 3. Python Environment
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### 4. Frontend Dependencies
```bash
cd frontend
npm ci
cd ..
```

### 5. Start Infrastructure & Run Historical Ingestion
```bash
docker compose -f infra/kafka/compose.yaml up -d
docker compose -f infra/phase5/compose.yaml up -d

# Idempotently export Phase 3 records and MERGE into Iceberg tables on MinIO
source .venv/bin/activate
python -m predictmed.lakehouse.pipeline
```

### 6. Start Backend & Frontend Dev Servers
```bash
# Terminal 1 – FastAPI backend (http://localhost:8000, Swagger UI at /docs)
source .venv/bin/activate
uvicorn predictmed.api.app:app --host 0.0.0.0 --port 8000

# Terminal 2 – React Vite dashboard (http://localhost:5173)
cd frontend
npm run dev -- --host 0.0.0.0
```

---

## Verification & Testing

```bash
# Python unit tests (no running Docker services required)
.venv/bin/pytest -v -m "not integration"

# Full Python suite (requires running Kafka, Spark, Iceberg REST & MinIO)
.venv/bin/pytest -v

# Frontend lint, unit tests, and production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Documentation Index

- [Complete Technical Report](docs/PREDICTMED_COMPLETE_TECHNICAL_REPORT.md)
- [Dataset Phase 2 Audit](docs/DATASET_PHASE2_AUDIT.md)
- [Timeline Engine Phase 3](docs/TIMELINE_ENGINE_PHASE3.md)
- [Kafka Phase 4 Ingestion](docs/KAFKA_PHASE4.md)
- [Lakehouse Infrastructure & Stages 2–4B](docs/PHASE5_INFRASTRUCTURE_ASSESSMENT.md)
- [FastAPI Backend Stage 2](docs/BACKEND_STAGE2_FASTAPI.md)
- [React Dashboard Stage 1](docs/FRONTEND_STAGE1_REACT_DASHBOARD.md)

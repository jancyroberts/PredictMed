# PredictMed

**Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection**  
Virtusa Season 6 Hackathon · Team `ANONYMOUS` · HIL Use Case 2 – Payer Context

> **Prototype & Clinical Disclaimer:** PredictMed is a software-engineering prototype populated with synthetic longitudinal development datasets (including the initial 20-patient Lakehouse development cohort and synthetic Dataset v1.1 / 100-member operational payer cohort). It is **`SYNTHETIC_DATA_VALIDATION_ONLY`**, **`NOT_CLINICALLY_VALIDATED`**, and **`NOT_APPROVED_FOR_CLINICAL_USE`**. Missing laboratory values are never imputed as normal, confirmed CKD stages remain separated from single-reading eGFR categories, and clinical timelines remain strictly separated from payer/insurance records.

---

## Overview

PredictMed combines a clinical/payer lakehouse (`Apache Kafka`, `Apache Spark`, `Apache Iceberg`, `MinIO`, `Apache Airflow`), experiment tracking (`MLflow`), dual-horizon CKD predictive & forecasting models (`XGBoost + Platt` and `HistGradientBoosting + Conformal Intervals`), native TreeSHAP explainability, an approval-gated autonomous feature-selection agent, a `FastAPI` backend, and an insurance-facing `React + TypeScript` dashboard.

### Architecture & Data Flow

```text
Synthetic Datasets (Dev 20-patient + Dataset v1.1)
   ├──► Safe CSV Loader, Timeline Engine & Lab Trend Engine (src/predictmed/data, timeline, features)
   │       └──► Spark 3.5.7 MERGE INTO ──► Iceberg REST (:8181) + MinIO S3 (:9000)
   ├──► Kafka (lab.results.raw / lab.results.dlq) ──► Spark Structured Streaming ──► Iceberg
   ├──► Apache Airflow (opt-in Compose profile) ──► Batch Ingestion & Daily Data Quality DAGs
   ├──► MLflow Tracking (opt-in Compose profile) ──► Model Registry & Agent Experiment Logs
   │
   ▼
FastAPI Backend (:8000)
   ├── Clinical & Payer APIs (/patients, /timeline, /kidney-observations, /insurance)
   ├── Module 11 CKD Deterioration Risk (/api/v1/ml/* — 90d & 180d XGBoost + Platt)
   ├── Module 13 Longitudinal eGFR Forecast (/api/v1/forecast/* — 90d & 180d HGBR + Conformal)
   ├── Module 15–17 Agentic Feature Selection & Experiments (/api/v1/agents/*, /api/v1/experiments/*)
   └── Module 18 Care Management & TreeSHAP XAI (/api/v1/care-management/* — 100-member cohort)
   │
   ▼
React + TypeScript Dashboard (:5173)
   ├── Overview · Patients · Kidney Health · Timeline · Insurance
   └── CKD Risk & Insights (unified Module 11 + 13 + XAI) · Alerts (operational risk overview)
```

---

## Implemented Modules & Verified Capabilities

- **Data Ingestion, Timelines & Feature Store (`data/`, `timeline/`, `features/`):**
  - Safe CSV ingestion preserving literal Sodium code `"NA"`, leading-zero phone numbers, qualitative dipstick values (`UPROT_DS`), standalone lab reports (`encounter_id=None`), undated event isolation, and unit-mismatch notices.
  - Leakage-free longitudinal kidney trend engineering and causal feature store generation.
- **Streaming, Lakehouse & Orchestration (`kafka/`, `streaming/`, `lakehouse/`, `infra/`):**
  - Apache Kafka (`4.4.0` KRaft) `LabEventProducer` / `LabEventConsumer` with dead-letter routing (`lab.results.raw` → `lab.results.dlq`) and PySpark Structured Streaming (`lab_streaming.py`) persisting validated events into Apache Iceberg (`1.10.0`) on MinIO S3 (`3.5.7` Spark).
  - Opt-in Docker Compose profiles in `infra/phase5/compose.yaml` for streaming (`streaming`), Apache Airflow batch & scheduled audit DAGs (`airflow` with `apache/airflow:2.10.5`), and MLflow (`mlflow`).
- **MLflow Tracking & Governance (`mlops/`):**
  - SQLite-backed MLflow tracking + MinIO artifact store registration for frozen Module 11 & Module 13 artifacts (`predictmed-module11-ckd-risk-90d/180d`, `predictmed-module13-egfr-forecast-90d/180d`) plus experiment tracking contracts for autonomous feature selection.
- **Module 11 — CKD Deterioration Risk Prediction (`ml/`, `models/module11/`):**
  - Frozen 90-day and 180-day `XGBoost + Platt` calibrated pipelines over a strict 55-feature contract (`NOT_CLINICALLY_VALIDATED`).
  - Locked synthetic v1.1 test performance: **90d** PR-AUC `0.5503`, ROC-AUC `0.9710`, Brier `0.0176`; **180d** PR-AUC `0.7930`, ROC-AUC `0.9676`, Brier `0.0404`.
- **Module 13 — Longitudinal eGFR Forecasting (`forecasting/`, `models/module13/`):**
  - Frozen 180-day (primary) and 90-day (secondary) persistence-anchored residual-delta `HistGradientBoostingRegressor` models over a strict 67-feature causal contract with Mondrian conformal prediction intervals (`80%` / `90%` / `95%`) and clinical guardrails.
- **Modules 15–17 — Agentic Feature Selection & Orchestration (`agents/`):**
  - Autonomous `FeatureSelectionAgent`, persistent JSON-backed workflow coordinator (`WorkflowCoordinator`), explicit human-review approval gate (`HUMAN_REVIEW_PENDING`), and `CandidateExperimentService` comparing approved subsets against baselines with MLflow logging.
- **Module 18 — Operational Care Management, XAI & Insurance Dashboard (`care_management/`, `frontend/`):**
  - Deterministic **100-member operational cohort** (`67` authentic Dataset v1.1 insured members + `33` deterministic synthetic administrative insurance supplement records) with cached FastAPI serving, review/follow-up persistence, and native TreeSHAP explainability.
  - Insurance-facing React 19 + TypeScript UI featuring a persistent viewport-fixed left sidebar (`Overview`, `Patients`, `Kidney Health`, `Timeline`, `Insurance`, `CKD Risk & Insights`, `Alerts`), unified `CKD Risk & Insights` workflow, redesigned `CKD Risk Alerts`, plus preserved direct routes (`/patients/:patientId`, `/agent-activity`, `/reviews`, `/about`, `/settings`) and backward-compatible redirects (`/risk-assessment`, `/ai-insights` → `/ckd-risk-insights`).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Python Core & Data** | Python `>=3.12`, Pandas, PyArrow (`>=18.0,<21.0`), Pydantic v2, `pydantic-settings` |
| **ML & Forecasting** | `scikit-learn`, `xgboost`, `scipy`, `joblib`, TreeSHAP explainability, Conformal Calibration |
| **MLOps & Orchestration** | `mlflow` (`>=3.18,<3.19`), `boto3`, Apache Airflow (`2.10.5`, opt-in Docker profile) |
| **Streaming & Lakehouse** | Apache Kafka (`4.4.0`), `kafka-python`, Apache Spark (`3.5.7`), Apache Iceberg (`1.10.0`), MinIO S3, PyIceberg |
| **Backend API** | FastAPI (`>=0.115,<1.0`), Uvicorn |
| **Frontend Dashboard** | React `19`, TypeScript, Vite `8`, Tailwind CSS `4`, React Router `7`, Axios, Recharts, Lucide React |
| **Testing & Linting** | `pytest`, `httpx`, `vitest`, `@testing-library/react`, `jsdom`, `oxlint` |

---

## Repository Structure

```text
.
├── docs/                       # Architecture audits, Module 11–18 reports, verification & metrics
├── frontend/                   # React + TypeScript + Vite insurance-facing dashboard
│   ├── src/
│   │   ├── components/         # Fixed sidebar shell, Recharts charts, risk/forecast/alert UI
│   │   ├── hooks/              # Synced 100-member CohortContext & async data hooks
│   │   ├── pages/              # Dashboard routes (Overview, Patients, KidneyMonitoring, etc.)
│   │   ├── services/           # Typed Axios API clients
│   │   ├── test/               # Vitest component test suite
│   │   └── types/              # TypeScript API contracts
│   └── .env.example            # Frontend API base URL template
├── infra/
│   ├── airflow/dags/           # Historical batch ingestion & scheduled data-quality DAGs
│   ├── kafka/compose.yaml      # Single-node Apache Kafka 4.4.0 (KRaft)
│   └── phase5/
│       ├── compose.yaml        # MinIO, Iceberg REST, Spark 3.5.7 + streaming/airflow/mlflow profiles
│       ├── mlflow/             # MLflow tracking server Dockerfile
│       ├── spark/              # Spark defaults configuration
│       └── .env.example        # Placeholder local credentials for MinIO, Iceberg, Airflow, MLflow
├── models/
│   ├── module11/               # Frozen 90d & 180d calibrated XGBoost risk artifacts
│   └── module13/               # Frozen 90d & 180d HistGradientBoosting & conformal artifacts
├── src/predictmed/
│   ├── agents/                 # Feature selection agent, orchestration, & candidate experiments
│   ├── api/                    # FastAPI app factory, settings, PyIceberg repo & 10 routers
│   ├── care_management/        # 100-member operational cohort, persistence & TreeSHAP XAI
│   ├── data/                   # Safe CSV loader (preserving "NA" and leading zeros)
│   ├── features/               # Laboratory trend engine & feature store
│   ├── forecasting/            # Module 13 residual-delta eGFR forecasting & conformal engine
│   ├── kafka/                  # Validated LabEvent producer & DLQ consumer
│   ├── lakehouse/              # JSONL exporter, pipeline runners & Spark MERGE INTO jobs
│   ├── ml/                     # Module 11 calibrated XGBoost inference & model registry
│   ├── mlops/                  # MLflow tracking & feature-selection experiment contracts
│   ├── schemas/                # Kafka LabEvent & validation schemas
│   ├── streaming/              # Kafka-to-Iceberg Spark Structured Streaming persistence
│   └── timeline/               # Longitudinal timeline & kidney observation builders
├── tests/                      # Unit, API, ML, forecasting, agent & integration tests
├── pyproject.toml              # Python dependencies & pytest configuration
└── README.md
```

---

## Local Setup & Run Instructions

### 1. Prerequisites
- **Python 3.12+**
- **Node.js 20+** and **npm**
- **Docker** and **Docker Compose** (for Kafka, MinIO, Iceberg REST Catalog, Spark, and optional Airflow/MLflow profiles)
- Local synthetic datasets under `data/` (excluded from Git via `.gitignore`)

### 2. Environment Configuration
Create untracked local `.env` files from the provided templates (never commit `.env` files):

```bash
cp infra/phase5/.env.example infra/phase5/.env
cp frontend/.env.example frontend/.env
```

Replace placeholder credentials in `infra/phase5/.env` before starting Docker services.

### 3. Python & Frontend Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cd frontend
npm ci
cd ..
```

### 4. Start Infrastructure & Ingestion (Optional for Full Lakehouse Stack)
```bash
docker compose -f infra/kafka/compose.yaml up -d
docker compose -f infra/phase5/compose.yaml up -d
# Optional profiles: --profile streaming --profile airflow --profile mlflow
```

### 5. Start Backend & Frontend Dev Servers
```bash
# Terminal 1 – FastAPI backend (http://127.0.0.1:8000, Swagger UI at /docs)
source .venv/bin/activate
uvicorn predictmed.api.app:app --host 0.0.0.0 --port 8000

# Terminal 2 – React Vite dashboard (http://localhost:5173)
cd frontend
npm run dev -- --host 0.0.0.0
```

---

## Verification & Testing

```bash
# Python non-integration suite (180 passed, 8 integration tests deselected)
.venv/bin/python -m pytest -v -m "not integration"

# Full Python suite (requires running Kafka, Spark, Iceberg REST & MinIO)
.venv/bin/python -m pytest -v

# Frontend lint, unit tests (47 passed across 13 files), and production build
cd frontend
npm run lint
npm test
npm run build
```

---

## Documentation Index

- [Complete Technical Report](docs/PREDICTMED_COMPLETE_TECHNICAL_REPORT.md)
- [Dataset v1.1 Integration Report](docs/DATASET_V1_1_INTEGRATION_REPORT.md)
- [Feature Store & Lab Trend Engine](docs/FEATURE_STORE_TREND_ENGINE.md)
- [Kafka-to-Iceberg Streaming](docs/verification/STEP_2B_KAFKA_ICEBERG_STREAMING.md)
- [Apache Airflow Batch Orchestration](docs/verification/STEP_2C_AIRFLOW_ORCHESTRATION.md)
- [Module 11 Model Readiness & Comparison](docs/module11/MODULE_11_READINESS_SUMMARY.md)
- [Module 13 Longitudinal eGFR Forecasting](docs/module13/MODULE_13_STEP_6_MODEL_PACKAGING_AND_INFERENCE.md)
- [Module 14 MLflow Registration & Tracking](docs/module14/MODULE_14_STEP_3_MLFLOW_MODEL_REGISTRATION.md)
- [Modules 15–17 Agentic Feature Selection & Experiments](docs/module17/MODULE_17_STEP_2_END_TO_END_AGENT_INTEGRATION.md)
- [Module 18.7.5 Unified CKD Risk & Insights](docs/module18/MODULE_18_7_5_UNIFIED_CKD_RISK_AND_INSIGHTS_DASHBOARD.md)
- [Module 18.7.6 Fixed Sidebar & CKD Risk Alerts](docs/module18/MODULE_18_7_6_GLOBAL_SIDEBAR_AND_ALERTS_REDESIGN.md)

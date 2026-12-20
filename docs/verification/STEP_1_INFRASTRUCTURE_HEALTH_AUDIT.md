# PredictMed — Step 1: Infrastructure and System Health Audit

**Audit Date:** 2026-12-17  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Mode:** Read-Only Verification Audit (no containers, datasets, models, services, or configurations modified)

---

## 1. Environment Details

| Component | Verified Value / Path |
|---|---|
| Project Root (Windows / WSL) | `D:\PredictMed` / `/mnt/d/PredictMed` |
| Linux / WSL Environment | Ubuntu 24.04.5 LTS (Noble Numbat), kernel `6.18.58.1-microsoft-standard-WSL2` (`x86_64`) |
| Python Virtual Environment | `/mnt/d/PredictMed/.venv` — Python `3.12.3`, pip `26.3.1`, editable `predictmed 0.1.0` |
| Key Python Packages | `fastapi 0.168.0`, `pyiceberg 0.12.0`, `pyarrow 20.0.0`, `kafka-python 3.0.13`, `pandas 3.1.2`, `scikit-learn 1.10.0`, `xgboost 3.4.1`, `scipy 1.18.1`, `joblib 1.6.0`, `pytest 9.2.0` |
| Frontend Runtime | Node.js `v26.14.0`, npm `11.21.3` |
| Docker & Compose | Docker `29.10.1` (`build c48360f`), Docker Compose `v5.8.1` |
| Backend Structure (`src/predictmed/`) | `api/`, `data/`, `features/`, `forecasting/`, `kafka/`, `lakehouse/`, `ml/`, `schemas/`, `timeline/` |
| Frontend Structure (`frontend/src/`) | `components/`, `hooks/`, `pages/`, `services/`, `test/`, `types/`, `utils/` (`React 19.3.1`, `TypeScript ~7.0.2`, `Vite ^8.4.0`, `Recharts ^3.11.3`) |
| Infrastructure Compose Files | `infra/kafka/compose.yaml`, `infra/phase5/compose.yaml`, `infra/phase5/spark/spark-defaults.conf` |
| Environment Config Files | `frontend/.env` (untracked; `.env.example` sets `VITE_API_BASE_URL=http://localhost:8000`), `infra/phase5/.env` (untracked; `.env.example` tracked; no secrets printed or tracked by Git) |
| Architecture Consistency | Python + FastAPI + React/TypeScript + Kafka + Spark + Apache Iceberg + Iceberg REST Catalog + MinIO + PySpark; Airflow `NOT CONFIGURED`; zero PostgreSQL dependencies |

---

## 2. Infrastructure Service Status Table

| Component | Container Name | Image & Version | Status / Uptime | Docker Health | Exposed Ports | Audit Status | Notes |
|---|---|---|---|---|---|---|---|
| Kafka Broker (KRaft) | `predictmed-kafka` | `apache/kafka:4.4.0` | Running (`Up 7 hours`) | `none` (no healthcheck in `compose.yaml`) | `9092->9092` | **HEALTHY** | Verified active broker metadata & topics via `KafkaAdminClient`; transient heartbeat timeout at `09:44:25Z` self-recovered. |
| MinIO Object Store | `predictmed-minio` | `coollabsio/minio:latest` | Running (`Up 7 hours`) | `healthy` | `9000->9000`, `9001->9001` | **HEALTHY** | `/minio/health/live` returned `200`; `/data/predictmed-warehouse` accessible. |
| MinIO Init Job | `predictmed-minio-init` | `coollabsio/minio:latest` | `Exited (0)` (6 hours ago) | `none` (`restart: "no"`) | None | **STOPPED** | Expected one-shot bucket bootstrap container; created `local/predictmed-warehouse` cleanly. |
| Iceberg REST Catalog | `predictmed-iceberg-rest` | `apache/iceberg-rest-fixture:1.10.0` | Running (`Up 7 hours`) | `healthy` | `8181->8181` | **HEALTHY** | `/v1/config` returned `200`; both `predictmed` and `predictmed_v1_1` namespaces accessible. |
| Spark Runtime Container | `predictmed-spark` | `apache/spark:3.5.7-java17-python3` | Running (`Up 7 hours`) | `healthy` | `4040->4040` | **HEALTHY** | Spark `3.5.7`, Scala `2.12.18`, Java `17.0.16`, Python `3.10.12`; Iceberg/AWS/Kafka Ivy JARs present; REST/MinIO/Kafka reachable from container. |
| Airflow (Webserver / Scheduler) | — | — | Not present | — | — | **NOT CONFIGURED** | No Airflow service in Compose files, no `dags/` folder, no `apache-airflow` in `.venv`, no `airflow` CLI in WSL. |
| Unrelated Leftover Container | `sweet_goodall` | `hello-world` | `Exited (0)` (8 days ago) | `none` | None | **STOPPED** | Non-PredictMed Docker test container. |

---

## 3. Kafka Connectivity Result (`HEALTHY`)
- Checked read-only via `KafkaAdminClient(bootstrap_servers=['localhost:9092'])`:
  - Cluster ID: `5L6g3nShT-eMCtK--X86sw`
  - Controller ID: `1`, Broker `1`: `localhost:9092` (`is_fenced: False`)
  - Existing Topics: `['__consumer_offsets', 'lab.results.dlq', 'lab.results.raw']`
  - Partitions per application topic: `lab.results.raw -> [0, 1, 2]`, `lab.results.dlq -> [0, 1, 2]`
- No messages published and no topic configurations altered.

---

## 4. MinIO Connectivity and Bucket Result (`HEALTHY`)
- `GET http://localhost:9000/minio/health/live` returned HTTP `200`.
- Verified inside `predictmed-minio` `/data`: warehouse directory `predictmed-warehouse` exists and contains Iceberg namespace prefixes `predictmed/` and `predictmed_v1_1/`.
- No objects created or deleted.

---

## 5. Iceberg REST Catalog Result (`HEALTHY`)
- `GET http://localhost:8181/v1/config` returned HTTP `200`.
- Verified namespaces via `GET /v1/namespaces` and `GET /v1/namespaces/{ns}/tables`:
  - **`predictmed` (5 tables)**: `clinical_events`, `insurance_events`, `kidney_observations`, `patient_lab_features`, `patient_timeline`
  - **`predictmed_v1_1` (10 tables)**: `diagnoses`, `encounters`, `insurance_claims`, `insurance_members`, `insurance_policies`, `lab_reports`, `lab_results`, `patients`, `prescriptions`, `vitals`
- Read-only `PyIcebergRepository.check_health()` returned `(True, ['clinical_events', 'insurance_events', 'kidney_observations', 'patient_lab_features', 'patient_timeline'])`.
- `GET http://localhost:8000/patients?limit=500` returned `20` Iceberg development patients; `GET http://localhost:8000/api/v1/ml/v1_1/patients?limit=10` confirmed `total: 8248` v1.1 non-test patients.

---

## 6. Airflow and Spark Status
- **Airflow (`NOT CONFIGURED`)**:
  - Not configured in `infra/kafka/compose.yaml` or `infra/phase5/compose.yaml`, no DAG directory or files under `D:\PredictMed`, and no `airflow` executable or `apache-airflow` dependency in `.venv` or WSL.
  - Recommendation: Add dedicated Airflow compose services and DAG definitions in a future orchestration step when scheduled batch DAG execution is implemented.
- **Spark (`HEALTHY`)**:
  - Container `predictmed-spark` (`apache/spark:3.5.7-java17-python3`) is `healthy` (`Up 7 hours`).
  - `spark-submit --version` verified Spark `3.5.7` (`Scala 2.12.18`, OpenJDK `17.0.16`).
  - Verified `/opt/spark/work-dir/.ivy2/jars` includes `iceberg-spark-runtime-3.5_2.12-1.10.0.jar`, `iceberg-aws-bundle-1.10.0.jar`, `spark-sql-kafka-0-10_2.12-3.5.7.jar`, and `kafka-clients-3.4.1.jar`.
  - Read-only network check from inside `predictmed-spark` confirmed: `http://iceberg-rest:8181/v1/config` -> `200`, `http://minio:9000/minio/health/live` -> `200`, `kafka:29092` TCP socket reachable.
  - No ingestion or transformation jobs were launched.

---

## 7. FastAPI Health Endpoint Results (`HEALTHY`)
Verified against the running FastAPI server (`http://localhost:8000`, `predictmed.api.app:app`):

| Endpoint | HTTP Status | Key Verified Fields |
|---|---|---|
| `GET /health` | `200` | `status: "ok"`, `catalog_reachable: true`, `namespace: "predictmed"`, 5 tables |
| `GET /api/v1/ml/health` | `200` | `status: "ok"`, `models_ready: true`, `model_version: "module11-v1.1.0"`, `horizons_available: [90, 180]`, `artifact_integrity_verified: true`, `cold_load_ms: 731.732` |
| `GET /api/v1/forecast/health` | `200` | `status: "ok"`, `models_ready: true`, `model_version: "module13-egfr-v1.1.0"`, `horizons_available: [90, 180]`, `calibrators_verified: true`, `artifact_integrity_verified: true` |
| `GET /api/v1/forecast/models` | `200` | `feature_count: 67`, `feature_list_sha256: ad5b4460...`, `90d` & `180d` `HistGradientBoostingRegressor` models `loaded_in_memory: true` |
| `GET /openapi.json` | `200` | 15 paths registered (`/health`, `/patients*`, `/api/v1/ml/*`, `/api/v1/forecast/*`) |

*No patient prediction or forecast requests (`POST /api/v1/ml/predict` or `POST /api/v1/forecast/egfr`) were executed in this audit.*

---

## 8. Frontend Lint, Tests, and Build Results (`HEALTHY`)
Verified in `D:\PredictMed\frontend`:
- **API Base URL Config**: `frontend/.env.example` specifies `VITE_API_BASE_URL=http://localhost:8000`; `frontend/src/services/api.ts` defaults to `import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'`.
- **Dev Server (`http://localhost:5173`)**: Running, returned HTTP `200`.
- **Lint (`npm run lint` / `oxlint`)**: Passed — **0 warnings, 0 errors** across 41 files (116 rules).
- **Unit/UI Tests (`npm test` / `vitest run`)**: Passed — **4 test files passed, 14/14 tests passed** (`Overview.test.tsx`: 1, `Dashboard.test.tsx`: 4, `MlPreview.test.tsx`: 4, `ForecastSection.test.tsx`: 5).
- **Production Build (`npm run build` / `tsc -b && vite build`)**: Succeeded in `11.42s` (`2908 modules transformed`, `dist/index.html`, `dist/assets/index-DFiuJ7Zs.css`, `dist/assets/index-BiOC28ur.js` 923.39 kB).

---

## 9. Dataset and Model Artifact Availability (`HEALTHY`)

- **Raw & Development Datasets**:
  - `data/raw/PredictMed_Initial_Development_Dataset.zip` and extracted `data/raw/PredictMed_Initial_Development_Dataset/data/` (10 canonical CSVs + docs/reports).
  - `data/raw/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1.zip` (`126,045,804` bytes).
- **Processed v1.1 Datasets**:
  - Canonical Hospital & Insurance CSVs under `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/{Hospital,Insurance}/`.
  - Feature outputs under `data/processed/v1.1/independent_features/`.
  - Module 11 split parquets under `data/processed/v1.1/ml_datasets/{horizon_90d,horizon_180d}/`.
  - Module 13 forecasting split parquets under `data/processed/v1.1/forecasting_datasets/{horizon_90d,horizon_180d}/`.
- **Model Registries (Fresh Python Process Integrity Verification)**:
  - **Module 11 (`ModelRegistry.ensure_loaded()`)**: Passed in `228.78 ms` (`module11-v1.1.0`, `SYNTHETIC_DATA_VALIDATION_ONLY`, horizons `[90, 180]`, manifest `docs/module11/MODULE_11_MODEL_MANIFEST.json`, all artifact/threshold/calibration SHA-256 checks verified).
  - **Module 13 (`ForecastModelRegistry.ensure_loaded()`)**: Passed (`module13-egfr-v1.1.0`, `SYNTHETIC_DATA_VALIDATION_ONLY`, horizons `[90, 180]`, manifest `models/module13/step6_packaging/MODULE_13_FORECAST_MODEL_MANIFEST.json`, verified `predictmed_egfr_forecast_90d_hist_gradient_boosting` and `predictmed_egfr_forecast_180d_hist_gradient_boosting` models, feature manifests, and conformal calibrators).

---

## 10. Locked Test-Partition Checksum Verification

| Dataset Split File | Expected Reference SHA-256 | Actual Observed SHA-256 | Status |
|---|---|---|---|
| `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet` | `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f` | `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f` | **MATCH** |
| `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet` | `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4` | `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4` | **MATCH** |
| `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet` | `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340` | `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340` | **MATCH** |
| `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet` | `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385` | `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385` | **MATCH** |

---

## 11. Errors, Warnings, and Missing Dependencies

1. **Airflow Not Configured (`NOT CONFIGURED`)**: Intended in the architecture stack, but no Airflow container, Compose service, DAG folder, or `apache-airflow` dependency exists in `D:\PredictMed`. *Diagnostic / Next action*: Introduce Airflow services and DAGs explicitly when workflow orchestration is authorized.
2. **Kafka Docker Healthcheck Missing (`compose.yaml` advisory)**: `predictmed-kafka` reports `Health=none` because `infra/kafka/compose.yaml` omits a `healthcheck` block (broker itself is **HEALTHY** via `KafkaAdminClient`). Historical log also showed one transient `NodeToControllerChannelManager` heartbeat request timeout at `2026-12-17 09:44:25Z` followed by clean KRaft reconnection and snapshot emission.
3. **Vite Production Bundle Size Warning**: `npm run build` emitted a Vite advisory warning that `dist/assets/index-BiOC28ur.js` (`923.39 kB`) exceeds `500 kB`.
4. **Expected Stopped / Leftover Containers**: `predictmed-minio-init` is `Exited (0)` by design (`restart: "no"`); unrelated container `sweet_goodall` (`hello-world`) is stopped (`Exited (0)`).
5. **No PostgreSQL Dependency**: Confirmed absent across `pyproject.toml`, Docker Compose configs, and `.venv`.

---

## 12. Overall Readiness Assessment

- **Runtime Core Stack (`HEALTHY`)**: Docker infrastructure (`predictmed-kafka`, `predictmed-minio`, `predictmed-iceberg-rest`, `predictmed-spark`), FastAPI (`http://localhost:8000`), React/Vite (`http://localhost:5173`), Iceberg lakehouse (`predictmed` + `predictmed_v1_1`), datasets, Module 11/13 registries, and all 4 locked test-partition SHA-256 checksums are **HEALTHY** and verified without modifications.
- **Orchestration Gap (`NOT CONFIGURED`)**: Airflow webserver/scheduler and DAG definitions are not yet present in the repository or running containers.
- **Recommendation**: Proceed to Step 2 end-to-end functional/data-flow verification across the live FastAPI, Iceberg/MinIO/Kafka, and React dashboard components; treat Airflow as out-of-scope (`NOT CONFIGURED`) until orchestration setup is requested.

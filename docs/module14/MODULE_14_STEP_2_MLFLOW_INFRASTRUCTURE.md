# PredictMed — Module 14, Step 14.2: MLflow Tracking Infrastructure

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Date:** 2026-12-18  
**Milestone:** Foundational MLflow tracking server, SQLite metadata backend, and MinIO artifact store (no PostgreSQL, no model retraining, no Module 11/13 artifact registration yet).

---

## 1. MLflow Version & Compatibility Assessment

Before modifying `.venv`, compatibility was tested via `pip install --dry-run` against PredictMed's Python `3.12.3` virtual environment (`/mnt/d/PredictMed/.venv`), then installed via `pip install -e "/mnt/d/PredictMed[dev,mlflow]"` and verified with `pip check` (`No broken requirements found.`).

| Package | Pre-Install `.venv` Version | Post-Install `.venv` Version | Impact Assessment |
|---|---:|---:|---|
| `mlflow` | Not installed | `3.18.2` | Added (`mlflow>=3.18,<3.19`), paired with `mlflow-skinny==3.18.2` & `mlflow-tracing==3.18.2` |
| `boto3` | Not installed | `1.45.3` | Added (`boto3>=1.35,<2.0`) for S3/MinIO artifact support |
| `pyarrow` | `20.0.0` | `20.0.0` | **Preserved** (satisfies `pyarrow>=18.0,<21.0` for PyIceberg) |
| `pydantic` | `2.14.4` | `2.14.4` | **Preserved** |
| `scikit-learn` | `1.10.0` | `1.10.0` | **Preserved** |
| `xgboost` | `3.4.1` | `3.4.1` | **Preserved** |
| `fastapi` | `0.168.0` | `0.168.0` | **Preserved** |
| `pyiceberg` | `0.12.0` | `0.12.0` | **Preserved** |
| `pandas` | `3.1.2` | `3.1.2` | **Preserved** |
| `scipy` | `1.18.1` | `1.18.1` | **Preserved** |
| `joblib` | `1.6.0` | `1.6.0` | **Preserved** |

**Container Image Compatibility Finding:**  
Inspection of upstream `ghcr.io/mlflow/mlflow:v3.18.2` showed `boto3=None`, `botocore=None`, and no `curl` binary inside the image. To support MinIO S3 artifact operations cleanly without runtime `pip install` steps on restart, [`infra/phase5/mlflow/Dockerfile`](../../infra/phase5/mlflow/Dockerfile) layers `"boto3>=1.35,<2.0"` onto `ghcr.io/mlflow/mlflow:v3.18.2` (built as `predictmed-mlflow:3.18.2`), and the Docker healthcheck probes `http://127.0.0.1:5000/health` using Python `urllib.request`.

---

## 2. Dependency Changes

Updated [`pyproject.toml`](../../pyproject.toml) by adding an optional `mlflow` extras group without altering `dependencies` or `dev`:

```toml
mlflow = [
    "mlflow>=3.18,<3.19",
    "boto3>=1.35,<2.0",
]
```

Installed cleanly into `/mnt/d/PredictMed/.venv` with `pip install -e "/mnt/d/PredictMed[dev,mlflow]"`. Global OS Python was not modified.

---

## 3. Docker Compose Service Configuration

Updated [`infra/phase5/compose.yaml`](../../infra/phase5/compose.yaml) with two opt-in services gated behind `profiles: ["mlflow"]` and one persistent named volume (`mlflow_data` -> Docker volume `predictmed_mlflow_data`):

- **`minio-mlflow-init` (`predictmed-minio-mlflow-init`)**:
  - Image: `coollabsio/minio:latest` (`restart: "no"`).
  - Depends on `minio` (`condition: service_healthy`).
  - Runs idempotently (`mc mb --ignore-existing "local/$${MLFLOW_ARTIFACT_BUCKET}"`) to ensure bucket `predictmed-mlflow` exists without modifying `predictmed-warehouse`.
- **`mlflow` (`predictmed-mlflow`)**:
  - Image built from `./mlflow/Dockerfile` (`predictmed-mlflow:3.18.2`), `profiles: ["mlflow"]`.
  - Depends on `minio` (`service_healthy`) and `minio-mlflow-init` (`service_completed_successfully`).
  - Exposes `5000:5000`, attaches to the `default` network, mounts `mlflow_data:/mlflow`, and restarts `unless-stopped`.
  - Command:
    `mlflow server --host 0.0.0.0 --port 5000 --workers 1 --backend-store-uri sqlite:////mlflow/mlflow.db --artifacts-destination s3://predictmed-mlflow/artifacts --serve-artifacts --allowed-hosts ...`
  - **Memory sizing note:** Initial `mem_limit: 1024m` caused a SIGKILL (`exit -9`) during an in-container CLI execution because MLflow `3.18.2` + background job schedulers consume ~1.76–1.84 GiB under load. Updated `compose.yaml` to `mem_limit: 2048m`, `cpus: "1.5"`, after which steady-state operation stabilized (`restart=0`, `healthy`).

---

## 4. SQLite Tracking Configuration

- **Backend & Registry Store URI:** `sqlite:////mlflow/mlflow.db` persisted on Docker volume `predictmed_mlflow_data` (zero PostgreSQL).
- **Concurrency Guard:** `--workers 1` limits server writes to a single worker process so SQLite avoids multi-worker write lock contention.
- **Startup Initialization:** Server logs confirmed automatic SQLite schema creation and Alembic table migration (`Creating initial MLflow database tables...`, `Updating database tables`).

---

## 5. MinIO Artifact-Store Configuration

- **Dedicated Bucket:** `predictmed-mlflow` (coexists separately alongside existing `predictmed-warehouse`).
- **Server Artifact Routing:** `--artifacts-destination s3://predictmed-mlflow/artifacts` with `--serve-artifacts` enabled.
- **Container S3 Endpoint:** `MLFLOW_S3_ENDPOINT_URL=http://minio:9000` (inside Compose `default` network) with credentials passed exclusively from `${MINIO_ROOT_USER}` and `${MINIO_ROOT_PASSWORD}` in `infra/phase5/.env`.
- **Proxied Client Transfers:** Because `--serve-artifacts` is active, clients upload and download artifacts over HTTP (`mlflow-artifacts:/...`) via `http://localhost:5000`, avoiding host-vs-container DNS mismatches (`minio:9000` vs `localhost:9000`).

---

## 6. Environment Variables

Updated [`infra/phase5/.env.example`](../../infra/phase5/.env.example) with placeholder documentation (no real credentials committed):

- `MLFLOW_TRACKING_URI=http://localhost:5000`
- `MLFLOW_ARTIFACT_BUCKET=predictmed-mlflow`
- `MLFLOW_CONTAINER_S3_ENDPOINT_URL=http://minio:9000`
- `MLFLOW_S3_ENDPOINT_URL=http://localhost:9000`
- `AWS_ACCESS_KEY_ID=replace_with_minio_user`
- `AWS_SECRET_ACCESS_KEY=replace_with_strong_password`
- `MLFLOW_S3_IGNORE_TLS=false` *(commented: only required if MinIO HTTPS with a self-signed certificate is enabled; local default uses plain `http://`)*

---

## 7. Health Verification

- `docker compose -f infra/phase5/compose.yaml --env-file infra/phase5/.env --profile mlflow config --services` listed `minio`, `minio-mlflow-init`, `mlflow`, `minio-init`, `iceberg-rest`, `spark`.
- `docker ps --filter name=predictmed-mlflow` reported `Up (healthy)` on `0.0.0.0:5000->5000/tcp`.
- `curl -sSi http://127.0.0.1:5000/health` returned `HTTP/1.1 200 OK` with body `OK`.
- `docker inspect predictmed-mlflow` after final recreation at `mem_limit: 2048m` showed `restart=0 status=healthy`.

---

## 8. Experiment & Artifact Upload/Download Test Results

Executed a temporary client verification script (`MLFLOW_TRACKING_URI=http://localhost:5000`) against the live server:
1. Created temporary experiment `__predictmed_infra_smoke_f3c9845a` (`exp_id=1`).
2. Logged run `f4c50ba4847746dbb6b84114981e00b2` with parameter `infra_store="sqlite+minio"` and metric `connectivity_ok=1.0`.
3. Uploaded `checks/smoke_artifact.txt` (`45` bytes, SHA-256 `9fe44b86d374a938135efad950297dc9bfda45834cd0d23d8efc4dc170cfcec7`).
4. Confirmed via `boto3` inside `predictmed-mlflow` that MinIO contained `predictmed-mlflow` key `artifacts/1/f4c50ba4847746dbb6b84114981e00b2/artifacts/checks/smoke_artifact.txt` while preserving `predictmed-warehouse`.
5. Downloaded the artifact back via `mlflow.artifacts.download_artifacts` and verified identical SHA-256 checksum.

---

## 9. Persistence & Regression Verification

### Metadata & Artifact Persistence Across Restart
1. Restarted the server cleanly: `docker compose ... --profile mlflow restart mlflow`.
2. Re-verified `GET /health` returned `200 OK`.
3. Re-read `exp_id=1` and `run_id=f4c50ba4847746dbb6b84114981e00b2` from `http://localhost:5000`: confirmed `infra_store="sqlite+minio"`, `connectivity_ok=1.0`, and re-downloaded the MinIO artifact with matching SHA-256 `9fe44b86d374a938135efad950297dc9bfda45834cd0d23d8efc4dc170cfcec7`.
4. Soft-deleted the smoke run/experiment via `MlflowClient` and purged it with `mlflow gc --tracking-uri http://127.0.0.1:5000 --older-than 0d0h0m0s --experiment-ids 1 --run-ids f4c50ba4847746dbb6b84114981e00b2`.
5. Confirmed clean final state: MinIO buckets `['predictmed-mlflow', 'predictmed-warehouse']`, `mlflow_objs: []`, and active MLflow experiments `[('0', 'Default')]`.

### Regression & Preservation Checks After Dependency/Compose Changes
- **Targeted API & Packaging Tests:** `python -m pytest -q tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/ml/test_step11_6_inference_and_packaging.py tests/forecasting/test_step13_6_packaging_and_inference.py` -> **`25 passed`** (FastAPI inference endpoints and Module 11/13 registries unaffected).
- **Locked Test Partition SHA-256 Checksums (verified unchanged):**
  - Module 11 `90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
  - Module 11 `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
  - Module 13 `180d`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
  - Module 13 `90d`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

---

## 10. Security Considerations

- **No hardcoded secrets:** MinIO credentials (`MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`) are injected exclusively via `infra/phase5/.env` (`gitignored`) and never embedded in `compose.yaml`, Dockerfiles, or `.env.example`.
- **Host Header & CORS Controls:** MLflow security middleware remains enabled; `--allowed-hosts` restricts accepted `Host` headers to local loopback and internal Compose service names (`localhost`, `127.0.0.1`, `mlflow`, `predictmed-mlflow`), without using `*` or `--disable-security-middleware`.
- **No TLS bypass unless needed:** MinIO uses internal plain `http://` locally; `MLFLOW_S3_IGNORE_TLS` is documented as `false` by default.
- **Serving Decoupling:** Existing FastAPI endpoints (`POST /api/v1/ml/predict`, `POST /api/v1/forecast/egfr`) continue loading frozen local `.joblib` manifests and do not depend on MLflow availability or credentials.

---

## 11. Known Limitations & Next Steps

### Known Limitations
- **Single-node SQLite backend:** Suitable for local development with `--workers 1`, not multi-writer distributed concurrent training clusters.
- **Memory footprint (~1.84 GiB idle/post-boot):** `predictmed-mlflow` uses ~91.8% of its `2048m` limit (`docker stats`: `1.835GiB / 2GiB`), so running extra heavy CLI tasks (`mlflow gc`) inside the container's own cgroup is discouraged; run client/GC scripts from the host `.venv` with `--tracking-uri http://localhost:5000` (or against a temporarily stopped/larger container when purging local SQLite).
- **Local plain-HTTP authentication:** Tracking server is scoped for local development/Docker network access and does not enable MLflow basic auth or TLS termination yet.

### Final Status Summary

- **Implemented:**
  - `mlflow>=3.18,<3.19` and `boto3>=1.35,<2.0` added to `[project.optional-dependencies].mlflow` in [`pyproject.toml`](../../pyproject.toml) and installed in `.venv`.
  - Custom Dockerfile [`infra/phase5/mlflow/Dockerfile`](../../infra/phase5/mlflow/Dockerfile) (`ghcr.io/mlflow/mlflow:v3.18.2` + `boto3`).
  - Opt-in `mlflow` profile services (`minio-mlflow-init`, `mlflow`) and `predictmed_mlflow_data` SQLite volume in [`infra/phase5/compose.yaml`](../../infra/phase5/compose.yaml).
  - Placeholder environment variable docs in [`infra/phase5/.env.example`](../../infra/phase5/.env.example).
- **Tested successfully:**
  - `pip check` passed with zero dependency conflicts or core ML downgrades.
  - Bucket creation (`predictmed-mlflow` alongside untouched `predictmed-warehouse`).
  - Experiment creation, param/metric logging, MinIO artifact upload/download + SHA-256 verification, persistence across container restart, and `mlflow gc` cleanup.
  - `25 passed` across Module 11/13 API & model packaging tests; all 4 locked test partition hashes verified untouched.
- **Running persistently:**
  - `predictmed-mlflow` container (`predictmed-mlflow:3.18.2`) is currently up and `healthy` on port `5000`, alongside existing `predictmed-minio`, `predictmed-iceberg-rest`, `predictmed-spark`, and `predictmed-kafka`.
- **Not yet implemented:**
  - Provenance-honest registration/backfill of frozen Module 11 and Module 13 models into MLflow (Step 14.3).
  - Live MLflow experiment tracking instrumentation inside Module 11 / Module 13 training pipelines (Step 14.4).
  - Autonomous feature-selection agent run tracking integration (Step 14.5).

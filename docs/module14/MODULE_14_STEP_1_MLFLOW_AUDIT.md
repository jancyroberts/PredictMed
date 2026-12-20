# PredictMed — Module 14, Step 1: MLflow Integration Repository Audit & Implementation Plan

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection (Virtusa Season 6 Hackathon, Team VCSE_SIT, HIL Use Case 2 – Payer Context)  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Audit Date:** 2026-12-17  
**Audit Scope:** Strictly READ-ONLY repository and environment inspection ahead of MLflow integration. Zero packages were installed, zero services were started or modified, zero models were retrained or altered, and zero locked test partitions were touched.

---

## 1. Repository Inspection Summary

PredictMed already includes end-to-end data ingestion, streaming persistence, Iceberg lakehouse storage, Airflow batch orchestration (opt-in), FastAPI serving, React/TypeScript dashboarding, and two frozen ML model families (Module 11 and Module 13).

### Key Project Directories & Files Inspected
- **Python packaging & dependencies:** [`pyproject.toml`](../../pyproject.toml) (declares core runtime + `dev` extras; no `ml` or `mlflow` optional dependency group yet, and no root `requirements*.txt` files exist).
- **Module 11 source package (`src/predictmed/ml/`):** 14 modules covering dataset preparation (`dataset_prep.py`, `v1_1_cohort.py`), training (`training.py`), probability calibration (`calibration.py`, `calibrators.py`), threshold optimization (`thresholds.py`), evaluation & reporting (`evaluation.py`, `metrics.py`, `reporting.py`), schema/feature retrieval (`prediction_schema.py`, `patient_features.py`), and frozen serving (`model_registry.py`, `inference.py`, `__init__.py`).
- **Module 13 source package (`src/predictmed/forecasting/`):** 18 modules covering configuration & splitting (`config.py`, `targets.py`, `splitting.py`, `quality.py`, `cohort_store.py`), baseline & advanced training (`baselines.py`, `train_baselines.py`, `evaluation_baselines.py`, `advanced_models.py`, `train_advanced.py`), locked evaluation & conformal uncertainty (`final_evaluation.py`, `uncertainty.py`), and frozen serving (`schemas.py`, `registry.py`, `inference.py`, `pipeline.py`, `cli.py`, `__init__.py`).
- **Frozen model artifacts (`models/`):** 58 files across `models/module11/` (18 files) and `models/module13/` (40 files), including `.joblib` models, calibration/threshold configs, conformal calibrators, feature manifests, and JSON evaluation reports.
- **Evaluation reports & visualizations (`docs/`):**
  - Module 11 reports and JSON/CSV metrics: `docs/MODULE_11_STEP_1_DATASET_VERIFICATION.json`, `docs/MODULE_11_STEP_2_TRAINING_METRICS.json` (+ `.md`), `docs/MODULE_11_STEP_3_CALIBRATION_METRICS.json` (+ `.md`), `docs/MODULE_11_STEP_4_FINAL_TEST_METRICS.json` (+ `.md` and `.csv`), and `docs/module11/` (`MODULE_11_MODEL_MANIFEST.json`, `MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json`, `MODULE_11_STEP_5_COMPLETE_METRICS.csv`, comparison/packaging/readiness docs).
  - Module 13 reports and JSON/CSV metrics: `docs/module13/` (`MODULE_13_STEP_1_...` through `MODULE_13_STEP_8_...` plus `module13_1_*`, `module13_3_*`, `module13_4_*`, `module13_5_*` CSV/JSON files).
  - Visual plots (`docs/plots/`): 32 `.svg` artifacts (11 under `docs/plots/`, 7 under `docs/plots/module11/`, 14 under `docs/plots/module13/`).
- **Infrastructure (`infra/`):**
  - `infra/kafka/compose.yaml` (Kafka broker + ZooKeeper / Kafka network `kafka_default`).
  - `infra/phase5/compose.yaml` (MinIO, MinIO init, Iceberg REST Catalog, Spark, opt-in `streaming` profile, opt-in `airflow` profile, `.env`, `.env.example`, `spark/spark-defaults.conf`).
  - `infra/airflow/dags/` (DAGs for historical batch ingestion and data-quality auditing).

---

## 2. Current MLflow Installation & Configuration Status

A full case-insensitive repository search for `mlflow` across source, tests, infrastructure, docs, and model artifacts returned **0 matches**. Runtime environment and container checks confirmed that **MLflow is completely unconfigured at this stage**.

| Check Area | Observed Status | Evidence |
|---|---|---|
| `mlflow` in `.venv` | **Not installed** (`None`) | Checked via `/mnt/d/PredictMed/.venv/bin/python` (`importlib.metadata`) |
| `mlflow` / `boto3` / `sqlalchemy` / `alembic` | **All `None` in `.venv`** | Checked alongside existing packages (`scikit-learn==1.10.0`, `xgboost==3.4.1`, `joblib==1.6.0`, `scipy==1.18.1`, `pandas==3.1.2`, `pyarrow==20.0.0`, `fastapi==0.168.0`, `pydantic==2.14.4`, `pyiceberg==0.12.0`) |
| `pyproject.toml` dependency declarations | **Not declared** | No `mlflow` or `boto3` dependency listed |
| `MLFLOW_*` environment variables | **None defined** | Checked OS/WSL env (`{}`) and `infra/phase5/.env.example` / `compose.yaml` |
| MLflow tracking server / Docker service | **Not present** | Running containers (`docker ps -a`): `predictmed-spark`, `predictmed-iceberg-rest`, `predictmed-minio`, `predictmed-kafka` (+ exited `predictmed-minio-init`, `sweet_goodall`); no MLflow service exists |
| MLflow backend store (SQLite/DB) | **Not configured** | No `mlflow.db` or `mlruns/` directory exists |
| MLflow artifact store (MinIO/S3) | **Not configured** | MinIO runs on `:9000`/`:9001` with `predictmed-warehouse` for Iceberg, but no MLflow artifact bucket or prefix exists |
| MLflow experiments, runs, or registered models | **None exist (0)** | Tracking and registry currently rely solely on file-based JSON manifests (`MODULE_11_MODEL_MANIFEST.json`, `MODULE_13_FORECAST_MODEL_MANIFEST.json`) |

---

## 3. Module 11 Audit Findings (CKD Deterioration Classification)

### Architecture & Training Provenance (Directly Observed)
- **Objective:** Binary prediction of CKD deterioration over `90d` and `180d` horizons using Dataset v1.1 (`module11-v1.1.0`).
- **Input Contract:** Exact 55 features (`feature_manifest_sha256`: `92136fb7ac9fcf7f52d3b98358bf766dab10268af309dbfb09d295778b384410`).
- **Data Splitting & CV:** Patient-level `train` / `validation` / locked `test` partitions; hyperparameter search used 5-fold `StratifiedGroupKFold(n_splits=5)` grouped by `patient_id` with `random_seed: 42`, selecting candidates on `validation.pr_auc`.
- **Dataset Counts (from `models/module11/horizon_{90d,180d}/training_config.json`):**
  - **90-day:** `train_examples=27,133` (`6,742` patients; `885` positives, `26,248` negatives); `validation_examples=5,510` (`1,433` patients; `181` positives).
  - **180-day:** `train_examples=24,785` (`6,756` patients; `3,273` positives, `21,512` negatives); `validation_examples=5,062` (`1,439` patients; `643` positives).
- **Models Evaluated:** Logistic Regression (`SGDClassifier` / linear baseline with `StandardScaler`), Random Forest, and XGBoost (`eval_metric="aucpr"`, `tree_method="hist"`), using `SimpleImputer(strategy="median", add_indicator=True)` + `OneHotEncoder` fit on training folds only.
- **Probability Calibration & Thresholds:** 5-fold patient-grouped out-of-fold probabilities on `train.parquet` only (`Platt` scaling vs `Isotonic`), evaluated on `validation.parquet`. Selected calibration for XGBoost on both horizons is **Platt scaling**.
- **Selected Model Hyperparameters (`xgboost` `best_params` in `docs/MODULE_11_STEP_2_TRAINING_METRICS.json`):** Both `90d` and `180d` selected `{'n_estimators': 250, 'max_depth': 6, 'learning_rate': 0.03, 'subsample': 0.8, 'colsample_bytree': 0.7, 'min_child_weight': 15, 'reg_lambda': 10.0}`.

### Recorded Performance Metrics (Selected XGBoost + Platt Models)
Source: `docs/module11/MODULE_11_STEP_5_COMPLETE_METRICS.csv` & `docs/module11/MODULE_11_MODEL_MANIFEST.json`.

| Horizon | CV PR-AUC | Val PR-AUC | Locked Test PR-AUC | Locked Test ROC-AUC | Locked Test Brier | Locked Test ECE | Max-F1 Threshold (Test F1) | High-Sens Screening Threshold (Test Recall) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **90d** | `0.547384` | `0.573782` | `0.550309` | `0.971025` | `0.017558` | `0.004322` | `0.240188` (`0.542936`) | `0.123298` (`0.789809`) |
| **180d** | `0.803011` | `0.816260` | `0.792988` | `0.967626` | `0.040430` | `0.010308` | `0.432791` (`0.726631`) | `0.391906` (`0.783486`) |

### Module 11 Packaging & Governance Status
- Frozen serving is handled by `predictmed.ml.model_registry.ModelRegistry` loading `docs/module11/MODULE_11_MODEL_MANIFEST.json` (`manifest_version: "1.0.0"`, `model_version: "module11-v1.1.0"`).
- **Important Gap:** Currently `training.py`, `calibration.py`, `thresholds.py`, and `evaluation.py` write local `.joblib` and `.json` files directly, without any MLflow experiment run logs, hyperparameter sweep history, or model registry versions.

---

## 4. Module 13 Audit Findings (Longitudinal eGFR Forecasting)

### Architecture & Training Provenance (Directly Observed)
- **Objective:** Continuous residual-delta eGFR forecasting (`predicted_egfr = clip(latest_egfr + delta_hat, 1.0, 150.0)`) for **180d (PRIMARY)** and **90d (SECONDARY)** horizons (`module13-egfr-v1.1.0`).
- **Input Contract:** Exact 67 causal features (`feature_list_sha256`: `ad5b446032fced13d652a8d5df4dbffa5ff962fb0370ff1f734e34ed7a303ac1`).
- **Data Splitting & CV:** Patient-isolated `train` / `validation` / locked `test` partitions; 5-fold `GroupKFold(n_splits=5)` grouped by `patient_id` with `random_seed: 20261217`; `sample_weight_mode: "uniform"`.
- **Models Evaluated:**
  - Step 13.3 Baselines: Persistence, Historical Linear Trend, Ridge Regression, Elastic Net Regression (`models/module13/step3_baselines/horizon_{90d,180d}/`).
  - Step 13.4 Advanced Models: Random Forest Regressor, XGBoost Regressor, **HistGradientBoosting Regressor** (`models/module13/step4_advanced/horizon_{90d,180d}/`).
- **Selected Model & Hyperparameters:** `hist_gradient_boosting` for both horizons (`loss="absolute_error"`, `learning_rate=0.05`, `max_iter=300`, `max_leaf_nodes=31`, `min_samples_leaf=20`, `l2_regularization=1.0`, `target_mode="residual_delta"`).
- **Uncertainty Quantification (Step 13.5):** Conformal prediction intervals calibrated strictly from training 5-fold `GroupKFold` out-of-fold residuals using `mondrian_patient_weighted_marginal` across eGFR bands (`G1-G2 >=60`, `G3a-G3b 30-59`, `G4-G5 <30`) and `80%`, `90%`, `95%` nominal coverage levels (`conformal_calibrator.json`), plus secondary `mondrian_patient_max_simultaneous`.

### Recorded Performance Metrics (Validation & Locked Test)
Sources: `models/module13/step4_advanced/horizon_{90d,180d}/model_metadata.json`, `models/module13/step5_final_evaluation/horizon_{90d,180d}/evaluation_metadata.json`, and `docs/module13/module13_5_locked_test_comparison.csv`.

| Horizon (Role) | Val MAE (HGB vs Ridge) | Locked Test Split | Test HGB MAE (Unweighted / Patient-Weighted) | Test HGB RMSE | Test HGB $R^2$ | Test Ridge MAE (Weighted) | Test Persistence MAE (Weighted) |
|---|---:|---|---:|---:|---:|---:|---:|
| **180d (PRIMARY)** | `2.7528` vs `3.0895` | `3,727` obs / `1,053` pts | `2.7289` / `2.7705` | `4.7037` | `0.9410` | `3.1538` | `3.5048` |
| **90d (SECONDARY)** | `1.5507` vs `1.8232` | `4,847` obs / `756` pts | `1.5453` / `1.5582` | `2.5784` | `0.9800` | `1.8321` | `1.9793` |

### Module 13 Packaging & Governance Status
- Frozen serving is handled by `predictmed.forecasting.registry.ForecastModelRegistry` reading `models/module13/step6_packaging/MODULE_13_FORECAST_MODEL_MANIFEST.json` (`manifest_version: "1.0.0"`, `inference_schema_version: "1.0.0"`, `model_version: "module13-egfr-v1.1.0"`).
- As with Module 11, all training/tuning/calibration artifacts are stored purely as local files; no MLflow experiment or model registry integration exists yet.

---

## 5. Model Artifact Preservation & Integrity Verification

All existing frozen artifacts, registries, and locked test datasets were verified **intact and unchanged** during this audit:

1. **Registry Integrity Verification (`task-2957`, exited `0`):**
   - `ModelRegistry.ensure_loaded()` verified cleanly: `M11_verified: [90, 180] module11-v1.1.0`.
   - `ForecastModelRegistry.ensure_loaded()` verified cleanly: `M13_verified: [90, 180] module13-egfr-v1.1.0`.
2. **Primary Frozen Artifact Checksums (from verified manifests):**
   - Module 11 `90d` `calibrated_xgboost.joblib`: `8a77bfa1572c3d1fc6be7126bd321152181d1db53012edb447b9d8478f797146`
   - Module 11 `180d` `calibrated_xgboost.joblib`: `f2f1a87a7977d2f85ac05702eb2f92caa3e95264aaad7bb5310d6c1bae227d24`
   - Module 13 `180d` `hist_gradient_boosting.joblib`: `225b0642f3927340c1aabcd7ee03a041799c5122379ad7d980d372913359aa77` (`conformal_calibrator.json`: `7b806faa...`)
   - Module 13 `90d` `hist_gradient_boosting.joblib`: `383fcc8dd386ff0b9c9961a758d10261b3ae93e7c30adf943fe1f42a6812fecd` (`conformal_calibrator.json`: `0f9a5aaa...`)
3. **Locked Test Dataset SHA-256 Verification (`Get-FileHash`, exact match to manifests):**
   - `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
   - `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
   - `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
   - `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

### Non-Negotiable Preservation Constraints
- Do **not** retrain, overwrite, move, or re-serialize any existing `.joblib`, threshold, calibration, or manifest files when registering them in MLflow; register the exact frozen bytes and verify post-registration SHA-256 identity.
- Keep `SYNTHETIC_DATA_VALIDATION_ONLY`, `NOT_CLINICALLY_VALIDATED`, and `NOT_APPROVED_FOR_CLINICAL_USE` governance status tags explicitly attached to all Module 11 and Module 13 MLflow model versions and aliases.
- Do **not** alter `ModelRegistry` or `ForecastModelRegistry` default runtime loading paths during MLflow adoption; FastAPI serving (`POST /api/v1/ml/predict`, `POST /api/v1/forecast/egfr`) must continue working even when the optional MLflow tracking server is stopped.

---

## 6. Missing Components for Full MLflow Integration

1. **Dependencies:** `mlflow` and `boto3` (for S3/MinIO artifact upload/download) are absent from `.venv` and `pyproject.toml`.
2. **MLflow Infrastructure & Storage:** No tracking server container, SQLite backend store volume, MinIO artifact bucket (e.g., `predictmed-mlflow`), or `MLFLOW_*` configuration in `infra/phase5/compose.yaml` and `.env.example`.
3. **Provenance-Safe Tracking Layer (`src/predictmed/mlops/` or `src/predictmed/mlflow_tracking/`):** No shared helper module exists for URI configuration, safe fail-open/optional logging, standardized run tags (`module`, `horizon`, `provenance_origin`, `dataset_version`, `feature_contract_sha256`, `clinical_status`), or artifact checksum verification.
4. **Historical Backfill / Registration Utility:** No reproducible script to register existing Module 11 (6 base + 6 calibrated or selected 2 + baseline comparisons) and Module 13 (Step 3 + Step 4 + conformal calibrators) frozen artifacts into MLflow experiments & Model Registry without retraining.
5. **Training Pipeline Instrumentation:** Existing CLI/training scripts (`training.py`, `calibration.py`, `train_baselines.py`, `train_advanced.py`, `final_evaluation.py`) do not emit MLflow runs, nested CV fold logs, or metric series.
6. **Future Agent Experiment Contract:** No parent/child MLflow run schema or objective/leakage logging standard exists yet for the planned autonomous feature-selection agent.
7. **Automated Tests:** Zero tests verify MLflow artifact parity, backfill idempotency, offline graceful fallback, or registry metadata tags.

---

## 7. Recommended MLflow Architecture (Zero PostgreSQL)

To stay 100% faithful to PredictMed's lightweight, PostgreSQL-free architecture (`SQLite` metadata + `MinIO` object storage, matching the existing Iceberg REST and Airflow services in `infra/phase5/compose.yaml`):

### Recommended Architecture
- **Backend Store (Experiment, Run, Param, Metric & Model Registry Metadata):**  
  `sqlite:////mlflow/mlflow.db` stored on a dedicated persistent Docker volume (`predictmed_mlflow_data`) — **no PostgreSQL**. (This mirrors Airflow's local `sqlite:////opt/airflow/metadata/airflow.db` and Iceberg REST's `jdbc:sqlite:/home/iceberg/iceberg_catalog.db` conventions.)
- **Artifact Store (Model `.joblib`, Calibrators, Feature Manifests, Evaluation JSON/CSV, SVG Plots):**  
  Reuse the existing `predictmed-minio` container (`:9000`) with a dedicated bucket `s3://predictmed-mlflow/artifacts` initialized via an opt-in init step or bucket setup (sharing the existing `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` / `AWS_REGION` `.env` variables, with `MLFLOW_S3_ENDPOINT_URL` set cleanly for container-to-container vs host access).
- **Tracking Server Deployment (`infra/phase5/compose.yaml`):**  
  Add an **opt-in Docker Compose profile** `profiles: ["mlflow"]` running `mlflow server` (`--backend-store-uri sqlite:////mlflow/mlflow.db`, `--artifacts-destination s3://predictmed-mlflow/artifacts`, `--serve-artifacts`, exposed on port `5000`) on `default` network so it resolves `http://minio:9000`.  
  - **Why `--serve-artifacts` is strongly recommended:** When clients (host Python `.venv`, Airflow containers, or future agent processes) log or fetch artifacts via the tracking server (`http://localhost:5000` or `http://mlflow:5000`), `--serve-artifacts` proxies S3 artifact transfers through MLflow's HTTP server. That avoids host-vs-container DNS mismatches (`http://minio:9000` inside Docker vs `http://localhost:9000` on WSL/Windows) and avoids spreading raw MinIO credentials to every client script.
- **Serving Decoupling:** Keep `ModelRegistry` (Module 11) and `ForecastModelRegistry` (Module 13) backed by verified local manifests on disk by default, with optional metadata cross-references (`mlflow_run_id`, `mlflow_model_name`, `mlflow_model_version`) rather than making live FastAPI predictions network-dependent on MLflow.

---

## 8. Ordered Implementation Plan

### Phase 14.2 — Dependencies & Opt-In MLflow Infrastructure
1. Determine an MLflow release compatible with `.venv` (`Python 3.12`, `pyarrow 20.0.0`, `pydantic 2.14.4`, `scikit-learn 1.10.0`, `xgboost 3.4.1`) and add `mlflow` + `boto3` as an explicit optional extra (e.g., `[project.optional-dependencies] mlops = [...]`) or documented dependency in `pyproject.toml`, then install only into `D:\PredictMed\.venv`.
2. Add opt-in `mlflow` service (`profiles: ["mlflow"]`, port `5000`, `predictmed_mlflow_data` SQLite volume, `--serve-artifacts`, `s3://predictmed-mlflow/artifacts`) and `minio-mlflow-init` bucket creation in `infra/phase5/compose.yaml`, plus `MLFLOW_*` placeholders in `infra/phase5/.env.example`.
3. Verify MLflow UI/REST health endpoint (`http://localhost:5000/health` or `/api/2.0/mlflow/experiments/search`), SQLite schema creation, and MinIO artifact write/read without touching existing Kafka, Spark, Iceberg, or `predictmed-warehouse` buckets.

### Phase 14.3 — Provenance-Honest Registration of Existing Frozen Artifacts (No Retraining)
Implement an idempotent script and shared helper (`src/predictmed/mlops/`) to record existing Module 11 and Module 13 artifacts cleanly:
- **Critical Provenance Distinction:** Every MLflow run created during this backfill MUST carry explicit tags distinguishing **existing training history / offline JSON reconstructions** from **future live runs**:
  - `provenance_origin = "reconstructed_from_saved_reports"` (for recorded baseline/CV/validation/test metrics and hyperparameters read verbatim from existing JSON/CSV files)
  - `artifact_origin = "backfilled_frozen_artifact"` (for logging pre-existing `.joblib`, calibrators, thresholds, feature manifests, and `.svg` plots without re-running `fit()`)
  - Never overwrite or fake original run timestamps as if MLflow captured them live; preserve original `created_at` / manifest dates in tags/params (e.g., `original_created_at`).
- **Experiments & Registered Models to Create:**
  - Experiment `predictmed-module11-ckd-risk`: log LR, RF, and XGBoost baseline/calibrated records for `90d` and `180d` from `MODULE_11_STEP_2_TRAINING_METRICS.json`, `MODULE_11_STEP_3_CALIBRATION_METRICS.json`, `MODULE_11_STEP_5_COMPLETE_METRICS.csv`, thresholds, manifests, and `docs/plots/*.svg` + `docs/plots/module11/*.svg`. Register frozen production candidates:
    - `predictmed-ckd-risk-90d` (alias/tag: `frozen-v1.1`, `SYNTHETIC_DATA_VALIDATION_ONLY`)
    - `predictmed-ckd-risk-180d` (alias/tag: `frozen-v1.1`, `SYNTHETIC_DATA_VALIDATION_ONLY`)
  - Experiment `predictmed-module13-egfr-forecasting`: log Step 13.3 baselines (Persistence, Linear Trend, Ridge, Elastic Net) and Step 13.4/13.5 models (RF, XGBoost, HistGradientBoosting + conformal uncertainty metrics) for `180d` and `90d`, along with `conformal_calibrator.json`, `feature_manifest.json`, and `docs/plots/module13/*.svg`. Register frozen production candidates:
    - `predictmed-egfr-forecast-180d` (PRIMARY, alias/tag: `frozen-v1.1`)
    - `predictmed-egfr-forecast-90d` (SECONDARY, alias/tag: `frozen-v1.1`)
- Verify SHA-256 checksums of artifacts downloaded back from MinIO/MLflow match the frozen files on disk byte-for-byte.

### Phase 14.4 — Live Experiment Tracking for Future Training Workflows
1. Introduce a thin, testable tracking wrapper (active only when `MLFLOW_TRACKING_URI` is configured / tracking enabled, with clean no-op fallback so existing unit tests remain isolated and fast).
2. Instrument Module 11 (`training.py`, `calibration.py`, `thresholds.py`, `evaluation.py`) and Module 13 (`train_baselines.py`, `train_advanced.py`, `final_evaluation.py`) so **future live training runs** (`provenance_origin = "live_training_run"`) log parent/nested CV runs, preprocessing configs, patient-split hashes, per-fold metrics, final validation/test metrics, and plots automatically.
3. Keep all currently frozen `module11-v1.1.0` and `module13-egfr-v1.1.0` outputs untouched unless explicitly executing a new tracked training run into a new output directory/version.

### Phase 14.5 — Future Autonomous Feature-Selection Agent Tracking Contract
Define a structured MLflow logging schema before implementing the feature-selection agent:
- **Parent Run (`agent_session`):** stores patient cohort spec, dataset version, horizon, baseline feature-contract hash, leakage guard configuration, and search budget.
- **Nested Child Runs (`candidate_feature_subset`):** one child run per evaluated feature subset logging:
  - `subset_feature_count`, `feature_list_sha256`, `added_features`, `removed_features` (artifact JSON)
  - `leakage_audit_passed` (`true`/`false`), `grouped_cv_scheme`, `cv_metric_mean`, `cv_metric_std`, `val_metric` (only when allowed by the selection protocol)
  - Promotion/rejection rationale tag (`selection_decision`: `selected`, `rejected_leakage`, `rejected_parsimony`, `rejected_score`) so every agent decision is auditable without touching locked test splits.

---

## 9. Risks, Compatibility Constraints & Uncertainties

| Risk / Constraint | Impact | Mitigation |
|---|---|---|
| **SQLite backend concurrency** | Concurrent MLflow writes (e.g., parallel Grid/Agent worker runs writing to `sqlite:////mlflow/mlflow.db`) can raise `database is locked`. | Serialize writes via `--workers 1` on `mlflow server` (sufficient for single-node local dev) and batch child-run logging or queue parallel workers through one tracking server; never allow multiple containers to mount `mlflow.db` directly via `sqlite:///` paths. |
| **Package compatibility (`pyarrow 20.0.0`, `pydantic 2.14.4`, `scikit-learn 1.10.0`, `xgboost 3.4.1`)** | Installing an older or unpinned `mlflow` wheel could downgrade `pyarrow`, `pydantic`, or `scikit-learn`, potentially breaking PyIceberg (`>=0.8,<1.0`, `pyarrow>=18,<21`) or `.joblib` unpickling of frozen sklearn pipelines. | Dry-run dependency resolution first (`pip install --dry-run`) or isolate `mlflow server` in its own container while installing `mlflow-skinny` (or compatible `mlflow` version with zero downgrades to `scikit-learn`/`pyarrow`/`pydantic`) in `.venv`. Verify `ModelRegistry` and `ForecastModelRegistry` unit tests immediately after install. |
| **MinIO endpoint routing (Docker vs WSL host)** | Scripts run inside WSL (`localhost:9000`) while Compose services talk to `minio:9000`. Direct S3 client writes fail if tracking server hands out `minio:9000` URIs to host scripts. | Enable `--serve-artifacts` on the `mlflow` server so clients upload/download artifacts via MLflow HTTP (`:5000`) without direct S3 network routing dependencies. |
| **Historical vs Live Provenance Confusion** | Backfilling frozen models could look as though MLflow tracked the original training runs live. | Enforce mandatory tags (`provenance_origin="reconstructed_from_saved_reports"`, `artifact_origin="backfilled_frozen_artifact"`, `mlflow_live_tracked="false"`, `original_created_at=...`) on all historical registration runs. |
| **FastAPI Runtime Coupling** | Making `/api/v1/ml/predict` or `/api/v1/forecast/egfr` fetch artifacts from MLflow at request time would add latency and break predictions when MLflow is stopped. | Keep inference registries loading verified local files by default; treat MLflow as an offline MLOps tracking, lineage, and registry plane. |
| **Credential Exposure** | Putting raw MinIO secrets in tracked MLflow params/tags would leak credentials into SQLite/UI. | Pass MinIO credentials exclusively via `${MINIO_ROOT_USER}` / `${MINIO_ROOT_PASSWORD}` in `infra/phase5/.env` (excluded by `.gitignore`) and never log env vars into MLflow tags. |

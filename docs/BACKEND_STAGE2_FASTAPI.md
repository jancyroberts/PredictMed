# PredictMed – Backend Development Stage 2: FastAPI Implementation

**Status:** Implemented & Verified (Pending Human Approval)  
**Architecture:** Read-Only `FastAPI` + `PyIceberg` (`0.12.0`) + `PyArrow` (`20.0.0`) → Iceberg REST Catalog (`http://localhost:8181`) + MinIO (`http://localhost:9000`)

---

## 1. Dependencies & Installation

Updated [pyproject.toml](file:///home/jancy/predictmed/pyproject.toml) with `[build-system]` (`setuptools>=68.0`), `[tool.setuptools.packages.find]` (`where = ["src"]`), pinned runtime dependencies, and `[project.optional-dependencies] dev` without upgrading pre-existing packages (`pydantic==2.14.4`, `pandas==3.1.2`, `numpy==2.5.5`, `kafka-python==3.0.13`, `pytest==9.2.0`):

| Package | Version Constraint (`pyproject.toml`) | Installed Version in `.venv` |
|---|---|---|
| `fastapi` | `>=0.115,<1.0` | `0.165.2` |
| `uvicorn[standard]` | `>=0.32,<1.0` | `0.56.0` |
| `pyiceberg[pyarrow]` | `>=0.8.0,<1.0` | `0.12.0` |
| `pyarrow` | `>=18.0,<21.0` | `20.0.0` |
| `pydantic-settings` | `>=2.0,<3.0` | `2.16.4` |
| `httpx` (`dev`) | `>=0.27,<1.0` | `0.29.0` |

Install into the existing virtual environment from `/home/jancy/predictmed`:

```bash
.venv/bin/pip install -e ".[dev]"
```

---

## 2. Environment Configuration

`ApiSettings` in [config.py](file:///home/jancy/predictmed/src/predictmed/api/config.py) loads non-secret defaults for local development and reads credentials dynamically from environment variables or untracked local `.env` / `infra/phase5/.env` (`SecretStr`, never hardcoded, never logged or returned in API payloads):

| Setting | Environment Variable(s) | Default (Host Dev) |
|---|---|---|
| Iceberg REST URI | `PREDICTMED_ICEBERG_REST_URI` / `ICEBERG_REST_URI` | `http://localhost:8181` |
| Catalog Name | `PREDICTMED_ICEBERG_CATALOG` / `ICEBERG_CATALOG` | `lakehouse` |
| Namespace | `PREDICTMED_ICEBERG_NAMESPACE` / `ICEBERG_NAMESPACE` | `predictmed` |
| Warehouse | `PREDICTMED_ICEBERG_WAREHOUSE` / `ICEBERG_WAREHOUSE` | `s3://predictmed-warehouse/` |
| MinIO S3 Endpoint | `PREDICTMED_S3_ENDPOINT` / `S3_ENDPOINT` | `http://localhost:9000` |
| Path-Style S3 Access | `PREDICTMED_S3_PATH_STYLE_ACCESS` / `S3_PATH_STYLE_ACCESS` | `true` |
| AWS Region | `PREDICTMED_AWS_REGION` / `AWS_REGION` | `us-east-1` |
| S3 Access Key | `PREDICTMED_S3_ACCESS_KEY` / `MINIO_ROOT_USER` / `AWS_ACCESS_KEY_ID` | Required via env / `.env` (`None` → HTTP `503`) |
| S3 Secret Key | `PREDICTMED_S3_SECRET_KEY` / `MINIO_ROOT_PASSWORD` / `AWS_SECRET_ACCESS_KEY` | Required via env / `.env` (`None` → HTTP `503`) |

---

## 3. Implemented Backend Structure

```text
src/predictmed/api/
├── __init__.py             # Exports create_app and app
├── app.py                  # FastAPI factory, lifespan wiring, module-level app instance
├── config.py               # Pydantic BaseSettings & catalog property builder
├── dependencies.py         # Repository dependency, patient existence guard, date/pagination helpers
├── errors.py               # PatientNotFoundError (404), InvalidQueryParameterError (422), LakehouseUnavailableError (503)
├── repository.py           # PatientLakehouseRepository protocol & strictly read-only PyIcebergRepository
├── schemas.py              # Pydantic v2 models mapped to live lakehouse.predictmed schemas
└── routers/
    ├── __init__.py
    ├── health.py           # GET /health
    ├── patients.py         # GET /patients, GET /patients/{patient_id}
    ├── timelines.py        # GET /patients/{patient_id}/timeline/clinical
    ├── kidney.py           # GET /patients/{patient_id}/kidney-observations
    └── insurance.py        # GET /patients/{patient_id}/insurance

tests/api/
├── __init__.py
├── conftest.py             # FakeLakehouseRepository & FailingLakehouseRepository test doubles
├── test_patients_api.py    # Health, listing, filtering, pagination, 404, 503 safety unit tests
├── test_clinical_kidney_insurance_api.py  # Chronology, date/category filters, NA/UPROT_DS, Decimal, 404/422 unit tests
└── test_iceberg_integration.py            # Live read-only tests against localhost:8181 + localhost:9000
```

### Read-Only Guarantee
`PyIcebergRepository` initializes `load_catalog("lakehouse", ...)` lazily inside a lock and exposes only read operations (`list_tables`, `load_table`, and `table.scan(row_filter=EqualTo("patient_id", ...)).to_arrow().to_pylist()`). It never creates, alters, appends, merges, overwrites, or deletes Iceberg tables or snapshots.

---

## 4. API Endpoints & Verified Example Responses

| Method | Path | Query Filters | Status Codes |
|---|---|---|---|
| `GET` | `/health` | — | `200`, `503` |
| `GET` | `/patients` | `has_insurance`, `gender`, `search`, `limit`, `offset` | `200`, `422`, `503` |
| `GET` | `/patients/{patient_id}` | — | `200`, `404`, `503` |
| `GET` | `/patients/{patient_id}/timeline/clinical` | `event_type`, `event_category`, `source_table`, `encounter_id`, `standalone_only`, `from_date`, `to_date`, `include_undated`, `limit`, `offset` | `200`, `404`, `422`, `503` |
| `GET` | `/patients/{patient_id}/kidney-observations` | `test_code`, `lab_report_id`, `encounter_id`, `result_flag`, `from_date`, `to_date`, `limit`, `offset` | `200`, `404`, `422`, `503` |
| `GET` | `/patients/{patient_id}/insurance` | `event_type`, `event_category`, `source_table`, `claim_status`, `from_date`, `to_date`, `limit`, `offset` | `200`, `404`, `422`, `503` |

### `GET /health`

```json
{
  "status": "ok",
  "catalog_reachable": true,
  "namespace": "predictmed",
  "tables_available": [
    "clinical_events",
    "insurance_events",
    "kidney_observations",
    "patient_timeline"
  ]
}
```

### `GET /patients/HP00037/timeline/clinical?limit=1`

```json
{
  "patient_id": "HP00037",
  "pagination": {
    "total": 178,
    "limit": 1,
    "offset": 0,
    "returned": 1
  },
  "events": [
    {
      "event_id": "dx:DX00105",
      "patient_id": "HP00037",
      "event_type": "clinical",
      "event_category": "Diagnosis",
      "event_date": "2025-08-01T00:00:00",
      "event_date_raw": "2025-08-01",
      "date_precision": "date",
      "source_table": "diagnoses",
      "source_record_id": "DX00105",
      "source_file": "diagnoses.csv",
      "source_row_number": 33,
      "encounter_id": "ENC00276",
      "title": "[Confirmed] I10 - Essential (primary) hypertension",
      "description": "",
      "structured_data": {
        "ckd_stage": null,
        "date_precision": "date",
        "diabetes_type": null,
        "diagnosis_code": "I10",
        "diagnosis_date": "2025-08-01",
        "diagnosis_name": "Essential (primary) hypertension",
        "diagnosis_status": "Confirmed",
        "notes": null,
        "source_type": "Structured diagnosis"
      },
      "original_values": {
        "ckd_stage": null,
        "diabetes_type": null,
        "diagnosis_code": "I10",
        "diagnosis_date": "2025-08-01",
        "diagnosis_id": "DX00105",
        "diagnosis_name": "Essential (primary) hypertension",
        "diagnosis_status": "Confirmed",
        "encounter_id": "ENC00276",
        "notes": null,
        "patient_id": "HP00037",
        "source_type": "Structured diagnosis"
      },
      "ingestion_source": "phase3_batch",
      "ingested_at": "2026-12-08T17:56:50.121389Z"
    }
  ]
}
```

### `GET /patients/HP00037/kidney-observations?test_code=UPROT_DS&limit=1`

```json
{
  "patient_id": "HP00037",
  "summary": {
    "total_observations": 4,
    "distinct_test_codes": ["UPROT_DS"],
    "qualitative_count": 4,
    "missing_reference_range_count": 4,
    "missing_result_flag_count": 4
  },
  "pagination": {
    "total": 4,
    "limit": 1,
    "offset": 0,
    "returned": 1
  },
  "observations": [
    {
      "result_id": "RES003943",
      "event_id": "labres:RES003943",
      "patient_id": "HP00037",
      "lab_report_id": "LABR00482",
      "encounter_id": "ENC00276",
      "observed_at": "2025-08-01T09:11:00",
      "observed_at_raw": "2025-08-01 09:11:00",
      "test_code": "UPROT_DS",
      "test_name": "Urine Protein (Dipstick)",
      "result_value": null,
      "result_text": "Negative",
      "unit": null,
      "unit_normalized": null,
      "reference_range": null,
      "result_flag": null,
      "test_method": "Dipstick (qualitative)",
      "source_table": "lab_results",
      "source_file": "lab_results.csv",
      "source_row_number": 1144,
      "ingestion_source": "phase3_batch",
      "ingested_at": "2026-12-08T17:56:53.144428Z"
    }
  ]
}
```

### `GET /patients/HP00048/insurance` (Unlinked Patient)

```json
{
  "patient_id": "HP00048",
  "has_insurance": false,
  "insurance_member_id": null,
  "insurance_provider": null,
  "policy_number": null,
  "pagination": {
    "total": 0,
    "limit": 200,
    "offset": 0,
    "returned": 0
  },
  "events": []
}
```

### `GET /patients/UNKNOWN` (`404 Not Found`)

```json
{
  "error": {
    "code": "PATIENT_NOT_FOUND",
    "message": "Patient 'UNKNOWN' was not found.",
    "patient_id": "UNKNOWN"
  }
}
```

---

## 5. Verification & Testing

### Live Data-Integrity Checks Verified
- **All 20 patients** retrieved from `lakehouse.predictmed.patient_timeline` with 10-digit leading-zero phone numbers intact (`"0000698120"`, `"0000650947"`, etc.).
- **`HP00037`:** `178` clinical events returned chronologically without insurance mixing; `5` insurance events returned with `encounter_id=null` and `DECIMAL(12,2)` precision (`"8300.00"`); `5` Sodium observations with literal `test_code="NA"` and unit `"mmol/L"`; `4` qualitative `UPROT_DS` rows with `result_value=null`, `unit=null`, `reference_range=null`, `result_flag=null`; `EGFR` verbatim unit `"mL/min/1.73 m2"`.
- **`HP00048`:** `131` clinical events returned with zero `Diagnosis` and zero `Prescription` records (missing data stays missing), `2` standalone `Laboratory Report` records with `encounter_id=null`, and `has_insurance=false` with `events=[]`.

### Test & Compilation Commands

Run unit tests (mocked lakehouse repository, no Docker required):

```bash
.venv/bin/pytest -v tests/api/ -m "not integration"
```

Run live read-only API integration tests (requires MinIO + Iceberg REST running):

```bash
.venv/bin/pytest -v tests/api/test_iceberg_integration.py
```

Run complete project test suite and compilation check:

```bash
.venv/bin/pytest -v
.venv/bin/python -m compileall -q src tests
```

Observed results:
- `.venv/bin/pytest -v tests/api/ -m "not integration"` → **10 passed, 3 deselected**
- `.venv/bin/pytest -v` (full repository suite including FastAPI unit/integration, historical ingestion unit/Spark reconciliation, Kafka unit/integration, data loader, and Phase 3 timeline tests) → **47 passed, 0 failed, 0 skipped**
- `.venv/bin/python -m compileall -q src tests` → **exit code 0**

---

## 6. Local Development Startup

Ensure Phase 5 MinIO (`9000`) and Iceberg REST (`8181`) containers are healthy (`docker ps`), then start FastAPI from `/home/jancy/predictmed`:

```bash
.venv/bin/uvicorn predictmed.api.app:app --host 0.0.0.0 --port 8000
```

Interactive OpenAPI documentation is served at:

- Swagger UI: `http://localhost:8000/docs`
- OpenAPI Schema: `http://localhost:8000/openapi.json`

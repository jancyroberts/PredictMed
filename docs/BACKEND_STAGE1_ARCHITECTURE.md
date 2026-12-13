# PredictMed – Backend Development Stage 1: FastAPI & Iceberg Query Architecture

**Status:** Architecture & Design Proposal (Pending Human Approval)  
**Scope:** Backend Stage 1 ONLY — inspection, query engine evaluation, FastAPI architecture, Pydantic schemas, and security/data-integrity specification. No backend endpoints or new Python dependencies are installed or implemented in this stage.

---

## 1. Environment & Infrastructure Inspection Summary

### 1.1 Existing Python Project & Dependencies

| Item | Observed State |
|---|---|
| Project root | `/home/jancy/predictmed` |
| Python interpreter | Python `3.12.3` in `.venv` |
| `pyproject.toml` declared runtime deps | `kafka-python>=3.0.13`, `pandas>=2.0`, `pydantic>=2.0` |
| `pyproject.toml` dev deps | `pytest>=8.0` |
| Installed key packages (`.venv/bin/pip list`) | `pydantic==2.14.4`, `pandas==3.1.2`, `numpy==2.5.5`, `pandera==0.36.0`, `kafka-python==3.0.13`, `pytest==9.2.0` |
| Backend/lakehouse client packages currently installed | **None** (`fastapi`, `uvicorn`, `pyiceberg`, `pyarrow`, `pydantic-settings`, `httpx` are not installed) |
| Existing source packages | `src/predictmed/{data,kafka,lakehouse,schemas,timeline}` |
| Existing test suites | `tests/{test_kafka_ingestion.py,test_kafka_integration.py,test_lab_event.py}`, `tests/timeline/`, `tests/lakehouse/` |

### 1.2 Running Docker Infrastructure & Memory Budget

Observed from `docker ps`, `docker network ls`, `docker stats --no-stream`, and `infra/phase5/compose.yaml`:

| Container | Image | Host Ports | Memory Limit | Observed Live Memory |
|---|---|---|---|---|
| `predictmed-minio` | `coollabsio/minio:latest` | `9000`, `9001` | `512m` | `124.7 MiB` |
| `predictmed-iceberg-rest` | `apache/iceberg-rest-fixture:1.10.0` | `8181` | `512m` | `148.6 MiB` |
| `predictmed-spark` | `apache/spark:3.5.7-java17-python3` | `4040` | `2048m` | `959.2 MiB` |
| `predictmed-kafka` | Kafka broker (`kafka_default`) | `9092` | `7.575 GiB` (WSL cap) | `654.3 MiB` |

- **Total host/WSL2 memory ceiling:** `7.575 GiB` (~`1.89 GiB` already consumed by baseline idle/warm infrastructure).
- **Docker networks:** `phase5_default` (MinIO, Iceberg REST, Spark) and `kafka_default` (Kafka, attached externally to `spark`).
- **Iceberg REST Catalog configuration (`infra/phase5/compose.yaml` & `curl http://localhost:8181/v1/config`):**
  - Implementation: `org.apache.iceberg.jdbc.JdbcCatalog` backed by persistent SQLite (`predictmed_iceberg_catalog_data` volume)
  - Warehouse URI: `s3://predictmed-warehouse/`
  - Internal MinIO endpoint configured inside catalog container: `http://minio:9000` with `s3.path-style-access=true`
  - `/v1/config` returns `"defaults": {}` and `"overrides": {}`, meaning client applications running on the WSL2 host can supply `s3.endpoint=http://localhost:9000` directly without colliding with server-enforced endpoint overrides.
- **Spark configuration (`infra/phase5/spark/spark-defaults.conf`):**
  - `spark.master = local[2]`, `spark.driver.memory = 1024m`, `spark.executor.memory = 1024m`
  - Catalog `lakehouse` (`org.apache.iceberg.spark.SparkCatalog`, `type = rest`, `uri = http://iceberg-rest:8181`, `s3.endpoint = http://minio:9000`, `s3.path-style-access = true`)

### 1.3 Live Iceberg Table Schemas (`lakehouse.predictmed`)

Verified directly via `DESCRIBE TABLE lakehouse.predictmed.<table>` in `predictmed-spark` (Apache Iceberg format-version `2`). All 20 synthetic patients are populated.

#### 1) `lakehouse.predictmed.patient_timeline` (Unpartitioned — 20 rows, 20 distinct patients)

| Column | Iceberg/Spark Type | Nullable / Notes |
|---|---|---|
| `patient_id` | `string` | Required (`required: true` in REST schema) |
| `insurance_member_id` | `string` | Nullable (`None` for 5 patients without linked insurance) |
| `patient_name` | `string` | Patient full name |
| `date_of_birth` | `date` | ISO calendar date |
| `gender` | `string` | Source value preserved |
| `phone_number` | `string` | 10-digit string preserving leading zeros |
| `address` | `string` | Street/city/state/ZIP text |
| `blood_group` | `string` | Nullable |
| `registration_date` | `date` | ISO calendar date |
| `insurance_provider` | `string` | Nullable |
| `policy_number` | `string` | Nullable |
| `clinical_event_count` | `int` | Count of clinical events |
| `insurance_event_count` | `int` | Count of insurance events |
| `undated_event_count` | `int` | Count of undated events |
| `first_event_date` | `timestamp_ntz` | Earliest dated event (`None` if none) |
| `last_event_date` | `timestamp_ntz` | Latest dated event (`None` if none) |
| `data_quality_warnings` | `array<string>` | Timeline engine quality warnings |
| `source_traceability_json` | `string` | JSON map of source tables/IDs |
| `source_file` | `string` | `patients.csv` |
| `source_row_number` | `bigint` | 1-based CSV data row number |
| `updated_at` | `timestamp` | UTC ingestion timestamp |

#### 2) `lakehouse.predictmed.clinical_events` (Partitioned by `months(event_date)` — 3,366 rows, 20 distinct patients)

| Column | Iceberg/Spark Type | Nullable / Notes |
|---|---|---|
| `event_id` | `string` | Deterministic event key (e.g., `enc:...`, `labres:...`) |
| `patient_id` | `string` | Foreign key to `patient_timeline.patient_id` |
| `event_type` | `string` | Domain classification (`clinical`) |
| `event_category` | `string` | `Encounter`, `Diagnosis`, `Vital`, `Laboratory Report`, `Laboratory Result`, `Prescription` |
| `event_date` | `timestamp_ntz` | Partition column (`months(event_date)`) |
| `event_date_raw` | `string` | Verbatim raw date/datetime string from source CSV |
| `date_precision` | `string` | `"datetime"` or `"date"` |
| `source_table` | `string` | Source CSV table name (`encounters`, `diagnoses`, `vitals`, `lab_reports`, `lab_results`, `prescriptions`) |
| `source_record_id` | `string` | Primary key from source table |
| `source_file` | `string` | Source CSV filename |
| `source_row_number` | `bigint` | 1-based CSV row number |
| `encounter_id` | `string` | Nullable (`None` for 6 standalone `lab_reports` and their child `lab_results`) |
| `title` | `string` | Event display title |
| `description` | `string` | Human-readable summary |
| `structured_data_json` | `string` | JSON object preserving parsed structured attributes |
| `original_values_json` | `string` | JSON object preserving raw CSV strings verbatim |
| `ingestion_source` | `string` | Ingestion provenance (e.g., `phase3_batch`) |
| `ingested_at` | `timestamp` | UTC ingestion timestamp |

#### 3) `lakehouse.predictmed.insurance_events` (Partitioned by `years(event_date)` — 80 rows, 15 distinct patients)

| Column | Iceberg/Spark Type | Nullable / Notes |
|---|---|---|
| `event_id` | `string` | Deterministic event key |
| `patient_id` | `string` | Foreign key to `patient_timeline.patient_id` |
| `event_type` | `string` | Domain classification (`insurance`) |
| `event_category` | `string` | `Insurance Membership`, `Policy`, `Claim` |
| `event_date` | `timestamp_ntz` | Partition column (`years(event_date)`) |
| `event_date_raw` | `string` | Verbatim raw date string |
| `date_precision` | `string` | `"date"` or `"datetime"` |
| `source_table` | `string` | `insurance_members`, `insurance_policies`, `insurance_claims` |
| `source_record_id` | `string` | Source record primary key |
| `source_file` | `string` | Source CSV filename |
| `source_row_number` | `bigint` | 1-based CSV row number |
| `encounter_id` | `string` | Explicitly `None` — no fabricated clinical-to-insurance joins |
| `insurance_member_id` | `string` | Member ID |
| `policy_id` | `string` | Policy ID (nullable on member enrollment rows) |
| `claim_id` | `string` | Claim ID (nullable on non-claim rows) |
| `claim_status` | `string` | Nullable claim adjudication status |
| `currency` | `string` | Nullable (e.g., `INR`) |
| `bill_amount` | `decimal(12,2)` | Nullable exact monetary amount |
| `approved_amount` | `decimal(12,2)` | Nullable exact monetary amount |
| `rejected_amount` | `decimal(12,2)` | Nullable exact monetary amount |
| `title` | `string` | Event display title |
| `description` | `string` | Event description |
| `structured_data_json` | `string` | JSON object of structured insurance metadata |
| `original_values_json` | `string` | JSON object of raw source fields |
| `ingestion_source` | `string` | Ingestion provenance |
| `ingested_at` | `timestamp` | UTC ingestion timestamp |

#### 4) `lakehouse.predictmed.kidney_observations` (Partitioned by `months(observed_at)` — 2,134 rows, 20 distinct patients)

| Column | Iceberg/Spark Type | Nullable / Notes |
|---|---|---|
| `result_id` | `string` | Source `lab_results` primary key |
| `event_id` | `string` | `labres:<result_id>` cross-reference to `clinical_events` |
| `patient_id` | `string` | Foreign key to `patient_timeline.patient_id` |
| `lab_report_id` | `string` | Parent `lab_reports` ID |
| `encounter_id` | `string` | Nullable (`None` for standalone lab reports) |
| `observed_at` | `timestamp_ntz` | Partition column (`months(observed_at)`) |
| `observed_at_raw` | `string` | Verbatim raw collection timestamp |
| `test_code` | `string` | Preserves literal `"NA"` (127 Sodium rows) and `"UPROT_DS"` |
| `test_name` | `string` | Verbatim test name |
| `result_value` | `double` | Nullable (`None` for qualitative results such as `UPROT_DS`) |
| `result_text` | `string` | Nullable qualitative/text value (`"1+"`, `"Trace"`, `"Negative"`, etc.) |
| `unit` | `string` | Nullable verbatim source unit (e.g., `"mL/min/1.73 m2"`) |
| `unit_normalized` | `string` | Nullable normalized lowercase unit for comparison |
| `reference_range` | `string` | Nullable (`None` on 391 rows; never guessed when absent) |
| `result_flag` | `string` | Nullable (`None` when absent; never coerced to `"Normal"`) |
| `test_method` | `string` | Nullable analytical method |
| `source_table` | `string` | `lab_results` |
| `source_file` | `string` | `lab_results.csv` |
| `source_row_number` | `bigint` | 1-based CSV row number |
| `ingestion_source` | `string` | Ingestion provenance |
| `ingested_at` | `timestamp` | UTC ingestion timestamp |

---

## 2. Query Architecture Evaluation & Recommendation

Three query architectures were evaluated against the live Iceberg 1.10.0 stack and the 7.575 GiB WSL2 RAM constraint:

| Criterion | Option 1: **PyIceberg + PyArrow (Recommended)** | Option 2: **FastAPI → Apache Spark (`predictmed-spark`)** | Option 3: **Lightweight SQL Query Service (Trino / DuckDB Server)** |
|---|---|---|---|
| **Iceberg `1.10.0` compatibility** | **Native REST Catalog protocol** (`pyiceberg[pyarrow]>=0.8.0`). Reads Iceberg v2 metadata, `months()`/`years()` partitions, `timestamp_ntz`, `decimal(12,2)`, `array<string>`, and Parquet files directly via `PyArrowFileIO`. | Native (`iceberg-spark-runtime-3.5_2.12:1.10.0`), already installed in `predictmed-spark`. | **Mixed:** Trino supports Iceberg REST natively; DuckDB's `iceberg` extension is less mature with REST Catalog v2 hidden partitioning and `timestamp_ntz` metadata nuances. |
| **Memory consumption (7.575 GiB cap)** | **Very low (~100–200 MiB total)** inside the FastAPI Python process. Zero new JVM or external containers required. | **Very high (~1.0–1.5 GiB additional/active JVM overhead).** Running per-request `spark-submit` risks OOM inside the `2048m` container; running a persistent Thrift/Spark Connect server permanently consumes `>1 GiB` RAM. | **Medium-to-High:** Trino requires another JVM container (`1–2 GiB` RAM); a dedicated DuckDB service adds another managed runtime process (`200–400 MiB`). |
| **Query latency (20 patients, ~5.6k total rows)** | **Sub-second (~50–250 ms)** via REST snapshot lookup + `EqualTo("patient_id", ...)` row-group/partition pruning and PyArrow reads. | **High:** ~10–15s per `spark-submit` JVM startup, or ~0.5–2s over Spark Connect/Thrift after heavy warmup. | **Low-to-Medium (~100–400 ms)** once running, but adds network hop + server lifecycle overhead. |
| **Architectural complexity** | **Minimal.** Single repository class inside FastAPI (`load_catalog(...)` → `table.scan(row_filter=...)`). No extra containers, IPC bridges, or JDBC drivers. | **High.** Requires enabling Spark Thrift Server / Spark Connect or managing subprocess invocations, async job queues, and JVM concurrency inside `local[2]`. | **Medium-to-High.** Requires configuring, networking, securing, and monitoring an extra Docker container (Trino/DuckDB service) and synchronizing S3 credentials. |
| **Reliability & testability** | **High.** Deterministic read-only PyArrow tables; repository interface trivially mockable in pytest unit tests without Docker; clean integration tests against `localhost:8181`/`9000`. | **Lower for interactive HTTP.** Single-node `local[2]` driver contention with batch/streaming jobs (e.g., future Kafka → Spark streaming writes). | **Medium.** Extra container failure mode and cross-container S3 config surface. |
| **Maintainability** | **High.** Pure Python + Pydantic models aligned directly with existing `src/predictmed/` conventions. | **Medium.** Mixes Python API tier with JVM Spark SQL/PySpark lifecycle concerns. | **Medium.** Splits query logic across SQL engine deployment config and Python API code. |

### Final Decision: **Option 1 — PyIceberg (`pyiceberg[pyarrow]`) Direct Read-Only Query Architecture**

1. **Right-sized for the 20-patient prototype & 7.575 GiB host:** Keeps `predictmed-spark` (`local[2]`, `2048m`) exclusively dedicated to Spark batch/streaming ingestion (Kafka → Spark → Iceberg), avoiding JVM memory exhaustion and driver contention.
2. **Full Iceberg v2 fidelity:** PyIceberg reads exact snapshots from `apache/iceberg-rest-fixture:1.10.0` (`http://localhost:8181`) and fetches only matching Parquet data files from MinIO (`http://localhost:9000`) via `PyArrowFileIO` with path-style addressing (`s3.path-style-access=true`).
3. **Host + Container portability:** Because `GET /v1/config` returns empty `defaults` and `overrides`, FastAPI can run either directly in `.venv` on WSL2 (`http://localhost:8181` & `http://localhost:9000`) or inside a future Compose service on `phase5_default` (`http://iceberg-rest:8181` & `http://minio:9000`) solely by changing environment variables.
4. **Upgrade path preserved:** If future analytical workloads require cross-patient SQL aggregations over millions of rows, PyArrow tables returned by PyIceberg can be queried in-process by DuckDB or routed through Spark SQL without changing the FastAPI HTTP contract or Pydantic schemas.

---

## 3. Proposed FastAPI Backend Structure

```text
src/predictmed/api/
├── __init__.py
├── app.py                  # create_app() factory, lifespan catalog initialization, CORS/exception handlers
├── config.py               # Settings (pydantic-settings / BaseSettings) reading env vars + SecretStr credentials
├── dependencies.py         # FastAPI Depends() providers for IcebergRepository
├── errors.py               # Typed domain/infrastructure exceptions -> standardized JSON error handlers
├── repository.py           # ReadOnlyIcebergRepository protocol + PyIcebergRepository implementation
├── schemas.py              # Pydantic v2 response & query-filter models matching live Iceberg columns
└── routers/
    ├── __init__.py
    ├── health.py           # GET /health
    ├── patients.py         # GET /patients, GET /patients/{patient_id}
    ├── timelines.py        # GET /patients/{patient_id}/timeline/clinical
    ├── kidney.py           # GET /patients/{patient_id}/kidney-observations
    └── insurance.py        # GET /patients/{patient_id}/insurance

tests/api/
├── __init__.py
├── conftest.py             # Mock in-memory repository fixture + TestClient
├── test_patients_api.py    # Patient listing, detail, 404 handling, phone leading-zero preservation
├── test_clinical_api.py    # Chronological ordering, filters, undated events, strict insurance exclusion
├── test_kidney_api.py      # Literal "NA" test_code, qualitative UPROT_DS, null flags, verbatim units
├── test_insurance_api.py   # DECIMAL(12,2) precision, 5 unlinked patients, null encounter_id invariant
└── test_iceberg_integration.py  # @pytest.mark.integration tests querying live localhost:8181 + localhost:9000
```

### Architectural Layering

1. **Routers (`routers/*.py`):** Validate HTTP parameters (`patient_id`, category/test filters, date bounds, pagination) and delegate purely to injected `IcebergRepository` abstractions. Zero direct S3/Iceberg calls inside route handlers.
2. **Repository (`repository.py`):** Defines a `Protocol` (`PatientLakehouseRepository`) implemented by `PyIcebergRepository`.
   - Uses `pyiceberg.catalog.load_catalog("lakehouse", **catalog_properties)` initialized once in app `lifespan` (and closed cleanly on shutdown).
   - Executes **read-only scans only** (`table.scan(row_filter=EqualTo("patient_id", patient_id), selected_fields=...)`), converting Arrow batches via `.to_arrow().to_pylist()`.
   - Sorts deterministically in Python/Arrow (`event_date` / `observed_at` ascending, tie-broken by `event_id` / `result_id`) so timeline ordering matches Phase 3 semantics even across Iceberg partition files.
3. **Configuration (`config.py`):** Reads catalog and MinIO connection parameters strictly from environment variables / untracked `.env` without defaults containing secrets.

---

## 4. API Endpoint & Pydantic Schema Design

All API routes are mounted under versioned prefix `/api/v1` (except liveness `/health` at root or `/api/v1/health`; proposed root `/health` + `/api/v1/...` resources). All JSON payloads preserve `null` for missing values (`ConfigDict` defaults, no `exclude_none=True` hiding clinical absence) and never invent derived values.

### 4.1 Common Envelope & Error Schemas

```python
class ErrorDetail(BaseModel):
    code: str            # e.g. "PATIENT_NOT_FOUND", "LAKEHOUSE_UNAVAILABLE", "VALIDATION_ERROR"
    message: str         # Safe human-readable message (never leaks S3/JDBC credentials or tracebacks)
    patient_id: str | None = None

class ErrorResponse(BaseModel):
    error: ErrorDetail

class PaginationMeta(BaseModel):
    total: int
    limit: int
    offset: int
    returned: int
```

- **`404 Not Found`:** Returned when `{patient_id}` does not exist in `lakehouse.predictmed.patient_timeline`.
- **`422 Unprocessable Entity`:** Returned on invalid query parameters (e.g., `from_date > to_date`, negative `offset`, out-of-bounds `limit`).
- **`503 Service Unavailable`:** Returned if Iceberg REST Catalog (`8181`) or MinIO (`9000`) is unreachable, returning sanitized status without internal URIs/credentials.

---

### 4.2 Health Check — `GET /health`

Verifies API process health and non-mutating reachability of the `lakehouse.predictmed` namespace (e.g., `catalog.list_tables("predictmed")`). Never returns endpoint secrets, access keys, or stack traces.

```python
class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    catalog_reachable: bool
    namespace: str
    tables_available: list[str]
```

---

### 4.3 Patient Listing — `GET /patients`

Reads `lakehouse.predictmed.patient_timeline`.

- **Query parameters:**
  - `has_insurance: bool | None = None` (filters `insurance_member_id IS NOT NULL` vs `IS NULL`)
  - `gender: str | None = None`
  - `search: str | None = None` (case-insensitive substring match on `patient_id` or `patient_name`)
- **Response (`200 OK`):** `PatientListResponse`

```python
class PatientSummary(BaseModel):
    patient_id: str
    patient_name: str
    date_of_birth: date
    gender: str
    phone_number: str                      # Preserves leading zeros (10-digit string)
    blood_group: str | None
    registration_date: date
    insurance_member_id: str | None        # Null for unlinked patients
    insurance_provider: str | None
    policy_number: str | None
    clinical_event_count: int
    insurance_event_count: int
    undated_event_count: int
    first_event_date: datetime | None      # timestamp_ntz (naive ISO-8601)
    last_event_date: datetime | None
    data_quality_warnings_count: int

class PatientListResponse(BaseModel):
    total: int
    patients: list[PatientSummary]
```

---

### 4.4 Patient Detail — `GET /patients/{patient_id}`

Reads `lakehouse.predictmed.patient_timeline` with `EqualTo("patient_id", patient_id)`.

- **Response (`200 OK`):** `PatientDetailResponse` (`404` if missing)

```python
class PatientDetailResponse(BaseModel):
    patient_id: str
    insurance_member_id: str | None
    patient_name: str
    date_of_birth: date
    gender: str
    phone_number: str                      # Leading zeros preserved
    address: str
    blood_group: str | None
    registration_date: date
    insurance_provider: str | None
    policy_number: str | None
    clinical_event_count: int
    insurance_event_count: int
    undated_event_count: int
    first_event_date: datetime | None
    last_event_date: datetime | None
    data_quality_warnings: list[str]
    source_traceability: dict[str, Any]    # Parsed from source_traceability_json
    source_file: str
    source_row_number: int | None
    updated_at: datetime
```

---

### 4.5 Clinical Timeline — `GET /patients/{patient_id}/timeline/clinical`

Reads `lakehouse.predictmed.clinical_events` filtered by `patient_id` (and validates patient existence against `patient_timeline` so unknown patients return `404` rather than empty `200`). Strictly contains clinical events only (`encounters`, `diagnoses`, `vitals`, `lab_reports`, `lab_results`, `prescriptions`).

- **Query parameters:**
  - `event_category: str | None = None`
  - `source_table: str | None = None`
  - `encounter_id: str | None = None` (exact match; standalone lab reports have `encounter_id=None`)
  - `standalone_only: bool = False` (filters `encounter_id is None`)
  - `from_date: datetime | None = None`
  - `to_date: datetime | None = None`
  - `include_undated: bool = True`
  - `limit: int = Field(default=200, ge=1, le=1000)`
  - `offset: int = Field(default=0, ge=0)`
- **Response (`200 OK`):** `ClinicalTimelineResponse`

```python
class ClinicalEventItem(BaseModel):
    event_id: str
    patient_id: str
    event_type: str
    event_category: str
    event_date: datetime | None
    event_date_raw: str | None
    date_precision: str
    source_table: str
    source_record_id: str
    source_file: str
    source_row_number: int | None
    encounter_id: str | None               # Null for standalone lab_reports/lab_results
    title: str
    description: str
    structured_data: dict[str, Any]        # Parsed from structured_data_json
    original_values: dict[str, Any]        # Parsed from original_values_json verbatim
    ingestion_source: str
    ingested_at: datetime

class ClinicalTimelineResponse(BaseModel):
    patient_id: str
    pagination: PaginationMeta
    events: list[ClinicalEventItem]
```

---

### 4.6 Kidney Observations — `GET /patients/{patient_id}/kidney-observations`

Reads `lakehouse.predictmed.kidney_observations` filtered by `patient_id` (checks `patient_timeline` for `404` on unknown patients).

- **Query parameters:**
  - `test_code: str | None = None` (case-sensitive exact match, explicitly supporting `"NA"` for Sodium and `"UPROT_DS"` for urine protein dipstick without treating `"NA"` as null)
  - `lab_report_id: str | None = None`
  - `encounter_id: str | None = None`
  - `result_flag: str | None = None`
  - `from_date: datetime | None = None`
  - `to_date: datetime | None = None`
  - `limit: int = Field(default=500, ge=1, le=2000)`
  - `offset: int = Field(default=0, ge=0)`
- **Response (`200 OK`):** `KidneyObservationsResponse`

```python
class KidneyObservationItem(BaseModel):
    result_id: str
    event_id: str
    patient_id: str
    lab_report_id: str
    encounter_id: str | None
    observed_at: datetime | None
    observed_at_raw: str | None
    test_code: str                         # Literal "NA" preserved as string, never coerced to null
    test_name: str
    result_value: float | None             # Null for qualitative UPROT_DS
    result_text: str | None                # Preserves qualitative results ("1+", "Trace", etc.)
    unit: str | None                       # Verbatim source unit (e.g., "mL/min/1.73 m2")
    unit_normalized: str | None
    reference_range: str | None            # Null when absent in source (never fabricated)
    result_flag: str | None                # Null when absent in source (never defaulted to "Normal")
    test_method: str | None
    source_table: str
    source_file: str
    source_row_number: int | None
    ingestion_source: str
    ingested_at: datetime

class KidneyObservationsSummary(BaseModel):
    total_observations: int
    distinct_test_codes: list[str]
    qualitative_count: int
    missing_reference_range_count: int
    missing_result_flag_count: int

class KidneyObservationsResponse(BaseModel):
    patient_id: str
    summary: KidneyObservationsSummary
    pagination: PaginationMeta
    observations: list[KidneyObservationItem]
```

---

### 4.7 Insurance Timeline — `GET /patients/{patient_id}/insurance`

Reads patient linkage metadata from `patient_timeline` (`insurance_member_id`, `insurance_provider`, `policy_number`) and events from `lakehouse.predictmed.insurance_events` filtered by `patient_id`.

- **Unlinked patients:** If the patient exists in `patient_timeline` (`200 OK`) but has no insurance (`5` patients in dataset), returns `has_insurance=False`, null summary fields, and `events=[]` — never `404` and never fabricates dummy policies/claims.
- **Query parameters:**
  - `event_category: str | None = None`
  - `source_table: str | None = None` (`insurance_members`, `insurance_policies`, `insurance_claims`)
  - `claim_status: str | None = None`
  - `from_date: datetime | None = None`
  - `to_date: datetime | None = None`
  - `limit: int = Field(default=200, ge=1, le=1000)`
  - `offset: int = Field(default=0, ge=0)`
- **Response (`200 OK`):** `InsuranceResponse`

```python
class InsuranceEventItem(BaseModel):
    event_id: str
    patient_id: str
    event_type: str
    event_category: str
    event_date: datetime | None
    event_date_raw: str | None
    date_precision: str
    source_table: str
    source_record_id: str
    source_file: str
    source_row_number: int | None
    encounter_id: Literal[None] = None     # Strictly decoupled from clinical encounters
    insurance_member_id: str | None
    policy_id: str | None
    claim_id: str | None
    claim_status: str | None
    currency: str | None
    bill_amount: Decimal | None            # Preserves DECIMAL(12,2) precision without float drift
    approved_amount: Decimal | None
    rejected_amount: Decimal | None
    title: str
    description: str
    structured_data: dict[str, Any]
    original_values: dict[str, Any]
    ingestion_source: str
    ingested_at: datetime

class InsuranceResponse(BaseModel):
    patient_id: str
    has_insurance: bool
    insurance_member_id: str | None
    insurance_provider: str | None
    policy_number: str | None
    pagination: PaginationMeta
    events: list[InsuranceEventItem]
```

*(Note: Pydantic v2 serializes `Decimal` cleanly or via `PlainSerializer(lambda v: f"{v:.2f}" if v is not None else None)` so exact 2-decimal formatting from Iceberg `decimal(12,2)` is preserved across JSON consumers.)*

---

## 5. Configuration, Security & Data-Integrity Guarantees

### 5.1 Environment-Based Configuration (No Hardcoded Credentials)

Configuration uses `pydantic_settings.BaseSettings`:

| Setting | Env Variable (or `PREDICTMED_*` override) | Default (Non-Secret Host Dev) | Notes |
|---|---|---|---|
| Catalog URI | `PREDICTMED_ICEBERG_REST_URI` | `http://localhost:8181` | Use `http://iceberg-rest:8181` inside Docker |
| Catalog Name / Namespace | `PREDICTMED_ICEBERG_CATALOG` / `PREDICTMED_ICEBERG_NAMESPACE` | `lakehouse` / `predictmed` | Read-only target |
| Warehouse | `PREDICTMED_ICEBERG_WAREHOUSE` | `s3://predictmed-warehouse/` | Matches catalog |
| S3 Endpoint | `PREDICTMED_S3_ENDPOINT` | `http://localhost:9000` | Use `http://minio:9000` inside Docker |
| S3 Path-Style Access | `PREDICTMED_S3_PATH_STYLE_ACCESS` | `true` | Required for MinIO |
| AWS Region | `AWS_REGION` | `us-east-1` | Matches Compose config |
| S3 Access Key / Secret Key | `PREDICTMED_S3_ACCESS_KEY` (fallback `MINIO_ROOT_USER`), `PREDICTMED_S3_SECRET_KEY` (fallback `MINIO_ROOT_PASSWORD`) | **Required (`SecretStr`, no code default)** | Loaded from untracked `infra/phase5/.env` locally or secret manager; never committed or logged |

### 5.2 Security & Read-Only Enforcement

1. **Application-layer read-only contract:** `PyIcebergRepository` exposes only read methods (`list_patients`, `get_patient`, `get_clinical_events`, `get_kidney_observations`, `get_insurance_events`) and never calls Iceberg table mutation APIs (`append`, `overwrite`, `delete`, `create_table`, `drop_table`).
2. **Recommended MinIO IAM hardening (Stage 2+ / production):** Provision a dedicated read-only MinIO service account restricted to `s3:GetObject` and `s3:ListBucket` on `predictmed-warehouse` for the FastAPI runtime so read-only enforcement holds at the storage boundary as well as in application code.
3. **Zero credential leakage:** `SecretStr` prevents accidental stringification in logs; structured exception handlers catch `pyiceberg` / `pyarrow` / `botocore` errors and return sanitized `503` `ErrorResponse` payloads with no access keys, headers, or presigned URLs.
4. **No PII/secret logging:** Request logs record HTTP method, route path, status code, duration, and `patient_id` only — never patient phone numbers, addresses, or S3 credentials.

### 5.3 Clinical & Insurance Data-Integrity Rules

1. **Literal `"NA"` preservation:** Sodium `test_code = "NA"` is stored as string `"NA"` in Iceberg. Queries must never pass Iceberg strings through `pandas.read_csv(..., na_values=...)`-style coercions; PyArrow `to_pylist()` preserves `"NA"` directly as Python `str`. FastAPI query filters must pass `test_code="NA"` straight to `EqualTo("test_code", test_code)`.
2. **Leading-zero phone numbers:** `phone_number` stays `str` end-to-end across PyArrow, Pydantic, and JSON serialization.
3. **Qualitative urine protein (`UPROT_DS`) & missing lab values:** Rows with `result_value=None` and `unit=None` return `null` numerically while preserving `result_text` verbatim (`"1+"`, `"Trace"`, `"Negative"`, etc.). Missing `reference_range` and `result_flag` (`391` rows) always remain `null` and are **never** defaulted to `"Normal"`.
4. **Verbatim units preserved alongside normalized units:** Both `unit` (exact source string, e.g., `"mL/min/1.73 m2"`) and `unit_normalized` are returned cleanly without overwriting source units.
5. **Strict clinical vs. insurance separation:** Clinical timelines read only `clinical_events` (and `kidney_observations` read only `kidney_observations`); insurance reads only `insurance_events` + patient linkage columns. `insurance_events.encounter_id` remains `null` everywhere, with no heuristic or invented claim-to-encounter joins.
6. **JSON string parsing safety:** `source_traceability_json`, `structured_data_json`, and `original_values_json` are parsed via `json.loads(...)` inside the repository/Pydantic validators so consumers receive structured JSON objects rather than double-escaped JSON strings.

---

## 6. Dependencies Required for Stage 2 Implementation

> **Note:** None of the packages below are installed in `.venv` yet (per Stage 1 constraint). Installation awaits approval of this design.

| Package | Role |
|---|---|
| `fastapi>=0.115` | REST API framework, OpenAPI generation, dependency injection |
| `uvicorn[standard]>=0.32` | ASGI server for local development and deployment |
| `pyiceberg[pyarrow]>=0.8.0` | Iceberg REST Catalog client + `PyArrowFileIO` Parquet/S3 reader |
| `pydantic-settings>=2.0` | Typed environment/`.env` configuration with `SecretStr` |
| `httpx>=0.27` (dev/test) | Required by FastAPI `TestClient` in pytest |

---

## 7. Next Step (Pending Approval)

Upon approval of this Stage 1 architecture document, **Backend Stage 2** will:
1. Add the approved FastAPI/PyIceberg dependencies to `pyproject.toml` and install them into `.venv`.
2. Implement `src/predictmed/api/` following the exact structure, schemas, read-only Iceberg queries, and security/data-integrity rules specified above.
3. Add unit tests (mocked repository) and integration tests (verifying live queries for all 20 patients, Sodium `"NA"`, qualitative `UPROT_DS`, missing flags, standalone lab reports, and unlinked insurance patients against `lakehouse.predictmed`), keeping all existing Phase 3/4/5 tests passing.

# PredictMed — Phase 5, Stage 4A: Iceberg Data Model Design

## 1. Architecture Evaluation & Design Decision

### Layer Evaluation
We evaluated three candidate Iceberg layers against the 10 verified source CSV tables (`20` patients, `3,446` clinical/insurance records) and future Kafka streaming ingestion:

1. **Raw / Source-Preserving CSV Mirror Tables (10 tables):** *Rejected to avoid unnecessary duplication.* Mirroring all 10 static CSV tables 1-to-1 in Iceberg would double storage and maintenance for 3,446 small records while the immutable source CSVs already reside on disk (`data/raw/`) and every curated Iceberg row retains full lossless `original_values_json`, `source_table`, `source_record_id`, `source_file`, and `source_row_number`.
2. **Curated Longitudinal Event & Patient Tables (`patient_timeline`, `clinical_events`, `insurance_events`):** *Adopted.* Separates clinical vs. insurance domains cleanly while preserving all source columns, nulls, qualitative results, diagnosis statuses, and verbatim units. Storing the 11 `patients.csv` demographic fields directly on `patient_timeline` avoids a separate redundant `patients` table.
3. **Kidney Observation Table (`kidney_observations`):** *Adopted.* Provides a typed analytical projection of renal/kidney-related `Laboratory Result` rows (`2,134` renal-panel rows, `769` core-7 rows) so longitudinal kidney trajectory queries do not need to parse JSON payloads repeatedly from `clinical_events`.
4. **Future Streaming Bronze Table (`raw_kafka_lab_events`, deferred to streaming stage):** When continuous Kafka ingestion (`lab.results.raw`) is enabled, a single lightweight bronze table can store raw validated Kafka JSON events before `MERGE INTO` promotes them into `clinical_events` and `kidney_observations` (while rejected messages continue going to `lab.results.dlq`).

**Resulting Core Catalog Namespace:** `lakehouse.predictmed` with **4 Iceberg v2 tables** (`patient_timeline`, `clinical_events`, `insurance_events`, `kidney_observations`) — zero duplicate tables, 100% row-level source traceability.

---

## 2. Proposed Table Schemas & Nullability

### Table 1: `lakehouse.predictmed.patient_timeline`
- **Purpose:** Patient-level master profile and longitudinal summary (`20` rows — one per verified patient `HP00007`–`HP00054`), preserving all 11 `patients.csv` columns alongside Phase 3 timeline summary metrics and traceability.
- **Primary / Business Key:** `patient_id` (`^HP\d{5}$`)
- **Partitioning:** **Unpartitioned** (`20` rows; partitioning a 20-row table would create unnecessary small-file overhead).

| Column | Iceberg Type | Nullable | Source / Purpose |
| --- | --- | --- | --- |
| `patient_id` | `STRING` | `NOT NULL` | PK from `patients.patient_id` |
| `insurance_member_id` | `STRING` | `NULL` | Nullable FK (`IMxxxxx`, 5 patients unlinked) |
| `patient_name` | `STRING` | `NOT NULL` | Fictitious name from `patients.csv` |
| `date_of_birth` | `DATE` | `NOT NULL` | Preserves `YYYY-MM-DD` date precision |
| `gender` | `STRING` | `NULL` | Controlled string (`Female`/`Male`) |
| `phone_number` | `STRING` | `NULL` | String preserving leading zeros (e.g., `'0000415807'`) |
| `address` | `STRING` | `NULL` | Synthetic coarse address |
| `blood_group` | `STRING` | `NULL` | ABO/Rh string |
| `registration_date` | `DATE` | `NOT NULL` | Hospital registration date |
| `insurance_provider` | `STRING` | `NULL` | Nullable insurer name (null when unlinked) |
| `policy_number` | `STRING` | `NULL` | Nullable primary `policy_id` |
| `clinical_event_count` | `INT` | `NOT NULL` | Count of dated clinical events |
| `insurance_event_count` | `INT` | `NOT NULL` | Count of dated insurance events |
| `undated_event_count` | `INT` | `NOT NULL` | Count of events with `event_date IS NULL` |
| `first_event_date` | `TIMESTAMP_NTZ` | `NULL` | Earliest clinical/insurance event date (naive) |
| `last_event_date` | `TIMESTAMP_NTZ` | `NULL` | Latest clinical/insurance event date (naive) |
| `data_quality_warnings` | `ARRAY<STRING>` | `NULL` | Warnings emitted by Phase 3 builder |
| `source_traceability_json` | `STRING` | `NOT NULL` | Map of `source_table -> [source_record_id]` |
| `source_file` | `STRING` | `NOT NULL` | Source CSV filename (`patients.csv`) |
| `source_row_number` | `BIGINT` | `NULL` | 1-based data row index in `patients.csv` |
| `updated_at` | `TIMESTAMP` | `NOT NULL` | Iceberg write timestamp |

---

### Table 2: `lakehouse.predictmed.clinical_events`
- **Purpose:** Unified longitudinal clinical event store covering `Encounter` (`156`), `Diagnosis` (`64`), `Vital` (`156`), `Laboratory Report` (`284`), `Laboratory Result` (`2,294`), and `Prescription` (`412`) — `3,366` total rows from the 20-patient dataset plus future validated clinical stream events.
- **Primary / Dedup Key:** `(patient_id, event_id)` (e.g., `enc:ENC00046`, `dx:DX00019`, `vit:VIT00046`, `labrep:LABR00078`, `labres:RES000607`, `rx:RX000125`, or Kafka `event_id`).
- **Partitioning:** `months(event_date)` (hidden Iceberg partitioning; keeps ~19 monthly partitions small and groups undated rows cleanly in the `null` partition without fabricating dates).

| Column | Iceberg Type | Nullable | Notes |
| --- | --- | --- | --- |
| `event_id` | `STRING` | `NOT NULL` | Deterministic stable event key (`<prefix>:<source_record_id>`) |
| `patient_id` | `STRING` | `NOT NULL` | FK -> `patient_timeline.patient_id` |
| `event_type` | `STRING` | `NOT NULL` | Always `'clinical'` |
| `event_category` | `STRING` | `NOT NULL` | One of 6 clinical categories |
| `event_date` | `TIMESTAMP_NTZ` | `NULL` | Naive timestamp/date (`DATE` stored at `00:00:00`, no invented TZ) |
| `event_date_raw` | `STRING` | `NULL` | Exact original CSV/event date string |
| `date_precision` | `STRING` | `NOT NULL` | `'date'` or `'datetime'` |
| `source_table` | `STRING` | `NOT NULL` | One of 6 clinical CSV table names (or `'kafka_raw'`) |
| `source_record_id` | `STRING` | `NOT NULL` | Original PK (`encounter_id`, `diagnosis_id`, `result_id`, etc.) |
| `source_file` | `STRING` | `NOT NULL` | Source CSV filename or topic (`lab.results.raw`) |
| `source_row_number` | `BIGINT` | `NULL` | 1-based CSV row index (or Kafka offset for stream events) |
| `encounter_id` | `STRING` | `NULL` | Nullable (`NULL` for the 6 standalone lab reports & their results) |
| `title` | `STRING` | `NOT NULL` | Preserves `[Confirmed]`/`[Suspected]`/`[Ruled Out]` & test code |
| `description` | `STRING` | `NULL` | Notes / regimen / report reference |
| `structured_data_json` | `STRING` | `NOT NULL` | Typed JSON payload preserving `None` nulls and `ckd_stage` verbatim |
| `original_values_json` | `STRING` | `NOT NULL` | Verbatim raw CSV fields (keeps `'NA'`, units, ranges) |
| `ingestion_source` | `STRING` | `NOT NULL` | `'phase3_batch'` or `'kafka_stream'` |
| `ingested_at` | `TIMESTAMP` | `NOT NULL` | Ingestion execution timestamp |

---

### Table 3: `lakehouse.predictmed.insurance_events`
- **Purpose:** Unified longitudinal payer/insurance history covering `Insurance Membership` (`15`), `Policy` (`49`), and `Claim` (`16`) — `80` rows, strictly separated from clinical events and linked only through verified `patients.insurance_member_id`.
- **Primary / Dedup Key:** `(patient_id, event_id)` (prefixes `insmem:`, `pol:`, `clm:`).
- **Partitioning:** `years(event_date)` (covers `2022`–`2026` cleanly without fragmenting 80 rows into tiny monthly files).

| Column | Iceberg Type | Nullable | Notes |
| --- | --- | --- | --- |
| `event_id` | `STRING` | `NOT NULL` | `insmem:<id>`, `pol:<id>`, `clm:<id>` |
| `patient_id` | `STRING` | `NOT NULL` | FK -> `patient_timeline.patient_id` |
| `event_type` | `STRING` | `NOT NULL` | Always `'insurance'` |
| `event_category` | `STRING` | `NOT NULL` | `'Insurance Membership'`, `'Policy'`, or `'Claim'` |
| `event_date` | `TIMESTAMP_NTZ` | `NULL` | `enrollment_date`, `policy_start_date`, or `claim_submission_date` |
| `event_date_raw` | `STRING` | `NULL` | Exact original CSV date string |
| `date_precision` | `STRING` | `NOT NULL` | `'date'` |
| `source_table` | `STRING` | `NOT NULL` | `insurance_members`, `insurance_policies`, or `insurance_claims` |
| `source_record_id` | `STRING` | `NOT NULL` | `insurance_member_id`, `policy_id`, or `claim_id` |
| `source_file` | `STRING` | `NOT NULL` | Source CSV filename |
| `source_row_number` | `BIGINT` | `NULL` | 1-based CSV row index |
| `encounter_id` | `STRING` | `NULL` | Always `NULL` (never invent claim-to-encounter links) |
| `insurance_member_id` | `STRING` | `NOT NULL` | Verified member ID (`IMxxxxx`) |
| `policy_id` | `STRING` | `NULL` | Populated for `Policy` and `Claim` events |
| `claim_id` | `STRING` | `NULL` | Populated for `Claim` events |
| `claim_status` | `STRING` | `NULL` | `Settled` / `Approved` / `Rejected` / `Submitted` |
| `currency` | `STRING` | `NULL` | `'INR'` per dataset README |
| `bill_amount` | `DECIMAL(12, 2)` | `NULL` | Exact monetary precision (`Claim`) |
| `approved_amount` | `DECIMAL(12, 2)` | `NULL` | Exact monetary precision (`Claim`) |
| `rejected_amount` | `DECIMAL(12, 2)` | `NULL` | Exact monetary precision (`Claim`) |
| `title` | `STRING` | `NOT NULL` | Summary title |
| `description` | `STRING` | `NULL` | Coverage window / claim treatment summary |
| `structured_data_json` | `STRING` | `NOT NULL` | Full typed insurance attributes |
| `original_values_json` | `STRING` | `NOT NULL` | Verbatim CSV fields |
| `ingestion_source` | `STRING` | `NOT NULL` | `'phase3_batch'` |
| `ingested_at` | `TIMESTAMP` | `NOT NULL` | Ingestion execution timestamp |

---

### Table 4: `lakehouse.predictmed.kidney_observations`
- **Purpose:** Analytical projection of kidney-related `Laboratory Result` rows (`2,134` renal-panel rows across 19 analytes, including the 7 core tests `EGFR`, `CREAT`, `UACR`, `UALB`, `UCREAT`, `UPROT`, `UPROT_DS` and 127 literal `'NA'` Sodium rows) without inferring CKD stage or risk labels.
- **Primary / Dedup Key:** `(patient_id, result_id)` (1-to-1 with `clinical_events` via `event_id = concat('labres:', result_id)`).
- **Partitioning:** `months(observed_at)`.

| Column | Iceberg Type | Nullable | Notes |
| --- | --- | --- | --- |
| `result_id` | `STRING` | `NOT NULL` | Original `lab_results.result_id` (or Kafka `event_id`) |
| `event_id` | `STRING` | `NOT NULL` | FK -> `clinical_events.event_id` (`labres:<result_id>`) |
| `patient_id` | `STRING` | `NOT NULL` | FK -> `patient_timeline.patient_id` |
| `lab_report_id` | `STRING` | `NOT NULL` | Links to parent `Laboratory Report` (`LABRxxxxx`) |
| `encounter_id` | `STRING` | `NULL` | Nullable (preserves standalone lab reports) |
| `observed_at` | `TIMESTAMP_NTZ` | `NULL` | Parent `collection_datetime` (naive) |
| `observed_at_raw` | `STRING` | `NULL` | Exact raw timestamp string |
| `test_code` | `STRING` | `NOT NULL` | Preserves literal `'NA'` for Sodium |
| `test_name` | `STRING` | `NOT NULL` | Analyte name |
| `result_value` | `DOUBLE` | `NULL` | Numeric result (`NULL` for qualitative `UPROT_DS`) |
| `result_text` | `STRING` | `NULL` | Qualitative text (`'1+'`, `'Trace'`, `'Negative'`, `'2+'`, `'3+'`) |
| `unit` | `STRING` | `NULL` | Verbatim unit (`'mL/min/1.73 m2'`, `NULL` for `UPROT_DS`) |
| `unit_normalized` | `STRING` | `NULL` | Comparison helper (`'ml/min/1.73 m2'`) without altering `unit` |
| `reference_range` | `STRING` | `NULL` | Preserved verbatim (`NULL` for `UALB`, `UCREAT`, `UPROT`, `UPROT_DS`) |
| `result_flag` | `STRING` | `NULL` | `Normal`/`High`/`Low` or `NULL` (never imputed) |
| `test_method` | `STRING` | `NULL` | Lab assay method |
| `source_table` | `STRING` | `NOT NULL` | `'lab_results'` or `'kafka_raw'` |
| `source_file` | `STRING` | `NOT NULL` | `'lab_results.csv'` or `'lab.results.raw'` |
| `source_row_number` | `BIGINT` | `NULL` | 1-based CSV row index or Kafka offset |
| `ingestion_source` | `STRING` | `NOT NULL` | `'phase3_batch'` or `'kafka_stream'` |
| `ingested_at` | `TIMESTAMP` | `NOT NULL` | Ingestion execution timestamp |

---

## 3. Relationships, Partitioning, Deduplication & Lineage

### Relationships
- `patient_timeline.patient_id` (1) → `clinical_events.patient_id` (N)
- `patient_timeline.patient_id` (1) → `insurance_events.patient_id` (N) *(only when `insurance_member_id IS NOT NULL`)*
- `clinical_events.event_id` (1, `Laboratory Result`) ↔ `kidney_observations.event_id` (0..1)
- Within `clinical_events`, `Laboratory Result` rows link to `Laboratory Report` via `structured_data_json.lab_report_id` (and to `Encounter` via nullable `encounter_id`).

### Partitioning Rationale
- **`patient_timeline`:** Unpartitioned (`20` rows).
- **`clinical_events` & `kidney_observations`:** `months(event_date)` / `months(observed_at)` — produces ~20 balanced monthly partitions over the 2025–2026 observation window, supports time-range pruning for longitudinal queries and late-event merges, and isolates `NULL` dates automatically.
- **`insurance_events`:** `years(event_date)` — matches low row volume (`80` rows spanning 2022–2026).

### Stable Event Identifiers & Deduplication Strategy
- **CSV Batch Events:** Deterministic `event_id = "<prefix>:<source_record_id>"` (`enc:`, `dx:`, `vit:`, `labrep:`, `labres:`, `rx:`, `insmem:`, `pol:`, `clm:`). Re-running batch ingestion produces identical `event_id`s.
- **Kafka Stream Events:** Use the upstream `LabEvent.event_id` (or `kafka:<event_id>` / `event_id` directly) as `event_id` and `result_id`.
- **Upsert / Idempotency (`MERGE INTO`):** Iceberg v2 `MERGE INTO` matches on `(patient_id, event_id)` (or `(patient_id, result_id)` for `kidney_observations`):
  - `WHEN NOT MATCHED THEN INSERT *`
  - `WHEN MATCHED` with identical payload/values → skip overwrite (or update only metadata/audit fields when an explicit revision supersedes), preserving Iceberg snapshot history so historical values are never silently lost.

### Schema Evolution Approach
- Iceberg v2 assigns immutable numeric **field IDs** to every column, allowing safe additive changes (`ALTER TABLE ... ADD COLUMNS (...)`), column comments, and nullability widening (`DROP NOT NULL`) without rewriting existing Parquet files.
- Incompatible changes (narrowing types, renaming business keys, changing `DECIMAL` scale incompatibly) are prohibited in place; new attributes from future Kafka schemas or CSV versions are added as nullable columns or preserved inside `structured_data_json` / `original_values_json`.

### Data Lineage & CSV Row Traceability
Every record across all 4 tables carries:
1. `source_table` + `source_record_id` (exact CSV primary key, e.g., `RES000607`, `LABR00084`, `CLM00004`).
2. `source_file` (exact filename e.g., `lab_results.csv` or Kafka topic `lab.results.raw`).
3. `source_row_number` (1-based CSV data row number, or Kafka partition/offset for streaming records).
4. `original_values_json` (complete verbatim JSON copy of the raw CSV row prior to typing).
5. `ingestion_source` + `ingested_at` + Iceberg `snapshots` history.

---

## 4. Stage 4A Validation Results (Temporary Tables)

Validated in Spark `3.5.7` + Iceberg `1.10.0` against `lakehouse.stage4a_design_test` (`iceberg-rest` + MinIO `S3FileIO`), using temporary test records only and dropping all test tables/namespaces afterward:

- **DDL Creation:** All 4 Iceberg v2 tables (`clinical_events`, `insurance_events`, `kidney_observations`, `patient_timeline`) created cleanly with `TIMESTAMP_NTZ`, `DECIMAL(12,2)`, `ARRAY<STRING>`, `months(...)` / `years(...)` hidden partitioning, and `format-version=2`.
- **Edge-Case Write & Readback Verified:**
  - Leading-zero phone number `'0000415807'` and `insurance_member_id=None` preserved in `patient_timeline`.
  - Literal `'NA'` Sodium `test_code` preserved as `'NA'` (not `NULL`).
  - Qualitative `UPROT_DS` (`result_value=None`, `result_text='1+'`, `unit=None`) preserved without zero/normal coercion.
  - Standalone `encounter_id=None` and undated `observed_at=None` stored and queried cleanly under `months(observed_at)` partitioning.
  - Verbatim eGFR unit `'mL/min/1.73 m2'` preserved.
- **`MERGE INTO` & Schema Evolution Verified:** Executed idempotent `MERGE INTO` on `(patient_id, result_id)` (`3` rows remained `3` rows) and `ALTER TABLE ... ADD COLUMNS (specimen_type STRING)` (`specimen_type=None` on existing rows without error).
- **Cleanup:** Dropped all temporary tables (`PURGE`) and `lakehouse.stage4a_design_test`.

---

## 5. Known Limitations

1. **Historical Data Not Yet Loaded:** Only schema/DDL validation was executed in Stage 4A; full 20-patient ingestion awaits Stage 4B approval.
2. **Naive `TIMESTAMP_NTZ` vs `DATE` Comparison:** `DATE`-only source fields (`Diagnosis`, `Prescription`, `Insurance Membership`, `Policy`, `Claim`) map to `00:00:00` in `TIMESTAMP_NTZ`, with `date_precision='date'` and `event_date_raw` preserving original precision.
3. **Kafka `LabEvent` Schema Differences:** Existing Phase 4 `LabEvent` requires non-null numeric `value` and `'mL/min/1.73m2'` (without space in demo), whereas historical `lab_results.csv` has qualitative `UPROT_DS` rows and `'mL/min/1.73 m2'`; `kidney_observations` handles both via `unit` (verbatim) and `unit_normalized`.
4. **No Clinical Labels or ML Features:** No CKD stage inference, deterioration labels, or ML training attributes are included in Stage 4A.

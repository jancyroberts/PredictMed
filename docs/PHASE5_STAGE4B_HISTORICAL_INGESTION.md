# PredictMed — Phase 5, Stage 4B: Historical Dataset Ingestion

## 1. Ingestion Architecture

Stage 4B reuses the verified Phase 3 data loader and longitudinal timeline builder directly (no duplicate transformation logic) and loads the 4 Iceberg tables under `lakehouse.predictmed` via Apache Spark `3.5.7` + Iceberg `1.10.0`:

```text
  data/raw/PredictMed_Initial_Development_Dataset/data/*.csv (10 CSVs, read-only)
     │
     ▼
  Host .venv: predictmed.lakehouse.exporter.export_phase3_to_jsonl()
     │  Calls Phase 3 load_predictmed_dataset(), build_all_patient_timelines(),
     │  and extract_all_kidney_observations(); attaches source_file + source_row_number
     ▼
  Staged JSONL (patient_timeline, clinical_events, insurance_events, kidney_observations)
     │  Copied temporarily to predictmed-spark:/opt/spark/work-dir/staging
     ▼
  predictmed-spark: spark-submit /workspace/src/predictmed/lakehouse/spark_ingest.py
     │  1. Creates namespace & 4 Iceberg v2 tables if absent
     │  2. Reads JSONL with explicit StructType schemas (preserves 'NA', '0000...', NULLs)
     │  3. Verifies zero conflicting payload updates before mutating Iceberg
     │  4. Executes idempotent MERGE INTO ... WHEN NOT MATCHED THEN INSERT *
     ▼
  Iceberg REST Catalog (predictmed-iceberg-rest:8181) + MinIO (predictmed-minio:9000)
```

---

## 2. Files Created

| File | Purpose |
| --- | --- |
| `src/predictmed/lakehouse/__init__.py` | Package export (`export_phase3_to_jsonl`) |
| `src/predictmed/lakehouse/exporter.py` | Serializes Phase 3 `PatientTimeline` & `KidneyObservationReport` objects with 1-based `source_row_number` into deterministic JSONL |
| `src/predictmed/lakehouse/spark_ingest.py` | Creates Iceberg v2 tables, checks for conflicting records, and runs insert-only `MERGE INTO` |
| `src/predictmed/lakehouse/pipeline.py` | Orchestrates temporary JSONL export, staging inside `predictmed-spark`, `spark-submit`, and staging cleanup |
| `tests/lakehouse/test_historical_ingestion.py` | Exporter unit test + live Spark/Iceberg reconciliation integration test |
| `docs/PHASE5_STAGE4B_HISTORICAL_INGESTION.md` | Stage 4B architecture, reconciliation, retrieval, and runbook |

*(Phase 3 timeline code, Phase 4 Kafka code, `infra/phase5/compose.yaml`, `infra/kafka/compose.yaml`, and all source datasets were not modified.)*

---

## 3. Source-to-Iceberg Mapping & Reconciliation

| Iceberg Table | Source Tables | Expected Rows | Actual Rows | Distinct Patients | Dedup Key |
| --- | --- | ---: | ---: | ---: | --- |
| `lakehouse.predictmed.patient_timeline` | `patients.csv` + timeline summaries | 20 | **20** | **20** | `patient_id` |
| `lakehouse.predictmed.clinical_events` | `encounters`, `diagnoses`, `vitals`, `lab_reports`, `lab_results`, `prescriptions` | 3,366 | **3,366** | **20** | `(patient_id, event_id)` |
| `lakehouse.predictmed.insurance_events` | `insurance_members`, `insurance_policies`, `insurance_claims` | 80 | **80** | **15** | `(patient_id, event_id)` |
| `lakehouse.predictmed.kidney_observations` | Renal subset of `lab_results` + parent `lab_reports` | 2,134 | **2,134** | **20** | `(patient_id, result_id)` |

### Category Breakdown Verified in Iceberg
- **`clinical_events` (3,366):** `Encounter`: 156, `Diagnosis`: 64, `Vital`: 156, `Laboratory Report`: 284, `Laboratory Result`: 2,294, `Prescription`: 412.
- **`insurance_events` (80):** `Insurance Membership`: 15, `Policy`: 49, `Claim`: 16.
- **Duplicates:** `0` across all 4 tables.

### Data & Null Preservation Verified
- Literal `'NA'` Sodium `test_code`: **127** rows in `kidney_observations` (preserved as `'NA'`).
- Leading-zero 10-digit `phone_number`: **20/20** patients preserved in `patient_timeline`.
- Unlinked patients (`insurance_member_id IS NULL`): **5** patients preserved in `patient_timeline` (`0` rows in `insurance_events`).
- Qualitative `UPROT_DS` dipstick rows: **61** rows with `result_value=NULL`, `unit=NULL`, and non-null `result_text` (`1+`, `2+`, `3+`, `Trace`, `Negative`).
- Verbatim eGFR unit `'mL/min/1.73 m2'`: **134** rows preserved.
- Standalone `Laboratory Report` (`encounter_id IS NULL`): **6** reports (and their child results) retained.
- Missing `reference_range` & `result_flag` in `kidney_observations`: **391** rows retained as `NULL` (`UALB` 110 + `UCREAT` 110 + `UPROT` 110 + `UPROT_DS` 61).
- Diagnosis statuses: `Confirmed`: 45, `Suspected`: 18, `Ruled Out`: 1.

---

## 4. Idempotency & Conflict Protection Results

- **Run 1:** Exported `20` / `3,366` / `80` / `2,134` records and merged into Iceberg (`snapshots=1`).
- **Run 2 (Idempotency Test):** Executed `python -m predictmed.lakehouse.pipeline` a second time with the identical dataset.
  - Conflict check (`_assert_no_conflicts`) confirmed `0` conflicting keys.
  - `MERGE INTO ... WHEN NOT MATCHED THEN INSERT *` inserted `0` new rows (`20` / `3,366` / `80` / `2,134` unchanged, `0` duplicates, `snapshots=2` across both runs).
- **Conflict Policy:** If an existing key ever arrives with a differing `original_values_json` or measurement payload, `_assert_no_conflicts()` aborts before mutating Iceberg rather than silently overwriting historical records.

---

## 5. Patient Timeline Retrieval Examples (Spark SQL)

Verified chronological retrieval across all 20 patients and specifically inspected 3 contrasting patients via Spark SQL:

1. **`HP00037`** (`Male`, `1973-08-24`, linked `IM00031`): `178` clinical events (`4` Diagnosis including `Confirmed` `I10`/`E11.9` and `N18.9` `Suspected` → `Ruled Out`, `8` Encounter, `8` Vital, `18` Lab Report, `124` Lab Result, `16` Prescription) + `5` separated insurance events (`IM00031`, 3 policies, settled claim `CLM00035` for `8300.00` INR) + `6` eGFR values (`98.1` → `98.2` `mL/min/1.73 m2`).
2. **`HP00048`** (`Male`, `1961-10-08`, unlinked `insurance_member_id=NULL`): `131` clinical events (`7` Encounter, `7` Vital, `12` Lab Report including standalone `LABR00645`/`LABR00646`, `105` Lab Result, `0` Diagnosis, `0` Prescription) + `0` insurance events + `7` eGFR values (`81.6` → `77.9` `mL/min/1.73 m2`).
3. **`HP00013`** (`Female`, `1946-10-13`, linked `IM00011`): `196` clinical events (`4` Diagnosis with non-monotonic `ckd_stage` `G2 -> G3a -> G2`, `10` Encounter, `10` Vital, `14` Lab Report, `128` Lab Result, `30` Prescription) + `7` separated insurance events (`IM00011`, 4 policies, 2 claims `CLM00007`/`CLM00008`) + `8` eGFR values (`63.7` → `38.9` → `63.8` `mL/min/1.73 m2`).

---

## 6. MinIO Storage Verification

Objects observed under `predictmed-warehouse/predictmed/` (`70` objects total: `46` Parquet files, `24` Iceberg metadata/Avro files):
- `patient_timeline`: `1` Parquet file, `6` metadata/Avro files
- `clinical_events`: `20` Parquet files, `6` metadata/Avro files
- `insurance_events`: `5` Parquet files, `6` metadata/Avro files
- `kidney_observations`: `20` Parquet files, `6` metadata/Avro files

---

## 7. Known Limitations & Safe Rerun Commands

- **Known Limitations:**
  - `predictmed-spark` runs Python `3.10.12` without `pandas`/`pydantic`, so `pipeline.py` exports JSONL via host `.venv` (`Python 3.12.3`) and stages files temporarily inside `predictmed-spark` before running `spark-submit`.
  - `_merge_insert_only` protects against silent overwrites by aborting on key conflicts; deliberate future historical corrections will require an explicit versioned revision policy.
- **Safe Idempotent Rerun Command:**
  ```bash
  cd /home/jancy/predictmed
  PYTHONPATH=src .venv/bin/python -m predictmed.lakehouse.pipeline
  ```
- **Test Commands:**
  ```bash
  .venv/bin/pytest -v
  .venv/bin/python -m compileall -q src tests
  ```

# PredictMed — Phase 3: Longitudinal Patient Timeline Engine

## 1. Architecture

Phase 3 builds a deterministic, read-only data-loading and longitudinal timeline assembly pipeline over the 20 verified synthetic patients (`HP00007`–`HP00054`) without modifying source files or running ML training:

```text
data/raw/PredictMed_Initial_Development_Dataset/data/*.csv (10 tables, read-only)
   │
   ▼
predictmed.data.loader.load_predictmed_dataset()
   │  dtype=str, keep_default_na=False, na_values=[""]
   │  explicit date/datetime parsing + non-destructive DateValidationIssue tracking
   ▼
DatasetBundle (10 DataFrames + parsed_dates + date_issues)
   │
   ├──► predictmed.timeline.builder.build_patient_timeline(patient_id, dataset)
   │    predictmed.timeline.builder.build_all_patient_timelines(dataset)
   │       ├──► clinical_events (sorted chronologically)
   │       ├──► insurance_events (sorted chronologically)
   │       ├──► undated_events (missing dates retained separately)
   │       ├──► data_quality_warnings & source_traceability
   │
   └──► predictmed.timeline.kidney.extract_kidney_observations(timeline)
        predictmed.timeline.kidney.extract_all_kidney_observations(timelines)
           └──► KidneyObservationReport (raw units, dates, qualitative results, unit warnings)
```

---

## 2. Source-to-Event Mapping

All 10 CSV tables are represented without fabricating rows or links:

| Source Table | Event Type | Event Category | `event_date` Source Field | Precision | `encounter_id` |
| --- | --- | --- | --- | --- | --- |
| `patients.csv` | *(demographics)* | — | — | — | — |
| `encounters.csv` | `clinical` | `Encounter` | `encounter_date` | `datetime` | `encounter_id` |
| `diagnoses.csv` | `clinical` | `Diagnosis` | `diagnosis_date` | `date` | `encounter_id` |
| `vitals.csv` | `clinical` | `Vital` | `measured_at` | `datetime` | `encounter_id` |
| `lab_reports.csv` | `clinical` | `Laboratory Report` | `collection_datetime` | `datetime` | `encounter_id` (nullable) |
| `lab_results.csv` | `clinical` | `Laboratory Result` | Parent `lab_reports.collection_datetime` | `datetime` | Parent `encounter_id` (nullable) |
| `prescriptions.csv` | `clinical` | `Prescription` | `prescription_date` | `date` | `encounter_id` |
| `insurance_members.csv` | `insurance` | `Insurance Membership` | `enrollment_date` | `date` | `None` |
| `insurance_policies.csv` | `insurance` | `Policy` | `policy_start_date` | `date` | `None` |
| `insurance_claims.csv` | `insurance` | `Claim` | `claim_submission_date` | `date` | `None` |

---

## 3. Event Schema (`src/predictmed/timeline/schema.py`)

- **`TimelineEvent`** (`ConfigDict(extra="forbid")`):
  - `event_id`: Unique timeline event identifier (`<prefix>:<source_record_id>`).
  - `patient_id`: Hospital patient identifier (`^HP\d{5}$`).
  - `event_type`: Strictly `"clinical"` or `"insurance"`.
  - `event_category`: Strictly validated against the 6 clinical categories or 3 insurance categories; unknown categories and `event_type`/`event_category` mismatches are rejected by Pydantic validation.
  - `event_date`: `datetime | date | None` preserving original naive dates/timestamps (timezone-aware only if source strings carry timezone offsets; never invented).
  - `source_table` & `source_record_id`: Exact traceability to the source CSV row.
  - `encounter_id`: Nullable (`None` for standalone lab reports and all insurance events).
  - `title` & `description`: Human-readable summaries preserving diagnosis status (`Confirmed`, `Suspected`, `Ruled Out`) and test codes.
  - `structured_data`: Typed attributes (rejecting `NaN`/`inf` floats, keeping missing fields as `None`).
  - `original_values`: Raw string/null dictionary copied verbatim from the CSV row (including `"NA"` test codes, leading-zero phone numbers, original eGFR units `'mL/min/1.73 m2'`, and raw date strings).
- **`PatientTimeline`**:
  - `patient_id`, `demographics`, `clinical_events`, `insurance_events`, `undated_events`, `data_quality_warnings`, `source_traceability`.

---

## 4. Relationship Handling

- **Patient Grouping:** Events are grouped strictly by `patient_id`.
- **Lab Reports & Results:** `lab_results` are joined to `lab_reports` via `lab_report_id` (`LEFT JOIN` semantics) to inherit `patient_id`, `encounter_id`, and `collection_datetime`. All 6 standalone lab reports (`LABR00083`, `LABR00084`, `LABR00645`, `LABR00646`, `LABR00720`, `LABR00721`) and their child results are retained with `encounter_id=None`.
- **Insurance Linkage:** `insurance_members`, `insurance_policies`, and `insurance_claims` are linked only when `patients.insurance_member_id` is populated (15 linked patients, 5 unlinked). Claim-to-encounter mappings are never fabricated (`encounter_id=None` on all insurance events).
- **Clinical Nuances Preserved:** `Confirmed`, `Suspected`, and `Ruled Out` diagnoses remain explicit; non-monotonic `ckd_stage` labels (e.g., `HP00013`: `G2 -> G3a -> G2`) are preserved verbatim without forcing monotonicity.

---

## 5. Sorting Rules

- **Dated Events (`clinical_events` and `insurance_events`):** Sorted independently by `(sort_datetime, event_category, source_record_id)`, where `date` values map to midnight `datetime(year, month, day, 0, 0, 0)` solely for comparison while preserving `event_date` and `date_precision` untouched.
- **Undated Events (`undated_events`):** Any event with `event_date=None` is retained in `undated_events` (sorted by `(event_category, source_record_id)`) rather than fabricated or dropped.

---

## 6. Missing-Data Handling

- **CSV Loading (`src/predictmed/data/loader.py`):** Uses `pd.read_csv(..., dtype=str, keep_default_na=False, na_values=[""])` so literal `"NA"` (127 Sodium rows) and 10-digit leading-zero phone numbers are never corrupted, while `""` maps to `None`.
- **No Imputation:** Missing vitals, missing `reference_range`/`result_flag`, missing `discharge_date`, unlinked insurance fields, and patients without diagnoses/prescriptions (`HP00040`, `HP00048`) remain `None`/empty and are never treated as zero or `"Normal"`.
- **Qualitative Labs:** All 61 `UPROT_DS` dipstick rows retain `result_value=None`, `unit=None`, and `result_text` (`1+`, `2+`, `3+`, `Trace`, `Negative`).
- **Invalid Dates:** Unparseable date strings are recorded in `DatasetBundle.date_issues` and surfaced in `data_quality_warnings` without discarding the source row.

---

## 7. Kidney-Function Extraction (`src/predictmed/timeline/kidney.py`)

`extract_kidney_observations()` and `extract_all_kidney_observations()` extract available renal/kidney-related laboratory observations from `Laboratory Result` timeline events:

- **Core 7 kidney codes (`CORE_KIDNEY_TEST_CODES`):** `EGFR` (134), `CREAT` (134), `UACR` (110), `UALB` (110), `UCREAT` (110), `UPROT` (110), `UPROT_DS` (61) — **769** observations total.
- **Extended renal panel (`RENAL_PANEL_TEST_CODES`, 19 codes total):** Adds `BUN` (128), `UREA` (128), `NA` (127), `K` (127), `CL` (127), `HCO3` (127), `PHOS` (106), `CA` (93), `ALB` (87), `URIC` (95), `UPH` (110), `USG` (110) — **2,134** observations total across the 20 patients.
- **Guardrails:** Original units (including `'mL/min/1.73 m2'`) and dates are preserved verbatim; qualitative dipstick results are retained; missing core tests are listed in `missing_core_tests` rather than treated as normal; conflicting/incompatible units per `test_code` are flagged in `unit_warnings` instead of being converted or combined; no CKD stage inference or deterioration labels are computed.

---

## 8. Test Results & Dataset Totals

- **Full Test Suite (`.venv/bin/pytest -v`):** **32 passed, 0 failed**:
  - `tests/timeline/test_data_loader.py` — 5 passed
  - `tests/timeline/test_timeline_engine.py` — 10 passed
  - `tests/test_lab_event.py` — 3 passed (Phase 4)
  - `tests/test_kafka_ingestion.py` — 13 passed (Phase 4)
  - `tests/test_kafka_integration.py` — 1 passed (Phase 4)
- **Timeline Generation Summary (20 patients, `3,446` total events = `3,366` clinical + `80` insurance + `0` undated):**
  - `Encounter`: 156 | `Diagnosis`: 64 | `Vital`: 156 | `Laboratory Report`: 284 | `Laboratory Result`: 2,294 | `Prescription`: 412
  - `Insurance Membership`: 15 | `Policy`: 49 | `Claim`: 16
- **Compilation Check:** `.venv/bin/python -m compileall -f src tests` passed with exit code `0`.

---

## 9. Known Limitations

1. **Cohort Scope:** Covers the 20-patient synthetic development subset only; no supervised deterioration label, index date, or horizon is defined.
2. **Same-Day `DATE` vs `TIMESTAMP` Ordering:** Tables with `DATE`-precision fields (`Diagnosis`, `Prescription`, `Insurance Membership`, `Policy`, `Claim`) sort at `00:00:00` on that calendar date, ahead of `TIMESTAMP` events recorded later the same day.
3. **Claim-to-Encounter Linkage:** `insurance_claims.csv` has no `encounter_id` foreign key, so claims remain patient-level insurance timeline events.
4. **External Dependency Warning:** `kafka-python==3.0.13` continues to emit internal `importlib.resources.read_text` deprecation warnings during Phase 4 test collection/execution.

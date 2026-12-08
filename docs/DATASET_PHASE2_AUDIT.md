# PredictMed — Phase 2: Dataset Verification & Audit Report

## 1. Dataset Overview

- **Archive:** `data/raw/PredictMed_Initial_Development_Dataset.zip` (194,156 bytes, SHA-256 `3c51658745171a2e50a02ac8dbcc75ae8774618ba1bfc88ce0d7b6139ca0e40e`), extracted read-only into `data/raw/PredictMed_Initial_Development_Dataset/`.
- **Provenance:** Synthetic software-test dataset built `2026-12-08` (reference date `2026-12-07`) as a **20-patient** development subset extracted from the 60-patient synthetic v1 dataset (`PredictMed_Synthetic_Dataset_v1.zip`), per `documentation/README.md` and `reports/dataset_inventory.xlsx`.
- **File Format:** UTF-8 CSVs with LF newlines, header rows, empty strings (`""`) representing `NULL`, and string-typed identifiers/codes/phone numbers.
- **Clinical Disclaimer:** **SYNTHETIC SOFTWARE-TEST DATA ONLY.** No clinical accuracy, diagnosis, treatment, or real-world performance claim is made. No supervised CKD deterioration label, index date, or prediction horizon is defined.

### Inspected Documentation & Reports
- `documentation/README.md`
- `documentation/relationship_summary.md`
- `documentation/data_dictionary.xlsx`
- `reports/dataset_inventory.xlsx`
- `reports/patient_selection_summary.xlsx`
- `reports/schema_comparison.xlsx`
- `reports/validation_report.xlsx`
- `reports/source_integrity_check.json`
- `reports/selected_patient_ids.csv` & `reports/selected_patient_ids.txt`

*(Build scripts in `documentation/build_scripts/` were not executed.)*

---

## 2. Actual Table Statistics

All 10 CSV tables in `data/raw/PredictMed_Initial_Development_Dataset/data/` were loaded with `dtype=str, keep_default_na=False, na_values=[""]` so literal `"NA"` values were preserved.

| Table | Rows | Columns | Primary Key | Null PKs | Dup PKs | Dup Full Rows | Missing (`NULL`) Columns (Count) |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- |
| `patients.csv` | 20 | 11 | `patient_id` | 0 | 0 | 0 | `insurance_member_id` (5), `insurance_provider` (5), `policy_number` (5) |
| `encounters.csv` | 156 | 9 | `encounter_id` | 0 | 0 | 0 | `discharge_date` (148) |
| `diagnoses.csv` | 64 | 11 | `diagnosis_id` | 0 | 0 | 0 | `ckd_stage` (37), `diabetes_type` (57), `notes` (18) |
| `vitals.csv` | 156 | 13 | `vital_id` | 0 | 0 | 0 | `respiratory_rate` (15), `temperature` (6), `spo2` (7), `weight_kg` (5), `bmi` (5) |
| `lab_reports.csv` | 284 | 12 | `lab_report_id` | 0 | 0 | 0 | `encounter_id` (6) |
| `lab_results.csv` | 2,294 | 10 | `result_id` | 0 | 0 | 0 | `result_value` (61), `result_text` (2,233), `unit` (61), `reference_range` (431), `result_flag` (431) |
| `prescriptions.csv` | 412 | 11 | `prescription_id` | 0 | 0 | 0 | None |
| `insurance_members.csv` | 15 | 7 | `insurance_member_id` | 0 | 0 | 0 | None |
| `insurance_policies.csv` | 49 | 8 | `policy_id` | 0 | 0 | 0 | None |
| `insurance_claims.csv` | 16 | 19 | `claim_id` | 0 | 0 | 0 | `admission_date` (12), `discharge_date` (12), `settlement_date` (4) |

All observed row counts match `documentation/README.md` and `reports/validation_report.xlsx` exactly.

---

## 3. Schema Summary

### Column Definitions & Observed Types

1. **`patients.csv`** (11 cols): `patient_id` (`^HP\d{5}$`), `insurance_member_id` (`^IM\d{5}$`, nullable), `patient_name`, `date_of_birth` (DATE, `1946-03-09`..`1977-10-23`), `gender` (`Male`: 13, `Female`: 7), `phone_number` (10-digit strings all starting with `0`), `address`, `blood_group` (`O+`: 8, `A+`: 5, `B+`: 5, `AB+`: 1, `O-`: 1), `registration_date` (DATE, `2024-03-09`..`2025-08-29`), `insurance_provider` (nullable), `policy_number` (nullable FK -> `insurance_policies.policy_id`).
2. **`encounters.csv`** (9 cols): `encounter_id` (`^ENC\d{5}$`), `patient_id`, `encounter_date` (TIMESTAMP, `2025-04-01 08:53:00`..`2026-11-29 09:41:00`), `encounter_type` (`OP`: 148, `Emergency`: 6, `IP`: 2), `department`, `doctor_id`, `visit_reason`, `clinical_notes`, `discharge_date` (TIMESTAMP, 8 non-null: 2 `IP` + 6 `Emergency`, `2025-08-07 11:32:00`..`2026-06-23 17:55:00`).
3. **`diagnoses.csv`** (11 cols): `diagnosis_id` (`^DX\d{5}$`), `patient_id`, `encounter_id`, `diagnosis_code`, `diagnosis_name`, `diagnosis_status` (`Confirmed`, `Suspected`, `Ruled Out`), `diagnosis_date` (DATE, `2025-04-01`..`2026-11-28`), `ckd_stage` (`G2`: 5, `G3a`: 7, `G3b`: 11, `G4`: 4, NULL: 37), `diabetes_type` (`Type 2`: 7, NULL: 57), `source_type`, `notes`.
4. **`vitals.csv`** (13 cols): `vital_id` (`^VIT\d{5}$`), `patient_id`, `encounter_id`, `measured_at` (TIMESTAMP, `2025-04-01 08:59:00`..`2026-11-29 09:48:00`), `systolic_bp` (`104`..`169` mmHg), `diastolic_bp` (`52`..`123` mmHg), `heart_rate` (`60`..`102` bpm), `respiratory_rate` (`12.0`..`20.0`, 15 NULL), `temperature` (`36.0`..`38.3` °C, 6 NULL), `spo2` (`95.0`..`100.0` %, 7 NULL), `height_cm` (`150.4`..`178.1`), `weight_kg` (`46.8`..`105.1`, 5 NULL), `bmi` (`18.3`..`35.0`, 5 NULL).
5. **`lab_reports.csv`** (12 cols): `lab_report_id` (`^LABR\d{5}$`), `patient_id`, `encounter_id` (6 NULL), `lab_order_id`, `sample_id`, `laboratory_name`, `referring_doctor`, `specimen_type` (`Blood`: 174, `Spot urine`: 110), `collection_datetime` (`2025-04-01 09:50:00`..`2026-11-29 10:34:00`), `received_datetime` (`2025-04-01 10:08:00`..`2026-11-29 12:22:00`), `report_datetime` (`2025-04-01 16:37:00`..`2026-11-29 17:43:00`), `report_status` (`Final`: 284).
6. **`lab_results.csv`** (10 cols): `result_id` (`^RES\d{6}$`), `lab_report_id`, `test_code` (127 literal `'NA'` rows), `test_name`, `result_value` (DECIMAL, 2,233 populated / 61 NULL), `result_text` (61 populated / 2,233 NULL), `unit` (61 NULL for `UPROT_DS`), `reference_range` (431 NULL), `result_flag` (`Normal`/`High`/`Low`, 431 NULL), `test_method`.
7. **`prescriptions.csv`** (11 cols): `prescription_id` (`^RX\d{6}$`), `patient_id`, `encounter_id`, `prescription_date` (DATE, `2025-04-01`..`2026-11-28`), `doctor_id`, `medication_name`, `dosage`, `frequency`, `route` (`Oral`: 412), `duration`, `medication_status` (`Completed`: 358, `Active`: 53, `Discontinued`: 1).
8. **`insurance_members.csv`** (7 cols): `insurance_member_id` (`^IM\d{5}$`), `customer_name`, `date_of_birth` (DATE, `1946-03-09`..`1974-07-03`), `gender`, `phone_number`, `enrollment_date` (DATE, `2022-07-08`..`2025-03-12`), `pre_existing_disease_disclosure`.
9. **`insurance_policies.csv`** (8 cols): `policy_id` (`^POL\d{5}$`), `insurance_member_id`, `policy_type` (`Individual`: 29, `Family`: 14, `Group`: 6), `policy_start_date` (`2022-07-08`..`2026-11-17`), `policy_end_date` (`2023-07-07`..`2027-11-16`), `sum_insured` (INR, `300,000`..`1,500,000`), `premium_amount` (INR, `7,920`..`45,000`), `policy_status` (`Expired`: 35, `Active`: 13, `Cancelled`: 1).
10. **`insurance_claims.csv`** (19 cols): `claim_id` (`^CLM\d{5}$`), `insurance_member_id`, `policy_id`, `claim_submission_date` (`2025-10-07`..`2026-11-30`), `hospital_name`, `hospital_id`, `admission_date` (4 populated), `discharge_date` (4 populated), `claim_type` (`Cashless` / `Reimbursement`), `diagnosis_code`, `diagnosis_description`, `procedure_code`, `treatment_description`, `bill_amount` (`1,700`..`145,300` INR), `approved_amount` (`0.0`..`140,700.0`), `rejected_amount` (`0.0`..`4,600.0`), `claim_status` (`Settled`: 12, `Approved`: 3, `Rejected`: 1), `settlement_date` (12 populated), `supporting_document_reference`.

`reports/schema_comparison.xlsx` shows 100% column-name and column-order `MATCH` against the PDF schema across all 10 tables.

---

## 4. Relationship Findings

All foreign keys and cross-table invariants passed with **0 orphans** and **0 mismatches**:

- `patients.insurance_member_id -> insurance_members.insurance_member_id`: 15 non-null checked, 0 orphans (5 patients unlinked).
- `patients.policy_number -> insurance_policies.policy_id`: 15 non-null checked, 0 orphans; all 15 policies belong to the patient's linked `insurance_member_id`.
- `encounters.patient_id -> patients.patient_id`: 156/156 valid.
- `diagnoses` -> `patients` (64/64) and `encounters` (64/64): 0 `patient_id` mismatches against referenced encounters.
- `vitals` -> `patients` (156/156) and `encounters` (156/156): 1-to-1 with encounters (0 encounters without vitals, 0 encounters with >1 vital row), 0 `patient_id` mismatches.
- `lab_reports` -> `patients` (284/284) and `encounters` (278 non-null/278): 6 standalone lab reports have `encounter_id = NULL`; 0 `patient_id` mismatches on linked reports.
- `lab_results.lab_report_id -> lab_reports.lab_report_id`: 2,294/2,294 valid; every lab report has >=1 result (0 empty reports).
- `prescriptions` -> `patients` (412/412) and `encounters` (412/412): 0 `patient_id` mismatches.
- `insurance_policies.insurance_member_id -> insurance_members.insurance_member_id`: 49/49 valid (members hold 1–5 policies each).
- `insurance_claims` -> `insurance_members` (16/16) and `insurance_policies` (16/16): 0 cases where the claim's member differs from the policy owner.
- **Demographic parity (patients vs linked insurance_members):** 0 mismatches across `name`, `date_of_birth`, `gender`, and `phone_number`.
- **Cross-system linkage gap:** `insurance_claims` has no `encounter_id` foreign key, though its 4 inpatient/admission claims (`CLM00007`, `CLM00012`, `CLM00036`, `CLM00044`) match the dates of the 2 `IP` encounters (`ENC00332`, `ENC00405`) and 2 linked `Emergency` encounters (`ENC00097`, `ENC00124`).

---

## 5. Data Quality Findings

1. **Date & Timestamp Validity:** 0 unparseable dates/timestamps across all 18 date/datetime columns in all 10 tables.
2. **Chronological Consistency (0 violations found):**
   - `encounters.encounter_date >= patients.registration_date` (0 violations).
   - `encounters.discharge_date >= encounters.encounter_date` (0 violations).
   - `vitals.measured_at >= encounter_date` and same calendar date (0 violations).
   - `diagnoses.diagnosis_date` and `prescriptions.prescription_date` match their `encounter_date` calendar date (0 violations).
   - `lab_reports`: `collection_datetime <= received_datetime <= report_datetime` (0 violations), `collection_datetime >= registration_date` (0 violations), and `collection_datetime >= encounter_date` when linked (0 violations).
   - `insurance_policies`: `policy_start_date <= policy_end_date` and `policy_start_date >= enrollment_date` (0 violations).
   - `insurance_claims`: `admission_date <= discharge_date <= claim_submission_date` and `claim_submission_date <= settlement_date` (0 violations).
3. **Clinical & Arithmetic Checks:**
   - Vitals: 0 rows with `systolic_bp <= diastolic_bp`; 0 rows with `|bmi - weight_kg / (height_cm/100)^2| > 0.1`.
   - Lab results: `result_value` and `result_text` are strictly mutually exclusive (0 both-populated, 0 both-null); 0 non-numeric `result_value`; 0 mismatches between `result_flag` and `reference_range` on the 1,863 rows with both populated.
   - Insurance claims: 0 rows where `approved_amount + rejected_amount != bill_amount` across all 16 adjudicated claims (`Settled`: 12, `Approved`: 3, `Rejected`: 1).
4. **Notable Nuances & Subtleties:**
   - **Literal `'NA'` string:** 127 rows in `lab_results.csv` have `test_code = 'NA'` (Sodium).
   - **Leading-zero phone numbers:** All 20 `patients.phone_number` (and linked `insurance_members.phone_number`) values are 10-digit strings beginning with `'0'`; numeric parsing strips the leading zero.
   - **Emergency `discharge_date`:** All 6 `Emergency` encounters carry a `discharge_date` in addition to the 2 `IP` encounters, whereas `data_dictionary.xlsx` notes `discharge_date` as *"required for completed inpatient stay"*.
   - **Non-monotonic CKD stage coding in `diagnoses.csv`:** Some patients have fluctuating documented `ckd_stage` strings across encounters (`HP00013`: `G2 -> G3a -> G2`; `HP00039`: `G3a -> G2`; `HP00043`: `G3b -> G3a`; `HP00045`: `G3b -> G4 -> G3b`; `HP00054`: `G3b -> G3a`).
   - **Confirmed vs Suspected/Ruled Out:** `HP00037` has `N18.9` (`Suspected` then `Ruled Out`, 0 confirmed CKD diagnoses). `HP00040` and `HP00048` have 0 diagnosis rows and 0 prescription rows.
   - **Discrepancy note vs full source:** `reports/validation_report.xlsx` notes 0 ERROR/WARNING rule failures in this 20-patient subset (the full 60-patient source had 1 flag/range disagreement `RES005434` and 4 empty `Pending` lab reports `LABR00657`, `LABR00658`, `LABR00790`, `LABR00791`, none of which are in this subset).

---

## 6. Kidney-Related Laboratory Field Analysis

`lab_results.csv` contains **2,294** rows spanning **23** distinct analytes (`284` `lab_reports`: `174` Blood, `110` Spot urine; all `Final`).

| `test_code` | `test_name` | Rows | Unit | Observed Range / Values | Reference Range(s) | Notes |
| --- | --- | ---: | --- | --- | --- | --- |
| `EGFR` | eGFR | 134 | `mL/min/1.73 m2` | `22.7` – `101.4` | `>=90` | CKD-EPI 2021 (synthetic); unit has space before `m2` |
| `CREAT` | Serum Creatinine | 134 | `mg/dL` | `0.86` – `3.18` | `0.6-1.1` (F, 49) / `0.7-1.3` (M, 85) | Sex-stratified range |
| `UACR` | Albumin-to-Creatinine Ratio | 110 | `mg/g` | `4.3` – `1527.0` | `<30` | Urine chemistry |
| `UALB` | Urine Albumin | 110 | `mg/L` | `2.93` – `1824.79` | `NULL` | No reference range / flag |
| `UCREAT` | Urine Creatinine | 110 | `mg/dL` | `46.5` – `219.2` | `NULL` | No reference range / flag |
| `UPROT` | Urine Protein | 110 | `mg/dL` | `1.6` – `399.1` | `NULL` | No reference range / flag |
| `UPROT_DS` | Urine Protein (Dipstick) | 61 | `NULL` | `1+` (27), `Trace` (17), `Negative` (8), `2+` (6), `3+` (3) | `NULL` | Text-only (`result_value` is `NULL`) |
| `BUN` | Blood Urea Nitrogen | 128 | `mg/dL` | `7.8` – `35.0` | `7-20` | — |
| `UREA` | Blood Urea | 128 | `mg/dL` | `16.7` – `74.9` | `15-40` | — |
| `NA` | Sodium | 127 | `mmol/L` | `132.0` – `147.0` | `135-145` | Literal `'NA'` string code |
| `K` | Potassium | 127 | `mmol/L` | `3.5` – `5.3` | `3.5-5.1` | — |
| `CL` | Chloride | 127 | `mmol/L` | `95.0` – `108.0` | `98-107` | — |
| `HCO3` | Bicarbonate | 127 | `mmol/L` | `21.0` – `30.0` | `22-29` | — |
| `PHOS` | Phosphorus | 106 | `mg/dL` | `2.7` – `4.6` | `2.5-4.5` | — |
| `CA` | Calcium (Total) | 93 | `mg/dL` | `8.5` – `10.2` | `8.5-10.5` | — |
| `ALB` | Serum Albumin | 87 | `g/dL` | `3.6` – `4.5` | `3.5-5.0` | — |
| `URIC` | Uric Acid | 95 | `mg/dL` | `2.6` – `8.6` | `2.6-6.0` (F, 35) / `3.5-7.2` (M, 60) | Sex-stratified range |
| `UPH` | Urine pH | 110 | `pH` | `5.0` – `7.3` | `4.5-8.0` | — |
| `USG` | Urine Specific Gravity | 110 | `ratio` | `1.004` – `1.028` | `1.005-1.030` | — |
| `HBA1C` | HbA1c | 40 | `%` | `4.8` – `10.8` | `<5.7` | Glycemic panel |
| `FBS` | Fasting Blood Glucose | 40 | `mg/dL` | `60.0` – `193.0` | `70-99` | Glycemic panel |
| `PPBS` | Postprandial Blood Glucose | 40 | `mg/dL` | `82.0` – `254.0` | `<140` | Glycemic panel |
| `EAG` | Estimated Average Glucose | 40 | `mg/dL` | `91.1` – `263.3` | `NULL` | Calculated from HbA1c |

**Unit String Discrepancy:** Source `lab_results.csv` stores `'mL/min/1.73 m2'`, the schema PDF uses `'mL/min/1.73 m²'`, and existing synthetic Kafka demo events (`src/predictmed/kafka/producer.py`, `tests/test_lab_event.py`) used `'mL/min/1.73m2'`. Both spaces and superscript `²` must be normalized during comparison while preserving the original string.

---

## 7. Patient Selection Verification

- `reports/selected_patient_ids.csv` (20 rows), `reports/selected_patient_ids.txt` (20 lines), and `data/patients.csv` (20 rows) contain the exact same **20 unique patient IDs**: `HP00007`, `HP00011`, `HP00013`, `HP00016`, `HP00018`, `HP00020`, `HP00022`, `HP00028`, `HP00029`, `HP00035`, `HP00037`, `HP00038`, `HP00039`, `HP00040`, `HP00041`, `HP00043`, `HP00044`, `HP00045`, `HP00048`, `HP00054`.
- `insurance_member_id` links in `selected_patient_ids.csv` match `patients.csv` 100% (15 linked, 5 unlinked: `HP00018`, `HP00022`, `HP00038`, `HP00043`, `HP00048`).
- **Selected patient coverage per table:**
  - `patients.csv`: 20 / 20
  - `encounters.csv`: 20 / 20 (5–11 encounters/patient)
  - `vitals.csv`: 20 / 20 (5–11 vitals/patient)
  - `lab_reports.csv`: 20 / 20 (7–24 reports/patient; 4–10 distinct lab collection dates; span 267–587 days)
  - `lab_results.csv`: 20 / 20 (64–171 results/patient)
  - `diagnoses.csv`: 18 / 20 (`HP00040`, `HP00048` have 0 diagnosis rows)
  - `prescriptions.csv`: 18 / 20 (`HP00040`, `HP00048` have 0 prescription rows)
  - `insurance_members.csv`: 15 / 20 linked patients
  - `insurance_policies.csv`: 15 / 20 linked patients (1–5 policies/member)
  - `insurance_claims.csv`: 7 / 20 linked patients (`HP00011`, `HP00013`, `HP00016`, `HP00035`, `HP00037`, `HP00044`, `HP00054`)

---

## 8. Known Limitations

1. **Small synthetic cohort (`n=20`):** Software-test subset from a 60-patient synthetic v1 dataset; not representative of real clinical epidemiology.
2. **Short longitudinal horizon:** Lab collection spans range from 267 to 587 days (~9 to ~19 months), with 4–10 lab dates per patient.
3. **No ground-truth deterioration label:** `observed_egfr_pattern` in `patient_selection_summary.xlsx` is a retrospective descriptive summary across the whole timeline, not a supervised target or clinical outcome.
4. **Missing clinical scenarios:** No Type 1 diabetes, no patients with <4 lab dates, all prescriptions use `Oral` route, and few inpatient stays (`2` `IP`, `6` `Emergency`).
5. **Simplified coding & adjudication:** Diagnoses only include `E11.9`, `I10`, and `N18.*`; insurance claims have no copay/deductible (`approved + rejected == bill`) and no explicit `currency` column (INR by convention).

---

## 9. Recommendations for the Longitudinal Patient Timeline Engine

1. **Strict CSV/ID Loading:** Always read source CSVs with `dtype=str, keep_default_na=False, na_values=[""]` to protect `'NA'` (Sodium) and leading-zero phone/ID strings.
2. **Preserve Missingness & Null Semantics:** Never impute missing vitals, missing `reference_range`, or missing diagnoses/prescriptions (`HP00040`, `HP00048`) as normal.
3. **Support Standalone Lab Reports:** Use `LEFT JOIN` (not `INNER JOIN`) when linking `lab_reports` to `encounters`, since 6 reports have `encounter_id = NULL`; anchor timeline ordering on `collection_datetime` (while tracking `report_datetime` separately to avoid future-knowledge leakage).
4. **Separate Qualitative vs Quantitative Lab Results:** Handle both `result_value` (numeric) and `result_text` (`UPROT_DS` dipstick grades) explicitly without forcing `UPROT_DS` into float.
5. **Unit & Flag Normalization:** Normalize whitespace/superscript differences (e.g., `mL/min/1.73 m2` vs `mL/min/1.73m2` vs `mL/min/1.73 m²`) in comparison views while keeping original strings intact.
6. **Multi-Point Trajectory Over Single Values:** Never classify CKD or deterioration from a single eGFR value; respect `diagnosis_status` (`Confirmed` vs `Suspected` vs `Ruled Out`) and allow non-monotonic stage transitions in historical views.
7. **Temporal Leakage Guardrails:** Never feed `patient_selection_summary.xlsx` descriptive pattern labels or post-index `report_datetime`/claims/diagnoses into retrospective feature windows.

---

## 10. Unresolved Questions Requiring Human Review

1. **Population Confirmation:** Confirm that the 60-patient v1 dataset (from which these 20 patients were extracted) is the intended canonical source rather than `raw_source_copy/` (an older 20-patient set in `files.zip`).
2. **Deterioration Label, Index Date & Horizon Definition:** Confirm the formal clinical/operational definition of CKD deterioration (e.g., eGFR decline slope/percentage threshold, confirmed KDIGO stage progression, sustained drop over >=2 measurements >=90 days apart), index date selection, and prediction horizon before building supervised features.
3. **Full-Source Inherited Issues:** Confirm expected handling before any 60-patient run for `RES005434` (flag/range disagreement in full source) and the 4 `Pending` lab reports with 0 results (`LABR00657`, `LABR00658`, `LABR00790`, `LABR00791`).
4. **eGFR Unit Canonicalization:** Confirm whether downstream Kafka/Iceberg schemas should standardize on `'mL/min/1.73 m2'` (matching source CSVs) or accept `'mL/min/1.73m2'` / `'mL/min/1.73 m²'` via unit normalization.
5. **Insurance Claim-to-Encounter Linking:** Confirm whether claims should remain patient-level (`insurance_member_id`) timeline events or be heuristically matched to `IP`/`Emergency` encounters by date.
6. **Emergency `discharge_date` Rule:** Confirm whether `discharge_date` on `Emergency` encounters is expected alongside `IP` stays.

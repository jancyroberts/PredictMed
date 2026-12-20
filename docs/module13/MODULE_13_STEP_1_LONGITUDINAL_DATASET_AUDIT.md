# PredictMed — Module 13, Step 13.1: Longitudinal eGFR Dataset Audit

> [!IMPORTANT]
> **Audit Scope & Integrity Policy:** Read-only feasibility audit against `PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1`. Zero models were trained, zero CSV/Parquet files were altered, zero measurements were fabricated, and locked `test` split records (`n = 1,500` patients) were strictly excluded from all horizon feasibility and baseline error analyses (`train` + `validation` non-test cohort `n = 8,500` patients).
>
> **Status:** `SYNTHETIC_DATA_VALIDATION_ONLY` | `NOT_CLINICALLY_VALIDATED` | `NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. Dataset Sources Inspected

All longitudinal eGFR analyses were anchored directly to canonical source tables (never existing binary deterioration labels or supplied pre-joined feature files as targets):

- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Hospital/patients.csv` (`10,000` unique patients)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Hospital/lab_results.csv` (`3,793,908` rows; `110,955` rows with `test_code == "EGFR"`)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Hospital/lab_reports.csv` (`447,795` reports providing `collection_datetime`, `report_datetime`, `patient_id`, `encounter_id`)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Hospital/encounters.csv` (`138,134` encounters distinguishing `Outpatient` vs `Inpatient`)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Hospital/diagnoses.csv` (`56,831` diagnosis rows identifying acute `N17.9` AKI episode windows and `N18.6` dialysis initiation)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/ML_Dataset/patient_split_assignments.csv` (`train = 7,000`, `validation = 1,500`, `test = 1,500`)
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/ML_Dataset/prediction_examples.csv`
- `data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1/Documentation/README.md` & `clinical_assumptions_and_references.md`
- Existing feature pipeline: `src/predictmed/features/v1_1_pipeline.py` & `src/predictmed/features/trends.py`

Supporting CSV tables generated alongside this audit:
- `docs/module13/module13_1_horizon_feasibility_summary.csv`
- `docs/module13/module13_1_stage_coverage_bias.csv`

---

## 2. Unique Patient Counts (Full Canonical v1.1 Cohort)

| Cohort Subset | Unique Patients | Percentage of 10,000 |
|---|---:|---:|
| Total patients in `Hospital/patients.csv` | `10,000` | `100.00%` |
| Patients with `≥ 1` valid numeric eGFR | `10,000` | `100.00%` |
| Patients with `≥ 2` valid numeric eGFR (`All` / `Outpatient`) | `10,000` / `10,000` | `100.00%` / `100.00%` |
| Patients with `≥ 3` valid numeric eGFR (`All` / `Outpatient`) | `9,985` / `9,985` | `99.85%` / `99.85%` |
| Patients with `≥ 4` valid numeric eGFR (`All` / `Outpatient`) | `9,721` / `9,721` | `97.21%` / `97.21%` |
| Patients with `≥ 5` valid numeric eGFR (`All` / `Outpatient`) | `9,314` / `9,312` | `93.14%` / `93.12%` |
| Patients with AKI diagnosis (`N17.9`) | `692` | `6.92%` |
| Patients initiating maintenance dialysis (`N18.6`) | `1,295` | `12.95%` |

---

## 3. eGFR Observation Distribution

- **Total `test_code == "EGFR"` rows:** `110,955` (`108,873` `Outpatient`, `2,082` `Inpatient`)
- **Per-patient observation counts (All valid eGFR):**
  - Min: `2` | p25: `7.0` | **Median: `10.0`** | Mean: `11.10` | p75: `14.0` | Max: `44`
- **Per-patient observation counts (Outpatient-only valid eGFR):**
  - Min: `2` | p25: `7.0` | **Median: `9.0`** | Mean: `10.89` | p75: `14.0` | Max: `44`
- **Observed eGFR value distribution:**
  - Min: `4.7` | p5: `7.6` | p25: `13.95` | **Median: `33.8`** | Mean: `41.76` | p75: `63.5` | p95: `101.3` | Max: `132.2` `mL/min/1.73m2`

---

## 4. Follow-Up Duration

Across all `10,000` patients (`100%` have `≥ 2` valid eGFR observations):
- **Overall dataset calendar coverage:** `2019-01-01 07:25:00` to `2026-06-29 08:33:00`
- **Patient follow-up span (`max(collection_datetime) - min(collection_datetime)`):**
  - Min: `89.89 days`
  - p25: `976.14 days` (`~2.67 years`)
  - **Median: `1,207.93 days` (`~3.31 years`)**
  - Mean: `1,152.77 days` (`~3.16 years`)
  - p75: `1,386.33 days` (`~3.80 years`)
  - Max: `1,808.97 days` (`~4.95 years`)

---

## 5. Measurement Interval Analysis

Across consecutive inter-observation gaps (`Δt` in days):

| Metric | All Valid eGFR (`n = 100,955` gaps) | Outpatient Valid eGFR (`n = 98,873` gaps) |
|---|---:|---:|
| Minimum | `0.85 days` | `7.89 days` |
| 5th percentile | `35.00 days` | `37.89 days` |
| 25th percentile | `55.85 days` | `57.07 days` |
| **Median** | **`94.95 days`** | **`96.98 days`** |
| Mean | `114.19 days` | `116.59 days` |
| 75th percentile | `155.13 days` | `156.98 days` |
| 95th percentile | `259.92 days` | `261.97 days` |
| Maximum | `695.02 days` | `695.02 days` |
| Share `≤ 35 days` | `4.99%` | **`3.38%`** |
| Share `36 – 90 days` | `40.36%` | `40.53%` |
| Share `91 – 180 days` | `39.34%` | `40.31%` |
| Share `> 180 days` | `15.31%` | `15.77%` |

This aligns directly with the documented simulator cadence (`clinical_assumptions_and_references.md`): ~6 months for G1–G2, 3–4 months for G3b–G4, `< 2` months for G5, and ~9–10 months for controls.

---

## 6. Data Quality Findings

| Check | Result | Detail |
|---|---|---|
| Missing numeric `result_value` | `0` (`0.00%`) | All `110,955` `EGFR` rows carry finite floats |
| Qualitative text on `EGFR` | `0` | None present |
| Invalid `collection_datetime` / `report_datetime` | `0` / `0` | `100%` valid ISO timestamps (`2–25h` report lag) |
| Implausible values (`<= 0` or `> 200`) | `0` | Strictly `[4.7, 132.2]` `mL/min/1.73m2` |
| Unit mismatches | `0` | `100%` uniform `'mL/min/1.73m2'` |
| Duplicate `(patient_id, collection_datetime)` | `0` | Zero duplicate collection timestamps |
| Out-of-order CSV records per patient | `0` patients | Chronologically monotonic in source CSV |
| Non-outpatient (acute) eGFR rows | `2,082` (`1.88%`) | Must be excluded from chronic baseline & forecast targets |
| Dialysis censoring | `1,295` patients | Per dataset rule, zero valid eGFR values are reported after maintenance dialysis initiation (`N18.6`) |

---

## 7. eGFR Trend & Fluctuation Patterns

Across `100,955` consecutive eGFR transitions:
- `2,202` consecutive transitions have `|ΔeGFR| ≥ 15 mL/min/1.73m2`.
- `2,670` transitions have `|pct_change| ≥ 30%`, and `2,428` are drops `≥ 25%`.
- `692` patients have documented `N17.9` AKI episode windows where transient drops reflect acute illness rather than chronic progression.
- Among `10,000` patients with `≥ 2` outpatient eGFR readings:
  - `4,571` patients (`45.71%`) exhibit `≥ 25%` net decline from first to last outpatient reading (**sustained decline candidates**).
  - `366` patients (`3.66%`) show a `≥ 25%` step drop followed by `≥ 20%` rebound from minimum (**transient dip / recovery pattern**), reinforcing why acute fluctuations must not be conflated with steady CKD decline or extrapolated uncritically.

---

## 8–10. Forecast Horizon Feasibility (Non-Test Cohort, `n = 8,500` Patients)

Feasibility was evaluated on strictly `split in ('train', 'validation')` (`95,346` eGFR rows; `93,425` eligible outpatient non-AKI rows), requiring `≥ 2` eligible historical outpatient eGFR observations spanning `≥ 60` days inside `[t0 - 365d, t0]` (`report_datetime <= t0`), pre-dialysis at `t0`, and finding the nearest future outpatient non-AKI eGFR inside `[t0 + H - tol, t0 + H + tol]`.

Two landmark-generation schemes were audited:
- **Strategy A — Existing `prediction_examples.csv` landmarks** (`42,536` candidate index times across `8,248` non-test patients)
- **Strategy B — All eligible outpatient eGFR visits `t0`** (`83,785` candidate visits across `8,469` non-test patients)

### Summary Feasibility Table (`±14 days` and `±30 days` tolerances)

| Horizon | Strategy | Tol (`±d`) | Usable Examples | Unique Patients | Non-Test Patient Coverage | Dialysis Censored Missed | Share `G1–G2` | Share `G4–G5` | Verdict |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| **30d** | Pred Examples | `7d` | `1,038` | `749` | **`8.81%`** | `85` | `1.25%` | **`97.40%`** | **Not Feasible** |
| **30d** | Pred Examples | `14d` | `2,731` | `1,583` | **`18.62%`** | `177` | `0.88%` | **`96.92%`** | **Not Feasible** |
| **30d** | Outpatient Visits | `14d` | `10,799` | `2,129` | **`25.05%`** | `812` | `0.31%` | **`98.44%`** | **Not Feasible (Severe Bias)** |
| **90d** | Pred Examples | `14d` | `10,155` | `3,915` | `46.06%` | `469` | `2.25%` | `73.27%` | **Conditionally Feasible (`G3a–G5`)** |
| **90d** | Outpatient Visits | `14d` | `27,873` | `4,379` | `51.52%` | `2,168` | `1.59%` | `79.21%` | **Feasible (G3a–G5 Rich)** |
| **90d** | Outpatient Visits | `30d` | `44,357` | `4,996` | `58.78%` | `2,102` | `1.43%` | `75.37%` | **Feasible** |
| **180d** | Pred Examples | `14d` | `10,117` | `5,134` | `60.40%` | `943` | `44.08%` | `42.72%` | **Strongly Feasible (Balanced)** |
| **180d** | Pred Examples | `30d` | `22,500` | `6,827` | **`80.32%`** | `918` | `40.53%` | `41.09%` | **Strongly Feasible (Balanced)** |
| **180d** | Outpatient Visits | `14d` | `21,298` | `5,992` | **`70.49%`** | `4,250` | `26.26%` | `60.32%` | **Strongly Feasible** |
| **180d** | Outpatient Visits | `30d` | `46,652` | `7,238` | **`85.15%`** | `4,129` | `24.44%` | `58.02%` | **Strongly Feasible** |

### Horizon-by-Horizon Assessment
- **30-Day Horizon (Section 8) — NOT FEASIBLE FOR GENERAL COHORT:**
  - `96.6%` of consecutive outpatient intervals exceed `35` days. Consequently, only `8.81%` (`±7d`) to `25.05%` (`±14d` visit landmarks) of patients have a valid 30-day target, and **`96.9%–98.4%` of covered rows belong to `G4–G5` (`< 30`)**. The `< 1%` `G1–G2` subset that gets retested at ~30 days exhibits extreme persistence MAE (`20.94–24.66`) because early-stage patients are only retested that quickly during acute deterioration spikes (classic indication/surveillance bias). Tight tolerances fail sample size; `±30d` spans `[0d, 60d]` and ceases to be a 30-day forecast.
- **90-Day Horizon (Section 9) — FEASIBLE WITH EXPLICIT STAGE-COVERAGE SCOPING:**
  - Captures `27,873` (`±14d`) to `44,357` (`±30d`) usable visit-level transitions (`4,379–4,996` patients, `51.5%–58.8%` of non-test cohort) and `10,155–16,716` `prediction_examples` pairs. Coverage is concentrated in `G3a–G5` (`~98%` of pairs; only `1.6%–2.3%` `G1–G2`), matching clinical follow-up practice where mild `G1–G2` CKD is tested semiannually rather than quarterly.
- **180-Day Horizon (Section 10) — HIGHLY FEASIBLE ACROSS ALL CKD STAGES:**
  - Matches both semiannual `G1–G2` visits and quarterly `G3–G5` monitoring, reaching `60.4%–85.2%` patient coverage (`10,117–46,652` examples) with broad representation across `G1–G2` (`24%–44%`), `G3a–G3b` (`13%–18%`), and `G4–G5` (`41%–60%`).

---

## 11. Analytical Baselines & Target-Generation Recommendations (Step 5)

Non-ML analytical comparisons (`Outpatient_Visit_Landmarks`, `±14d` and `±30d`):

| Horizon (`±Tol`) | Baseline Band | Persistence MAE | Linear Extrap MAE | Key Insight |
|---|---|---:|---:|---|
| `90d (±14d)` | Overall | `1.760` | **`1.502`** | Linear trend improves overall RMSE (`2.657` vs `2.759`) and beats persistence in all bands |
| `90d (±14d)` | `G1–G2 (≥60)` | `7.831` | **`6.195`** | Moderate gain over persistence |
| `90d (±14d)` | `G3a–G3b (30–59)` | `3.130` | **`2.746`** | Consistent trend signal |
| `90d (±14d)` | `G4–G5 (<30)` | `1.306` | **`1.106`** | Low variance & predictable steady decline |
| `180d (±14d)` | Overall | `3.495` | **`3.302`** | Slight MAE win, but overall RMSE degrades (`5.484` vs `5.154`) |
| `180d (±14d)` | **`G1–G2 (≥60)`** | **`4.620`** | `5.649` | **Unregularized OLS overshoots by `+1.03` MAE on short noisy `G1–G2` histories!** |
| `180d (±14d)` | `G3a–G3b (30–59)` | `6.370` | **`5.249`** | Clear improvement (`-1.12` MAE) |
| `180d (±14d)` | `G4–G5 (<30)` | `2.366` | **`1.847`** | Strong trend predictability |

### Target-Generation Recommendations
1. **Primary Forecasting Horizons:** Build Module 13 models for **90 days** (`±14d` primary, `±21d` sensitivity check) and **180 days** (`±14d` / `±30d`), and **defer/exclude 30-day cohort forecasting** (report infeasibility honestly rather than fitting an indication-biased model).
2. **Use `Outpatient_Visit_Landmarks` (with patient-clustered splits matching `patient_split_assignments.csv`):** Yields `2.7x` more longitudinal `(t0, y)` training pairs (`27,873` at `90d ±14d`; `21,298`–`46,652` at `180d`) than fixed `prediction_examples` landmarks while maintaining strict patient-grouped splitting (`train` / `validation` / locked `test`).
3. **Chronic Outpatient Targets Only:** Filter targets to `encounter_type == "Outpatient"` outside any `N17.9` AKI episode window so transient inpatient AKI dips do not corrupt future eGFR regression targets.
4. **Target Formulation — Forecast `ΔeGFR` + Offset Conditioning (`Δt_actual`):** Because targets fall in `[H - tol, H + tol]` (`median offset ~6.3–15.1d`), include actual elapsed horizon `target_delta_days = (y_collection_dt - t0).days` only for evaluation/horizon-conditioned inference (`target_delta_days = 90` or `180` at prediction time — never leaking actual future visit timing into `t0` inputs!) or predict bounded `ΔeGFR = eGFR(t_future) - eGFR(t0)` normalized or combined with `eGFR(t0)` and evaluate error back in native eGFR space (`mL/min/1.73 m²`).
5. **Required Baselines for Module 13.2:** Benchmark regularized regression (`Ridge` / `ElasticNet`) and tree models against BOTH:
   - Last-observation persistence (`y_hat = eGFR(t0)`)
   - Linear trend extrapolation (`y_hat = clip(eGFR(t0) + slope * H / 365.25)`)
   reporting stratified MAE/RMSE by baseline band (`G1–G2`, `G3a–G3b`, `G4–G5`) so `G1–G2` overshoot improvements over raw OLS are explicitly verified.

---

## 12. Potential Leakage Risks

1. **Future Diagnosis / AKI / Dialysis Leakage:** Do not use `N18.6` dialysis initiation dates or future `N17.9` AKI episodes occurring after `t0` as features, nor exclude patients from evaluation solely because they started dialysis after `t0` without explicitly reporting dialysis-censoring rates (`469–2,168` at 90d; `918–4,250` at 180d).
2. **Future Encounter Frequency / `target_delta_days` Leakage:** Knowing the exact number of days until the next future visit (`t_future - t0`) leaks illness severity at prediction time; at inference time, any horizon feature must be fixed strictly to nominal `H` (`90` or `180`).
3. **Report-Time Delay Leakage:** All historical predictor labs must satisfy `report_datetime <= t0`, whereas the target `y` is indexed by `collection_datetime` in `(t0, t0 + H + tol]`.
4. **Cross-Index Patient Leakage:** Using multiple visit landmarks per patient requires strict patient-level splitting (`patient_split_assignments.csv`) and `GroupKFold` / `StratifiedGroupKFold` CV so the same patient never appears in both training and validation.
5. **Test Partition Preservation:** The `1,500` `test` patients in `patient_split_assignments.csv` were untouched in this audit and must remain untouched until single-shot final evaluation in Module 13.

---

## 13. Recommended Forecasting Strategy

1. **Step 13.2 — Leak-Free Longitudinal Regression Dataset Preparation:** Construct patient-disjoint `train` (`7,000` patients), `validation` (`1,500`), and locked `test` (`1,500`) Parquet datasets for **90-day (`±14d`)** and **180-day (`±21d` / `±30d`)** horizons using `Outpatient_Visit_Landmarks`, preserving baseline `eGFR(t0)`, point-in-time slopes/UACR/vitals/labs/medications, and dialysis censoring metadata.
2. **Step 13.3 — Model Training & Stratified Evaluation:** Compare:
   - Persistence baseline
   - Unregularized linear extrapolation
   - `Ridge` / `HuberRegressor` (`ΔeGFR` + regularized linear trend shrinkage)
   - Gradient-boosted regression (`XGBoost` / `LightGBM` / `HistGradientBoosting` with quantile/interval uncertainty or conformal prediction intervals so clinicians/reviewers see prediction uncertainty rather than bare point estimates!)
3. **Step 13.4 — Dashboard Integration (Module 13 UI):** Display predicted 90-day and 180-day **eGFR point forecast + uncertainty band** cleanly separated from Module 11's **outcome probability** cards, continuing to note `SYNTHETIC_DATA_VALIDATION_ONLY`.

---

## 14. Limitations

- Dataset v1.1 is rule-based synthetic data (`seed = 20261214`); follow-up intervals and disease progression dynamics follow simulator rules rather than real clinical EHR populations.
- Maintenance dialysis stops eGFR measurement cleanly (`1,295` patients), meaning long-horizon eGFR targets exclude the highest-severity rapid progressors who transition to dialysis before `t0 + 90d` or `t0 + 180d` (survivorship / informative censoring bias must be documented alongside regression metrics).
- `90d` forecasting lacks dense `G1–G2` coverage (`~1.6%–2.3%` of targets), and `30d` forecasting is infeasible across the cohort (`~97%–98%` severe `G4–G5` selection bias).
- No forecasting models were trained in Step 13.1.

---

## Commands Executed (Read-Only)
1. Raw eGFR, patient, interval, quality & clinical pattern audit (`Hospital/patients.csv`, `encounters.csv`, `lab_reports.csv`, `lab_results.csv`, `diagnoses.csv`): `.venv/bin/python` inspection script (`task-1795`, `17s`, exit code `0`).
2. Non-test (`n = 8,500`) horizon feasibility, tolerance sensitivity, dialysis censoring, and baseline persistence vs linear trend error analysis (`task-1800`, `61s`, exit code `0`), emitting `docs/module13/module13_1_horizon_feasibility_summary.csv` and `docs/module13/module13_1_stage_coverage_bias.csv`.

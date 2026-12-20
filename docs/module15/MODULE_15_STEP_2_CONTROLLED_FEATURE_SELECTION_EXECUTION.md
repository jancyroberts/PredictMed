# PredictMed — Module 15, Step 2: Controlled End-to-End Feature Selection Execution and Validation

**Module:** Module 15.2 — Controlled End-to-End Feature Selection Execution and Validation  
**Date Executed:** 2026-12-18  
**Project Root:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Dataset Scope:** Approved synthetic Dataset v1.1 (`train.parquet` and `validation.parquet` partitions only)  
**MLflow Tracking URI:** `http://127.0.0.1:5000` (`predictmed-mlflow`)  
**MLflow Experiment:** `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`)

---

## 1. Executive Summary

Both bounded controlled workflows of the Module 15.1 `FeatureSelectionAgent` completed successfully against the approved synthetic Dataset v1.1 training and validation splits, with full Module 14.5 MLflow tracking enabled (`mlflow_degraded_reason: null`):

- **Workflow A (Module 11, 180-day CKD deterioration classification, `xgboost`, 55-feature contract):**
  - Evaluated all 6 candidate subsets across `24,785` training rows (`6,756` patients) and `5,062` validation rows (`1,439` patients) using 5-fold `StratifiedGroupKFold` grouped by `patient_id`.
  - Top-ranked candidate: **`cand_05_model_importance`** (`19/55` features, composite score `0.841840`), achieving **validation PR-AUC `0.815182`** and **CV PR-AUC `0.802725`** versus the complete 55-feature baseline `cand_01_baseline_full` (validation PR-AUC `0.811750`, CV PR-AUC `0.797887`) — a **+0.003432 validation PR-AUC improvement** with 36 fewer features (`65.5%` reduction), alongside slightly higher validation Brier score (`0.064908` vs `0.064149`) and ECE (`0.086349` vs `0.085435`).
- **Workflow B (Module 13, 180-day longitudinal eGFR regression, `hist_gradient_boosting`, 67-feature contract):**
  - Evaluated all 6 candidate subsets across `17,465` training rows (`4,910` patients) and `3,610` validation rows (`1,051` patients) using 5-fold `GroupKFold` grouped by `patient_id`.
  - Top-ranked candidate by composite score: **`cand_04_redundancy_reduction`** (`52/67` features, composite score `0.757745`), achieving **validation patient-balanced MAE `2.7921`** and **CV patient-balanced MAE `2.7735`** versus the complete 67-feature baseline `cand_01_baseline_full` (rank #2, composite score `0.747346`, validation patient-balanced MAE `2.7615`, CV patient-balanced MAE `2.7678`). In pure validation accuracy terms, `cand_01_baseline_full` kept a slight edge (`-0.0306` lower MAE), whereas `cand_04_redundancy_reduction` removed 15 highly collinear (`|r| > 0.90`) features (`22.4%` reduction) with minimal error trade-off (`+0.0306` MAE).
- **Governance, Leakage & Frozen Artifact Integrity:**
  - Every candidate (`12/12`) passed all leakage checks (`passed=True`: index cutoff, zero patient overlap, zero locked-test access) and remains in **`VALIDATION_PENDING`** (`auto_promoted_to_serving=False`).
  - All 4 locked test partition SHA-256 checksums, all 20 pre/post disk integrity checks per workflow, and all 4 frozen MLflow registered models (`v1`) remained completely untouched.
  - Focused automated test suite (`tests/agents`, `tests/mlops/test_feature_selection_contract.py`, `tests/mlops/test_live_tracking.py`) passed: **`13 passed in 61.13s`**.

---

## 2. Execution Configuration & Partition Provenance

No locked `test.parquet` partition was read or referenced during analysis, candidate generation, cross-validation, surrogate importance ranking, or validation evaluation.

### 2.1 Approved Partitions & Contracts Used

| Property | Workflow A (Module 11 — Classification) | Workflow B (Module 13 — eGFR Forecasting) |
|---|---|---|
| **Workflow ID** | `m15_2_workflow_a_module11_180d` | `m15_2_workflow_b_module13_180d` |
| **Target Task & Horizon** | CKD deterioration classification (`180d`) | Longitudinal eGFR regression (`180d`) |
| **Model Family** | `xgboost` | `hist_gradient_boosting` |
| **Base Feature Contract** | 55 frozen features | 67 frozen causal features |
| **Base Feature Contract SHA-256** | `92136fb7ac9fcf7f52d3b98358bf766dab10268af309dbfb09d295778b384410` | `ad5b446032fced13d652a8d5df4dbffa5ff962fb0370ff1f734e34ed7a303ac1` |
| **CV Strategy** | `StratifiedGroupKFold(n_splits=5, group=patient_id)` | `GroupKFold(n_splits=5, group=patient_id)` |
| **Train Partition** | `data/processed/v1.1/ml_datasets/horizon_180d/train.parquet` (`24,785` rows, `6,756` patients, `3,273` positives) | `data/processed/v1.1/forecasting_datasets/horizon_180d/train.parquet` (`17,465` rows, `4,910` patients) |
| **Train SHA-256** | `54574acd0672d9430d1dcfcd1d98b016302d8f9e12cb1e14eeb4afaae62b9e39` | `dc65313b3c52e0b2a97d2d46ca563276e65cf72de2688563f015743aec101fdf` |
| **Validation Partition** | `data/processed/v1.1/ml_datasets/horizon_180d/validation.parquet` (`5,062` rows, `1,439` patients, `643` positives) | `data/processed/v1.1/forecasting_datasets/horizon_180d/validation.parquet` (`3,610` rows, `1,051` patients) |
| **Validation SHA-256** | `599a49abd42d211beae374e77c6fa91f791249d8786cf7dcd9a465fed55054be` | `da7d3660025c42ea3d5743c390bc94351d4c1cbfbe600f3cc925ccd139f62fb9` |
| **Split Manifest SHA-256** | `2364932a263cfc083943cd3e0313e357f63e605aa7955a438c0cde80ebe02f1e` | `4843d70ba1423ce5d983bb2fea16067ea3898805f76daff367bb873d547980a8` |
| **Patient Overlap (Train vs Val)** | `0` patients | `0` patients |

---

## 3. Workflow A Results — Module 11 (`180d`, `xgboost`, 55 Features)

**MLflow Parent Run:** `fs_workflow_m15_2_workflow_a_module11_180d_module11_180d` (`run_id="942a62f74ed14bc796e0bb7fdd061d4a"`, `experiment_id="3"`)

### 3.1 Candidate Comparison Table (Ranked by Composite Score)

| Rank | Candidate ID | Features | Excluded | Composite Score | CV PR-AUC | CV ROC-AUC | Val PR-AUC | Val ROC-AUC | Val Brier | Val ECE | Subset SHA-256 (prefix) | MLflow Child `run_id` |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| **1** | `cand_05_model_importance` | **19 / 55** | 36 | **0.841840** | **0.802725** | **0.960171** | **0.815182** | **0.966462** | 0.064908 | 0.086349 | `3df5405141fa...` | `d52f1cfbcbe6415884336229284dda90` |
| **2** | `cand_01_baseline_full` *(baseline)* | 55 / 55 | 0 | 0.466773 | 0.797887 | 0.959696 | 0.811750 | 0.966257 | **0.064149** | **0.085435** | `2a271b6a82dc...` | `d45ddd54b7b34e29b3f4022f937a190f` |
| **3** | `cand_02_correlation_filter` | 47 / 55 | 8 | 0.407138 | 0.795886 | — | 0.810755 | 0.965976 | 0.064473 | 0.089558 | `8a849bc86e2d...` | `88a7809b54494342aa486165da58c55c` |
| **4** | `cand_06_combined` | 15 / 55 | 40 | 0.317359 | 0.794969 | — | 0.808460 | 0.964235 | 0.066776 | 0.094758 | `0a5853ff1234...` | `0b28188a65474c56bedba80fb4df359c` |
| **5** | `cand_04_redundancy_reduction` | 44 / 55 | 11 | 0.288916 | 0.796564 | — | 0.809088 | 0.966047 | 0.065134 | 0.086845 | `ff55adf0053b...` | `2cd6197bd9dc49939a4159ea01a26862` |
| **6** | `cand_03_missingness_filter` | 54 / 55 | 1 | 0.266535 | 0.797158 | — | 0.809256 | 0.965688 | 0.064579 | 0.085748 | `b508d0ed5a13...` | `59b92e52954d44e9aace40b91ecbc03e` |

*(Note: All Workflow A candidates recorded `leakage_audit.passed = True` and `approval_status = "VALIDATION_PENDING"`, with `warnings = []`.)*

### 3.2 Workflow A Observations & Baseline Comparison

- **Baseline vs Best-Ranked Candidate:** `cand_05_model_importance` outperformed `cand_01_baseline_full` on both **CV PR-AUC** (`0.802725` vs `0.797887`, `+0.004838`) and **Validation PR-AUC** (`0.815182` vs `0.811750`, `+0.003432`) as well as Validation ROC-AUC (`0.966462` vs `0.966257`, `+0.000205`), while cutting the feature count from 55 to 19.
- **Calibration Trade-off Note:** Uncalibrated probability calibration metrics on validation were slightly tighter for `cand_01_baseline_full` (`Brier=0.064149`, `ECE=0.085435`) than `cand_05_model_importance` (`Brier=0.064908`, `ECE=0.086349`).
- **Missingness Audit Finding:** Only 1 feature (`uacr_slope_per_year_365d`, missing rate `61.618%`) exceeded the 40% missingness threshold (`cand_03_missingness_filter` excluded 1 feature).
- **Over-pruning Effect:** `cand_06_combined` reduced features down to 15/55 (40 excluded), which lowered validation PR-AUC (`0.808460`) and increased ECE (`0.094758`) relative to `cand_05_model_importance` (`19/55`).

---

## 4. Workflow B Results — Module 13 (`180d`, `hist_gradient_boosting`, 67 Features)

**MLflow Parent Run:** `fs_workflow_m15_2_workflow_b_module13_180d_module13_180d` (`run_id="be2fe5bfa9414b40a91b6a6742d0b5d8"`, `experiment_id="3"`)

### 4.1 Candidate Comparison Table (Ranked by Composite Score)

| Rank | Candidate ID | Strategy | Features | Excluded | Composite Score | CV Bal. MAE | CV Bal. RMSE | Val Bal. MAE | Val Bal. RMSE | Val Bal. $R^2$ | Val Visit MAE | Val MedAE | Val P95 AE | MLflow Child `run_id` |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **1** | `cand_04_redundancy_reduction` | `redundancy_reduction` | **52 / 67** | 15 | **0.757745** | 2.7735 | 4.7295 | 2.7921 | 4.8036 | 0.9792 | 2.0449 | 0.9340 | 7.4755 | `31900970d1bf41eab20a467d5d4fe1be` |
| **2** | `cand_01_baseline_full` *(baseline)* | `baseline_complete_contract` | 67 / 67 | 0 | 0.747346 | **2.7678** | **4.7154** | **2.7615** | **4.7642** | **0.9796** | **2.0301** | 0.9277 | 7.4886 | `a4e97b4a8c1e4627ab0b5d615f062052` |
| **3** | `cand_06_combined` | `combined_feature_selection` | 3 / 67 | 64 | 0.742906 | 2.8693 | 4.9033 | 2.9112 | 5.0477 | 0.9770 | 2.1102 | **0.9132** | 7.7410 | `8342b7ac0e5e4767bddfcc1ef683bdf4` |
| **4** | `cand_03_missingness_filter` | `missingness_based_filtering` | 66 / 67 | 1 | 0.739652 | 2.7697 | 4.7205 | 2.7719 | 4.7692 | 0.9795 | 2.0358 | 0.9207 | **7.4419** | `9bf7d6b030b84f6380b92ccd2a315f2e` |
| **5** | `cand_02_correlation_filter` | `correlation_based_selection` | 60 / 67 | 7 | 0.731748 | 2.7843 | 4.7600 | 2.7909 | 4.8159 | 0.9791 | 2.0435 | 0.9159 | 7.5356 | `09e90efa34674680bf826f6e4704d8b4` |
| **6** | `cand_05_model_importance` | `model_based_feature_importance` | 3 / 67 | 64 | 0.343343 | 3.3162 | 5.1973 | 3.2755 | 5.2042 | 0.9756 | 2.5057 | 1.3138 | 8.7899 | `87a6c701bb604c39a99ad64e7ebfa8d5` |

### 4.2 Subset Hashes, Redundancy, Stability & Score Breakdown (Workflow B)

- **`cand_04_redundancy_reduction`** (`308b71ad8892c0732b3d37c9056c2e05d71f0f4f0fba779656d5c26184bf66b8`): `validation_performance=0.9405`, `feature_parsimony=0.2239`, `low_missingness=0.9691`, `low_redundancy=0.1000`, `cv_stability=1.0`, `mean_jaccard_similarity=1.0`, `max_abs_correlation=0.9`, `mean_missing_rate_pct=3.0938`.
- **`cand_01_baseline_full`** (`ab9f1944000f9dacc783f72bece6d8151690152955a7d051cfa1c1073735d7bb`): `validation_performance=1.0`, `feature_parsimony=0.0`, `low_missingness=0.9735`, `low_redundancy=0.0`, `cv_stability=1.0`, `mean_jaccard_similarity=1.0`, `max_abs_correlation=1.0`, `mean_missing_rate_pct=2.6544`.
- **`cand_06_combined`** (`2fd4623b1926911fbe43c170066025326e8c02678978155348f769fbec1cabd1`): `validation_performance=0.7088`, `feature_parsimony=0.9552`, `low_missingness=0.9981`, `low_redundancy=0.1000`, `cv_stability=1.0`, `max_abs_correlation=0.9`, `mean_missing_rate_pct=0.1928`.
- **`cand_03_missingness_filter`** (`1917bccde2b76bb62226f281832b35691373a0f1f0fbbc270de9c7420e619989`): `validation_performance=0.9798`, `feature_parsimony=0.0149`, `low_missingness=0.9854`, `low_redundancy=0.0`, `cv_stability=1.0`, `max_missing_rate_pct=29.7338`, `mean_missing_rate_pct=1.4588`.
- **`cand_02_correlation_filter`** (`98ca870a1d96bb1bfec009ef85bcb57c1ec52e239ecfa7994e4b44cf8033a896`): `validation_performance=0.9428`, `feature_parsimony=0.1045`, `low_missingness=0.9754`, `low_redundancy=0.0`, `cv_stability=1.0`, `max_abs_correlation=1.0`, `mean_missing_rate_pct=2.4646`.
- **`cand_05_model_importance`** (`c5a3f8245df23da15f312201d81d17825a3216280a84fcad58b0196d29f0b1ad`): `validation_performance=0.0`, `feature_parsimony=0.9552`, `low_missingness=1.0`, `low_redundancy=0.0006`, `cv_stability=1.0`, `max_abs_correlation=0.99941`, `mean_missing_rate_pct=0.0`.

### 4.3 Excluded Features & Scientific Reasons (Workflow B)

- **Redundancy Pruning (`cand_04_redundancy_reduction`, 15 removed at `|r| > 0.90`):**
  - `egfr_obs_per_year_365d` (`with egfr_count_365d`, `|r|=1.000`), `missing_albumin_365d` (`with missing_phosphorus_365d`, `|r|=1.000`), `missing_bicarbonate_365d` (`with missing_potassium_365d`, `|r|=1.000`), `egfr_time_weighted_mean_180d` (`with baseline_egfr`, `|r|=1.000`), `egfr_ols_intercept_at_t0` (`with latest_egfr`, `|r|=0.999`), `egfr_time_weighted_mean_90d` (`with latest_egfr`, `|r|=0.999`), `baseline_egfr` (`with latest_egfr`, `|r|=0.998`), `egfr_min_365d` (`with latest_egfr`, `|r|=0.998`), `egfr_max_365d` (`with egfr_time_weighted_mean_365d`, `|r|=0.994`), `egfr_time_weighted_mean_365d` (`with latest_egfr`, `|r|=0.994`), `ever_insulin` (`with on_insulin`, `|r|=0.978`), `on_esa` (`with ever_esa`, `|r|=0.955`), `ever_sglt2i` (`with on_sglt2i`, `|r|=0.951`), `egfr_ols_slope_per_year_90d_3obs` (`with egfr_slope_per_year_365d`, `|r|=0.946`), `ever_rasi` (`with on_rasi`, `|r|=0.929`).
- **Missingness Filtering (`cand_03_missingness_filter`, 1 removed > 40%):**
  - `uacr_slope_per_year_365d` (`missing_rate=81.5574%`, threshold `40.0%`).
- **Target Correlation Filtering (`cand_02_correlation_filter`, 7 removed at `|r_target| < 0.02`):**
  - `egfr_abs_change_last` (`0.0096`), `uacr_pct_change_last` (`0.0164`), `latest_sodium` (`0.0080`), `aki_episodes_365d` (`0.0119`), `days_since_latest_egfr` (`0.0050`), `has_diabetes` (`0.0114`), `aki_history` (`0.0153`).
- **Surrogate Importance Pruning (`cand_05_model_importance`, 64 removed; `cand_06_combined`, 64 removed):**
  - Execution warning explicitly logged: *"HistGradientBoostingRegressor does not expose native impurity feature_importances_; training-only RandomForestRegressor surrogate was used strictly for importance ranking."*
  - Because `RandomForestRegressor` concentrated impurity importance almost entirely on 3 dominant features, aggressive importance pruning (`cand_05_model_importance`, `cand_06_combined`) collapsed the subset to `3/67` features and degraded validation patient-balanced MAE (`3.2755` and `2.9112` vs `2.7615` baseline). Note also that `cand_06_combined` achieved composite rank #3 despite `2.9112` MAE solely due to its `0.9552` feature parsimony weight in the multi-objective composite score.

---

## 5. MLflow Tracking, Governance & Integrity Verification

### 5.1 MLflow Experiment Audit (`PredictMed_Autonomous_Feature_Selection`, `experiment_id="3"`)

Queried directly from `http://127.0.0.1:5000` after execution:
- Total persisted runs: **`14`** (`2` parent workflow runs + `12` nested child candidate runs).
- All `12` child runs are cleanly parent-linked to `942a62f74ed14bc796e0bb7fdd061d4a` (Workflow A, 6 child runs) or `be2fe5bfa9414b40a91b6a6742d0b5d8` (Workflow B, 6 child runs).
- All `12` candidate runs carry governance tags: `VALIDATION_PENDING` and `SYNTHETIC_DATA_VALIDATION_ONLY`.
- No temporary or orphan diagnostic runs exist in Experiment 3.

### 5.2 Locked Test Partition & Frozen Model Verification

All four locked test files were verified unchanged via SHA-256 (`Get-FileHash`) after execution, and all four MLflow registered models remained untouched at version `1`:

- **Locked Test SHA-256 Verification:**
  - `data/processed/v1.1/ml_datasets/horizon_90d/test.parquet`: `30ED86A78A2703146CAF112D281FE8E6321D6F71BEF27B49096234E6C704FD2F` (unchanged)
  - `data/processed/v1.1/ml_datasets/horizon_180d/test.parquet`: `B7EEA1EF34A6A181A08825208FF33AD625EDBD38A95F97A78CF1E1DBF44B6FF4` (unchanged)
  - `data/processed/v1.1/forecasting_datasets/horizon_180d/test.parquet`: `D13D1423011999D51C7C2AA78174CB629C4C86DC91B75A02D4AAE163613A8340` (unchanged)
  - `data/processed/v1.1/forecasting_datasets/horizon_90d/test.parquet`: `886C678CEFF1C3B6893A02AFA14BB1EF599C007EAB60DB7B637C3B293D3C8385` (unchanged)
- **Frozen Model Disk Integrity Checks:** `20 / 20` pre-checks and `20 / 20` post-checks passed in both Workflow A and Workflow B.
- **Frozen MLflow Registered Models:**
  - `predictmed-module11-ckd-risk-90d`: versions `["1"]`
  - `predictmed-module11-ckd-risk-180d`: versions `["1"]`
  - `predictmed-module13-egfr-forecast-90d`: versions `["1"]`
  - `predictmed-module13-egfr-forecast-180d`: versions `["1"]`

### 5.3 Automated Verification Tests

Executed after both workflows finished:

```bash
/mnt/d/PredictMed/.venv/bin/python -m pytest -q tests/agents tests/mlops/test_feature_selection_contract.py tests/mlops/test_live_tracking.py
```

- **Result:** **`13 passed in 61.13s (0:01:01)`**, exit code `0`, `0` skipped, `0` failed.

---

## 6. Limitations & Next Steps

1. **Synthetic Data Only:** All metrics reflect synthetic Dataset v1.1 validation splits and do not establish clinical validity or real-world generalization.
2. **Human Review Required:** Recommended subsets (`cand_05_model_importance` for Workflow A; `cand_04_redundancy_reduction` or `cand_01_baseline_full` for Workflow B) remain strictly in `VALIDATION_PENDING` and require explicit governance sign-off before any model retraining or serving update.
3. **Surrogate Importance Caveat (Workflow B):** `RandomForestRegressor` surrogate pruning for `HistGradientBoostingRegressor` severely under-selected features (`3/67`); permutation importance on training folds should be considered in future iterations if model-importance pruning is desired for `HistGradientBoostingRegressor`.
4. **No Automatic Promotion:** Frozen Module 11 (`module11-v1.1.0`) and Module 13 (`module13-egfr-v1.1.0`) serving pipelines remain active and unaltered.

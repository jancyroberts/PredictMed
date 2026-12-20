# PredictMed — Module 15.1: Autonomous Feature Selection Agent Core

**Project:** PredictMed — Agentic AI for Chronic Kidney Disease (CKD) Deterioration Detection  
**Workspace:** `D:\PredictMed` (`/mnt/d/PredictMed`)  
**Experiment:** `PredictMed_Autonomous_Feature_Selection` (`experiment_id=3`, `http://127.0.0.1:5000`)  
**Date:** 2026-12-18  
**Governance Status:** `SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE`

---

## 1. Architecture & Package Layout

The Module 15.1 core agent implements empirical feature analysis, multi-strategy candidate generation, patient-grouped evaluation, transparent multi-factor ranking, and provenance-guarded MLflow logging directly on top of the **Module 14.5 experiment contract** (`predictmed.mlops.feature_selection_contract`), without duplicating Module 14.5 schemas, approval transitions, or tracking client logic.

### Implemented Files
- [`src/predictmed/agents/feature_selection/__init__.py`](../../src/predictmed/agents/feature_selection/__init__.py): Public package exports.
- [`src/predictmed/agents/feature_selection/schemas.py`](../../src/predictmed/agents/feature_selection/schemas.py): Agent request/analysis/ranking/response schemas (`FeatureSelectionStrategy`, `FeatureSelectionRequest`, `DataAnalysisReport`, `RankedCandidateSummary`, `FeatureSelectionResponse`), reusing Module 14.5 `WorkflowSessionConfig` and `CandidateExperimentRecord`.
- [`src/predictmed/agents/feature_selection/feature_analyzer.py`](../../src/predictmed/agents/feature_selection/feature_analyzer.py): Train-only missingness, target correlation, pairwise redundancy, and lightweight model importance analysis, plus subset-aware `build_subset_preprocessor` and `assert_no_locked_test_rows`.
- [`src/predictmed/agents/feature_selection/candidate_generator.py`](../../src/predictmed/agents/feature_selection/candidate_generator.py): Deterministic subset generation across 6 strategies preserving canonical feature ordering, per-feature exclusion justifications, subset SHA-256 checksums, and temporal/future leakage checks.
- [`src/predictmed/agents/feature_selection/candidate_evaluator.py`](../../src/predictmed/agents/feature_selection/candidate_evaluator.py): Strict patient-grouped CV and validation evaluator for Module 11 (`classification`: `StratifiedGroupKFold`, `pr_auc`, `roc_auc`, `brier_score`, `ece`) and Module 13 (`regression`: `GroupKFold`, residual-delta `latest_egfr` anchoring, patient-balanced `mae`, `rmse`, `r2`, `median_abs_error`, `p95_abs_error`), plus empirical fold Jaccard stability tracking.
- [`src/predictmed/agents/feature_selection/agent.py`](../../src/predictmed/agents/feature_selection/agent.py): End-to-end `FeatureSelectionAgent.run()` coordinator, transparent ranking (`_rank_candidates`), and MLflow parent/child run + JSON report logging.
- [`tests/agents/test_feature_selection_agent.py`](../../tests/agents/test_feature_selection_agent.py): Focused offline unit, determinism, safety, unavailable-analysis, and fallback test suite.

*(Full multi-agent workflow orchestration and automated UI integration remain outside scope for Module 16 / future steps.)*

---

## 2. Candidate Generation Strategies

`generate_candidate_subsets()` preserves canonical `MODEL_FEATURES` (55f) / `FORECASTING_MODEL_FEATURES` (67f) order and assigns deterministic IDs (`cand_01_*` ... `cand_06_*`) and order-invariant SHA-256 hashes:

1. **`BASELINE_FULL` (`baseline_complete_contract`):** Retains the full canonical contract (`55` or `67` features) with zero exclusions as the evaluation reference.
2. **`CORRELATION_FILTER` (`correlation_based_selection`):** Retains numeric/binary features meeting `|corr(f, target)| >= min_target_abs_corr` on training data (recording exact exclusion reasons otherwise); skips cleanly with an explicit warning if target correlation is unavailable (e.g., zero-variance target).
3. **`MISSINGNESS_FILTER` (`missingness_based_filtering`):** Drops features exceeding `max_missing_rate_pct` (default `40.0%`) based solely on observed training missingness, while protecting required `latest_egfr` anchoring in Module 13 residual-delta mode with explicit warnings if needed.
4. **`REDUNDANCY_REDUCTION` (`redundancy_reduction`):** Scans pairwise training `|r| >= redundancy_corr_threshold` (default `0.90`) deterministically, retaining the feature with lower missingness (tie-breaking on higher target `|r|`, then earlier canonical order) and recording `redundant_with_<kept>_abs_r_<val>`.
5. **`MODEL_IMPORTANCE` (`model_based_feature_importance`):** Fits a training-only estimator aligned to `model_family` (using an RF surrogate cleanly noted in warnings for `hist_gradient_boosting`, which lacks native `feature_importances_`) and selects top features covering `importance_min_cum_weight` (or `importance_top_k`); skips cleanly without fabrication if single-class/insufficient samples prevent fitting.
6. **`COMBINED` (`combined_feature_selection`):** Sequentially composes available empirical filters (Missingness -> Correlation -> Redundancy -> Model Importance) while omitting any unavailable step cleanly and recording cumulative exclusion reasons.

---

## 3. Evaluation Methodology

- **Split & Patient Isolation:** Rejects any `test` / `locked_test` rows via `assert_no_locked_test_rows()` on both `train_df` and `val_df`, and verifies zero shared `patient_id` values between `train_df` and `val_df` as well as across every CV fold.
- **Preprocessing Parity:** `build_subset_preprocessor()` mirrors Module 11/13 training transforms restricted to the selected columns (`SimpleImputer(strategy="median", add_indicator=True)` + optional `StandardScaler` for linear models; `SimpleImputer(most_frequent)` for binary indicators; `SimpleImputer(constant, "MISSING")` + `OneHotEncoder(handle_unknown="ignore")`).
- **Task-Appropriate Metrics:**
  - Module 11 (`classification`): `evaluate_probabilities()` (`pr_auc`, `roc_auc`, `brier_score`, `ece`).
  - Module 13 (`regression`): `compute_regression_metrics()` with inverse-visit patient balancing (`mae_patient_balanced`, `rmse_patient_balanced`, `r2_patient_balanced`, `mae_visit_weighted`, `rmse_visit_weighted`, `median_abs_error`, `p95_abs_error`).

---

## 4. Transparent Ranking Logic

`_rank_candidates()` disqualifies any candidate with `leakage_audit.passed=False` (`score=-1e9`). Eligible candidates are scored strictly using **actually observed** components (re-normalized by active weights if any analysis is unavailable, never fabricated):

- **Validation Performance (weight `0.55`):** Min-max normalized `val.pr_auc` (higher better for Module 11) or `val.mae_patient_balanced` (lower better for Module 13).
- **Feature Parsimony (weight `0.15`):** `1.0 - (feature_count / base_feature_count)`.
- **Low Missingness (weight `0.10`):** `1.0 - (mean_missing_rate_pct / 100.0)`.
- **Low Redundancy (weight `0.10`):** `1.0 - max_abs_correlation` (when pairwise correlations were computed).
- **CV Stability (weight `0.10`):** Mean pairwise CV-fold Jaccard similarity (when available).

Every candidate receives a human-readable `ranking_reason` summarizing its validation metric, CV metric, feature count vs baseline, exclusion count, and leakage status.

---

## 5. MLflow Integration & Human Approval Restrictions

- Logs into existing `PredictMed_Autonomous_Feature_Selection` (`experiment_id="3"`) via `FeatureSelectionExperimentContract`:
  - **Parent run:** `fs_workflow_<workflow_id>_<module>_<horizon>d` storing workflow config + parent artifacts (`analysis/analysis_report.json`, `recommendation/ranking_summary.json`, `recommendation/recommendation.json`).
  - **Nested child runs:** `cand_<candidate_id>_<candidate_version>` storing subset SHA-256, exclusions, leakage audit, approval state, and permitted `cv.*` / `val.*` metrics.
- Falls back cleanly when MLflow is stopped/unreachable (`mlflow_degraded_reason` populated, zero exceptions).
- **Approval Restriction:** Every candidate leaves `FeatureSelectionAgent.run()` at `CandidateStatus.VALIDATION_PENDING` with `auto_promoted_to_serving=False`. Advancing past `VALIDATION_PENDING` requires explicit human action via `transition_approval_status()` / `record_approval_update()`.

---

## 6. Verification & Integrity Results

1. **Focused Agent Tests (`tests/agents/test_feature_selection_agent.py`):** **`4 passed`** in `73.94s`:
   - `test_agent_m11_generation_determinism_filtering_ranking_and_approval`
   - `test_agent_m13_regression_evaluation_and_offline_fallback`
   - `test_leakage_and_locked_test_guards`
   - `test_unavailable_analysis_reported_honestly_without_fabrication`
2. **Isolated Live MLflow Smoke Run (`PredictMed_Autonomous_Feature_Selection`, `experiment_id="3"`):**
   - Verified parent workflow run (`28414cab63a44e9395397658c7b96649`) + 6 nested candidate child runs, provenance & approval tags (`VALIDATION_PENDING`, `SYNTHETIC_DATA_VALIDATION_ONLY`, `locked_test_access=FORBIDDEN`), and `20` disk integrity checks; purged temporary smoke runs via `mlflow gc` leaving experiment `3` clean.
3. **Full Relevant Regression Suite:**
   `python -m pytest -q tests/agents tests/mlops tests/api/test_ml_api.py tests/api/test_forecast_api.py tests/ml/test_step11_2_training.py tests/ml/test_step11_3_calibration_thresholds.py tests/ml/test_step11_6_inference_and_packaging.py tests/forecasting/test_step13_3_baselines.py tests/forecasting/test_step13_4_advanced.py tests/forecasting/test_step13_6_packaging_and_inference.py`
   - Result: **`55 passed, 1 warning`** in `93.51s`.
4. **Frozen Contracts, Artifacts & Locked Test Hashes:**
   - Module 11 (`55` features) and Module 13 (`67` features) frozen contracts, models (`v1` in MLflow Registry and `.joblib` on disk), thresholds, and calibration remain completely untouched.
   - All four locked `test.parquet` SHA-256 hashes verified unchanged:
     - Module 11 `90d`: `30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f`
     - Module 11 `180d`: `b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4`
     - Module 13 `180d`: `d13d1423011999d51c7c2aa78174cb629c4c86dc91b75a02d4aae163613a8340`
     - Module 13 `90d`: `886c678ceff1c3b6893a02afa14bb1ef599c007eab60db7b637c3b293d3c8385`

---

## 7. Known Limitations

- **Categorical target-correlation handling:** Pearson correlation is computed for numeric and binary columns; categorical features (`sex`, `confirmed_ckd_stage`, `latest_egfr_category`, `latest_uacr_category`) are preserved in `CORRELATION_FILTER` rather than assigned fabricated scalar correlation values, and pruned only during `MODEL_IMPORTANCE` / `COMBINED` stages when importance scores are available.
- **HGBR importance proxy:** Because scikit-learn's `HistGradientBoostingRegressor` lacks a built-in `.feature_importances_` attribute, the analyzer uses a training-only `RandomForestRegressor` surrogate strictly for empirical importance ranking and explicitly logs a warning noting this surrogate.
- **Module 16 scope boundary:** Multi-workflow orchestration, scheduling, and dashboard surfacing of agent recommendations belong to subsequent modules.

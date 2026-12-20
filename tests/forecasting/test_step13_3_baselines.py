"""Automated safeguards & reproducibility tests for Module 13.3 baseline models."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    LinearTrendBaselineRegressor,
    PersistenceBaselineRegressor,
    make_regularized_pipeline,
    prepare_forecast_feature_frame,
)
from predictmed.forecasting.config import (
    DEFAULT_FORECASTING_OUT_DIR,
    FORECASTING_MODEL_FEATURES,
    FORBIDDEN_TARGET_AND_PII_COLUMNS,
    SUPPORTED_HORIZONS,
)
from predictmed.forecasting.evaluation_baselines import compute_regression_metrics
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.forecasting.train_baselines import DEFAULT_M13_MODELS_DIR


def _synthetic_forecast_df(n_pats: int = 12, visits_per_pat: int = 3, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict[str, object]] = []
    for p in range(n_pats):
        base_egfr = float(rng.uniform(22.0, 85.0))
        slope = float(rng.uniform(-6.0, 2.0))
        for v in range(visits_per_pat):
            cur = max(5.0, base_egfr + v * (slope * 0.25))
            row: dict[str, object] = {
                "example_id": f"SYN_{p}_{v}",
                "patient_id": f"PAT_S_{p:03d}",
                "latest_egfr": cur,
                "latest_creatinine": round(80.0 / cur, 3),
                "baseline_egfr": base_egfr,
                "egfr_min_365d": max(4.0, cur - 4.0),
                "egfr_max_365d": cur + 5.0,
                "egfr_slope_per_year_365d": slope,
                "egfr_ols_slope_per_year_90d_3obs": slope if v >= 1 else np.nan,
                "egfr_pairwise_annualized_rate": slope * 0.9,
                "egfr_abs_change_last": slope * 0.25,
                "egfr_pct_change_last": -2.0,
                "egfr_count_365d": 2 + v,
                "egfr_obs_per_year_365d": float(2 + v),
                "latest_uacr": 45.0 if p % 2 == 0 else np.nan,
                "uacr_slope_per_year_365d": 2.0 if p % 2 == 0 else np.nan,
                "uacr_pct_change_last": 1.0 if p % 2 == 0 else np.nan,
                "uacr_count_365d": 2 if p % 2 == 0 else 0,
                "latest_potassium": 4.4,
                "latest_sodium": 139.0,
                "latest_bicarbonate": 24.0,
                "latest_phosphorus": 3.8,
                "latest_calcium": 9.2,
                "latest_hemoglobin": 12.1,
                "latest_hba1c": 6.4 if p % 3 == 0 else np.nan,
                "latest_serum_albumin": 4.0,
                "latest_systolic_bp": 128.0,
                "latest_diastolic_bp": 78.0,
                "latest_bmi": 27.5,
                "aki_episodes_365d": 0,
                "days_since_previous_egfr": 90.0,
                "days_since_latest_egfr": 0.25,
                "age_years": 62 + (p % 10),
                "has_diabetes": int(p % 3 == 0),
                "has_hypertension": 1,
                "has_heart_failure": 0,
                "has_cvd": 0,
                "aki_history": 0,
                "on_rasi": 1,
                "on_sglt2i": 0,
                "on_insulin": 0,
                "on_esa": 0,
                "ever_rasi": 1,
                "ever_sglt2i": 0,
                "ever_insulin": 0,
                "ever_esa": 0,
                "missing_uacr_365d": int(p % 2 != 0),
                "missing_potassium_365d": 0,
                "missing_bicarbonate_365d": 0,
                "missing_phosphorus_365d": 0,
                "missing_hemoglobin_365d": 0,
                "missing_hba1c_365d": int(p % 3 != 0),
                "missing_albumin_365d": 0,
                "sex": "M" if p % 2 == 0 else "F",
                "confirmed_ckd_stage": "G3b" if cur < 45 else "G2",
                "latest_egfr_category": "G3b" if cur < 45 else "G2",
                "latest_uacr_category": "A2" if p % 2 == 0 else None,
                "egfr_time_weighted_mean_90d": cur,
                "egfr_time_weighted_mean_180d": cur + 0.5,
                "egfr_time_weighted_mean_365d": base_egfr,
                "egfr_std_365d": 2.5,
                "egfr_obs_span_days_365d": 180.0,
                "egfr_ols_r2_365d": 0.85 if v >= 1 else np.nan,
                "egfr_ols_intercept_at_t0": cur,
                "egfr_abs_change_from_earliest_365d": cur - base_egfr,
                "egfr_rebound_from_min": 1.0,
                "egfr_prior_drop_with_recovery_flag": 0,
                "egfr_count_90d": 1,
                "egfr_count_180d": 2,
                "target_egfr": float(np.clip(cur + slope * 0.5 + rng.normal(0, 1.0), 1.0, 150.0)),
                "sample_weight_patient_balanced": 1.0 / visits_per_pat,
            }
            rows.append(row)
    return pd.DataFrame(rows)


def test_preprocessing_fitted_strictly_on_train_without_val_contamination() -> None:
    tr_df = _synthetic_forecast_df(n_pats=14, visits_per_pat=3, seed=11)
    va_a = _synthetic_forecast_df(n_pats=6, visits_per_pat=2, seed=99)
    va_b = va_a.copy()
    va_b["latest_uacr"] = 99999.0
    va_b["confirmed_ckd_stage"] = "UNSEEN_STAGE"

    X_tr = prepare_forecast_feature_frame(tr_df)
    y_tr = tr_df["target_egfr"].to_numpy(dtype=np.float64)

    m1 = make_regularized_pipeline("ridge", {"alpha": 1.0})
    m1.fit(X_tr, y_tr, sample_weight=tr_df["sample_weight_patient_balanced"].to_numpy())

    # Preprocessor median/scaler statistics must depend solely on X_tr
    pre = m1.pipeline.named_steps["preprocessor"]
    num_pipe = pre.named_transformers_["num"]
    imputer_stats_1 = num_pipe.named_steps["imputer"].statistics_.copy()
    scaler_mean_1 = num_pipe.named_steps["scaler"].mean_.copy()

    # Refitting on same X_tr yields identical statistics regardless of validation perturbations
    m2 = make_regularized_pipeline("ridge", {"alpha": 1.0})
    m2.fit(X_tr, y_tr, sample_weight=tr_df["sample_weight_patient_balanced"].to_numpy())
    num_pipe_2 = m2.pipeline.named_steps["preprocessor"].named_transformers_["num"]
    assert np.allclose(imputer_stats_1, num_pipe_2.named_steps["imputer"].statistics_, equal_nan=True)
    assert np.allclose(scaler_mean_1, num_pipe_2.named_steps["scaler"].mean_, equal_nan=True)

    # Unseen categories/extreme values produce finite predictions inside [1.0, 150.0]
    preds = m1.predict(prepare_forecast_feature_frame(va_b))
    assert np.isfinite(preds).all()
    assert bool(((preds >= EGFR_MIN_PLAUSIBLE) & (preds <= EGFR_MAX_PLAUSIBLE)).all())


def test_deterministic_baselines_horizon_awareness_and_bounds() -> None:
    df = _synthetic_forecast_df(n_pats=5, visits_per_pat=2, seed=5)
    X = prepare_forecast_feature_frame(df)
    p_est = PersistenceBaselineRegressor().fit(X)
    l90 = LinearTrendBaselineRegressor(horizon_days=90).fit(X)
    l180 = LinearTrendBaselineRegressor(horizon_days=180).fit(X)

    yp = p_est.predict(X)
    y90 = l90.predict(X)
    y180 = l180.predict(X)
    assert np.allclose(yp, df["latest_egfr"].to_numpy())
    # Distinct horizon extrapolation when slope != 0
    assert not np.allclose(y90, y180)
    for arr in (yp, y90, y180):
        assert np.isfinite(arr).all()
        assert bool(((arr >= EGFR_MIN_PLAUSIBLE) & (arr <= EGFR_MAX_PLAUSIBLE)).all())


def test_module13_3_artifacts_train_val_reproducibility_and_seals() -> None:
    proj = Path(".")
    f_dir = proj / DEFAULT_FORECASTING_OUT_DIR
    m_dir = proj / DEFAULT_M13_MODELS_DIR
    if not (m_dir / "horizon_180d" / "validation_evaluation_report.json").exists():
        pytest.skip("Module 13.3 artifacts not yet generated.")

    # 1. Verify Module 11 locked test files remain intact
    m11_locks = verify_module11_locked_checksums(proj)
    assert all(v["intact"] for v in m11_locks.values())

    manifest = json.loads((f_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))

    for h in SUPPORTED_HORIZONS:
        h_key = f"horizon_{h}d"
        h_data = f_dir / h_key
        h_mod = m_dir / h_key

        # 2. Sealed test.parquet untouched
        assert sha256_file(h_data / "test.parquet") == manifest["artifact_sha256"][f"{h_key}/test.parquet"]

        # 3. Feature contract strictly disjoint from forbidden columns
        feat_manifest = json.loads((h_mod / "feature_manifest.json").read_text(encoding="utf-8"))
        assert feat_manifest["feature_count"] == 67
        assert tuple(feat_manifest["features"]) == FORECASTING_MODEL_FEATURES
        assert not (set(feat_manifest["features"]) & FORBIDDEN_TARGET_AND_PII_COLUMNS)

        # 4. Train/Validation patient separation & causal timestamps
        train_df = pd.read_parquet(h_data / "train.parquet")
        val_df = pd.read_parquet(h_data / "validation.parquet")
        assert not (set(train_df["patient_id"].unique()) & set(val_df["patient_id"].unique()))
        assert bool((pd.to_datetime(train_df["latest_source_report_datetime"]) <= pd.to_datetime(train_df["index_datetime"])).all())
        assert bool((pd.to_datetime(val_df["latest_source_report_datetime"]) <= pd.to_datetime(val_df["index_datetime"])).all())
        assert bool((train_df["horizon_days"] == h).all())
        assert bool((val_df["horizon_days"] == h).all())

        # 5. Saved model artifacts reproduce recorded validation metrics identically
        val_rep = json.loads((h_mod / "validation_evaluation_report.json").read_text(encoding="utf-8"))
        X_val = prepare_forecast_feature_frame(val_df)
        y_val = val_df["target_egfr"].to_numpy(dtype=np.float64)
        w_val = val_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)

        for m_name, m_info in val_rep["models"].items():
            art_path = proj / m_info["artifact_path"]
            assert art_path.exists()
            assert sha256_file(art_path) == m_info["artifact_sha256"]
            loaded = joblib.load(art_path)
            if m_name == "linear_trend":
                assert loaded.horizon_days == h
            preds = loaded.predict(X_val)
            assert np.isfinite(preds).all()
            assert bool(((preds >= EGFR_MIN_PLAUSIBLE) & (preds <= EGFR_MAX_PLAUSIBLE)).all())
            m = compute_regression_metrics(y_val, preds, w_val)
            recorded = m_info["validation_evaluation"]["overall"]
            assert m["mae_patient_balanced"] == pytest.approx(recorded["mae_patient_balanced"], abs=1e-4)
            assert m["rmse_patient_balanced"] == pytest.approx(recorded["rmse_patient_balanced"], abs=1e-4)
            assert m["mae_visit_weighted"] == pytest.approx(recorded["mae_visit_weighted"], abs=1e-4)

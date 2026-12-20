"""Automated safeguards & reproducibility tests for Module 13.5 locked evaluation & uncertainty."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from predictmed.forecasting.baselines import EGFR_MAX_PLAUSIBLE, EGFR_MIN_PLAUSIBLE
from predictmed.forecasting.config import DEFAULT_FORECASTING_OUT_DIR, SUPPORTED_HORIZONS
from predictmed.forecasting.evaluation_baselines import compute_regression_metrics
from predictmed.forecasting.final_evaluation import (
    DEFAULT_M13_FINAL_EVAL_DIR,
    EXPECTED_TEST_SHA256,
)
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.forecasting.train_advanced import (
    DEFAULT_M13_ADVANCED_MODELS_DIR,
    _baseline_checksum_snapshot,
)
from predictmed.forecasting.train_baselines import DEFAULT_M13_MODELS_DIR
from predictmed.forecasting.uncertainty import (
    fit_conformal_calibrator,
    generate_training_oof_predictions,
)
from tests.forecasting.test_step13_3_baselines import _synthetic_forecast_df


def test_oof_conformal_calibration_no_leakage_and_monotonic_ordered_intervals() -> None:
    tr_df = _synthetic_forecast_df(n_pats=18, visits_per_pat=3, seed=31)
    tr_df["horizon_days"] = 180
    va_df = _synthetic_forecast_df(n_pats=6, visits_per_pat=2, seed=77)
    va_df["horizon_days"] = 180

    params = {
        "target_mode": "residual_delta",
        "sample_weight_mode": "uniform",
        "loss": "absolute_error",
        "learning_rate": 0.05,
        "max_iter": 30,
        "max_leaf_nodes": 15,
        "min_samples_leaf": 5,
        "l2_regularization": 1.0,
    }
    oof_df = generate_training_oof_predictions(
        train_df=tr_df, hyperparameters=params, n_splits=5, random_state=20261217
    )
    assert len(oof_df) == len(tr_df)
    assert (oof_df["oof_abs_residual"] >= 0.0).all()

    cal = fit_conformal_calibrator(
        oof_df=oof_df, horizon_days=180, strategy="mondrian_patient_weighted_marginal"
    )
    preds = va_df["latest_egfr"].to_numpy(dtype=np.float64)
    pi_df = cal.predict_intervals_df(latest_egfr=preds, y_pred=preds)

    for pct in (80, 90, 95):
        lo = pi_df[f"pi_{pct}_lower"].to_numpy()
        hi = pi_df[f"pi_{pct}_upper"].to_numpy()
        assert np.isfinite(lo).all() and np.isfinite(hi).all()
        assert bool(((lo >= EGFR_MIN_PLAUSIBLE) & (hi <= EGFR_MAX_PLAUSIBLE)).all())
        assert bool(((lo <= preds + 1e-6) & (preds <= hi + 1e-6)).all())

    assert bool((pi_df["pi_95_lower"] <= pi_df["pi_90_lower"]).all())
    assert bool((pi_df["pi_90_lower"] <= pi_df["pi_80_lower"]).all())
    assert bool((pi_df["pi_80_upper"] <= pi_df["pi_90_upper"]).all())
    assert bool((pi_df["pi_90_upper"] <= pi_df["pi_95_upper"]).all())


def test_locked_test_evaluation_artifacts_privacy_reproducibility_and_seals() -> None:
    proj = Path(".")
    f_dir = proj / DEFAULT_FORECASTING_OUT_DIR
    b_dir = proj / DEFAULT_M13_MODELS_DIR
    a_dir = proj / DEFAULT_M13_ADVANCED_MODELS_DIR
    e_dir = proj / DEFAULT_M13_FINAL_EVAL_DIR
    if not (e_dir / "horizon_180d" / "locked_test_evaluation_report.json").exists():
        pytest.skip("Module 13.5 final evaluation artifacts not yet generated.")

    # 1. Verify Module 11 locked test checksums intact
    m11_locks = verify_module11_locked_checksums(proj)
    assert all(v["intact"] for v in m11_locks.values())

    split_man = json.loads((f_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))

    for h in SUPPORTED_HORIZONS:
        h_key = f"horizon_{h}d"
        h_data = f_dir / h_key
        h_base = b_dir / h_key
        h_adv = a_dir / h_key
        h_ev = e_dir / h_key

        # 2. Sealed Module 13.2 test parquet & baseline/advanced models remain untouched
        test_sha = sha256_file(h_data / "test.parquet")
        assert test_sha == EXPECTED_TEST_SHA256[h]
        assert test_sha == split_man["artifact_sha256"][f"{h_key}/test.parquet"]

        adv_meta = json.loads((h_adv / "model_metadata.json").read_text(encoding="utf-8"))
        assert _baseline_checksum_snapshot(h_base) == adv_meta["baseline_hashes_verified"]
        adv_rep = json.loads((h_adv / "validation_evaluation_report.json").read_text(encoding="utf-8"))
        hgbr_info = adv_rep["advanced_models"]["hist_gradient_boosting"]
        assert sha256_file(proj / hgbr_info["artifact_path"]) == hgbr_info["artifact_sha256"]

        # 3. Verify evaluation report & privacy-safe parquet predictions
        rep = json.loads((h_ev / "locked_test_evaluation_report.json").read_text(encoding="utf-8"))
        preds_df = pd.read_parquet(h_ev / "test_predictions.parquet")
        oof_df = pd.read_parquet(h_ev / "oof_calibration_residuals.parquet")

        for forbidden_id in ("patient_id", "patient_name", "phone_number", "address"):
            assert forbidden_id not in preds_df.columns
            assert forbidden_id not in oof_df.columns
        assert "patient_ref" in preds_df.columns and "patient_ref" in oof_df.columns

        # 4. Verify calibration used ONLY train.parquet OOF count (never test rows)
        tr_rows = len(pd.read_parquet(h_data / "train.parquet", columns=["example_id"]))
        assert rep["conformal_calibration"]["oof_examples"] == tr_rows

        # 5. Verify interval nesting, finiteness & exact metric/coverage reproduction
        y_true = preds_df["target_egfr"].to_numpy(dtype=np.float64)
        y_pred = preds_df["pred_hist_gradient_boosting"].to_numpy(dtype=np.float64)
        w = preds_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)

        m_re = compute_regression_metrics(y_true, y_pred, w)
        rec = rep["models_test_evaluation"]["hist_gradient_boosting"]["overall"]
        assert m_re["mae_patient_balanced"] == pytest.approx(rec["mae_patient_balanced"], abs=1e-4)
        assert m_re["rmse_patient_balanced"] == pytest.approx(rec["rmse_patient_balanced"], abs=1e-4)
        assert m_re["mae_visit_weighted"] == pytest.approx(rec["mae_visit_weighted"], abs=1e-4)

        assert bool((preds_df["pi_95_lower"] <= preds_df["pi_90_lower"]).all())
        assert bool((preds_df["pi_90_lower"] <= preds_df["pi_80_lower"]).all())
        assert bool((preds_df["pi_80_lower"] <= preds_df["pred_hist_gradient_boosting"] + 1e-4).all())
        assert bool((preds_df["pred_hist_gradient_boosting"] <= preds_df["pi_80_upper"] + 1e-4).all())
        assert bool((preds_df["pi_80_upper"] <= preds_df["pi_90_upper"]).all())
        assert bool((preds_df["pi_90_upper"] <= preds_df["pi_95_upper"]).all())

        for pct in (80, 90, 95):
            lo = preds_df[f"pi_{pct}_lower"].to_numpy()
            hi = preds_df[f"pi_{pct}_upper"].to_numpy()
            inside = (y_true >= lo) & (y_true <= hi)
            pat_cov = float(np.sum(w * inside) / np.sum(w))
            assert pat_cov == pytest.approx(
                rep["prediction_intervals_test_primary"][f"{pct}%"]["empirical_coverage_patient_balanced"],
                abs=1e-4,
            )

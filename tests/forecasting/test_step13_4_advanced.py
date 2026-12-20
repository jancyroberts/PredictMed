"""Automated safeguards & reproducibility tests for Module 13.4 advanced forecasting models."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from predictmed.forecasting.advanced_models import make_advanced_pipeline
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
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
from predictmed.forecasting.train_advanced import (
    ADVANCED_MODELS_ORDER,
    DEFAULT_M13_ADVANCED_MODELS_DIR,
    _baseline_checksum_snapshot,
)
from predictmed.forecasting.train_baselines import DEFAULT_M13_MODELS_DIR
from tests.forecasting.test_step13_3_baselines import _synthetic_forecast_df


def test_advanced_pipeline_train_only_preprocessing_and_bounds() -> None:
    tr_df = _synthetic_forecast_df(n_pats=16, visits_per_pat=3, seed=21)
    va_df = _synthetic_forecast_df(n_pats=6, visits_per_pat=2, seed=42)
    va_perturbed = va_df.copy()
    va_perturbed["latest_uacr"] = 99999.0
    va_perturbed["confirmed_ckd_stage"] = "UNSEEN_CAT"

    X_tr = prepare_forecast_feature_frame(tr_df)
    y_tr = tr_df["target_egfr"].to_numpy(dtype=np.float64)
    w_tr = tr_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)

    for m_name, params in (
        (
            "random_forest",
            {
                "target_mode": "residual_delta",
                "n_estimators": 20,
                "max_depth": 4,
                "min_samples_leaf": 2,
                "max_features": "sqrt",
            },
        ),
        (
            "hist_gradient_boosting",
            {
                "target_mode": "direct",
                "loss": "squared_error",
                "learning_rate": 0.1,
                "max_iter": 25,
                "max_leaf_nodes": 15,
                "min_samples_leaf": 5,
                "l2_regularization": 1.0,
            },
        ),
        (
            "xgboost",
            {
                "target_mode": "residual_delta",
                "objective": "reg:squarederror",
                "n_estimators": 20,
                "max_depth": 3,
                "learning_rate": 0.1,
                "subsample": 0.8,
                "colsample_bytree": 0.8,
                "min_child_weight": 2,
                "reg_lambda": 1.0,
            },
        ),
    ):
        est1 = make_advanced_pipeline(m_name, params, random_state=20261217)
        est1.fit(X_tr, y_tr, sample_weight=w_tr)
        preds = est1.predict(prepare_forecast_feature_frame(va_perturbed))
        assert np.isfinite(preds).all()
        assert bool(((preds >= EGFR_MIN_PLAUSIBLE) & (preds <= EGFR_MAX_PLAUSIBLE)).all())

        # Preprocessor statistics come solely from X_tr
        num_imp_1 = est1.pipeline.named_steps["preprocessor"].named_transformers_["num"].named_steps["imputer"].statistics_
        est2 = make_advanced_pipeline(m_name, params, random_state=20261217)
        est2.fit(X_tr, y_tr, sample_weight=w_tr)
        num_imp_2 = est2.pipeline.named_steps["preprocessor"].named_transformers_["num"].named_steps["imputer"].statistics_
        assert np.allclose(num_imp_1, num_imp_2, equal_nan=True)


def test_module13_4_artifacts_reproduce_validation_and_preserve_locks() -> None:
    proj = Path(".")
    f_dir = proj / DEFAULT_FORECASTING_OUT_DIR
    b_dir = proj / DEFAULT_M13_MODELS_DIR
    a_dir = proj / DEFAULT_M13_ADVANCED_MODELS_DIR
    if not (a_dir / "horizon_180d" / "validation_evaluation_report.json").exists():
        pytest.skip("Module 13.4 advanced model artifacts not yet generated.")

    # 1. Verify Module 11 locked test checksums intact
    m11_locks = verify_module11_locked_checksums(proj)
    assert all(v["intact"] for v in m11_locks.values())

    manifest = json.loads((f_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))

    for h in SUPPORTED_HORIZONS:
        h_key = f"horizon_{h}d"
        h_data = f_dir / h_key
        h_base = b_dir / h_key
        h_adv = a_dir / h_key

        # 2. Sealed test.parquet untouched
        assert sha256_file(h_data / "test.parquet") == manifest["artifact_sha256"][f"{h_key}/test.parquet"]

        # 3. Module 13.3 baseline artifacts untouched vs recorded hashes
        meta = json.loads((h_adv / "model_metadata.json").read_text(encoding="utf-8"))
        assert _baseline_checksum_snapshot(h_base) == meta["baseline_hashes_verified"]

        # 4. Feature manifest check (67 causal features, 0 forbidden)
        feat_man = json.loads((h_adv / "feature_manifest.json").read_text(encoding="utf-8"))
        assert feat_man["feature_count"] == 67
        assert tuple(feat_man["features"]) == FORECASTING_MODEL_FEATURES
        assert not (set(feat_man["features"]) & FORBIDDEN_TARGET_AND_PII_COLUMNS)

        # 5. Train vs Val zero patient overlap & correct horizon
        train_df = pd.read_parquet(h_data / "train.parquet")
        val_df = pd.read_parquet(h_data / "validation.parquet")
        assert not (set(train_df["patient_id"].unique()) & set(val_df["patient_id"].unique()))
        assert bool((val_df["horizon_days"] == h).all())

        # 6. Reload all 3 advanced models and verify identical validation metrics
        val_rep = json.loads((h_adv / "validation_evaluation_report.json").read_text(encoding="utf-8"))
        X_val = prepare_forecast_feature_frame(val_df)
        y_val = val_df["target_egfr"].to_numpy(dtype=np.float64)
        w_val = val_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)

        for m_name in ADVANCED_MODELS_ORDER:
            m_info = val_rep["advanced_models"][m_name]
            art_path = proj / m_info["artifact_path"]
            assert art_path.exists()
            assert sha256_file(art_path) == m_info["artifact_sha256"]

            loaded = joblib.load(art_path)
            preds = loaded.predict(X_val)
            assert np.isfinite(preds).all()
            assert bool(((preds >= EGFR_MIN_PLAUSIBLE) & (preds <= EGFR_MAX_PLAUSIBLE)).all())
            m = compute_regression_metrics(y_val, preds, w_val)
            rec = m_info["validation_evaluation"]["overall"]
            assert m["mae_patient_balanced"] == pytest.approx(rec["mae_patient_balanced"], abs=1e-4)
            assert m["rmse_patient_balanced"] == pytest.approx(rec["rmse_patient_balanced"], abs=1e-4)
            assert m["mae_visit_weighted"] == pytest.approx(rec["mae_visit_weighted"], abs=1e-4)

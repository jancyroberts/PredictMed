"""Automated tests for Step 11.3 calibration, leakage prevention, thresholds, and artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from predictmed.ml.calibration import (
    DEFAULT_STEP3_METRICS_PATH,
    _generate_oof_train_probabilities,
    calibrate_and_select_horizon,
)
from predictmed.ml.calibrators import IsotonicCalibrator, PlattSigmoidCalibrator
from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR
from predictmed.ml.thresholds import select_operating_thresholds
from predictmed.ml.training import DEFAULT_MODELS_DIR, prepare_feature_frame
from tests.ml.test_step11_2_training import _synthetic_feature_df


def test_calibrators_fit_strictly_on_train_oof_without_validation_leakage():
    X, y, groups = _synthetic_feature_df(n_patients=30, rows_per_patient=3, seed=11)
    oof = _generate_oof_train_probabilities(
        model_name="logistic_regression",
        best_params={"alpha": 1.0},
        X_train=X,
        y_train=y,
        groups_train=groups,
        n_splits=3,
    )
    assert len(oof) == len(y)
    assert np.all((oof >= 0.0) & (oof <= 1.0))

    platt = PlattSigmoidCalibrator().fit(oof, y)
    iso = IsotonicCalibrator().fit(oof, y)

    probe = np.array([0.05, 0.20, 0.50, 0.80, 0.95])
    p_platt = platt.predict(probe)
    p_iso = iso.predict(probe)
    assert np.all((p_platt >= 0.0) & (p_platt <= 1.0))
    assert np.all((p_iso >= 0.0) & (p_iso <= 1.0))
    # Monotonic ordering preserved
    assert np.all(np.diff(p_platt) >= -1e-12)
    assert np.all(np.diff(p_iso) >= -1e-12)


def test_threshold_selection_reproducible_and_respects_screening_recall():
    rng = np.random.default_rng(123)
    y_true = np.array([0] * 180 + [1] * 20, dtype=np.int64)
    y_prob = np.concatenate(
        [rng.uniform(0.01, 0.45, size=180), rng.uniform(0.30, 0.95, size=20)]
    )
    t1 = select_operating_thresholds(y_true, y_prob, min_screening_recall=0.80)
    t2 = select_operating_thresholds(y_true, y_prob, min_screening_recall=0.80)
    assert t1 == t2
    assert t1["default_0_50"]["threshold"] == 0.5
    assert t1["high_sensitivity_screening"]["target_achieved"] is True
    assert t1["high_sensitivity_screening"]["recall"] >= 0.80
    assert t1["max_f1"]["f1"] >= t1["default_0_50"]["f1"] - 1e-12


def test_mini_calibration_pipeline_preserves_test_lock_and_base_models(tmp_path: Path):
    base_data = Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d"
    if not (base_data / "train.parquet").exists():
        pytest.skip("Step 11.1 datasets not present")

    # Build tiny self-contained Step 11.1 + 11.2 fixture
    from predictmed.ml.training import train_and_validate_horizon

    tr = pd.read_parquet(base_data / "train.parquet").head(450)
    va = pd.read_parquet(base_data / "validation.parquet").head(150)
    te = pd.read_parquet(base_data / "test.parquet").head(50)

    mini_root = tmp_path / "ml_datasets" / "horizon_90d"
    mini_root.mkdir(parents=True)
    tr.to_parquet(mini_root / "train.parquet", index=False)
    va.to_parquet(mini_root / "validation.parquet", index=False)
    te.to_parquet(mini_root / "test.parquet", index=False)
    te_sha = hashlib.sha256((mini_root / "test.parquet").read_bytes()).hexdigest()
    (mini_root / "dataset_manifest.json").write_text(
        json.dumps({"splits": {"test": {"sha256": te_sha}}}), encoding="utf-8"
    )

    models_root = tmp_path / "models"
    step2 = train_and_validate_horizon(
        90,
        ml_datasets_dir=tmp_path / "ml_datasets",
        models_dir=models_root,
        n_splits=3,
        param_grids={
            "logistic_regression": [{"alpha": 1.0}],
            "random_forest": [{"n_estimators": 20, "max_depth": 5, "min_samples_leaf": 5, "max_features": "sqrt"}],
            "xgboost": [{"n_estimators": 20, "max_depth": 3, "learning_rate": 0.1}],
        },
    )
    step2_path = tmp_path / "step2.json"
    step2_path.write_text(json.dumps({"90d": step2}), encoding="utf-8")

    # Snapshot base model hashes to confirm base models are never overwritten
    base_hashes = {
        m: hashlib.sha256((models_root / "horizon_90d" / f"{m}.joblib").read_bytes()).hexdigest()
        for m in ("logistic_regression", "random_forest", "xgboost")
    }

    res = calibrate_and_select_horizon(
        90,
        ml_datasets_dir=tmp_path / "ml_datasets",
        models_dir=models_root,
        step2_metrics_path=step2_path,
        plots_dir=tmp_path / "plots",
        n_splits=3,
    )
    assert res["config"]["test_parquet_sha256_locked"] == te_sha
    assert hashlib.sha256((mini_root / "test.parquet").read_bytes()).hexdigest() == te_sha
    for m, h_before in base_hashes.items():
        assert hashlib.sha256((models_root / "horizon_90d" / f"{m}.joblib").read_bytes()).hexdigest() == h_before
        cal = joblib.load(models_root / "horizon_90d" / f"calibrated_{m}.joblib")
        probs = cal.predict_proba(prepare_feature_frame(va))[:, 1]
        assert np.all((probs >= 0.0) & (probs <= 1.0))


def test_saved_step11_3_calibration_artifacts_if_present():
    metrics_path = Path(DEFAULT_STEP3_METRICS_PATH)
    if not metrics_path.exists():
        pytest.skip("Step 11.3 calibration artifacts not generated yet")

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    for h in (90, 180):
        hk = f"{h}d"
        assert hk in metrics
        manifest = json.loads((Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "dataset_manifest.json").read_text(encoding="utf-8"))
        test_sha = hashlib.sha256((Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet").read_bytes()).hexdigest()
        assert metrics[hk]["config"]["test_parquet_sha256_locked"] == manifest["splits"]["test"]["sha256"] == test_sha

        assert Path(metrics[hk]["config"]["reliability_plot"]).exists()
        assert Path(metrics[hk]["config"]["probability_distribution_plot"]).exists()

        val_df = pd.read_parquet(Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "validation.parquet")
        X_val = prepare_feature_frame(val_df)
        for m_name in ("logistic_regression", "random_forest", "xgboost"):
            cal_path = Path(DEFAULT_MODELS_DIR) / f"horizon_{h}d" / f"calibrated_{m_name}.joblib"
            assert cal_path.exists()
            cal_pipe = joblib.load(cal_path)
            probs = cal_pipe.predict_proba(X_val)[:, 1]
            assert np.all((probs >= 0.0) & (probs <= 1.0))
            sel = metrics[hk]["models"][m_name]["selected_calibration"]
            expected_mean = metrics[hk]["models"][m_name]["methods"][sel]["probability_distribution"]["mean"]
            assert float(np.mean(probs)) == pytest.approx(expected_mean, abs=1e-5)

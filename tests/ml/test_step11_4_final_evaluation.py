"""Automated tests for Step 11.4 integrity-gated locked test evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from xgboost import XGBClassifier

from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR
from predictmed.ml.evaluation import (
    DEFAULT_STEP4_CSV_PATH,
    DEFAULT_STEP4_METRICS_PATH,
    EXPECTED_TEST_SHA256,
    evaluate_locked_test_horizon,
    sha256_file,
    verify_horizon_integrity,
)
from predictmed.ml.training import DEFAULT_MODELS_DIR


def test_integrity_check_rejects_corrupted_test_checksum(tmp_path: Path):
    base_data = Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d"
    base_models = Path(DEFAULT_MODELS_DIR) / "horizon_90d"
    if not (base_data / "test.parquet").exists() or not (base_models / "thresholds.json").exists():
        pytest.skip("Step 11.1/11.3 artifacts not present")

    with pytest.raises(RuntimeError, match="Integrity check failed"):
        verify_horizon_integrity(
            90,
            ml_datasets_dir=DEFAULT_ML_DATASETS_DIR,
            models_dir=DEFAULT_MODELS_DIR,
            expected_test_sha256="0" * 64,
        )


def test_final_test_evaluation_reproducible_zero_fit_and_zero_mutation(monkeypatch: pytest.MonkeyPatch):
    for h in (90, 180):
        if not (Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet").exists():
            pytest.skip("Locked test datasets not present")
        if not (Path(DEFAULT_MODELS_DIR) / f"horizon_{h}d" / "thresholds.json").exists():
            pytest.skip("Step 11.3 artifacts not present")

    # Prove NO fitting/retraining occurs during test evaluation
    def _forbid_fit(*args, **kwargs):
        raise AssertionError("fit() must never be called during Step 11.4 test evaluation")

    monkeypatch.setattr(LogisticRegression, "fit", _forbid_fit)
    monkeypatch.setattr(RandomForestClassifier, "fit", _forbid_fit)
    monkeypatch.setattr(XGBClassifier, "fit", _forbid_fit)
    monkeypatch.setattr(IsotonicRegression, "fit", _forbid_fit)

    # Snapshot SHA-256 of test datasets and models before evaluation
    pre_test_sha = {
        h: sha256_file(Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet")
        for h in (90, 180)
    }
    assert pre_test_sha == EXPECTED_TEST_SHA256

    r1 = evaluate_locked_test_horizon(90, generate_plots=False)
    r2 = evaluate_locked_test_horizon(90, generate_plots=False)
    assert r1["models"]["xgboost"]["pr_auc"] == r2["models"]["xgboost"]["pr_auc"]
    assert r1["models"]["xgboost"]["thresholds"] == r2["models"]["xgboost"]["thresholds"]
    assert r1["integrity_verified"]["artifact_sha256"] == r2["integrity_verified"]["artifact_sha256"]

    # Confirm test datasets remain completely unchanged after evaluation
    for h in (90, 180):
        assert sha256_file(Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet") == EXPECTED_TEST_SHA256[h]


def test_step11_4_output_artifacts_present_and_consistent():
    metrics_path = Path(DEFAULT_STEP4_METRICS_PATH)
    csv_path = Path(DEFAULT_STEP4_CSV_PATH)
    if not metrics_path.exists():
        pytest.skip("Step 11.4 evaluation outputs not generated yet")

    data = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert csv_path.exists()
    df = pd.read_csv(csv_path)
    # 2 horizons * 3 models * 3 operating points = 18 rows
    assert len(df) == 18

    assert Path(data["comparison_plot"]).exists()
    for h in (90, 180):
        hk = f"{h}d"
        assert data[hk]["integrity_verified"]["test_parquet_sha256"] == EXPECTED_TEST_SHA256[h]
        for plot_p in data[hk]["plots"].values():
            assert Path(plot_p).exists()

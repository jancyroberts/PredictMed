"""Automated tests for Step 11.2 preprocessing leakage, patient grouping, reproducibility, and artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import StratifiedGroupKFold

from predictmed.ml.dataset_prep import DEFAULT_ML_DATASETS_DIR, MODEL_FEATURES, NUMERIC_FEATURES
from predictmed.ml.metrics import evaluate_probabilities
from predictmed.ml.training import (
    DEFAULT_MODELS_DIR,
    DEFAULT_STEP2_METRICS_PATH,
    RANDOM_SEED,
    _make_estimator,
    prepare_feature_frame,
    train_and_validate_horizon,
)


def _synthetic_feature_df(n_patients: int = 24, rows_per_patient: int = 3, seed: int = 7) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    records = []
    labels = []
    groups = []
    for p in range(n_patients):
        pid = f"PAT_SYN_{p:04d}"
        is_pos_pat = p % 4 == 0
        for r in range(rows_per_patient):
            row = {col: float(rng.normal(50.0, 10.0)) for col in NUMERIC_FEATURES}
            row["age_years"] = float(40 + (p % 35))
            row["latest_egfr"] = float(25.0 + rng.normal(0, 3)) if is_pos_pat else float(70.0 + rng.normal(0, 5))
            row["egfr_slope_per_year_365d"] = float(-8.0 if is_pos_pat else 0.5)
            row["uacr_slope_per_year_365d"] = np.nan if p % 2 == 0 else float(rng.normal(5.0, 2.0))
            for bcol in (
                "has_diabetes", "has_hypertension", "has_heart_failure", "has_cvd",
                "aki_history", "on_rasi", "on_sglt2i", "on_insulin", "on_esa",
                "ever_rasi", "ever_sglt2i", "ever_insulin", "ever_esa",
                "missing_uacr_365d", "missing_potassium_365d", "missing_bicarbonate_365d",
                "missing_phosphorus_365d", "missing_hemoglobin_365d", "missing_hba1c_365d",
                "missing_albumin_365d",
            ):
                row[bcol] = int(rng.integers(0, 2))
            row["sex"] = "F" if p % 2 == 0 else "M"
            row["confirmed_ckd_stage"] = None if p % 3 == 0 else "G3b"
            row["latest_egfr_category"] = "G4" if is_pos_pat else "G2"
            row["latest_uacr_category"] = "A2" if p % 2 == 0 else None
            records.append(row)
            labels.append(1 if (is_pos_pat and r == rows_per_patient - 1) else 0)
            groups.append(pid)
    return prepare_feature_frame(pd.DataFrame(records)), np.asarray(labels, dtype=np.int64), np.asarray(groups)


def test_preprocessor_fits_exclusively_on_train_without_validation_leakage():
    X, y, _ = _synthetic_feature_df(n_patients=20, rows_per_patient=2)
    X_train = X.iloc[:24].copy()
    y_train = y[:24]
    X_val_extreme = X.iloc[24:].copy()
    # Corrupt validation with extreme numeric outliers -> must NOT change fitted imputer/scaler!
    X_val_extreme["latest_egfr"] = 1_000_000.0
    X_val_extreme["age_years"] = -9999.0

    pipe = _make_estimator("logistic_regression", {"alpha": 2.0}, scale_pos_weight=5.0)
    pipe.fit(X_train, y_train)

    pre = pipe.named_steps["preprocessor"]
    num_pipe = pre.named_transformers_["num"]
    imputer = num_pipe.named_steps["imputer"]
    scaler = num_pipe.named_steps["scaler"]

    egfr_idx = NUMERIC_FEATURES.index("latest_egfr")
    age_idx = NUMERIC_FEATURES.index("age_years")
    assert imputer.statistics_[egfr_idx] == pytest.approx(float(np.nanmedian(X_train["latest_egfr"])))
    assert imputer.statistics_[age_idx] == pytest.approx(float(np.nanmedian(X_train["age_years"])))
    assert abs(scaler.mean_[egfr_idx]) < 200.0
    assert abs(scaler.mean_[age_idx]) < 200.0


def test_patient_grouped_cv_has_zero_patient_overlap():
    X, y, groups = _synthetic_feature_df(n_patients=30, rows_per_patient=4)
    cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    seen_val_patients: set[str] = set()
    for tr_idx, va_idx in cv.split(X, y, groups):
        tr_pats = set(groups[tr_idx])
        va_pats = set(groups[va_idx])
        assert not (tr_pats & va_pats)
        seen_val_patients.update(va_pats)
    assert seen_val_patients == set(groups)


def test_training_is_reproducible_across_runs():
    X, y, _ = _synthetic_feature_df(n_patients=24, rows_per_patient=3)
    X_tr, y_tr = X.iloc[:48], y[:48]
    X_va = X.iloc[48:]

    for model_name, params in (
        ("logistic_regression", {"alpha": 2.0}),
        ("random_forest", {"n_estimators": 30, "max_depth": 5, "min_samples_leaf": 2, "max_features": "sqrt"}),
        ("xgboost", {"n_estimators": 20, "max_depth": 3, "learning_rate": 0.1}),
    ):
        p1 = _make_estimator(model_name, params, scale_pos_weight=4.0).fit(X_tr, y_tr).predict_proba(X_va)[:, 1]
        p2 = _make_estimator(model_name, params, scale_pos_weight=4.0).fit(X_tr, y_tr).predict_proba(X_va)[:, 1]
        assert np.allclose(p1, p2, atol=1e-12)


def test_mini_horizon_pipeline_artifacts_and_test_lock_preserved(tmp_path: Path):
    base_dir = Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d"
    if not (base_dir / "train.parquet").exists():
        pytest.skip("Step 11.1 datasets not present")

    # Build tiny deterministic subset preserving test.parquet lock untouched
    tr = pd.read_parquet(base_dir / "train.parquet").head(400)
    va = pd.read_parquet(base_dir / "validation.parquet").head(150)
    te = pd.read_parquet(base_dir / "test.parquet").head(50)

    mini_root = tmp_path / "ml_datasets" / "horizon_90d"
    mini_root.mkdir(parents=True)
    tr.to_parquet(mini_root / "train.parquet", index=False)
    va.to_parquet(mini_root / "validation.parquet", index=False)
    te.to_parquet(mini_root / "test.parquet", index=False)
    te_sha = hashlib.sha256((mini_root / "test.parquet").read_bytes()).hexdigest()
    (mini_root / "dataset_manifest.json").write_text(
        json.dumps({"splits": {"test": {"sha256": te_sha}}}), encoding="utf-8"
    )

    out_models = tmp_path / "models"
    res = train_and_validate_horizon(
        90,
        ml_datasets_dir=tmp_path / "ml_datasets",
        models_dir=out_models,
        n_splits=3,
        param_grids={
            "logistic_regression": [{"alpha": 10.0}],
            "random_forest": [{"n_estimators": 20, "max_depth": 5, "min_samples_leaf": 5, "max_features": "sqrt"}],
            "xgboost": [{"n_estimators": 20, "max_depth": 3, "learning_rate": 0.1}],
        },
    )
    assert res["config"]["test_parquet_sha256_locked"] == te_sha
    assert set(res["models"]) == {"logistic_regression", "random_forest", "xgboost"}
    for m_name in ("logistic_regression", "random_forest", "xgboost"):
        loaded = joblib.load(out_models / "horizon_90d" / f"{m_name}.joblib")
        probs = loaded.predict_proba(prepare_feature_frame(va))[:, 1]
        assert np.all((probs >= 0.0) & (probs <= 1.0))


def test_saved_step11_2_models_and_metrics_if_present():
    metrics_path = Path(DEFAULT_STEP2_METRICS_PATH)
    if not metrics_path.exists():
        pytest.skip("Step 11.2 trained models not generated yet")

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    for h in (90, 180):
        h_key = f"{h}d"
        assert h_key in metrics
        manifest = json.loads((Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "dataset_manifest.json").read_text(encoding="utf-8"))
        test_sha = hashlib.sha256((Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "test.parquet").read_bytes()).hexdigest()
        assert metrics[h_key]["config"]["test_parquet_sha256_locked"] == manifest["splits"]["test"]["sha256"] == test_sha

        val_df = pd.read_parquet(Path(DEFAULT_ML_DATASETS_DIR) / f"horizon_{h}d" / "validation.parquet")
        X_val = prepare_feature_frame(val_df)
        y_val = val_df["label"].to_numpy(dtype=np.int64)

        for m_name in ("logistic_regression", "random_forest", "xgboost"):
            art_path = Path(DEFAULT_MODELS_DIR) / f"horizon_{h}d" / f"{m_name}.joblib"
            assert art_path.exists()
            pipe = joblib.load(art_path)
            probs = pipe.predict_proba(X_val)[:, 1]
            recomputed = evaluate_probabilities(y_val, probs)
            assert recomputed["pr_auc"] == pytest.approx(metrics[h_key]["models"][m_name]["validation_metrics"]["pr_auc"], abs=1e-5)
            assert recomputed["roc_auc"] == pytest.approx(metrics[h_key]["models"][m_name]["validation_metrics"]["roc_auc"], abs=1e-5)

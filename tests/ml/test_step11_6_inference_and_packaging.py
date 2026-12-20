"""Automated tests for Module 11 Step 11.6 packaging, registry integrity, and inference."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pandas as pd
from pydantic import ValidationError
import pytest

from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import (
    DEFAULT_MODEL_MANIFEST_PATH as MANIFEST_PATH,
    MODEL_VERSION,
    DEFAULT_MODELS_DIR as MODELS_ROOT,
    ModelRegistry,
    ModelRegistryError,
    sha256_file,
)
from predictmed.ml.prediction_schema import (
    CLINICAL_VALIDATION_STATUS,
    DEPLOYMENT_STATUS,
    STATUS_SYNTHETIC_ONLY,
    FeatureInput,
    PredictionRequest,
    PredictionResponse,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPO_ROOT / "data" / "processed" / "v1.1" / "ml_datasets"

EXPECTED_90D_TEST_SHA = "30ed86a78a2703146caf112d281fe8e6321d6f71bef27b49096234e6c704fd2f"
EXPECTED_180D_TEST_SHA = "b7eea1ef34a6a181a08825208ff33ad625edbd38a95f97a78cf1e1dbf44b6ff4"


def _sample_feature_payload() -> dict[str, object]:
    val_df = pd.read_parquet(DATA_ROOT / "horizon_90d" / "validation.parquet")
    row = val_df.iloc[0]
    payload: dict[str, object] = {}
    for col in MODEL_FEATURES:
        val = row[col]
        if pd.isna(val):
            payload[col] = None
        elif hasattr(val, "item"):
            payload[col] = val.item()
        else:
            payload[col] = val
    return payload


def test_fresh_python_process_loads_both_frozen_models() -> None:
    code = (
        "from predictmed.ml.inference import CkdDeteriorationInferenceService; "
        "svc = CkdDeteriorationInferenceService(); "
        "health = svc.check_health(); "
        "assert health.models_ready is True; "
        "assert health.horizons_available == [90, 180]; "
        "print(health.model_version)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == MODEL_VERSION


def test_manifest_exists_and_checksums_match_disk() -> None:
    assert MANIFEST_PATH.exists()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["model_version"] == MODEL_VERSION
    assert manifest["status"] == STATUS_SYNTHETIC_ONLY
    assert manifest["clinical_validation_status"] == CLINICAL_VALIDATION_STATUS
    assert manifest["deployment_status"] == DEPLOYMENT_STATUS
    assert manifest["feature_count"] == 55
    assert list(manifest["feature_names"]) == list(MODEL_FEATURES)

    registry = ModelRegistry()
    bundles = registry.ensure_loaded()
    assert set(bundles.keys()) == {90, 180}
    assert bundles[90].screening_threshold == pytest.approx(0.123298, abs=1e-6)
    assert bundles[90].max_f1_threshold == pytest.approx(0.240188, abs=1e-6)
    assert bundles[180].screening_threshold == pytest.approx(0.391906, abs=1e-6)
    assert bundles[180].max_f1_threshold == pytest.approx(0.432791, abs=1e-6)


def test_dual_horizon_inference_and_threshold_comparisons() -> None:
    service = CkdDeteriorationInferenceService()
    payload = _sample_feature_payload()
    req_screen = PredictionRequest(
        patient_ref="SYNTH_TEST_001",
        features=FeatureInput(**payload),
        operating_mode="screening",
    )
    resp = service.predict(req_screen)
    assert isinstance(resp, PredictionResponse)
    assert 0.0 <= resp.horizon_90d_probability <= 1.0
    assert 0.0 <= resp.horizon_180d_probability <= 1.0
    assert resp.horizon_90d_threshold == pytest.approx(0.123298, abs=1e-6)
    assert resp.horizon_180d_threshold == pytest.approx(0.391906, abs=1e-6)
    assert resp.horizon_90d_screening_flag == (
        resp.horizon_90d_probability >= resp.horizon_90d.screening_threshold
    )
    assert resp.horizon_180d_screening_flag == (
        resp.horizon_180d_probability >= resp.horizon_180d.screening_threshold
    )
    assert resp.status == STATUS_SYNTHETIC_ONLY
    assert resp.clinical_validation_status == CLINICAL_VALIDATION_STATUS
    assert resp.deployment_status == DEPLOYMENT_STATUS

    req_f1 = PredictionRequest(
        patient_ref="SYNTH_TEST_001",
        features=FeatureInput(**payload),
        operating_mode="max_f1",
    )
    resp_f1 = service.predict(req_f1)
    assert resp_f1.horizon_90d_threshold == pytest.approx(0.240188, abs=1e-6)
    assert resp_f1.horizon_180d_threshold == pytest.approx(0.432791, abs=1e-6)
    assert resp_f1.horizon_90d_probability == pytest.approx(resp.horizon_90d_probability, abs=1e-9)
    assert resp_f1.horizon_180d_probability == pytest.approx(resp.horizon_180d_probability, abs=1e-9)


def test_missing_nullable_features_handled_by_frozen_imputer() -> None:
    payload = _sample_feature_payload()
    for nullable_col in [
        "egfr_slope_per_year_365d",
        "egfr_ols_slope_per_year_90d_3obs",
        "egfr_pairwise_annualized_rate",
        "egfr_abs_change_last",
        "egfr_pct_change_last",
        "latest_uacr",
        "uacr_slope_per_year_365d",
        "uacr_pct_change_last",
        "latest_potassium",
        "latest_sodium",
        "latest_bicarbonate",
        "latest_phosphorus",
        "latest_calcium",
        "latest_hemoglobin",
        "latest_hba1c",
        "latest_serum_albumin",
        "confirmed_ckd_stage",
        "latest_uacr_category",
    ]:
        payload[nullable_col] = None

    service = CkdDeteriorationInferenceService()
    resp = service.predict(
        PredictionRequest(patient_ref="SYNTH_MISSING_LABS", features=FeatureInput(**payload))
    )
    assert 0.0 <= resp.horizon_90d_probability <= 1.0
    assert 0.0 <= resp.horizon_180d_probability <= 1.0


def test_schema_rejects_invalid_features_types_ranges_and_email() -> None:
    base = _sample_feature_payload()

    with pytest.raises(ValidationError):
        FeatureInput(**{**base, "unexpected_column": 1.0})

    with pytest.raises(ValidationError):
        FeatureInput(**{**base, "age_years": "not-numeric"})

    with pytest.raises(ValidationError):
        FeatureInput(**{**base, "latest_egfr": -10.0})

    with pytest.raises(ValidationError):
        FeatureInput(**{**base, "latest_systolic_bp": 110.0, "latest_diastolic_bp": 115.0})

    with pytest.raises(ValidationError):
        PredictionRequest(
            patient_ref="patient@example.com",
            features=FeatureInput(**base),
        )


def test_missing_and_corrupted_artifacts_fail_loudly_without_fallback(tmp_path: Path) -> None:
    missing_dir = tmp_path / "missing_models"
    missing_registry = ModelRegistry(
        models_dir=missing_dir,
        manifest_path=tmp_path / "missing_manifest.json",
    )
    with pytest.raises(ModelRegistryError):
        missing_registry.ensure_loaded()

    service = CkdDeteriorationInferenceService(registry=missing_registry)
    health = service.check_health()
    assert health.status == "degraded"
    assert health.models_ready is False
    assert health.artifact_integrity_verified is False

    # Copy real models & manifest, then corrupt 90d joblib artifact
    copied_models = tmp_path / "models"
    shutil.copytree(MODELS_ROOT, copied_models)
    manifest_copy = tmp_path / "manifest.json"
    shutil.copy2(MANIFEST_PATH, manifest_copy)
    (copied_models / "horizon_90d" / "calibrated_xgboost.joblib").write_bytes(b"corrupted-bytes")

    corrupt_registry = ModelRegistry(models_dir=copied_models, manifest_path=manifest_copy)
    with pytest.raises(ModelRegistryError, match="SHA-256 mismatch"):
        corrupt_registry.ensure_loaded()


def test_cache_reuse_reproducibility_and_thread_safety() -> None:
    registry = ModelRegistry()
    b1 = registry.ensure_loaded()
    b2 = registry.ensure_loaded()
    assert b1 is b2

    service = CkdDeteriorationInferenceService(registry=registry)
    req = PredictionRequest(patient_ref="SYNTH_CONCURRENT", features=FeatureInput(**_sample_feature_payload()))

    baseline = service.predict(req)

    def _run_once(_: int) -> tuple[float, float]:
        out = service.predict(req)
        return out.horizon_90d_probability, out.horizon_180d_probability

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_run_once, range(24)))

    for p90, p180 in results:
        assert p90 == pytest.approx(baseline.horizon_90d_probability, abs=1e-12)
        assert p180 == pytest.approx(baseline.horizon_180d_probability, abs=1e-12)


def test_locked_test_parquet_checksums_remain_untouched() -> None:
    assert sha256_file(DATA_ROOT / "horizon_90d" / "test.parquet") == EXPECTED_90D_TEST_SHA
    assert sha256_file(DATA_ROOT / "horizon_180d" / "test.parquet") == EXPECTED_180D_TEST_SHA
    assert hashlib.sha256(b"verify-sha-helper").hexdigest()

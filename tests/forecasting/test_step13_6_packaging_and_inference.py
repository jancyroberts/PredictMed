"""Automated tests for Module 13.6 forecast model packaging, registry, CLI & inference."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from predictmed.forecasting.baselines import prepare_forecast_feature_frame
from predictmed.forecasting.cli import run_cli
from predictmed.forecasting.config import DEFAULT_FORECASTING_OUT_DIR, SUPPORTED_HORIZONS
from predictmed.forecasting.final_evaluation import (
    DEFAULT_M13_FINAL_EVAL_DIR,
    EXPECTED_TEST_SHA256,
)
from predictmed.forecasting.inference import (
    EgfrForecastingService,
    ForecastGuardrailError,
)
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.forecasting.registry import (
    DEFAULT_FORECAST_MANIFEST_PATH,
    ForecastModelRegistry,
    ForecastRegistryError,
    build_forecast_model_manifest,
)
from predictmed.forecasting.schemas import ForecastRequest
from predictmed.forecasting.train_advanced import (
    DEFAULT_M13_ADVANCED_MODELS_DIR,
    _baseline_checksum_snapshot,
)
from predictmed.forecasting.train_baselines import DEFAULT_M13_MODELS_DIR


SAMPLE_INPUT_PATH = Path("docs/module13/examples/sample_forecast_input.json")


def _load_sample_payload() -> dict:
    return json.loads(SAMPLE_INPUT_PATH.read_text(encoding="utf-8"))


def test_registry_fails_loudly_on_corrupted_or_missing_artifacts(tmp_path: Path) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 manifest not found.")

    # Copy manifest and corrupt one artifact hash
    tampered = json.loads(DEFAULT_FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    tampered["models"]["180d"]["model_artifact_sha256"] = "0" * 64
    bad_man_path = tmp_path / "bad_manifest.json"
    bad_man_path.write_text(json.dumps(tampered), encoding="utf-8")

    reg = ForecastModelRegistry(manifest_path=bad_man_path, project_root=Path("."))
    with pytest.raises(ForecastRegistryError, match="SHA-256 verification failed"):
        reg.ensure_loaded()

    # Corrupt calibrator file inside isolated temp copy
    tampered_cal = json.loads(DEFAULT_FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    tampered_cal["models"]["90d"]["calibrator_artifact_sha256"] = "f" * 64
    bad_cal_path = tmp_path / "bad_cal_manifest.json"
    bad_cal_path.write_text(json.dumps(tampered_cal), encoding="utf-8")
    reg2 = ForecastModelRegistry(manifest_path=bad_cal_path, project_root=Path("."))
    with pytest.raises(ForecastRegistryError, match="SHA-256 verification failed"):
        reg2.ensure_loaded()

    # Missing manifest fails loudly
    with pytest.raises(ForecastRegistryError, match="Missing Module 13 forecast manifest"):
        ForecastModelRegistry(manifest_path=tmp_path / "nonexistent.json").ensure_loaded()


def test_dual_horizon_residual_delta_inference_intervals_and_reproducibility() -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 artifacts not found.")

    service = EgfrForecastingService(ForecastModelRegistry())
    base_payload = _load_sample_payload()

    for h in (180, 90):
        # Verify feature key shuffling preserves exact ordered inference
        rev_features = dict(reversed(list(base_payload["features"].items())))
        payload = dict(base_payload)
        payload["horizon_days"] = h
        payload["features"] = rev_features

        req = ForecastRequest.model_validate(payload)
        res1 = service.predict(req)
        res2 = service.predict(req)
        assert res1.predicted_future_egfr == res2.predicted_future_egfr
        assert res1.lower_prediction_bound == res2.lower_prediction_bound
        assert res1.upper_prediction_bound == res2.upper_prediction_bound
        assert res1.horizon == f"{h}d"
        assert res1.horizon_days == h
        assert res1.status == "SYNTHETIC_DATA_VALIDATION_ONLY"
        assert res1.clinical_approval_status == "NOT_APPROVED_FOR_CLINICAL_USE"

        # Match exact raw HGBR artifact directly
        raw_model = joblib.load(f"models/module13/step4_advanced/horizon_{h}d/hist_gradient_boosting.joblib")
        X = prepare_forecast_feature_frame(pd.DataFrame([req.features.to_ordered_dict()]))
        expected_pred = round(float(raw_model.predict(X)[0]), 4)
        assert res1.predicted_future_egfr == pytest.approx(expected_pred, abs=1e-4)
        assert res1.predicted_egfr_change == pytest.approx(
            round(res1.predicted_future_egfr - res1.latest_observed_egfr, 4), abs=1e-4
        )
        # Observed vs predicted separation preserved
        assert res1.confirmed_persistent_ckd_stage == req.features.confirmed_ckd_stage
        assert "NOT a confirmed" in res1.predicted_ckd_g_category_note

    # Check all supported interval levels (80, 90, 95) & both coverage modes
    bounds_by_level = {}
    for lvl in (80, 90, 95):
        p = dict(base_payload)
        p["interval_level"] = lvl
        r = service.predict(ForecastRequest.model_validate(p))
        assert np.isfinite(r.predicted_future_egfr)
        assert r.lower_prediction_bound is not None and r.upper_prediction_bound is not None
        assert 1.0 <= r.lower_prediction_bound <= r.predicted_future_egfr <= r.upper_prediction_bound <= 150.0
        bounds_by_level[lvl] = (r.lower_prediction_bound, r.upper_prediction_bound)

    assert bounds_by_level[95][0] <= bounds_by_level[90][0] <= bounds_by_level[80][0]
    assert bounds_by_level[80][1] <= bounds_by_level[90][1] <= bounds_by_level[95][1]

    # Simultaneous mode produces distinct interpretation & wider intervals
    p_sim = dict(base_payload)
    p_sim["coverage_mode"] = "patient_max_simultaneous"
    r_sim = service.predict(ForecastRequest.model_validate(p_sim))
    assert "simultaneous" in r_sim.interval_calibration_metadata.coverage_interpretation.lower()
    assert r_sim.prediction_interval_width >= (bounds_by_level[90][1] - bounds_by_level[90][0])


def test_guardrails_reject_leakage_dialysis_inadequate_history_and_pii() -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 artifacts not found.")

    service = EgfrForecastingService(ForecastModelRegistry())
    base = _load_sample_payload()

    # 1. Reject extra / PII fields
    with pytest.raises(ValidationError):
        bad = dict(base)
        bad["patient_name"] = "Jane Doe"
        ForecastRequest.model_validate(bad)

    with pytest.raises(ValidationError):
        bad_feat = json.loads(json.dumps(base))
        bad_feat["features"]["unexpected_col"] = 1.0
        ForecastRequest.model_validate(bad_feat)

    # 2. Reject future-dated features (latest_source_report_datetime > index_date)
    with pytest.raises(ValidationError, match="FUTURE_FEATURE_TIMESTAMP_LEAKAGE"):
        fut = json.loads(json.dumps(base))
        fut["latest_source_report_datetime"] = "2029-01-01T00:00:00"
        ForecastRequest.model_validate(fut)

    # 3. Reject dialysis
    dial = json.loads(json.dumps(base))
    dial["dialysis_status"] = 1
    with pytest.raises(ForecastGuardrailError, match="DIALYSIS_FORECAST_PROHIBITED"):
        service.predict(ForecastRequest.model_validate(dial))

    dial_dt = json.loads(json.dumps(base))
    dial_dt["dialysis_initiation_date"] = "2020-01-01"
    with pytest.raises(ForecastGuardrailError, match="DIALYSIS_FORECAST_PROHIBITED"):
        service.predict(ForecastRequest.model_validate(dial_dt))

    # 4. Reject non-outpatient or insufficient history
    inpat = json.loads(json.dumps(base))
    inpat["is_outpatient_index"] = False
    with pytest.raises(ForecastGuardrailError, match="NON_OUTPATIENT_INDEX_REJECTED"):
        service.predict(ForecastRequest.model_validate(inpat))

    short_hist = json.loads(json.dumps(base))
    short_hist["egfr_history_obs_count"] = 1
    with pytest.raises(ForecastGuardrailError, match="INSUFFICIENT_HISTORICAL_OBSERVATIONS"):
        service.predict(ForecastRequest.model_validate(short_hist))

    short_span = json.loads(json.dumps(base))
    short_span["egfr_history_span_days"] = 20.0
    with pytest.raises(ForecastGuardrailError, match="INSUFFICIENT_HISTORICAL_OBSERVATIONS"):
        service.predict(ForecastRequest.model_validate(short_span))


def test_warning_codes_for_90d_early_ckd_aki_and_extreme_changes() -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 artifacts not found.")

    service = EgfrForecastingService(ForecastModelRegistry())
    base = _load_sample_payload()

    # Early CKD G1-G2 at 90 days must warn without narrowing/suppressing intervals
    early90 = json.loads(json.dumps(base))
    early90["horizon_days"] = 90
    early90["features"]["latest_egfr"] = 78.0
    early90["features"]["latest_egfr_category"] = "G2"
    early90["features"]["egfr_ols_intercept_at_t0"] = 78.0
    early90["features"]["confirmed_ckd_stage"] = "G2"
    r_early = service.predict(ForecastRequest.model_validate(early90))
    assert "EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL" in r_early.warning_codes
    assert r_early.prediction_interval_width is not None and r_early.prediction_interval_width > 15.0

    # AKI window & extreme change warnings
    aki_ext = json.loads(json.dumps(base))
    aki_ext["index_in_aki_window"] = True
    aki_ext["extreme_change_flag"] = True
    r_aki = service.predict(ForecastRequest.model_validate(aki_ext))
    assert "ACTIVE_AKI_WINDOW_INPUT" in r_aki.warning_codes
    assert "EXTREME_EGFR_TRAJECTORY_OR_CHANGE" in r_aki.warning_codes


def test_cli_execution_and_all_module_seals_unchanged(tmp_path: Path) -> None:
    if not DEFAULT_FORECAST_MANIFEST_PATH.exists():
        pytest.skip("Packaged Module 13 artifacts not found.")

    out_json = tmp_path / "cli_out.json"
    rc = run_cli(
        [
            "--input",
            str(SAMPLE_INPUT_PATH),
            "--horizon",
            "180",
            "--interval",
            "90",
            "--output",
            str(out_json),
        ]
    )
    assert rc == 0
    cli_res = json.loads(out_json.read_text(encoding="utf-8"))
    ref_180 = json.loads(
        Path("docs/module13/examples/sample_forecast_output_180d.json").read_text(encoding="utf-8")
    )
    assert cli_res["predicted_future_egfr"] == ref_180["predicted_future_egfr"]
    assert cli_res["lower_prediction_bound"] == ref_180["lower_prediction_bound"]
    assert cli_res["upper_prediction_bound"] == ref_180["upper_prediction_bound"]

    # Verify all upstream seals & checksums remain untouched
    proj = Path(".")
    m11_locks = verify_module11_locked_checksums(proj)
    assert all(v["intact"] for v in m11_locks.values())

    split_man = json.loads(
        (proj / DEFAULT_FORECASTING_OUT_DIR / "patient_split_manifest.json").read_text(encoding="utf-8")
    )
    manifest = json.loads(DEFAULT_FORECAST_MANIFEST_PATH.read_text(encoding="utf-8"))
    for h in SUPPORTED_HORIZONS:
        hk = f"{h}d"
        assert sha256_file(proj / DEFAULT_FORECASTING_OUT_DIR / f"horizon_{hk}" / "test.parquet") == EXPECTED_TEST_SHA256[h]
        assert sha256_file(proj / DEFAULT_FORECASTING_OUT_DIR / f"horizon_{hk}" / "test.parquet") == split_man["artifact_sha256"][f"horizon_{hk}/test.parquet"]
        adv_meta = json.loads((proj / DEFAULT_M13_ADVANCED_MODELS_DIR / f"horizon_{hk}" / "model_metadata.json").read_text(encoding="utf-8"))
        assert _baseline_checksum_snapshot(proj / DEFAULT_M13_MODELS_DIR / f"horizon_{hk}") == adv_meta["baseline_hashes_verified"]
        assert sha256_file(proj / manifest["models"][hk]["calibrator_artifact_path"]) == manifest["models"][hk]["calibrator_artifact_sha256"]
        assert sha256_file(proj / manifest["models"][hk]["model_artifact_path"]) == manifest["models"][hk]["model_artifact_sha256"]
        assert (proj / DEFAULT_M13_FINAL_EVAL_DIR / f"horizon_{hk}" / "test_predictions.parquet").exists()

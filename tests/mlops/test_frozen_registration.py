"""Unit and verification tests for Module 14.3 provenance-honest MLflow registration."""

from __future__ import annotations

from pathlib import Path

from predictmed.mlops.frozen_registration import (
    MODULE_11_EXPERIMENT_NAME,
    MODULE_13_EXPERIMENT_NAME,
    PROVENANCE_TAGS,
    REGISTERED_MODEL_NAMES,
    _collect_module11_payload,
    _collect_module13_payload,
    build_module11_signature,
    build_module13_signature,
    verify_frozen_artifacts_integrity,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_integrity_verification_and_all_supporting_paths_exist() -> None:
    integrity = verify_frozen_artifacts_integrity(PROJECT_ROOT)
    assert integrity["m11_registry_version"] == "module11-v1.1.0"
    assert integrity["m13_registry_version"] == "module13-egfr-v1.1.0"
    assert all(c["matches_expected"] for c in integrity["checks"])

    for horizon in (90, 180):
        p11 = _collect_module11_payload(PROJECT_ROOT, horizon, integrity["m11_manifest"])
        for paths in p11["supporting_artifacts"].values():
            for p in paths:
                assert p.exists(), f"Missing M11 supporting artifact: {p}"
        assert "cv.pr_auc_mean" in p11["metrics"]
        assert "val.pr_auc" in p11["metrics"]
        assert "locked_test.pr_auc" in p11["metrics"]

        p13 = _collect_module13_payload(PROJECT_ROOT, horizon, integrity["m13_manifest"])
        for paths in p13["supporting_artifacts"].values():
            for p in paths:
                assert p.exists(), f"Missing M13 supporting artifact: {p}"
        assert "cv.mae_patient_balanced" in p13["metrics"]
        assert "val.mae_patient_balanced" in p13["metrics"]
        assert "locked_test.mae_patient_balanced" in p13["metrics"]


def test_signatures_match_frozen_feature_contracts() -> None:
    sig11 = build_module11_signature()
    assert len(sig11.inputs.inputs) == 55
    assert sig11.outputs.inputs[0].name == "calibrated_probability"

    sig13 = build_module13_signature()
    assert len(sig13.inputs.inputs) == 67
    assert sig13.outputs.inputs[0].name == "predicted_egfr"


def test_provenance_and_naming_contracts() -> None:
    assert MODULE_11_EXPERIMENT_NAME == "PredictMed_Module11_CKD_Risk"
    assert MODULE_13_EXPERIMENT_NAME == "PredictMed_Module13_eGFR_Forecasting"
    assert REGISTERED_MODEL_NAMES == {
        ("module11", 90): "predictmed-module11-ckd-risk-90d",
        ("module11", 180): "predictmed-module11-ckd-risk-180d",
        ("module13", 90): "predictmed-module13-egfr-forecast-90d",
        ("module13", 180): "predictmed-module13-egfr-forecast-180d",
    }
    assert PROVENANCE_TAGS["provenance_origin"] == "reconstructed_from_saved_reports"
    assert PROVENANCE_TAGS["artifact_origin"] == "backfilled_frozen_artifact"
    assert PROVENANCE_TAGS["mlflow_live_tracked"] == "false"
    assert PROVENANCE_TAGS["governance_status"] == "SYNTHETIC_DATA_VALIDATION_ONLY"
    assert PROVENANCE_TAGS["clinical_validation"] == "NOT_CLINICALLY_VALIDATED"
    assert PROVENANCE_TAGS["approved_for_clinical_use"] == "false"

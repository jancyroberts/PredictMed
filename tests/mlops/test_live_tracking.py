"""Unit and safeguard tests for Module 14.4 live MLflow tracking helpers."""

from __future__ import annotations

import json
import math
from pathlib import Path

import joblib
import pytest
from sklearn.dummy import DummyClassifier

from predictmed.mlops.pipeline_tracking import (
    module11_experiment_name,
    module13_experiment_name,
    track_module11_calibration,
    track_module11_training,
    track_module13_training,
)
from predictmed.mlops.tracking import (
    GOVERNANCE_SYNTHETIC_ONLY,
    PROVENANCE_LIVE_EVALUATION,
    PROVENANCE_LIVE_TRAINING,
    MlflowTracker,
    build_live_run_tags,
    resolve_tracking_config,
    validate_metric_names,
)


def test_resolve_tracking_config_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PREDICTMED_MLFLOW_ENABLED", raising=False)
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    assert resolve_tracking_config() == (False, None)

    monkeypatch.setenv("PREDICTMED_MLFLOW_ENABLED", "true")
    assert resolve_tracking_config() == (True, "http://127.0.0.1:5000")
    assert resolve_tracking_config(enabled=False) == (False, None)

    monkeypatch.setenv("PREDICTMED_MLFLOW_ENABLED", "false")
    assert resolve_tracking_config(tracking_uri="http://127.0.0.1:5000") == (False, None)
    assert resolve_tracking_config(enabled=True) == (True, "http://127.0.0.1:5000")


def test_provenance_tags_and_experiment_separation() -> None:
    assert module11_experiment_name(90) != module11_experiment_name(180)
    assert module13_experiment_name(90) != module13_experiment_name(180)

    tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_TRAINING,
        predictmed_module="module11_step2_training",
        horizon_days=90,
        model_version="module11-test",
        feature_contract_count=55,
        feature_contract_sha256="abc123",
    )
    assert tags["provenance_origin"] == PROVENANCE_LIVE_TRAINING
    assert tags["governance_status"] == GOVERNANCE_SYNTHETIC_ONLY
    assert tags["mlflow_live_tracked"] == "true"

    eval_tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_EVALUATION,
        predictmed_module="module13_step5_evaluation",
        horizon_days=180,
        model_version="module13-test",
        feature_contract_count=67,
    )
    assert eval_tags["provenance_origin"] == PROVENANCE_LIVE_EVALUATION

    with pytest.raises(ValueError):
        build_live_run_tags(
            provenance_origin="reconstructed_from_saved_reports",
            predictmed_module="module11",
            horizon_days=90,
            model_version="x",
            feature_contract_count=55,
        )


def test_locked_test_metric_guard_prevents_tuning_leakage() -> None:
    with pytest.raises(ValueError, match="forbidden"):
        validate_metric_names({"locked_test.pr_auc": 0.9}, allow_locked_test=False)

    with pytest.raises(ValueError, match="forbidden"):
        validate_metric_names({"test.mae": 1.2}, allow_locked_test=False)

    cleaned = validate_metric_names(
        {"val.pr_auc": 0.55, "nan_metric": math.nan, "flag": True, "skip": "abc"},
        allow_locked_test=False,
    )
    assert cleaned == {"val.pr_auc": 0.55}

    allowed = validate_metric_names({"locked_test.pr_auc": 0.55}, allow_locked_test=True)
    assert allowed == {"locked_test.pr_auc": 0.55}


def test_graceful_fallback_when_tracking_server_unavailable(tmp_path: Path) -> None:
    tracker = MlflowTracker(
        enabled=True,
        tracking_uri="http://127.0.0.1:59999",
        connect_timeout_seconds=0.2,
    )
    assert tracker.requested_enabled is True
    assert tracker.available is False
    assert tracker.degraded_reason is not None

    with tracker.start_run(
        experiment_name="PredictMed_Unavailable_Test",
        run_name="noop_parent",
        tags=build_live_run_tags(
            provenance_origin=PROVENANCE_LIVE_TRAINING,
            predictmed_module="smoke",
            horizon_days=90,
            model_version="toy-v0",
            feature_contract_count=55,
        ),
    ) as parent:
        assert parent.active is False
        parent.log_params({"alpha": 0.1})
        parent.log_metrics({"val.pr_auc": 0.5}, allow_locked_test=False)
        parent.log_dict_artifact({"ok": True}, "summary.json")

    toy_art = tmp_path / "toy_dummy.joblib"
    joblib.dump(DummyClassifier(strategy="most_frequent").fit([[0], [1]], [0, 1]), toy_art)
    (tmp_path / "training_config.json").write_text(json.dumps({"horizon_days": 90}), encoding="utf-8")
    (tmp_path / "calibration_config.json").write_text(
        json.dumps({"calibration_fit_strategy": "toy", "calibration_selection_split": "val"}),
        encoding="utf-8",
    )
    (tmp_path / "thresholds.json").write_text(json.dumps({"toy": {}}), encoding="utf-8")
    (tmp_path / "model_metadata.json").write_text(json.dumps({"horizon_days": 180}), encoding="utf-8")

    m11_res = track_module11_training(
        horizon_days=90,
        config_payload={"cv_strategy": "toy", "random_seed": 42},
        model_results={
            "toy_clf": {
                "best_params": {"strategy": "most_frequent"},
                "cv_pr_auc_mean": 0.5,
                "validation_metrics": {"pr_auc": 0.51, "roc_auc": 0.52, "brier_score": 0.25},
                "artifact_path": str(toy_art),
            }
        },
        selected_model="toy_clf",
        models_dir=tmp_path,
        track_mlflow=True,
        mlflow_tracking_uri="http://127.0.0.1:59999",
    )
    assert m11_res["tracked"] is False

    m11_cal = track_module11_calibration(
        horizon_days=90,
        cal_config={"calibration_fit_strategy": "toy", "calibration_selection_split": "val"},
        model_results={"toy_clf": {"selected_calibration": "raw", "methods": {"raw": {}}, "thresholds": {}}},
        selected_final_model="toy_clf",
        models_dir=tmp_path,
        track_mlflow=True,
        mlflow_tracking_uri="http://127.0.0.1:59999",
    )
    assert m11_cal["tracked"] is False

    m13_res = track_module13_training(
        horizon_days=180,
        stage_label="module13_step4_advanced",
        metadata={"horizon_role": "PRIMARY", "selected_model": "toy_reg"},
        model_reports={
            "toy_reg": {
                "best_hyperparameters": {"target_mode": "residual_delta"},
                "best_cv_mae_patient_balanced": 2.5,
                "validation_evaluation": {"overall": {"mae_patient_balanced": 2.4}},
                "artifact_path": str(toy_art),
            }
        },
        models_dir=tmp_path,
        track_mlflow=True,
        mlflow_tracking_uri="http://127.0.0.1:59999",
    )
    assert m13_res["tracked"] is False

"""Register existing frozen Module 11 and Module 13 models into MLflow without retraining.

All metrics, hyperparameters, configurations, and artifact hashes are reconstructed strictly
from previously validated saved reports and frozen manifests on disk. Every MLflow run and
registered model carries explicit provenance tags distinguishing offline backfilled artifacts
from future live MLflow training runs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import mlflow
import pandas as pd
from mlflow.models.signature import ModelSignature
from mlflow.tracking import MlflowClient
from mlflow.types.schema import ColSpec, DataType, Schema

from predictmed.forecasting.config import (
    FORECASTING_MODEL_FEATURES,
    MODULE_11_LOCKED_TEST_SHA256,
)
from predictmed.forecasting.registry import (
    DEFAULT_FORECAST_MANIFEST_PATH,
    ForecastModelRegistry,
)
from predictmed.ml.dataset_prep import (
    BINARY_FEATURES,
    CATEGORICAL_FEATURES,
    MODEL_FEATURES,
)
from predictmed.ml.model_registry import (
    DEFAULT_MODEL_MANIFEST_PATH,
    ModelRegistry,
)

DEFAULT_MLFLOW_TRACKING_URI = "http://127.0.0.1:5000"
MODULE_11_EXPERIMENT_NAME = "PredictMed_Module11_CKD_Risk"
MODULE_13_EXPERIMENT_NAME = "PredictMed_Module13_eGFR_Forecasting"

REGISTERED_MODEL_NAMES: dict[tuple[str, int], str] = {
    ("module11", 90): "predictmed-module11-ckd-risk-90d",
    ("module11", 180): "predictmed-module11-ckd-risk-180d",
    ("module13", 90): "predictmed-module13-egfr-forecast-90d",
    ("module13", 180): "predictmed-module13-egfr-forecast-180d",
}

PROVENANCE_TAGS: dict[str, str] = {
    "provenance_origin": "reconstructed_from_saved_reports",
    "artifact_origin": "backfilled_frozen_artifact",
    "mlflow_live_tracked": "false",
    "governance_status": "SYNTHETIC_DATA_VALIDATION_ONLY",
    "clinical_validation": "NOT_CLINICALLY_VALIDATED",
    "approved_for_clinical_use": "false",
}

_INTEGER_NUMERIC_FEATURES: frozenset[str] = frozenset(
    {
        "egfr_count_365d",
        "uacr_count_365d",
        "aki_episodes_365d",
        "egfr_count_90d",
        "egfr_count_180d",
        "egfr_prior_drop_with_recovery_flag",
    }
)
_OPTIONAL_CATEGORICAL_FEATURES: frozenset[str] = frozenset(
    {"confirmed_ckd_stage", "latest_uacr_category"}
)


def sha256_file(path: Path | str) -> str:
    """Compute hex SHA-256 checksum of a file without modifying it."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class FrozenModule11PyfuncModel(mlflow.pyfunc.PythonModel):
    """Thin MLflow pyfunc wrapper loading the frozen calibrated Module 11 `.joblib` verbatim."""

    def load_context(self, context: mlflow.pyfunc.PythonModelContext) -> None:
        self._pipeline = joblib.load(context.artifacts["frozen_calibrated_joblib"])

    def predict(self, context: Any, model_input: pd.DataFrame) -> pd.DataFrame:
        ordered = model_input[list(MODEL_FEATURES)]
        probs = self._pipeline.predict_proba(ordered)[:, 1]
        return pd.DataFrame({"calibrated_probability": probs.astype(float)})


class FrozenModule13PyfuncModel(mlflow.pyfunc.PythonModel):
    """Thin MLflow pyfunc wrapper loading the frozen Module 13 forecasting `.joblib` verbatim."""

    def load_context(self, context: mlflow.pyfunc.PythonModelContext) -> None:
        self._pipeline = joblib.load(context.artifacts["frozen_forecast_joblib"])

    def predict(self, context: Any, model_input: pd.DataFrame) -> pd.DataFrame:
        ordered = model_input[list(FORECASTING_MODEL_FEATURES)]
        preds = self._pipeline.predict(ordered)
        return pd.DataFrame({"predicted_egfr": preds.astype(float)})


def _feature_colspec(name: str) -> ColSpec:
    """Map canonical PredictMed feature contracts to MLflow ColSpec without fake data."""
    if name in CATEGORICAL_FEATURES:
        return ColSpec(
            DataType.string,
            name,
            required=name not in _OPTIONAL_CATEGORICAL_FEATURES,
        )
    if name in BINARY_FEATURES or name in _INTEGER_NUMERIC_FEATURES:
        return ColSpec(DataType.long, name, required=False)
    return ColSpec(DataType.double, name, required=False)


def build_module11_signature() -> ModelSignature:
    """Derive Module 11 MLflow signature strictly from the 55-feature contract."""
    inputs = Schema([_feature_colspec(col) for col in MODEL_FEATURES])
    outputs = Schema([ColSpec(DataType.double, "calibrated_probability", required=True)])
    return ModelSignature(inputs=inputs, outputs=outputs)


def build_module13_signature() -> ModelSignature:
    """Derive Module 13 MLflow signature strictly from the 67-feature contract."""
    inputs = Schema([_feature_colspec(col) for col in FORECASTING_MODEL_FEATURES])
    outputs = Schema([ColSpec(DataType.double, "predicted_egfr", required=True)])
    return ModelSignature(inputs=inputs, outputs=outputs)


@dataclass(frozen=True)
class ArtifactCheckRecord:
    """Checksum verification record for one preserved artifact or locked test file."""

    name: str
    path: str
    expected_sha256: str | None
    actual_sha256: str
    matches_expected: bool


def _resolve(project_root: Path, rel_or_abs: str | Path) -> Path:
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (project_root / p)


def verify_frozen_artifacts_integrity(project_root: Path | str = ".") -> dict[str, Any]:
    """Verify frozen manifests, binaries, registries, and locked test partition SHA-256s."""
    root = Path(project_root).resolve()

    m11_manifest_path = _resolve(root, DEFAULT_MODEL_MANIFEST_PATH)
    m13_manifest_path = _resolve(root, DEFAULT_FORECAST_MANIFEST_PATH)
    m11_manifest = json.loads(m11_manifest_path.read_text(encoding="utf-8"))
    m13_manifest = json.loads(m13_manifest_path.read_text(encoding="utf-8"))

    checks: list[ArtifactCheckRecord] = []

    def check_file(name: str, path: Path, expected: str | None) -> None:
        if not path.exists():
            raise FileNotFoundError(f"Missing required artifact ({name}): {path}")
        actual = sha256_file(path)
        matches = True if expected is None else (actual == expected)
        if not matches:
            raise ValueError(
                f"SHA-256 mismatch for {name} ({path}): expected={expected}, actual={actual}"
            )
        checks.append(
            ArtifactCheckRecord(
                name=name,
                path=str(path.relative_to(root)),
                expected_sha256=expected,
                actual_sha256=actual,
                matches_expected=matches,
            )
        )

    # Module 11 artifacts & locked test partitions
    for hk in ("90d", "180d"):
        entry = m11_manifest["models"][hk]
        check_file(
            f"m11_{hk}_calibrated_model",
            _resolve(root, entry["model_artifact_path"]),
            entry["model_artifact_sha256"],
        )
        check_file(
            f"m11_{hk}_base_model",
            _resolve(root, entry["base_model_artifact_path"]),
            entry["base_model_artifact_sha256"],
        )
        check_file(
            f"m11_{hk}_training_config",
            _resolve(root, entry["training_config_path"]),
            entry["training_config_sha256"],
        )
        check_file(
            f"m11_{hk}_calibration_config",
            _resolve(root, entry["calibration_config_path"]),
            entry["calibration_config_sha256"],
        )
        check_file(
            f"m11_{hk}_thresholds",
            _resolve(root, entry["thresholds_config_path"]),
            entry["thresholds_config_sha256"],
        )
        locked_rel, locked_sha = MODULE_11_LOCKED_TEST_SHA256[f"horizon_{hk}"]
        check_file(
            f"m11_{hk}_locked_test_parquet",
            _resolve(root, locked_rel),
            entry.get("locked_test_parquet_sha256_ref") or locked_sha,
        )

    # Module 13 artifacts & locked test partitions
    for hk in ("90d", "180d"):
        entry = m13_manifest["models"][hk]
        ev_meta_path = _resolve(root, entry["evaluation_metadata_path"])
        ev_meta = json.loads(ev_meta_path.read_text(encoding="utf-8"))
        check_file(
            f"m13_{hk}_frozen_model",
            _resolve(root, entry["model_artifact_path"]),
            entry["model_artifact_sha256"],
        )
        check_file(
            f"m13_{hk}_feature_manifest",
            _resolve(root, entry["feature_manifest_path"]),
            entry["feature_manifest_sha256"],
        )
        check_file(
            f"m13_{hk}_conformal_calibrator",
            _resolve(root, entry["calibrator_artifact_path"]),
            entry["calibrator_artifact_sha256"],
        )
        check_file(
            f"m13_{hk}_locked_test_parquet",
            root / f"data/processed/v1.1/forecasting_datasets/horizon_{hk}/test.parquet",
            ev_meta["sealed_test_parquet_sha256"],
        )

    # Verify runtime serving registries still load cleanly (isolated from MLflow)
    m11_reg = ModelRegistry(models_dir=root / "models/module11", manifest_path=m11_manifest_path)
    m11_reg.ensure_loaded()
    m13_reg = ForecastModelRegistry(manifest_path=m13_manifest_path, project_root=root)
    m13_reg.ensure_loaded()

    return {
        "m11_manifest": m11_manifest,
        "m13_manifest": m13_manifest,
        "m11_registry_version": m11_reg.get_manifest()["model_version"],
        "m13_registry_version": m13_reg.get_manifest()["model_version"],
        "checks": [asdict(c) for c in checks],
    }


def _ensure_experiment(client: MlflowClient, name: str, tags: dict[str, str]) -> str:
    existing = client.get_experiment_by_name(name)
    if existing is not None:
        if existing.lifecycle_stage != "active":
            client.restore_experiment(existing.experiment_id)
        for k, v in tags.items():
            client.set_experiment_tag(existing.experiment_id, k, v)
        return existing.experiment_id
    return client.create_experiment(name=name, tags=tags)


def _find_existing_registered_version(
    client: MlflowClient,
    *,
    registered_model_name: str,
    expected_artifact_sha256: str,
    expected_model_version: str,
) -> Any | None:
    try:
        versions = client.search_model_versions(f"name='{registered_model_name}'")
    except Exception:
        return None
    for mv in versions:
        tags = mv.tags or {}
        if (
            tags.get("source_artifact_sha256") == expected_artifact_sha256
            and tags.get("predictmed_model_version") == expected_model_version
            and tags.get("provenance_origin") == PROVENANCE_TAGS["provenance_origin"]
        ):
            return mv
    return None


def _read_module11_metrics_from_csv(csv_path: Path, horizon_key: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["horizon"] == horizon_key and row["model"] == "xgboost":
                out[row["operating_point"]] = row
    return out


def _collect_module11_payload(root: Path, horizon_days: int, manifest: dict[str, Any]) -> dict[str, Any]:
    hk = f"{horizon_days}d"
    entry = manifest["models"][hk]
    train_cfg = json.loads(_resolve(root, entry["training_config_path"]).read_text(encoding="utf-8"))
    cal_cfg = json.loads(_resolve(root, entry["calibration_config_path"]).read_text(encoding="utf-8"))
    step2 = json.loads((root / "docs/MODULE_11_STEP_2_TRAINING_METRICS.json").read_text(encoding="utf-8"))
    xgb_step2 = step2[hk]["models"]["xgboost"]
    csv_rows = _read_module11_metrics_from_csv(
        root / "docs/module11/MODULE_11_STEP_5_COMPLETE_METRICS.csv", hk
    )
    max_f1_row = csv_rows["max_f1"]
    scr_row = csv_rows["high_sensitivity_screening"]

    params: dict[str, Any] = {
        "module": "module11_ckd_deterioration",
        "predictmed_model_version": manifest["model_version"],
        "training_dataset_version": manifest["training_dataset_version"],
        "horizon_days": horizon_days,
        "algorithm": entry["algorithm"],
        "selected_model_key": entry["selected_model_key"],
        "calibration_method": entry["calibration_method"],
        "calibration_fit_strategy": cal_cfg["calibration_fit_strategy"],
        "calibration_selection_split": cal_cfg["calibration_selection_split"],
        "cv_strategy": train_cfg["cv_strategy"],
        "random_seed": train_cfg["random_seed"],
        "feature_count": entry["feature_count"],
        "feature_manifest_sha256": manifest["feature_manifest_sha256"],
        "train_examples": train_cfg["train_examples"],
        "train_patients": train_cfg["train_patients"],
        "train_positives": train_cfg["train_positives"],
        "validation_examples": train_cfg["validation_examples"],
        "validation_patients": train_cfg["validation_patients"],
        "validation_positives": train_cfg["validation_positives"],
        "threshold_default_0_50": entry["selected_thresholds"]["default_0_50"],
        "threshold_max_f1": entry["selected_thresholds"]["max_f1"],
        "threshold_high_sensitivity_screening": entry["selected_thresholds"][
            "high_sensitivity_screening"
        ],
        "source_model_artifact_path": entry["model_artifact_path"],
        "source_model_artifact_sha256": entry["model_artifact_sha256"],
        "source_base_model_artifact_sha256": entry["base_model_artifact_sha256"],
        "locked_test_parquet_sha256_ref": entry["locked_test_parquet_sha256_ref"],
        "original_created_at_utc": manifest["created_at"],
    }
    for k, v in xgb_step2.get("best_params", {}).items():
        params[f"xgb_{k}"] = v

    metrics: dict[str, float] = {
        # Cross-validation & validation metrics (clearly separated from locked test)
        "cv.pr_auc_mean": float(max_f1_row["cv_pr_auc"]),
        "val.pr_auc": float(max_f1_row["validation_pr_auc"]),
        "val.roc_auc": float(max_f1_row["val_roc_auc"]),
        "val.raw_brier": float(max_f1_row["val_raw_brier"]),
        "val.raw_ece": float(max_f1_row["val_raw_ece"]),
        "val.cal_brier": float(max_f1_row["val_cal_brier"]),
        "val.cal_ece": float(max_f1_row["val_cal_ece"]),
        "val.max_f1_precision": float(max_f1_row["val_precision"]),
        "val.max_f1_recall": float(max_f1_row["val_recall_sensitivity"]),
        "val.max_f1_specificity": float(max_f1_row["val_specificity"]),
        "val.max_f1": float(max_f1_row["val_f1"]),
        "val.screening_precision": float(scr_row["val_precision"]),
        "val.screening_recall": float(scr_row["val_recall_sensitivity"]),
        "val.screening_specificity": float(scr_row["val_specificity"]),
        "val.screening_f1": float(scr_row["val_f1"]),
        # Locked test metrics (verified read-only from saved Step 11.4 / 11.5 report)
        "locked_test.pr_auc": float(max_f1_row["test_pr_auc"]),
        "locked_test.roc_auc": float(max_f1_row["test_roc_auc"]),
        "locked_test.brier_score": float(max_f1_row["test_brier"]),
        "locked_test.ece": float(max_f1_row["test_ece"]),
        "locked_test.max_f1_precision": float(max_f1_row["precision"]),
        "locked_test.max_f1_recall": float(max_f1_row["recall_sensitivity"]),
        "locked_test.max_f1_specificity": float(max_f1_row["specificity"]),
        "locked_test.max_f1": float(max_f1_row["f1"]),
        "locked_test.screening_precision": float(scr_row["precision"]),
        "locked_test.screening_recall": float(scr_row["recall_sensitivity"]),
        "locked_test.screening_specificity": float(scr_row["specificity"]),
        "locked_test.screening_f1": float(scr_row["f1"]),
        "locked_test.screening_alert_rate": float(scr_row["alert_rate"]),
    }

    supporting_artifacts: dict[str, list[Path]] = {
        "base_model": [_resolve(root, entry["base_model_artifact_path"])],
        "configs": [
            _resolve(root, entry["training_config_path"]),
            _resolve(root, entry["calibration_config_path"]),
            _resolve(root, entry["thresholds_config_path"]),
        ],
        "manifests": [_resolve(root, DEFAULT_MODEL_MANIFEST_PATH)],
        "reports": [
            _resolve(root, manifest["evaluation_report_references"]["step1_dataset_verification"]),
            _resolve(root, manifest["evaluation_report_references"]["step2_training_metrics"]),
            _resolve(root, manifest["evaluation_report_references"]["step3_calibration_metrics"]),
            _resolve(root, manifest["evaluation_report_references"]["step4_final_test_metrics"]),
            _resolve(root, manifest["evaluation_report_references"]["step5_comprehensive_comparison"]),
            _resolve(root, manifest["evaluation_report_references"]["step5_final_selection"]),
            root / "docs/MODULE_11_STEP_4_MODEL_COMPARISON.csv",
            root / "docs/module11/MODULE_11_STEP_5_COMPLETE_METRICS.csv",
            root / "docs/module11/MODULE_11_STEP_6_MODEL_PACKAGING_REPORT.md",
        ],
        "plots": [
            root / f"docs/plots/horizon_{hk}_prob_dist.svg",
            root / f"docs/plots/horizon_{hk}_reliability.svg",
            root / f"docs/plots/horizon_{hk}_test_confusion_matrices.svg",
            root / f"docs/plots/horizon_{hk}_test_pr_roc_curves.svg",
            root / f"docs/plots/horizon_{hk}_test_reliability.svg",
            root / "docs/plots/module11_step4_model_comparison.svg",
            root / f"docs/plots/module11/horizon_{hk}_model_comparison.svg",
            root / "docs/plots/module11/calibration_comparison.svg",
            root / "docs/plots/module11/feature_importance_comparison.svg",
            root / "docs/plots/module11/subgroup_performance_comparison.svg",
            root / "docs/plots/module11/threshold_performance_comparison.svg",
            root / "docs/plots/module11/validation_vs_test_performance.svg",
        ],
    }

    return {
        "entry": entry,
        "params": params,
        "metrics": metrics,
        "supporting_artifacts": supporting_artifacts,
    }


def _collect_module13_payload(root: Path, horizon_days: int, manifest: dict[str, Any]) -> dict[str, Any]:
    hk = f"{horizon_days}d"
    entry = manifest["models"][hk]
    adv_dir = root / f"models/module13/step4_advanced/horizon_{hk}"
    ev_dir = root / f"models/module13/step5_final_evaluation/horizon_{hk}"

    adv_meta = json.loads((adv_dir / "model_metadata.json").read_text(encoding="utf-8"))
    val_rep = json.loads(_resolve(root, entry["training_validation_report_ref"]).read_text(encoding="utf-8"))
    ev_meta = json.loads(_resolve(root, entry["evaluation_metadata_path"]).read_text(encoding="utf-8"))
    test_rep = json.loads(_resolve(root, entry["locked_test_evaluation_report_ref"]).read_text(encoding="utf-8"))
    cal_cfg = json.loads(_resolve(root, entry["calibrator_artifact_path"]).read_text(encoding="utf-8"))

    hgb_val = val_rep["advanced_models"]["hist_gradient_boosting"]
    val_overall = hgb_val["validation_evaluation"]["overall"]
    test_hgb = test_rep["models_test_evaluation"]["hist_gradient_boosting"]
    test_overall = test_hgb["overall"]
    test_dir = test_hgb["direction_agreement"]
    intervals = test_rep["prediction_intervals_test_primary"]

    params: dict[str, Any] = {
        "module": "module13_egfr_forecasting",
        "predictmed_model_version": manifest["model_version"],
        "inference_schema_version": manifest["inference_schema_version"],
        "dataset_version": manifest["dataset_version"],
        "horizon_days": horizon_days,
        "horizon_role": entry["horizon_role"],
        "model_family": entry["model_family"],
        "inference_mode": entry["inference_mode"],
        "clip_bounds": json.dumps(entry["clip_bounds"]),
        "cv_strategy": adv_meta["cv_strategy"],
        "random_seed": adv_meta["random_seed"],
        "feature_count": entry["feature_count"],
        "feature_list_sha256": manifest["feature_list_sha256"],
        "feature_manifest_sha256": entry["feature_manifest_sha256"],
        "conformal_strategy": cal_cfg["primary_strategy"]["strategy"],
        "conformal_source": cal_cfg["calibration_source"],
        "conformal_oof_examples": cal_cfg["oof_examples"],
        "conformal_oof_patients": cal_cfg["oof_patients"],
        "conformal_calibrator_sha256": entry["calibrator_artifact_sha256"],
        "train_examples": adv_meta["train_examples"],
        "train_patients": adv_meta["train_patients"],
        "validation_examples": adv_meta["validation_examples"],
        "validation_patients": adv_meta["validation_patients"],
        "test_examples": ev_meta["test_examples"],
        "test_patients": ev_meta["test_patients"],
        "direction_stability_band_egfr": ev_meta["direction_stability_band_egfr"],
        "source_model_artifact_path": entry["model_artifact_path"],
        "source_model_artifact_sha256": entry["model_artifact_sha256"],
        "locked_test_parquet_sha256_ref": entry["locked_test_parquet_sha256_ref"],
        "original_trained_at_utc": adv_meta["trained_at_utc"],
        "original_evaluated_at_utc": ev_meta["evaluated_at_utc"],
        "original_manifest_created_at_utc": manifest["created_at"],
    }
    for k, v in ev_meta.get("frozen_hyperparameters", {}).items():
        params[f"hgb_{k}"] = v

    metrics: dict[str, float] = {
        # Cross-validation & validation metrics
        "cv.mae_patient_balanced": float(hgb_val["best_cv_mae_patient_balanced"]),
        "val.mae_patient_balanced": float(val_overall["mae_patient_balanced"]),
        "val.rmse_patient_balanced": float(val_overall["rmse_patient_balanced"]),
        "val.r2_patient_balanced": float(val_overall["r2_patient_balanced"]),
        "val.mae_visit_weighted": float(val_overall["mae_visit_weighted"]),
        "val.rmse_visit_weighted": float(val_overall["rmse_visit_weighted"]),
        "val.r2_visit_weighted": float(val_overall["r2_visit_weighted"]),
        "val.median_abs_error": float(val_overall["median_abs_error"]),
        "val.p95_abs_error": float(val_overall["p95_abs_error"]),
        "val.bias_patient_balanced": float(val_overall["bias_patient_balanced"]),
        # Locked test point-forecast, direction & conformal interval metrics
        "locked_test.mae_patient_balanced": float(test_overall["mae_patient_balanced"]),
        "locked_test.rmse_patient_balanced": float(test_overall["rmse_patient_balanced"]),
        "locked_test.r2_patient_balanced": float(test_overall["r2_patient_balanced"]),
        "locked_test.mae_visit_weighted": float(test_overall["mae_visit_weighted"]),
        "locked_test.rmse_visit_weighted": float(test_overall["rmse_visit_weighted"]),
        "locked_test.r2_visit_weighted": float(test_overall["r2_visit_weighted"]),
        "locked_test.median_abs_error": float(test_overall["median_abs_error"]),
        "locked_test.p95_abs_error": float(test_overall["p95_abs_error"]),
        "locked_test.bias_patient_balanced": float(test_overall["bias_patient_balanced"]),
        "locked_test.dir_accuracy_patient_balanced": float(test_dir["accuracy_patient_balanced"]),
        "locked_test.dir_macro_f1": float(test_dir["macro_f1"]),
        "locked_test.worsen_recall": float(test_dir["per_class"]["worsening"]["recall"]),
        "locked_test.interval_80_coverage_pat_bal": float(
            intervals["80%"]["empirical_coverage_patient_balanced"]
        ),
        "locked_test.interval_90_coverage_pat_bal": float(
            intervals["90%"]["empirical_coverage_patient_balanced"]
        ),
        "locked_test.interval_95_coverage_pat_bal": float(
            intervals["95%"]["empirical_coverage_patient_balanced"]
        ),
        "locked_test.interval_80_mean_width": float(intervals["80%"]["mean_interval_width"]),
        "locked_test.interval_90_mean_width": float(intervals["90%"]["mean_interval_width"]),
        "locked_test.interval_95_mean_width": float(intervals["95%"]["mean_interval_width"]),
    }

    supporting_artifacts: dict[str, list[Path]] = {
        "configs": [
            _resolve(root, entry["feature_manifest_path"]),
            adv_dir / "model_metadata.json",
            adv_dir / "hyperparameter_search_results.json",
            _resolve(root, entry["evaluation_metadata_path"]),
        ],
        "calibration": [_resolve(root, entry["calibrator_artifact_path"])],
        "manifests": [_resolve(root, DEFAULT_FORECAST_MANIFEST_PATH)],
        "reports": [
            _resolve(root, entry["training_validation_report_ref"]),
            _resolve(root, entry["locked_test_evaluation_report_ref"]),
            root / "docs/module13/module13_3_baseline_comparison.csv",
            root / "docs/module13/module13_4_advanced_comparison.csv",
            root / "docs/module13/module13_5_locked_test_comparison.csv",
            root / "docs/module13/module13_5_bootstrap_confidence_intervals.csv",
            root / "docs/module13/module13_5_uncertainty_intervals.csv",
            root / "docs/module13/MODULE_13_STEP_4_ADVANCED_MODEL_DEVELOPMENT.md",
            root / "docs/module13/MODULE_13_STEP_5_FINAL_EVALUATION_AND_UNCERTAINTY.md",
            root / "docs/module13/MODULE_13_STEP_6_MODEL_PACKAGING_AND_INFERENCE.md",
        ],
        "plots": [
            root / f"docs/plots/module13/horizon_{hk}_baseline_comparison.svg",
            root / f"docs/plots/module13/horizon_{hk}_pred_vs_obs.svg",
            root / f"docs/plots/module13/horizon_{hk}_advanced_comparison.svg",
            root / f"docs/plots/module13/horizon_{hk}_advanced_pred_vs_obs.svg",
            root / f"docs/plots/module13/horizon_{hk}_test_error_distribution.svg",
            root / f"docs/plots/module13/horizon_{hk}_test_interval_coverage_width.svg",
            root / f"docs/plots/module13/horizon_{hk}_test_pred_vs_obs.svg",
        ],
    }

    return {
        "entry": entry,
        "params": params,
        "metrics": metrics,
        "supporting_artifacts": supporting_artifacts,
    }


def _log_supporting_artifacts(
    root: Path,
    groups: dict[str, list[Path]],
    extra_json: tuple[str, dict[str, Any]],
) -> list[dict[str, str]]:
    logged: list[dict[str, str]] = []
    for folder, paths in groups.items():
        for path in paths:
            if not path.exists():
                raise FileNotFoundError(f"Missing supporting artifact for MLflow logging: {path}")
            mlflow.log_artifact(str(path), artifact_path=folder)
            logged.append(
                {
                    "mlflow_folder": folder,
                    "source_path": str(path.relative_to(root)),
                    "sha256": sha256_file(path),
                }
            )

    with tempfile.TemporaryDirectory(prefix="predictmed_mlflow_inv_") as tmpdir:
        inv_path = Path(tmpdir) / extra_json[0]
        inv_path.write_text(json.dumps(extra_json[1], indent=2), encoding="utf-8")
        mlflow.log_artifact(str(inv_path), artifact_path="provenance")
    return logged


def register_all_frozen_models(
    *,
    project_root: Path | str = ".",
    tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Verify and register existing Module 11 and Module 13 frozen models in MLflow."""
    root = Path(project_root).resolve()
    uri = tracking_uri or os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_MLFLOW_TRACKING_URI

    integrity = verify_frozen_artifacts_integrity(root)
    mlflow.set_tracking_uri(uri)
    client = MlflowClient(tracking_uri=uri)

    m11_exp_id = _ensure_experiment(
        client,
        MODULE_11_EXPERIMENT_NAME,
        {
            **PROVENANCE_TAGS,
            "predictmed_module": "module11",
            "predictmed_model_version": integrity["m11_manifest"]["model_version"],
            "feature_contract_count": "55",
        },
    )
    m13_exp_id = _ensure_experiment(
        client,
        MODULE_13_EXPERIMENT_NAME,
        {
            **PROVENANCE_TAGS,
            "predictmed_module": "module13",
            "predictmed_model_version": integrity["m13_manifest"]["model_version"],
            "feature_contract_count": "67",
        },
    )

    m11_sig = build_module11_signature()
    m13_sig = build_module13_signature()
    results: dict[str, Any] = {
        "tracking_uri": uri,
        "experiments": {
            MODULE_11_EXPERIMENT_NAME: m11_exp_id,
            MODULE_13_EXPERIMENT_NAME: m13_exp_id,
        },
        "registrations": {},
        "integrity_checks_count": len(integrity["checks"]),
    }

    m11_pip = [
        "mlflow>=3.18,<3.19",
        "scikit-learn==1.10.0",
        "xgboost==3.4.1",
        "joblib==1.6.0",
        "pandas==3.1.2",
        "numpy>=2.0",
    ]
    m13_pip = [
        "mlflow>=3.18,<3.19",
        "scikit-learn==1.10.0",
        "joblib==1.6.0",
        "pandas==3.1.2",
        "numpy>=2.0",
    ]

    registrations_plan: list[tuple[str, int, str]] = [
        ("module11", 90, m11_exp_id),
        ("module11", 180, m11_exp_id),
        ("module13", 90, m13_exp_id),
        ("module13", 180, m13_exp_id),
    ]

    for mod_key, horizon_days, exp_id in registrations_plan:
        reg_name = REGISTERED_MODEL_NAMES[(mod_key, horizon_days)]
        if mod_key == "module11":
            payload = _collect_module11_payload(root, horizon_days, integrity["m11_manifest"])
            mod_ver = integrity["m11_manifest"]["model_version"]
            src_art_path = _resolve(root, payload["entry"]["model_artifact_path"])
            src_sha = payload["entry"]["model_artifact_sha256"]
            sig = m11_sig
            wrapper: mlflow.pyfunc.PythonModel = FrozenModule11PyfuncModel()
            pyfunc_artifacts = {"frozen_calibrated_joblib": str(src_art_path)}
            pip_reqs = m11_pip
            original_ts = integrity["m11_manifest"]["created_at"]
            contract_sha = integrity["m11_manifest"]["feature_manifest_sha256"]
            role_tag = "binary_ckd_deterioration_classifier"
        else:
            payload = _collect_module13_payload(root, horizon_days, integrity["m13_manifest"])
            mod_ver = integrity["m13_manifest"]["model_version"]
            src_art_path = _resolve(root, payload["entry"]["model_artifact_path"])
            src_sha = payload["entry"]["model_artifact_sha256"]
            sig = m13_sig
            wrapper = FrozenModule13PyfuncModel()
            pyfunc_artifacts = {
                "frozen_forecast_joblib": str(src_art_path),
                "conformal_calibrator_json": str(
                    _resolve(root, payload["entry"]["calibrator_artifact_path"])
                ),
            }
            pip_reqs = m13_pip
            original_ts = integrity["m13_manifest"]["created_at"]
            contract_sha = integrity["m13_manifest"]["feature_list_sha256"]
            role_tag = f"longitudinal_egfr_forecaster_{payload['entry']['horizon_role'].lower()}"

        existing_mv = _find_existing_registered_version(
            client,
            registered_model_name=reg_name,
            expected_artifact_sha256=src_sha,
            expected_model_version=mod_ver,
        )
        if existing_mv is not None:
            results["registrations"][reg_name] = {
                "action": "already_registered",
                "registered_model_name": reg_name,
                "version": str(existing_mv.version),
                "run_id": existing_mv.run_id,
                "source_artifact_path": payload["entry"]["model_artifact_path"],
                "source_artifact_sha256": src_sha,
            }
            continue

        run_tags = {
            **PROVENANCE_TAGS,
            "predictmed_module": mod_key,
            "predictmed_model_version": mod_ver,
            "horizon_days": str(horizon_days),
            "model_role": role_tag,
            "source_artifact_sha256": src_sha,
            "feature_contract_sha256": contract_sha,
            "original_created_at": original_ts,
            "registered_at_utc": datetime.now(UTC).isoformat(),
        }

        with mlflow.start_run(
            experiment_id=exp_id,
            run_name=f"backfill_{mod_key}_{horizon_days}d_{mod_ver}",
            tags=run_tags,
        ) as run:
            mlflow.log_params(payload["params"])
            mlflow.log_metrics(payload["metrics"])

            inventory_manifest = {
                "provenance": PROVENANCE_TAGS,
                "registered_model_name": reg_name,
                "predictmed_model_version": mod_ver,
                "horizon_days": horizon_days,
                "frozen_model_artifact": {
                    "source_path": payload["entry"]["model_artifact_path"],
                    "sha256": src_sha,
                },
                "metrics_source_note": (
                    "All cv.*, val.*, and locked_test.* values were loaded verbatim from "
                    "existing saved evaluation reports without retraining or recalculation."
                ),
            }
            logged_supporting = _log_supporting_artifacts(
                root,
                payload["supporting_artifacts"],
                ("artifact_inventory.json", inventory_manifest),
            )

            model_info = mlflow.pyfunc.log_model(
                name="model",
                python_model=wrapper,
                artifacts=pyfunc_artifacts,
                signature=sig,
                pip_requirements=pip_reqs,
                code_paths=[str(root / "src/predictmed")],
            )

        mv = mlflow.register_model(model_uri=model_info.model_uri, name=reg_name)

        rm_tags = {
            **PROVENANCE_TAGS,
            "predictmed_module": mod_key,
            "predictmed_model_version": mod_ver,
            "horizon_days": str(horizon_days),
        }
        for k, v in rm_tags.items():
            client.set_registered_model_tag(reg_name, k, v)
        client.update_registered_model(
            name=reg_name,
            description=(
                f"Frozen PredictMed {mod_key.upper()} ({horizon_days}d) artifact "
                f"({mod_ver}) registered without retraining from verified disk artifacts. "
                "SYNTHETIC_DATA_VALIDATION_ONLY / NOT_CLINICALLY_VALIDATED."
            ),
        )

        mv_tags = {
            **run_tags,
            "mlflow_run_id": run.info.run_id,
            "model_artifact_key": next(iter(pyfunc_artifacts.keys())),
        }
        for k, v in mv_tags.items():
            client.set_model_version_tag(reg_name, str(mv.version), k, v)
        client.set_registered_model_alias(reg_name, "frozen_v1_1", str(mv.version))

        results["registrations"][reg_name] = {
            "action": "registered",
            "registered_model_name": reg_name,
            "version": str(mv.version),
            "alias": "frozen_v1_1",
            "run_id": run.info.run_id,
            "experiment_id": exp_id,
            "model_uri": model_info.model_uri,
            "source_artifact_path": payload["entry"]["model_artifact_path"],
            "source_artifact_sha256": src_sha,
            "supporting_artifacts_count": len(logged_supporting),
            "logged_params_count": len(payload["params"]),
            "logged_metrics_count": len(payload["metrics"]),
        }

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Register existing frozen Module 11 and Module 13 models into MLflow."
    )
    parser.add_argument("--project-root", default=".", help="PredictMed repository root")
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help=f"MLflow tracking URI (default: MLFLOW_TRACKING_URI or {DEFAULT_MLFLOW_TRACKING_URI})",
    )
    args = parser.parse_args(argv)
    summary = register_all_frozen_models(
        project_root=args.project_root,
        tracking_uri=args.tracking_uri,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

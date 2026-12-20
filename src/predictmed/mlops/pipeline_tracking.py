"""Shared MLflow live experiment logging adapters for Module 11 and Module 13 pipelines."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.mlops.tracking import (
    PROVENANCE_LIVE_EVALUATION,
    PROVENANCE_LIVE_TRAINING,
    MlflowTracker,
    build_live_run_tags,
)


def _feature_sha256(features: tuple[str, ...]) -> str:
    payload = json.dumps(list(features), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def module11_experiment_name(horizon_days: int, override: str | None = None) -> str:
    return override or f"PredictMed_Module11_CKD_Risk_{int(horizon_days)}d"


def module13_experiment_name(horizon_days: int, override: str | None = None) -> str:
    return override or f"PredictMed_Module13_eGFR_Forecast_{int(horizon_days)}d"


def _make_tracker(
    track_mlflow: bool | None,
    mlflow_tracking_uri: str | None,
) -> MlflowTracker | None:
    tracker = MlflowTracker(enabled=track_mlflow, tracking_uri=mlflow_tracking_uri)
    if not tracker.requested_enabled:
        return None
    return tracker


def track_module11_training(
    *,
    horizon_days: int,
    config_payload: Mapping[str, Any],
    model_results: Mapping[str, Any],
    selected_model: str,
    models_dir: Path,
    model_version: str = "module11-live-unregistered",
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Track a future live Module 11 training & validation run (parent + per-model child runs)."""
    tracker = _make_tracker(track_mlflow, mlflow_tracking_uri)
    if tracker is None:
        return {"tracked": False, "reason": "disabled"}

    exp_name = module11_experiment_name(horizon_days, mlflow_experiment_name)
    feat_sha = _feature_sha256(MODEL_FEATURES)
    parent_tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_TRAINING,
        predictmed_module="module11_step2_training",
        horizon_days=horizon_days,
        model_version=model_version,
        feature_contract_count=len(MODEL_FEATURES),
        feature_contract_sha256=feat_sha,
        extra_tags={"selected_model_by_val_pr_auc": selected_model},
    )

    child_run_ids: dict[str, str | None] = {}
    with tracker.start_run(
        experiment_name=exp_name,
        run_name=f"live_train_module11_{horizon_days}d",
        tags=parent_tags,
        nested=False,
        allow_locked_test=False,
        experiment_tags={"horizon_days": str(horizon_days), "predictmed_module": "module11"},
    ) as parent:
        parent.log_params(
            {
                "horizon_days": horizon_days,
                "cv_strategy": config_payload.get("cv_strategy"),
                "random_seed": config_payload.get("random_seed"),
                "primary_selection_metric": config_payload.get("primary_selection_metric"),
                "train_examples": config_payload.get("train_examples"),
                "train_patients": config_payload.get("train_patients"),
                "train_positives": config_payload.get("train_positives"),
                "validation_examples": config_payload.get("validation_examples"),
                "validation_patients": config_payload.get("validation_patients"),
                "validation_positives": config_payload.get("validation_positives"),
                "feature_count": len(MODEL_FEATURES),
                "feature_contract_sha256": feat_sha,
                "selected_model": selected_model,
            }
        )
        parent.log_artifact(models_dir / "training_config.json", artifact_path="configs")

        sel_res = model_results.get(selected_model, {})
        sel_val = sel_res.get("validation_metrics", {})
        parent.log_metrics(
            {
                "cv.selected_pr_auc_mean": sel_res.get("cv_pr_auc_mean"),
                "val.selected_pr_auc": sel_val.get("pr_auc"),
                "val.selected_roc_auc": sel_val.get("roc_auc"),
                "val.selected_brier": sel_val.get("brier_score"),
            },
            allow_locked_test=False,
        )

        for m_name, m_res in model_results.items():
            child_tags = build_live_run_tags(
                provenance_origin=PROVENANCE_LIVE_TRAINING,
                predictmed_module="module11_step2_training",
                horizon_days=horizon_days,
                model_version=model_version,
                feature_contract_count=len(MODEL_FEATURES),
                feature_contract_sha256=feat_sha,
                extra_tags={
                    "candidate_model": m_name,
                    "is_selected_candidate": str(m_name == selected_model).lower(),
                },
            )
            with tracker.start_run(
                experiment_name=exp_name,
                run_name=f"{m_name}_{horizon_days}d",
                tags=child_tags,
                nested=True,
                allow_locked_test=False,
            ) as child:
                child_run_ids[m_name] = child.run_id
                child.log_params(
                    {
                        "model_name": m_name,
                        "horizon_days": horizon_days,
                        "class_weight_used": m_res.get("class_weight_used"),
                        "scale_pos_weight_used": m_res.get("scale_pos_weight_used"),
                        **{f"hp_{k}": v for k, v in (m_res.get("best_params") or {}).items()},
                    }
                )
                vm = m_res.get("validation_metrics") or {}
                child.log_metrics(
                    {
                        "cv.pr_auc_mean": m_res.get("cv_pr_auc_mean"),
                        "val.pr_auc": vm.get("pr_auc"),
                        "val.roc_auc": vm.get("roc_auc"),
                        "val.brier_score": vm.get("brier_score"),
                    },
                    allow_locked_test=False,
                )
                for idx, trial in enumerate(m_res.get("cv_trials") or []):
                    child.log_metrics(
                        {
                            "cv_trial.pr_auc_mean": trial.get("cv_pr_auc_mean"),
                            "cv_trial.pr_auc_std": trial.get("cv_pr_auc_std"),
                        },
                        step=idx,
                        allow_locked_test=False,
                    )
                if m_res.get("artifact_path"):
                    child.log_artifact(m_res["artifact_path"], artifact_path="candidate_model")
                if m_res.get("top_features") is not None:
                    child.log_dict_artifact(
                        m_res["top_features"], f"{m_name}_top_features.json", artifact_path="reports"
                    )

        return {
            "tracked": parent.active,
            "experiment_id": parent.experiment_id,
            "parent_run_id": parent.run_id,
            "child_run_ids": child_run_ids,
            "degraded_reason": tracker.degraded_reason,
        }


def track_module11_calibration(
    *,
    horizon_days: int,
    cal_config: Mapping[str, Any],
    model_results: Mapping[str, Any],
    selected_final_model: str,
    models_dir: Path,
    model_version: str = "module11-live-unregistered",
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Track a future live Module 11 calibration & threshold-selection run."""
    tracker = _make_tracker(track_mlflow, mlflow_tracking_uri)
    if tracker is None:
        return {"tracked": False, "reason": "disabled"}

    exp_name = module11_experiment_name(horizon_days, mlflow_experiment_name)
    feat_sha = _feature_sha256(MODEL_FEATURES)
    parent_tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_TRAINING,
        predictmed_module="module11_step3_calibration",
        horizon_days=horizon_days,
        model_version=model_version,
        feature_contract_count=len(MODEL_FEATURES),
        feature_contract_sha256=feat_sha,
        extra_tags={"selected_final_model": selected_final_model},
    )

    with tracker.start_run(
        experiment_name=exp_name,
        run_name=f"live_calibration_thresholds_{horizon_days}d",
        tags=parent_tags,
        nested=False,
        allow_locked_test=False,
    ) as parent:
        parent.log_params(
            {
                "horizon_days": horizon_days,
                "calibration_fit_strategy": cal_config.get("calibration_fit_strategy"),
                "calibration_selection_split": cal_config.get("calibration_selection_split"),
                "selected_final_model": selected_final_model,
                "selected_calibration_per_model": cal_config.get("selected_calibration_per_model"),
            }
        )
        parent.log_artifact(models_dir / "calibration_config.json", artifact_path="configs")
        parent.log_artifact(models_dir / "thresholds.json", artifact_path="configs")
        for plot_key in ("reliability_plot", "probability_distribution_plot"):
            if cal_config.get(plot_key):
                parent.log_artifact(cal_config[plot_key], artifact_path="plots")

        for m_name, m_res in model_results.items():
            sel_cal = str(m_res.get("selected_calibration"))
            child_tags = build_live_run_tags(
                provenance_origin=PROVENANCE_LIVE_TRAINING,
                predictmed_module="module11_step3_calibration",
                horizon_days=horizon_days,
                model_version=model_version,
                feature_contract_count=len(MODEL_FEATURES),
                feature_contract_sha256=feat_sha,
                extra_tags={"candidate_model": m_name, "selected_calibration": sel_cal},
            )
            with tracker.start_run(
                experiment_name=exp_name,
                run_name=f"cal_{m_name}_{horizon_days}d",
                tags=child_tags,
                nested=True,
                allow_locked_test=False,
            ) as child:
                methods = m_res.get("methods") or {}
                raw_m = methods.get("raw") or {}
                cal_m = methods.get(sel_cal) or {}
                th = m_res.get("thresholds") or {}
                max_f1 = th.get("max_f1") or {}
                scr = th.get("high_sensitivity_screening") or {}
                child.log_params(
                    {
                        "candidate_model": m_name,
                        "selected_calibration": sel_cal,
                        "oof_calibration_source": m_res.get("oof_calibration_source"),
                        "threshold_max_f1": max_f1.get("threshold"),
                        "threshold_screening": scr.get("threshold"),
                    }
                )
                child.log_metrics(
                    {
                        "val.raw_brier": raw_m.get("brier_score"),
                        "val.raw_ece": raw_m.get("ece"),
                        "val.cal_brier": cal_m.get("brier_score"),
                        "val.cal_ece": cal_m.get("ece"),
                        "val.cal_pr_auc": cal_m.get("pr_auc"),
                        "val.cal_roc_auc": cal_m.get("roc_auc"),
                        "val.max_f1": max_f1.get("f1"),
                        "val.screening_recall": scr.get("sensitivity"),
                        "val.screening_precision": scr.get("precision"),
                    },
                    allow_locked_test=False,
                )
                if m_res.get("calibrated_artifact_path"):
                    child.log_artifact(m_res["calibrated_artifact_path"], artifact_path="calibrated_model")

        return {
            "tracked": parent.active,
            "experiment_id": parent.experiment_id,
            "parent_run_id": parent.run_id,
            "degraded_reason": tracker.degraded_reason,
        }


def track_module11_evaluation(
    *,
    horizon_days: int,
    eval_result: Mapping[str, Any],
    model_version: str = "module11-live-unregistered",
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Track a locked test evaluation execution for Module 11 (`live_evaluation_run`)."""
    tracker = _make_tracker(track_mlflow, mlflow_tracking_uri)
    if tracker is None:
        return {"tracked": False, "reason": "disabled"}

    exp_name = module11_experiment_name(horizon_days, mlflow_experiment_name)
    feat_sha = _feature_sha256(MODEL_FEATURES)
    selected_prior = str(eval_result.get("selected_model_prior", "xgboost"))
    tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_EVALUATION,
        predictmed_module="module11_step4_evaluation",
        horizon_days=horizon_days,
        model_version=model_version,
        feature_contract_count=len(MODEL_FEATURES),
        feature_contract_sha256=feat_sha,
        extra_tags={"selected_model_prior": selected_prior},
    )

    with tracker.start_run(
        experiment_name=exp_name,
        run_name=f"live_locked_test_eval_{horizon_days}d",
        tags=tags,
        nested=False,
        allow_locked_test=True,
    ) as run:
        integ = eval_result.get("integrity_verified") or {}
        run.log_params(
            {
                "horizon_days": horizon_days,
                "test_examples": eval_result.get("test_examples"),
                "test_patients": eval_result.get("test_patients"),
                "test_positives": eval_result.get("test_positives"),
                "selected_model_prior": selected_prior,
                "test_parquet_sha256": integ.get("test_parquet_sha256"),
            }
        )
        m_res = (eval_result.get("models") or {}).get(selected_prior, {})
        th = m_res.get("thresholds") or {}
        max_f1 = th.get("max_f1") or {}
        scr = th.get("high_sensitivity_screening") or {}
        run.log_metrics(
            {
                "locked_test.pr_auc": m_res.get("pr_auc"),
                "locked_test.roc_auc": m_res.get("roc_auc"),
                "locked_test.brier_score": m_res.get("brier_score"),
                "locked_test.ece": m_res.get("ece"),
                "locked_test.max_f1": max_f1.get("f1"),
                "locked_test.screening_recall": scr.get("sensitivity"),
                "locked_test.screening_precision": scr.get("precision"),
            },
            allow_locked_test=True,
        )
        for p in (eval_result.get("plots") or {}).values():
            run.log_artifact(p, artifact_path="plots")
        run.log_dict_artifact(
            dict(eval_result),
            f"locked_test_eval_{horizon_days}d.json",
            artifact_path="reports",
        )
        return {
            "tracked": run.active,
            "experiment_id": run.experiment_id,
            "run_id": run.run_id,
            "degraded_reason": tracker.degraded_reason,
        }


def track_module13_training(
    *,
    horizon_days: int,
    stage_label: str,
    metadata: Mapping[str, Any],
    model_reports: Mapping[str, Any],
    models_dir: Path,
    plots_dir: Path | None = None,
    plot_filenames: tuple[str, ...] = (),
    report_files: tuple[Path, ...] = (),
    model_version: str = "module13-egfr-live-unregistered",
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Track a future live Module 13 baseline or advanced training run."""
    tracker = _make_tracker(track_mlflow, mlflow_tracking_uri)
    if tracker is None:
        return {"tracked": False, "reason": "disabled"}

    exp_name = module13_experiment_name(horizon_days, mlflow_experiment_name)
    feat_sha = _feature_sha256(FORECASTING_MODEL_FEATURES)
    selected_key = metadata.get("selected_model") or metadata.get("selected_baseline_model")
    parent_tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_TRAINING,
        predictmed_module=stage_label,
        horizon_days=horizon_days,
        model_version=model_version,
        feature_contract_count=len(FORECASTING_MODEL_FEATURES),
        feature_contract_sha256=feat_sha,
        extra_tags={
            "horizon_role": metadata.get("horizon_role"),
            "selected_model": selected_key,
        },
    )

    child_run_ids: dict[str, str | None] = {}
    with tracker.start_run(
        experiment_name=exp_name,
        run_name=f"live_{stage_label}_{horizon_days}d",
        tags=parent_tags,
        nested=False,
        allow_locked_test=False,
        experiment_tags={"horizon_days": str(horizon_days), "predictmed_module": "module13"},
    ) as parent:
        parent.log_params(
            {
                "horizon_days": horizon_days,
                "horizon_role": metadata.get("horizon_role"),
                "stage_label": stage_label,
                "cv_strategy": metadata.get("cv_strategy"),
                "random_seed": metadata.get("random_seed"),
                "train_examples": metadata.get("train_examples"),
                "train_patients": metadata.get("train_patients"),
                "validation_examples": metadata.get("validation_examples"),
                "validation_patients": metadata.get("validation_patients"),
                "feature_count": len(FORECASTING_MODEL_FEATURES),
                "feature_contract_sha256": feat_sha,
                "selected_model": selected_key,
            }
        )
        for cfg_name in ("model_metadata.json", "feature_manifest.json", "hyperparameter_search_results.json"):
            p = models_dir / cfg_name
            if p.exists():
                parent.log_artifact(p, artifact_path="configs")
        if (models_dir / "validation_evaluation_report.json").exists():
            parent.log_artifact(models_dir / "validation_evaluation_report.json", artifact_path="reports")
        for rf in report_files:
            parent.log_artifact(rf, artifact_path="reports")
        if plots_dir is not None:
            for pf in plot_filenames:
                parent.log_artifact(plots_dir / pf, artifact_path="plots")

        for m_name, m_res in model_reports.items():
            hp = m_res.get("best_hyperparameters") or {}
            child_tags = build_live_run_tags(
                provenance_origin=PROVENANCE_LIVE_TRAINING,
                predictmed_module=stage_label,
                horizon_days=horizon_days,
                model_version=model_version,
                feature_contract_count=len(FORECASTING_MODEL_FEATURES),
                feature_contract_sha256=feat_sha,
                extra_tags={
                    "candidate_model": m_name,
                    "is_selected_candidate": str(m_name == selected_key).lower(),
                },
            )
            with tracker.start_run(
                experiment_name=exp_name,
                run_name=f"{m_name}_{horizon_days}d",
                tags=child_tags,
                nested=True,
                allow_locked_test=False,
            ) as child:
                child_run_ids[m_name] = child.run_id
                child.log_params(
                    {
                        "model_type": m_name,
                        "horizon_days": horizon_days,
                        "target_mode": hp.get("target_mode", "direct"),
                        "sample_weight_mode": hp.get("sample_weight_mode", "uniform"),
                        **{f"hp_{k}": v for k, v in hp.items()},
                    }
                )
                ov = (m_res.get("validation_evaluation") or {}).get("overall") or {}
                da = (m_res.get("validation_evaluation") or {}).get("direction_agreement") or {}
                child.log_metrics(
                    {
                        "cv.mae_patient_balanced": m_res.get("best_cv_mae_patient_balanced"),
                        "val.mae_patient_balanced": ov.get("mae_patient_balanced"),
                        "val.rmse_patient_balanced": ov.get("rmse_patient_balanced"),
                        "val.r2_patient_balanced": ov.get("r2_patient_balanced"),
                        "val.mae_visit_weighted": ov.get("mae_visit_weighted"),
                        "val.rmse_visit_weighted": ov.get("rmse_visit_weighted"),
                        "val.r2_visit_weighted": ov.get("r2_visit_weighted"),
                        "val.median_abs_error": ov.get("median_abs_error"),
                        "val.p95_abs_error": ov.get("p95_abs_error"),
                        "val.dir_accuracy_patient_balanced": da.get("accuracy_patient_balanced"),
                        "val.dir_macro_f1": da.get("macro_f1"),
                        "val.train_val_mae_gap": m_res.get("train_val_mae_gap"),
                    },
                    allow_locked_test=False,
                )
                if m_res.get("artifact_path"):
                    child.log_artifact(m_res["artifact_path"], artifact_path="candidate_model")

        return {
            "tracked": parent.active,
            "experiment_id": parent.experiment_id,
            "parent_run_id": parent.run_id,
            "child_run_ids": child_run_ids,
            "degraded_reason": tracker.degraded_reason,
        }


def track_module13_evaluation(
    *,
    horizon_days: int,
    full_report: Mapping[str, Any],
    final_eval_dir: Path,
    plots_dir: Path | None = None,
    model_version: str = "module13-egfr-live-unregistered",
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Track a locked test evaluation + conformal uncertainty run for Module 13."""
    tracker = _make_tracker(track_mlflow, mlflow_tracking_uri)
    if tracker is None:
        return {"tracked": False, "reason": "disabled"}

    exp_name = module13_experiment_name(horizon_days, mlflow_experiment_name)
    feat_sha = _feature_sha256(FORECASTING_MODEL_FEATURES)
    meta = full_report.get("metadata") or {}
    cal = full_report.get("conformal_calibration") or {}
    primary_cal = cal.get("primary_strategy") or {}
    selected = str(meta.get("frozen_selected_model", "hist_gradient_boosting"))

    tags = build_live_run_tags(
        provenance_origin=PROVENANCE_LIVE_EVALUATION,
        predictmed_module="module13_step5_evaluation",
        horizon_days=horizon_days,
        model_version=model_version,
        feature_contract_count=len(FORECASTING_MODEL_FEATURES),
        feature_contract_sha256=feat_sha,
        extra_tags={
            "horizon_role": meta.get("horizon_role"),
            "frozen_selected_model": selected,
        },
    )

    with tracker.start_run(
        experiment_name=exp_name,
        run_name=f"live_locked_test_eval_{horizon_days}d",
        tags=tags,
        nested=False,
        allow_locked_test=True,
    ) as run:
        run.log_params(
            {
                "horizon_days": horizon_days,
                "horizon_role": meta.get("horizon_role"),
                "frozen_selected_model": selected,
                "test_examples": meta.get("test_examples"),
                "test_patients": meta.get("test_patients"),
                "sealed_test_parquet_sha256": meta.get("sealed_test_parquet_sha256"),
                "conformal_strategy": primary_cal.get("strategy"),
                "conformal_oof_examples": cal.get("oof_examples"),
                "conformal_oof_patients": cal.get("oof_patients"),
                **{f"hp_{k}": v for k, v in (meta.get("frozen_hyperparameters") or {}).items()},
            }
        )
        m_eval = (full_report.get("models_test_evaluation") or {}).get(selected) or {}
        ov = m_eval.get("overall") or {}
        da = m_eval.get("direction_agreement") or {}
        pi = full_report.get("prediction_intervals_test_primary") or {}
        run.log_metrics(
            {
                "locked_test.mae_patient_balanced": ov.get("mae_patient_balanced"),
                "locked_test.rmse_patient_balanced": ov.get("rmse_patient_balanced"),
                "locked_test.r2_patient_balanced": ov.get("r2_patient_balanced"),
                "locked_test.mae_visit_weighted": ov.get("mae_visit_weighted"),
                "locked_test.rmse_visit_weighted": ov.get("rmse_visit_weighted"),
                "locked_test.dir_accuracy_patient_balanced": da.get("accuracy_patient_balanced"),
                "locked_test.interval_80_coverage_pat_bal": (pi.get("80%") or {}).get(
                    "empirical_coverage_patient_balanced"
                ),
                "locked_test.interval_90_coverage_pat_bal": (pi.get("90%") or {}).get(
                    "empirical_coverage_patient_balanced"
                ),
                "locked_test.interval_95_coverage_pat_bal": (pi.get("95%") or {}).get(
                    "empirical_coverage_patient_balanced"
                ),
            },
            allow_locked_test=True,
        )
        for name, sub in (
            ("conformal_calibrator.json", "calibration"),
            ("evaluation_metadata.json", "configs"),
            ("locked_test_evaluation_report.json", "reports"),
        ):
            run.log_artifact(final_eval_dir / name, artifact_path=sub)
        if plots_dir is not None:
            for suffix in (
                f"horizon_{horizon_days}d_test_error_distribution.svg",
                f"horizon_{horizon_days}d_test_interval_coverage_width.svg",
                f"horizon_{horizon_days}d_test_pred_vs_obs.svg",
            ):
                run.log_artifact(plots_dir / suffix, artifact_path="plots")
        return {
            "tracked": run.active,
            "experiment_id": run.experiment_id,
            "run_id": run.run_id,
            "degraded_reason": tracker.degraded_reason,
        }

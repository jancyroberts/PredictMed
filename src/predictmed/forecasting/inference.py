"""Deterministic inference engine for Module 13 eGFR forecasting & guardrails."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

import numpy as np
import pandas as pd

from predictmed.features.v1_1_pipeline import _gcat_label
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    prepare_forecast_feature_frame,
)
from predictmed.forecasting.config import EXTREME_CHANGE_THRESHOLD_EGFR
from predictmed.forecasting.evaluation_baselines import DIRECTION_STABILITY_BANDS
from predictmed.forecasting.registry import (
    ForecastModelRegistry,
    ForecastRegistryError,
    LoadedForecastBundle,
)
from predictmed.forecasting.schemas import (
    CkdStageCategory,
    ForecastHealthResponse,
    ForecastModelDescriptor,
    ForecastModelsResponse,
    ForecastRequest,
    ForecastResponse,
    PredictionIntervalMetadata,
)
from predictmed.forecasting.uncertainty import assign_stage_band


class ForecastGuardrailError(ValueError):
    """Raised when an inference request violates clinical/causal eligibility rules."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class EgfrForecastingService:
    """Stateless, integrity-verified dual-horizon (180d & 90d) eGFR forecasting engine."""

    def __init__(self, registry: ForecastModelRegistry | None = None) -> None:
        self._registry = registry or ForecastModelRegistry()

    @property
    def registry(self) -> ForecastModelRegistry:
        return self._registry

    def check_health(self) -> ForecastHealthResponse:
        """Verify both forecasting horizons and their conformal calibrators are intact."""
        try:
            bundles = self._registry.ensure_loaded()
            manifest = self._registry.get_manifest()
            horizons = sorted(bundles.keys())
            calibrators_ok = all(
                "primary_strategy" in b.calibrator
                and len(b.calibrator["primary_strategy"].get("half_widths_by_band", {})) > 0
                for b in bundles.values()
            )
            ready = len(horizons) == 2 and calibrators_ok
            return ForecastHealthResponse(
                status="ok" if ready else "degraded",
                models_ready=ready,
                model_version=str(manifest["model_version"]),
                horizons_available=horizons,
                calibrators_verified=calibrators_ok,
                artifact_integrity_verified=True,
                detail=(
                    "Frozen 90d and 180d HistGradientBoosting eGFR forecasting models "
                    "and conformal calibrators verified and ready (synthetic validation only)."
                ),
            )
        except Exception as exc:
            return ForecastHealthResponse(
                status="degraded",
                models_ready=False,
                model_version="unavailable",
                horizons_available=[],
                calibrators_verified=False,
                artifact_integrity_verified=False,
                detail=f"Forecasting model registry unavailable ({type(exc).__name__}).",
            )

    def list_models(self) -> ForecastModelsResponse:
        """Return manifest and per-horizon descriptor metadata for 90d and 180d models."""
        bundles = self._registry.ensure_loaded()
        manifest = self._registry.get_manifest()
        models_out: dict[str, ForecastModelDescriptor] = {}
        for _, bundle in sorted(bundles.items()):
            meta = bundle.metadata
            hk = f"{bundle.horizon_days}d"
            strat = bundle.calibrator.get("primary_strategy", {})
            models_out[hk] = ForecastModelDescriptor(
                model_name=str(meta["model_name"]),
                model_version=str(meta["model_version"]),
                horizon_days=bundle.horizon_days,
                horizon_role=meta["horizon_role"],
                model_family=str(meta["model_family"]),
                inference_mode=str(meta["inference_mode"]),
                clip_bounds=list(meta["clip_bounds"]),
                model_artifact_path=str(meta["model_artifact_path"]),
                model_artifact_sha256=str(meta["model_artifact_sha256"]),
                feature_manifest_sha256=str(meta["feature_manifest_sha256"]),
                calibrator_artifact_sha256=str(meta["calibrator_artifact_sha256"]),
                supported_interval_levels=list(strat.get("nominal_levels", [80, 90, 95])),
                calibration_strategy_primary=str(strat.get("strategy", "mondrian_patient_weighted_marginal")),
                feature_count=int(meta["feature_count"]),
                dataset_version=str(meta["dataset_version"]),
                loaded_in_memory=True,
            )

        return ForecastModelsResponse(
            model_version=str(manifest["model_version"]),
            dataset_version=str(manifest["dataset_version"]),
            feature_count=int(manifest["feature_count"]),
            feature_names=list(manifest["feature_names"]),
            feature_list_sha256=str(manifest["feature_list_sha256"]),
            models=models_out,
        )

    def _enforce_input_guardrails(self, req: ForecastRequest) -> None:
        if req.dialysis_status == 1 or (
            req.dialysis_initiation_date is not None
            and req.dialysis_initiation_date <= req.index_date.date()
        ):
            raise ForecastGuardrailError(
                "DIALYSIS_FORECAST_PROHIBITED",
                "Cannot generate future eGFR forecasts on or after maintenance dialysis initiation.",
            )

        if not req.is_outpatient_index:
            raise ForecastGuardrailError(
                "NON_OUTPATIENT_INDEX_REJECTED",
                "Models are validated strictly on stable outpatient pre-dialysis index visits.",
            )

        if (
            req.latest_source_report_datetime is not None
            and req.latest_source_report_datetime > req.index_date
        ):
            raise ForecastGuardrailError(
                "FUTURE_FEATURE_TIMESTAMP_LEAKAGE",
                "Source report timestamp exceeds forecast index_date.",
            )

        obs_count = (
            req.egfr_history_obs_count
            if req.egfr_history_obs_count is not None
            else req.features.egfr_count_365d
        )
        span_days = (
            req.egfr_history_span_days
            if req.egfr_history_span_days is not None
            else req.features.egfr_obs_span_days_365d
        )
        if obs_count < 2 or span_days < 60.0:
            raise ForecastGuardrailError(
                "INSUFFICIENT_HISTORICAL_OBSERVATIONS",
                f"Requires >=2 historical outpatient eGFRs spanning >=60 days (got obs={obs_count}, span={span_days:.1f}d).",
            )

    def _resolve_conformal_interval(
        self,
        *,
        bundle: LoadedForecastBundle,
        latest_egfr: float,
        pred_egfr: float,
        interval_level: Literal[80, 90, 95],
        coverage_mode: Literal["patient_weighted_marginal", "patient_max_simultaneous"],
    ) -> tuple[float | None, float | None, float | None, PredictionIntervalMetadata, list[str], list[str]]:
        cal = bundle.calibrator
        strat_key = (
            "primary_strategy"
            if coverage_mode == "patient_weighted_marginal"
            else "simultaneous_strategy"
        )
        strat = cal.get(strat_key)
        band = str(assign_stage_band(np.array([latest_egfr]))[0])
        lvl_key = f"{interval_level}%"
        warnings: list[str] = []
        notes: list[str] = []

        if strat is None or band not in strat.get("half_widths_by_band", {}):
            warnings.append("UNSUPPORTED_CALIBRATION_STRATUM")
            notes.append(
                f"No calibration stratum available for stage_band={band!r}; bounds omitted rather than invented."
            )
            return (
                None,
                None,
                None,
                PredictionIntervalMetadata(
                    strategy=coverage_mode,
                    calibration_source=str(cal.get("calibration_source", "unknown")),
                    calibration_stratum=band,
                    stratum_supported=False,
                    coverage_interpretation="Unsupported stratum; prediction bounds omitted.",
                ),
                warnings,
                notes,
            )

        counts = strat.get("calibration_counts_by_band", {}).get(band, {})
        half_w = float(strat["half_widths_by_band"][band][lvl_key])
        raw_lo = pred_egfr - half_w
        raw_hi = pred_egfr + half_w
        lo = float(np.clip(raw_lo, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE))
        hi = float(np.clip(raw_hi, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE))
        lo = min(lo, pred_egfr)
        hi = max(hi, pred_egfr)
        constrained = (raw_lo < EGFR_MIN_PLAUSIBLE) or (raw_hi > EGFR_MAX_PLAUSIBLE)
        if constrained:
            warnings.append("PREDICTION_INTERVAL_PHYSIOLOGICAL_CLIPPED")
            constraint_note = (
                f"Raw interval [{raw_lo:.2f}, {raw_hi:.2f}] clipped to physiological eGFR bounds "
                f"[{EGFR_MIN_PLAUSIBLE}, {EGFR_MAX_PLAUSIBLE}]; preserves one-sided conformal coverage."
            )
            notes.append(constraint_note)
        else:
            constraint_note = None

        if coverage_mode == "patient_weighted_marginal":
            interp = (
                f"Patient-balanced marginal coverage ({interval_level}% nominal across an "
                f"exchangeable new patient's single random outpatient visit in {band})."
            )
        else:
            interp = (
                f"Patient-simultaneous coverage ({interval_level}% nominal simultaneously across "
                f"repeated outpatient visits of an exchangeable patient in {band})."
            )

        meta = PredictionIntervalMetadata(
            strategy=str(strat["strategy"]),
            calibration_source=str(cal["calibration_source"]),
            calibration_stratum=band,
            stratum_supported=True,
            stratum_calibration_examples=counts.get("examples"),
            stratum_calibration_patients=counts.get("patients"),
            coverage_interpretation=interp,
            half_width_unclipped=round(half_w, 4),
            bounds_constrained_to_physiological_range=constrained,
            bounds_constraint_note=constraint_note,
        )
        return round(lo, 4), round(hi, 4), round(hi - lo, 4), meta, warnings, notes

    def predict(self, request: ForecastRequest) -> ForecastResponse:
        """Run integrity-verified residual-delta eGFR forecast and uncertainty estimation."""
        self._enforce_input_guardrails(request)
        bundle = self._registry.get_bundle(request.horizon_days)

        # Build exact ordered 67-feature DataFrame matching frozen preprocessing
        row_dict = request.features.to_ordered_dict()
        X_frame = prepare_forecast_feature_frame(pd.DataFrame([row_dict]))

        # Residual-delta inference: model.predict_unclipped adds latest_egfr + delta_hat
        raw_pred = float(bundle.model.predict_unclipped(X_frame)[0])
        pred_egfr = float(np.clip(raw_pred, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE))
        latest_egfr = float(request.features.latest_egfr)
        delta_pred = pred_egfr - latest_egfr

        if not np.isfinite(pred_egfr):
            raise RuntimeError("Non-finite prediction generated by forecasting model")

        pred_gcat_raw = _gcat_label(pred_egfr)
        assert pred_gcat_raw is not None
        pred_gcat: CkdStageCategory = pred_gcat_raw  # type: ignore[assignment]

        band = DIRECTION_STABILITY_BANDS[request.horizon_days]
        if delta_pred < -band:
            trend: Literal["worsening", "stable", "improving"] = "worsening"
        elif delta_pred > band:
            trend = "improving"
        else:
            trend = "stable"

        lo, hi, width, pi_meta, pi_warnings, pi_notes = self._resolve_conformal_interval(
            bundle=bundle,
            latest_egfr=latest_egfr,
            pred_egfr=pred_egfr,
            interval_level=request.interval_level,
            coverage_mode=request.coverage_mode,
        )

        warning_codes: list[str] = []
        limitation_notes: list[str] = []

        # Guardrail A: Early CKD at 90 days
        if request.horizon_days == 90 and latest_egfr >= 60.0:
            warning_codes.append("EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL")
            limitation_notes.append(
                "90-day G1-G2 early-CKD stratum has sparse outpatient follow-up in Dataset v1.1 "
                "(test n=85 / 56 patients); prediction intervals are wide and showed modest "
                "under-coverage at 80%/90% nominal levels in locked test evaluation."
            )

        # Guardrail B: AKI & extreme changes
        if request.index_in_aki_window:
            warning_codes.append("ACTIVE_AKI_WINDOW_INPUT")
            limitation_notes.append(
                "Forecast index occurs inside an active AKI episode window; point forecasts "
                "exhibited elevated error (~10 MAE) on acute index events and cannot predict "
                "acute recovery dynamics reliably."
            )

        if request.features.aki_history == 1 or request.features.egfr_prior_drop_with_recovery_flag == 1:
            warning_codes.append("PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY")
            limitation_notes.append(
                "Patient has prior AKI history or prior >=10% dip-with-recovery pattern."
            )

        if (
            request.extreme_change_flag
            or abs(delta_pred) > EXTREME_CHANGE_THRESHOLD_EGFR
            or abs(request.features.egfr_abs_change_last or 0.0) > 25.0
        ):
            warning_codes.append("EXTREME_EGFR_TRAJECTORY_OR_CHANGE")
            limitation_notes.append(
                "Extreme historical or predicted eGFR change (>25-30 mL/min/1.73m2) detected; "
                "routine outpatient trend models have high error on abrupt >30-point shifts."
            )

        if abs(raw_pred - pred_egfr) > 1e-9:
            warning_codes.append("POINT_FORECAST_CLIPPED_TO_BOUNDS")
            limitation_notes.append(
                f"Unclipped residual prediction ({raw_pred:.2f}) constrained to [{EGFR_MIN_PLAUSIBLE}, {EGFR_MAX_PLAUSIBLE}]."
            )

        warning_codes.extend(pi_warnings)
        limitation_notes.extend(pi_notes)

        status_str = "ELIGIBLE_WITH_WARNINGS" if warning_codes else "ELIGIBLE"
        meta = bundle.metadata

        return ForecastResponse(
            patient_ref=request.patient_ref,
            model_version=str(meta["model_version"]),
            dataset_version=str(meta["dataset_version"]),
            forecast_generated_at=datetime.now(UTC),
            index_date=request.index_date,
            forecast_target_date=request.index_date + timedelta(days=request.horizon_days),
            horizon=f"{request.horizon_days}d",  # type: ignore[arg-type]
            horizon_days=request.horizon_days,
            model_name=str(meta["model_name"]),
            latest_observed_egfr=round(latest_egfr, 4),
            confirmed_persistent_ckd_stage=request.features.confirmed_ckd_stage,
            predicted_future_egfr=round(pred_egfr, 4),
            predicted_egfr_change=round(delta_pred, 4),
            predicted_ckd_g_category=pred_gcat,
            forecast_trend=trend,
            trend_stability_band_egfr=band,
            trend_band_note=(
                f"Provisional analytical band (+/-{band} mL/min/1.73m2 for {request.horizon_days}d); "
                "not a clinical diagnostic threshold."
            ),
            lower_prediction_bound=lo,
            upper_prediction_bound=hi,
            prediction_interval_width=width,
            prediction_interval_nominal_level=request.interval_level,
            interval_calibration_metadata=pi_meta,
            data_quality_and_eligibility_status=status_str,
            warning_codes=warning_codes,
            limitation_notes=limitation_notes,
        )

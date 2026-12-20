"""Inference engine wrapping frozen 90d & 180d calibrated PredictMed pipelines."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.model_registry import LoadedHorizonBundle, ModelRegistry
from predictmed.ml.prediction_schema import (
    HorizonModelMetadata,
    HorizonPredictionDetail,
    MlHealthResponse,
    MlModelsResponse,
    OperationalRiskTier,
    PredictionRequest,
    PredictionResponse,
)
from predictmed.ml.training import prepare_feature_frame


def _risk_tier(prob: float, screening_th: float, max_f1_th: float) -> OperationalRiskTier:
    if prob >= max_f1_th:
        return "ELEVATED_SCREENING_PRIORITY"
    if prob >= screening_th:
        return "MODERATE_MONITORING_PRIORITY"
    return "BASELINE_ROUTINE_MONITORING"


class CkdDeteriorationInferenceService:
    """Stateless inference wrapper around frozen calibrated 90d & 180d models."""

    def __init__(self, registry: ModelRegistry | None = None) -> None:
        self._registry = registry or ModelRegistry()

    @property
    def registry(self) -> ModelRegistry:
        return self._registry

    def check_health(self) -> MlHealthResponse:
        try:
            bundles = self._registry.ensure_loaded()
            manifest = self._registry.get_manifest()
            return MlHealthResponse(
                status="ok",
                models_ready=True,
                model_version=str(manifest["model_version"]),
                horizons_available=sorted(bundles.keys()),
                cold_load_ms=self._registry.cold_load_ms,
                artifact_integrity_verified=True,
                detail="Frozen 90d and 180d calibrated XGBoost models verified and ready.",
            )
        except Exception as exc:
            return MlHealthResponse(
                status="degraded",
                models_ready=False,
                model_version="unavailable",
                horizons_available=[],
                cold_load_ms=self._registry.cold_load_ms,
                artifact_integrity_verified=False,
                detail=f"ML model registry unavailable ({type(exc).__name__}).",
            )

    def list_models(self) -> MlModelsResponse:
        bundles = self._registry.ensure_loaded()
        manifest = self._registry.get_manifest()
        models_out: dict[str, HorizonModelMetadata] = {}
        for h, bundle in sorted(bundles.items()):
            meta = bundle.metadata
            models_out[f"{h}d"] = HorizonModelMetadata(
                model_name=str(meta["model_name"]),
                model_version=str(meta["model_version"]),
                prediction_horizon_days=h,
                algorithm=str(meta["algorithm"]),
                calibration_method=str(meta["calibration_method"]),
                model_artifact_path=str(meta["model_artifact_path"]),
                model_artifact_sha256=str(meta["model_artifact_sha256"]),
                feature_count=int(meta["feature_count"]),
                screening_threshold=bundle.screening_threshold,
                max_f1_threshold=bundle.max_f1_threshold,
                default_threshold=bundle.default_threshold,
                training_dataset_version=str(manifest["training_dataset_version"]),
                loaded_in_memory=True,
            )

        return MlModelsResponse(
            model_version=str(manifest["model_version"]),
            training_dataset_version=str(manifest["training_dataset_version"]),
            feature_count=int(manifest["feature_count"]),
            feature_names=list(manifest["feature_names"]),
            feature_manifest_sha256=str(manifest["feature_manifest_sha256"]),
            models=models_out,
        )

    def _predict_single_horizon(
        self,
        X_frame: pd.DataFrame,
        bundle: LoadedHorizonBundle,
        operating_mode: str,
    ) -> HorizonPredictionDetail:
        probs = bundle.pipeline.predict_proba(X_frame)[:, 1]
        prob = float(np.clip(probs[0], 0.0, 1.0))
        if not np.isfinite(prob):
            raise ValueError(f"Non-finite probability produced for {bundle.horizon_days}d horizon")

        selected_th = (
            bundle.screening_threshold
            if operating_mode == "screening"
            else bundle.max_f1_threshold
        )
        return HorizonPredictionDetail(
            horizon_days=bundle.horizon_days,
            deterioration_probability=round(prob, 6),
            screening_flag=bool(prob >= bundle.screening_threshold),
            max_f1_flag=bool(prob >= bundle.max_f1_threshold),
            selected_threshold=round(selected_th, 6),
            screening_threshold=round(bundle.screening_threshold, 6),
            max_f1_threshold=round(bundle.max_f1_threshold, 6),
            operational_risk_tier=_risk_tier(prob, bundle.screening_threshold, bundle.max_f1_threshold),
        )

    def predict(self, request: PredictionRequest) -> PredictionResponse:
        bundles = self._registry.ensure_loaded()
        manifest = self._registry.get_manifest()

        ordered = request.features.to_ordered_dict()
        if list(ordered.keys()) != list(MODEL_FEATURES):
            raise ValueError("Ordered feature keys mismatch MODEL_FEATURES")

        raw_df = pd.DataFrame([ordered], columns=list(MODEL_FEATURES))
        X_frame = prepare_feature_frame(raw_df)

        det_90 = self._predict_single_horizon(X_frame, bundles[90], request.operating_mode)
        det_180 = self._predict_single_horizon(X_frame, bundles[180], request.operating_mode)

        flag_90 = det_90.screening_flag if request.operating_mode == "screening" else det_90.max_f1_flag
        flag_180 = det_180.screening_flag if request.operating_mode == "screening" else det_180.max_f1_flag

        return PredictionResponse(
            patient_ref=request.patient_ref,
            prediction_timestamp=datetime.now(UTC),
            horizon_90d_probability=det_90.deterioration_probability,
            horizon_180d_probability=det_180.deterioration_probability,
            horizon_90d_screening_flag=flag_90,
            horizon_180d_screening_flag=flag_180,
            horizon_90d_threshold=det_90.selected_threshold,
            horizon_180d_threshold=det_180.selected_threshold,
            operating_mode=request.operating_mode,
            horizon_90d=det_90,
            horizon_180d=det_180,
            model_version=str(manifest["model_version"]),
            calibration_method=str(bundles[90].metadata["calibration_method"]),
        )

    def predict_batch_frame(
        self,
        raw_df: pd.DataFrame,
        *,
        operating_mode: str = "screening",
    ) -> tuple[list[HorizonPredictionDetail], list[HorizonPredictionDetail], str, str, datetime]:
        """Vectorized batch inference using identical frozen 90d & 180d pipelines and thresholds."""
        bundles = self._registry.ensure_loaded()
        manifest = self._registry.get_manifest()
        X_frame = prepare_feature_frame(raw_df)

        b90 = bundles[90]
        b180 = bundles[180]
        probs_90 = np.clip(b90.pipeline.predict_proba(X_frame)[:, 1], 0.0, 1.0)
        probs_180 = np.clip(b180.pipeline.predict_proba(X_frame)[:, 1], 0.0, 1.0)
        if not (np.all(np.isfinite(probs_90)) and np.all(np.isfinite(probs_180))):
            raise ValueError("Non-finite probability encountered during batch inference")

        th90_sel = b90.screening_threshold if operating_mode == "screening" else b90.max_f1_threshold
        th180_sel = b180.screening_threshold if operating_mode == "screening" else b180.max_f1_threshold

        details_90: list[HorizonPredictionDetail] = []
        details_180: list[HorizonPredictionDetail] = []
        for p90_raw, p180_raw in zip(probs_90, probs_180):
            p90 = float(p90_raw)
            p180 = float(p180_raw)
            details_90.append(
                HorizonPredictionDetail(
                    horizon_days=90,
                    deterioration_probability=round(p90, 6),
                    screening_flag=bool(p90 >= b90.screening_threshold),
                    max_f1_flag=bool(p90 >= b90.max_f1_threshold),
                    selected_threshold=round(th90_sel, 6),
                    screening_threshold=round(b90.screening_threshold, 6),
                    max_f1_threshold=round(b90.max_f1_threshold, 6),
                    operational_risk_tier=_risk_tier(p90, b90.screening_threshold, b90.max_f1_threshold),
                )
            )
            details_180.append(
                HorizonPredictionDetail(
                    horizon_days=180,
                    deterioration_probability=round(p180, 6),
                    screening_flag=bool(p180 >= b180.screening_threshold),
                    max_f1_flag=bool(p180 >= b180.max_f1_threshold),
                    selected_threshold=round(th180_sel, 6),
                    screening_threshold=round(b180.screening_threshold, 6),
                    max_f1_threshold=round(b180.max_f1_threshold, 6),
                    operational_risk_tier=_risk_tier(p180, b180.screening_threshold, b180.max_f1_threshold),
                )
            )

        return (
            details_90,
            details_180,
            str(manifest["model_version"]),
            str(b90.metadata["calibration_method"]),
            datetime.now(UTC),
        )

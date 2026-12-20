"""FastAPI routes for frozen Module 13 continuous eGFR forecasting (synthetic-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from predictmed.api.errors import (
    ForecastEligibilityError,
    ForecastModelUnavailableError,
    PatientNotFoundError,
)
from predictmed.api.schemas import ErrorResponse
from predictmed.forecasting.cohort_store import (
    ForecastCohortLookupError,
    ForecastingCohortStore,
)
from predictmed.forecasting.inference import (
    EgfrForecastingService,
    ForecastGuardrailError,
)
from predictmed.forecasting.registry import ForecastRegistryError
from predictmed.forecasting.schemas import (
    EgfrForecastApiRequest,
    ForecastHealthResponse,
    ForecastModelsResponse,
    ForecastPatientHistoryResponse,
    ForecastResponse,
)

router = APIRouter(prefix="/api/v1/forecast", tags=["eGFR Forecasting"])


def get_forecast_service(request: Request) -> EgfrForecastingService:
    """Inject lazy-loaded, integrity-verified forecasting service from app.state."""
    return request.app.state.forecast_service


def get_forecast_cohort_store(request: Request) -> ForecastingCohortStore:
    """Inject lazy-loaded non-test forecasting cohort feature store from app.state."""
    return request.app.state.forecast_cohort_store


@router.get(
    "/health",
    response_model=ForecastHealthResponse,
    responses={503: {"model": ForecastHealthResponse}},
    summary="Check frozen Module 13 eGFR forecasting models and conformal calibrator integrity",
)
def get_forecast_health(
    service: EgfrForecastingService = Depends(get_forecast_service),
) -> ForecastHealthResponse | JSONResponse:
    """Verify 90d & 180d forecasting models and conformal calibrators without loading test data."""
    payload = service.check_health()
    if not payload.models_ready:
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    return payload


@router.get(
    "/models",
    response_model=ForecastModelsResponse,
    responses={503: {"model": ErrorResponse}},
    summary="List packaged Module 13 90-day & 180-day eGFR forecasting models and calibrators",
)
def get_forecast_models(
    service: EgfrForecastingService = Depends(get_forecast_service),
) -> ForecastModelsResponse:
    """Return metadata, SHA-256 hashes, 67-feature manifest, and conformal calibration details."""
    try:
        return service.list_models()
    except ForecastRegistryError as exc:
        raise ForecastModelUnavailableError() from exc


@router.post(
    "/egfr",
    response_model=ForecastResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown patient reference"},
        422: {
            "model": ErrorResponse,
            "description": (
                "Validation failure or clinical/cohort ineligibility "
                "(PATIENT_OUTSIDE_FORECASTING_COHORT, ACTIVE_OR_POST_DIALYSIS_PATIENT, "
                "INSUFFICIENT_HISTORICAL_OBSERVATIONS, FUTURE_FEATURE_TIMESTAMP_LEAKAGE)"
            ),
        },
        500: {"model": ErrorResponse, "description": "Sanitized internal inference failure"},
        503: {"model": ErrorResponse, "description": "Model artifact or registry integrity failure"},
    },
    summary="Forecast 90d or 180d future outpatient eGFR with conformal prediction intervals",
    description=(
        "Retrieves a non-test patient's latest strictly causal 67-feature pre-dialysis outpatient "
        "record and predicts continuous future eGFR using frozen residual-delta HistGradientBoosting "
        "models with training-OOF Mondrian conformal intervals (80%, 90%, or 95%). Keeps "
        "latest_observed_egfr and confirmed_persistent_ckd_stage distinct from predicted_future_egfr "
        "and predicted_ckd_g_category. Warning codes include EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL, "
        "ACTIVE_AKI_WINDOW_INPUT, PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY, "
        "EXTREME_EGFR_TRAJECTORY_OR_CHANGE, and UNSUPPORTED_CALIBRATION_STRATUM. "
        "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED — NOT_APPROVED_FOR_CLINICAL_USE."
    ),
)
def post_forecast_egfr(
    payload: EgfrForecastApiRequest,
    service: EgfrForecastingService = Depends(get_forecast_service),
    cohort_store: ForecastingCohortStore = Depends(get_forecast_cohort_store),
) -> ForecastResponse:
    """Predict 90d or 180d future continuous eGFR and calibrated interval for an eligible patient."""
    horizon_days: Literal[90, 180] = 180 if payload.horizon == "180d" else 90
    try:
        forecast_req = cohort_store.build_forecast_request(
            patient_identifier=payload.patient_ref,
            horizon_days=horizon_days,
            interval_level=payload.interval_level,
            coverage_mode=payload.coverage_mode,
            index_datetime=payload.index_datetime,
        )
        return service.predict(forecast_req)
    except ForecastCohortLookupError as exc:
        if exc.status_code == 404:
            raise PatientNotFoundError(exc.patient_ref or payload.patient_ref) from exc
        raise ForecastEligibilityError(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            patient_id=exc.patient_ref,
        ) from exc
    except ForecastGuardrailError as exc:
        raise ForecastEligibilityError(
            status_code=422,
            code=exc.code,
            message=str(exc),
            patient_id=payload.patient_ref,
        ) from exc
    except ForecastRegistryError as exc:
        raise ForecastModelUnavailableError() from exc
    except Exception as exc:
        raise ForecastEligibilityError(
            status_code=500,
            code="INTERNAL_FORECAST_ERROR",
            message="Internal eGFR forecasting error.",
            patient_id=None,
        ) from exc


@router.get(
    "/patients/{patient_ref}/history",
    response_model=ForecastPatientHistoryResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Unknown patient reference"},
        422: {
            "model": ErrorResponse,
            "description": "Invalid identifier or patient inside sealed test partition",
        },
        500: {"model": ErrorResponse, "description": "Internal history retrieval error"},
    },
    summary="Retrieve authentic pre-index historical observed eGFR and UACR measurements",
    description=(
        "Returns chronological measured eGFR and UACR points for non-test Dataset v1.1 patients "
        "strictly up to the patient's forecast index_date (no fabricated or post-index points)."
    ),
)
def get_forecast_patient_history(
    patient_ref: str,
    index_datetime: datetime | None = Query(default=None),
    cohort_store: ForecastingCohortStore = Depends(get_forecast_cohort_store),
) -> ForecastPatientHistoryResponse:
    """Return observed historical eGFR/UACR measurements cut off cleanly at index_datetime."""
    try:
        return cohort_store.get_patient_history(
            patient_identifier=patient_ref,
            index_datetime=index_datetime,
        )
    except ForecastCohortLookupError as exc:
        if exc.status_code == 404:
            raise PatientNotFoundError(exc.patient_ref or patient_ref) from exc
        raise ForecastEligibilityError(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            patient_id=exc.patient_ref,
        ) from exc
    except Exception as exc:
        raise ForecastEligibilityError(
            status_code=500,
            code="INTERNAL_FORECAST_HISTORY_ERROR",
            message="Internal historical kidney observation retrieval error.",
            patient_id=None,
        ) from exc

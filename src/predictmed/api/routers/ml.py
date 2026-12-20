"""FastAPI routes for frozen Module 11 CKD deterioration inference (synthetic-only)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from predictmed.api.dependencies import (
    get_operational_store,
    get_repository,
    resolve_patient_source,
)
from predictmed.api.errors import ModelArtifactUnavailableError
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import ErrorResponse
from predictmed.care_management.operational_data import OperationalV11PatientDataStore
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import ModelRegistryError
from predictmed.ml.patient_features import build_patient_ml_features
from predictmed.ml.prediction_schema import (
    MlHealthResponse,
    MlModelsResponse,
    PatientMlFeaturesResponse,
    PredictionRequest,
    PredictionResponse,
    V11PatientListResponse,
)
from predictmed.ml.v1_1_cohort import V11FeatureStore

router = APIRouter(prefix="/api/v1/ml", tags=["ML Inference"])
_DEFAULT_V1_1_STORE = V11FeatureStore()


def get_ml_service(request: Request) -> CkdDeteriorationInferenceService:
    """Inject the lazy-loaded ML inference service stored on app.state."""
    return request.app.state.ml_service


def get_v1_1_store(request: Request) -> V11FeatureStore:
    """Inject the read-only non-test Dataset v1.1 feature store."""
    return getattr(request.app.state, "v1_1_store", _DEFAULT_V1_1_STORE)


@router.get(
    "/health",
    response_model=MlHealthResponse,
    responses={503: {"model": MlHealthResponse}},
    summary="Check frozen Module 11 ML artifact availability and integrity",
)
def get_ml_health(
    ml_service: CkdDeteriorationInferenceService = Depends(get_ml_service),
) -> MlHealthResponse | JSONResponse:
    """Return ML registry health (HTTP 503 when artifacts or checksums are unavailable)."""
    payload = ml_service.check_health()
    if not payload.models_ready:
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))
    return payload


@router.get(
    "/models",
    response_model=MlModelsResponse,
    summary="List packaged 90-day and 180-day models, thresholds, and feature manifest",
)
def get_ml_models(
    ml_service: CkdDeteriorationInferenceService = Depends(get_ml_service),
) -> MlModelsResponse:
    """Return frozen model metadata, SHA-256 checksums, and operating thresholds."""
    try:
        return ml_service.list_models()
    except ModelRegistryError as exc:
        raise ModelArtifactUnavailableError() from exc


@router.post(
    "/predict",
    response_model=PredictionResponse,
    summary="Run dual-horizon (90d and 180d) CKD deterioration inference on validated features",
)
def post_ml_predict(
    payload: PredictionRequest,
    ml_service: CkdDeteriorationInferenceService = Depends(get_ml_service),
) -> PredictionResponse:
    """Generate calibrated 90d and 180d probabilities using frozen XGBoost + Platt models."""
    try:
        return ml_service.predict(payload)
    except ModelRegistryError as exc:
        raise ModelArtifactUnavailableError() from exc


@router.get(
    "/patients/{patient_id}/features",
    response_model=PatientMlFeaturesResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Construct point-in-time 55-feature vector for a cohort patient",
)
def get_patient_ml_features(
    patient_id: str,
    index_datetime: datetime | None = Query(default=None),
    repo: PatientLakehouseRepository = Depends(get_repository),
    op_store: OperationalV11PatientDataStore | None = Depends(get_operational_store),
) -> PatientMlFeaturesResponse:
    """Assemble strictly point-in-time 55-feature payload or explain clinical/data ineligibility."""
    patient_row, source = resolve_patient_source(repo, op_store, patient_id)
    verified_pid = str(patient_row["patient_id"])
    clinical_events = source.get_clinical_events(verified_pid)
    kidney_observations = source.get_kidney_observations(verified_pid)
    return build_patient_ml_features(
        patient_row=patient_row,
        clinical_events=clinical_events,
        kidney_observations=kidney_observations,
        index_datetime=index_datetime,
    )


@router.get(
    "/v1_1/patients",
    response_model=V11PatientListResponse,
    summary="List non-test Dataset v1.1 patients for ML CKD risk assessment",
)
def get_v1_1_patients(
    limit: int = Query(default=250, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    eligibility: str = Query(default="all"),
    v1_1_store: V11FeatureStore = Depends(get_v1_1_store),
) -> V11PatientListResponse:
    """List non-test Dataset v1.1 patients (strictly separated from Phase 3 and test split)."""
    return v1_1_store.list_patients(
        limit=limit,
        offset=offset,
        search=search,
        stage=stage,
        eligibility=eligibility,
    )


@router.get(
    "/v1_1/patients/{patient_id}/features",
    response_model=PatientMlFeaturesResponse,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
    summary="Retrieve point-in-time 55-feature vector from Dataset v1.1 (non-test only)",
)
def get_v1_1_patient_features(
    patient_id: str,
    index_datetime: datetime | None = Query(default=None),
    v1_1_store: V11FeatureStore = Depends(get_v1_1_store),
) -> PatientMlFeaturesResponse:
    """Return 55-feature point-in-time vector or explicit ineligibility reasons for a v1.1 patient."""
    return v1_1_store.get_patient_features(patient_id, index_datetime=index_datetime)

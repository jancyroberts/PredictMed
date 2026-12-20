"""FastAPI application factory for PredictMed read-only Iceberg API."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from predictmed.agents.experiments import (
    CandidateExperimentService,
    build_experiment_store,
)
from predictmed.agents.orchestration import WorkflowCoordinator, build_workflow_store
from predictmed.api.config import ApiSettings, get_settings
from predictmed.api.errors import register_exception_handlers
from predictmed.api.repository import PatientLakehouseRepository, PyIcebergRepository
from predictmed.api.routers import (
    agents,
    care_management,
    experiments,
    forecast,
    health,
    insurance,
    kidney,
    ml,
    patients,
    timelines,
)
from predictmed.care_management.operational_data import OperationalV11PatientDataStore
from predictmed.care_management.service import CareManagementService
from predictmed.forecasting.cohort_store import ForecastingCohortStore
from predictmed.forecasting.inference import EgfrForecastingService
from predictmed.ml.inference import CkdDeteriorationInferenceService


def create_app(
    settings: ApiSettings | None = None,
    repository: PatientLakehouseRepository | None = None,
    ml_service: CkdDeteriorationInferenceService | None = None,
    forecast_service: EgfrForecastingService | None = None,
    forecast_cohort_store: ForecastingCohortStore | None = None,
    workflow_coordinator: WorkflowCoordinator | None = None,
    experiment_service: CandidateExperimentService | None = None,
    care_management_service: CareManagementService | None = None,
    operational_patient_store: OperationalV11PatientDataStore | None = None,
) -> FastAPI:
    """Construct the PredictMed FastAPI application with read-only lakehouse wiring."""
    resolved_settings = settings or get_settings()
    resolved_repo = repository or PyIcebergRepository(resolved_settings)
    resolved_ml_service = ml_service or CkdDeteriorationInferenceService()
    resolved_forecast_service = forecast_service or EgfrForecastingService()
    resolved_forecast_cohort_store = forecast_cohort_store or ForecastingCohortStore()
    resolved_care_management_service = care_management_service or CareManagementService(
        inference_service=resolved_ml_service,
        cache_dir=resolved_settings.care_management_cache_dir,
        cache_ttl_seconds=resolved_settings.care_management_cache_ttl_seconds,
    )
    resolved_operational_patient_store = operational_patient_store or OperationalV11PatientDataStore()
    if workflow_coordinator is not None:
        resolved_workflow_coordinator = workflow_coordinator
    else:
        resolved_wf_store = build_workflow_store(
            backend=resolved_settings.workflow_store_backend,
            storage_dir=resolved_settings.workflow_storage_dir,
            strict_init=False,
        )
        resolved_workflow_coordinator = WorkflowCoordinator(store=resolved_wf_store)

    if experiment_service is not None:
        resolved_experiment_service = experiment_service
    else:
        resolved_exp_store = build_experiment_store(
            backend=resolved_settings.workflow_store_backend,
            storage_dir=resolved_settings.experiment_storage_dir,
            strict_init=False,
        )
        resolved_experiment_service = CandidateExperimentService(
            workflow_store=resolved_workflow_coordinator.store,
            experiment_store=resolved_exp_store,
        )

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        fastapi_app.state.settings = resolved_settings
        fastapi_app.state.repository = resolved_repo
        fastapi_app.state.ml_service = resolved_ml_service
        fastapi_app.state.forecast_service = resolved_forecast_service
        fastapi_app.state.forecast_cohort_store = resolved_forecast_cohort_store
        fastapi_app.state.workflow_coordinator = resolved_workflow_coordinator
        fastapi_app.state.experiment_service = resolved_experiment_service
        fastapi_app.state.care_management_service = resolved_care_management_service
        fastapi_app.state.operational_patient_store = resolved_operational_patient_store
        yield

    fastapi_app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description=(
            "Read-only clinical timeline, kidney observation, insurance retrieval, "
            "synthetic-validated Module 11 ML inference, Module 13 longitudinal eGFR "
            "forecasting, Module 16 agent orchestration, and Module 17 candidate "
            "experiment evaluation API backed by Apache Iceberg and MinIO."
        ),
        lifespan=lifespan,
    )
    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.repository = resolved_repo
    fastapi_app.state.ml_service = resolved_ml_service
    fastapi_app.state.forecast_service = resolved_forecast_service
    fastapi_app.state.forecast_cohort_store = resolved_forecast_cohort_store
    fastapi_app.state.workflow_coordinator = resolved_workflow_coordinator
    fastapi_app.state.experiment_service = resolved_experiment_service
    fastapi_app.state.care_management_service = resolved_care_management_service
    fastapi_app.state.operational_patient_store = resolved_operational_patient_store

    register_exception_handlers(fastapi_app)

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(patients.router)
    fastapi_app.include_router(timelines.router)
    fastapi_app.include_router(kidney.router)
    fastapi_app.include_router(insurance.router)
    fastapi_app.include_router(ml.router)
    fastapi_app.include_router(forecast.router)
    fastapi_app.include_router(agents.router)
    fastapi_app.include_router(experiments.router)
    fastapi_app.include_router(care_management.router)

    return fastapi_app


app = create_app()

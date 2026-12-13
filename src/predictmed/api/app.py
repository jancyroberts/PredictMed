"""FastAPI application factory for PredictMed read-only Iceberg API."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from predictmed.api.config import ApiSettings, get_settings
from predictmed.api.errors import register_exception_handlers
from predictmed.api.repository import PatientLakehouseRepository, PyIcebergRepository
from predictmed.api.routers import health, insurance, kidney, patients, timelines


def create_app(
    settings: ApiSettings | None = None,
    repository: PatientLakehouseRepository | None = None,
) -> FastAPI:
    """Construct the PredictMed FastAPI application with read-only lakehouse wiring."""
    resolved_settings = settings or get_settings()
    resolved_repo = repository or PyIcebergRepository(resolved_settings)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        fastapi_app.state.settings = resolved_settings
        fastapi_app.state.repository = resolved_repo
        yield

    fastapi_app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description=(
            "Read-only clinical timeline, kidney observation, and insurance retrieval API "
            "backed by Apache Iceberg and MinIO."
        ),
        lifespan=lifespan,
    )
    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.repository = resolved_repo

    register_exception_handlers(fastapi_app)

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Accept", "Content-Type"],
    )

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(patients.router)
    fastapi_app.include_router(timelines.router)
    fastapi_app.include_router(kidney.router)
    fastapi_app.include_router(insurance.router)

    return fastapi_app


app = create_app()

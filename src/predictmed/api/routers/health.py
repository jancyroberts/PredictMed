"""Health check endpoint verifying catalog reachability without leaking secrets."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from predictmed.api.dependencies import get_repository
from predictmed.api.repository import PatientLakehouseRepository
from predictmed.api.schemas import HealthResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse}},
    summary="Check FastAPI and Iceberg catalog health",
)
def get_health(
    repo: PatientLakehouseRepository = Depends(get_repository),
) -> HealthResponse | JSONResponse:
    """Return service health and available Iceberg tables (HTTP 503 when unreachable)."""
    reachable, tables = repo.check_health()
    payload = HealthResponse(
        status="ok" if reachable else "degraded",
        catalog_reachable=reachable,
        namespace=repo.namespace,
        tables_available=tables,
    )
    if not reachable:
        return JSONResponse(status_code=503, content=payload.model_dump())
    return payload

"""Typed domain and infrastructure exceptions with sanitized HTTP handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from predictmed.api.schemas import ErrorDetail, ErrorResponse


class PredictMedApiError(Exception):
    """Base error mapped cleanly to ErrorResponse payloads."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, patient_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.patient_id = patient_id

    def to_response_body(self) -> dict[str, object]:
        payload = ErrorResponse(
            error=ErrorDetail(
                code=self.code,
                message=self.message,
                patient_id=self.patient_id,
            )
        )
        return payload.model_dump()


class PatientNotFoundError(PredictMedApiError):
    """Raised when a requested patient_id is absent from patient_timeline."""

    status_code = 404
    code = "PATIENT_NOT_FOUND"

    def __init__(self, patient_id: str) -> None:
        super().__init__(
            f"Patient '{patient_id}' was not found.",
            patient_id=patient_id,
        )


class InvalidQueryParameterError(PredictMedApiError):
    """Raised when query parameter combinations are invalid (e.g. inverted date range)."""

    status_code = 422
    code = "VALIDATION_ERROR"


class LakehouseUnavailableError(PredictMedApiError):
    """Raised on Iceberg REST Catalog, PyArrow, or MinIO S3 failures without leaking secrets."""

    status_code = 503
    code = "LAKEHOUSE_UNAVAILABLE"

    def __init__(
        self,
        message: str = "Iceberg catalog or object storage is currently unavailable.",
    ) -> None:
        super().__init__(message)


def register_exception_handlers(app: FastAPI) -> None:
    """Register unified sanitized JSON exception handlers on a FastAPI app."""

    @app.exception_handler(PredictMedApiError)
    async def handle_api_error(_request: Request, exc: PredictMedApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_response_body())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(part) for part in first_err.get("loc", ()))
        msg = first_err.get("msg", "Invalid request parameters.")
        detail_msg = f"{loc}: {msg}" if loc else msg
        payload = ErrorResponse(
            error=ErrorDetail(code="VALIDATION_ERROR", message=detail_msg, patient_id=None)
        )
        return JSONResponse(status_code=422, content=payload.model_dump())

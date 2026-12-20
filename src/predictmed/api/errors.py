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


class ModelArtifactUnavailableError(PredictMedApiError):
    """Raised when frozen ML artifacts or manifest integrity checks fail."""

    status_code = 503
    code = "ML_MODEL_UNAVAILABLE"

    def __init__(
        self,
        message: str = "CKD deterioration prediction model artifacts are currently unavailable.",
    ) -> None:
        super().__init__(message)


class ForecastModelUnavailableError(PredictMedApiError):
    """Raised when Module 13 forecasting artifacts or checksums fail integrity checks."""

    status_code = 503
    code = "FORECAST_MODEL_UNAVAILABLE"

    def __init__(
        self,
        message: str = "eGFR forecasting model artifacts are currently unavailable.",
    ) -> None:
        super().__init__(message)


class ForecastEligibilityError(PredictMedApiError):
    """Raised for cohort, dialysis, insufficient-history, or feature validation blocks."""

    def __init__(
        self,
        *,
        status_code: int = 422,
        code: str,
        message: str,
        patient_id: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(message, patient_id=patient_id)


class CareManagementDomainError(PredictMedApiError):
    """Raised for care-management lookup, validation, or sanitized internal errors."""

    def __init__(
        self,
        *,
        status_code: int = 422,
        code: str,
        message: str,
        patient_id: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(message, patient_id=patient_id)


class WorkflowNotFoundApiError(PredictMedApiError):
    """Raised when an orchestrated agent workflow_id is absent from the store."""

    status_code = 404
    code = "WORKFLOW_NOT_FOUND"

    def __init__(self, workflow_id: str) -> None:
        super().__init__(f"Workflow '{workflow_id}' was not found.", patient_id=None)


class WorkflowConflictApiError(PredictMedApiError):
    """Raised when attempting to reuse an already registered workflow_id."""

    status_code = 409
    code = "WORKFLOW_CONFLICT"

    def __init__(self, message: str) -> None:
        super().__init__(message, patient_id=None)


class WorkflowIdempotencyConflictApiError(PredictMedApiError):
    """Raised when an idempotency key is reused with different parameters."""

    status_code = 409
    code = "WORKFLOW_IDEMPOTENCY_CONFLICT"

    def __init__(self, message: str) -> None:
        super().__init__(message, patient_id=None)


class WorkflowResumeRejectedApiError(PredictMedApiError):
    """Raised when resume eligibility or safety checks reject resuming a workflow."""

    status_code = 409
    code = "WORKFLOW_RESUME_REJECTED"

    def __init__(self, message: str) -> None:
        super().__init__(message, patient_id=None)


class WorkflowStorageUnavailableApiError(PredictMedApiError):
    """Raised when configured persistent workflow storage fails without silent fallback."""

    status_code = 503
    code = "WORKFLOW_STORAGE_UNAVAILABLE"

    def __init__(self, message: str = "Persistent workflow storage is unavailable.") -> None:
        super().__init__(message, patient_id=None)


class ExperimentNotFoundApiError(PredictMedApiError):
    """Raised when an experiment_id or referenced workflow_id is absent."""

    status_code = 404
    code = "EXPERIMENT_NOT_FOUND"

    def __init__(self, message: str) -> None:
        super().__init__(message, patient_id=None)


class ExperimentAuthorizationApiError(PredictMedApiError):
    """Raised when an experiment violates explicit human approval, hash, or safety gates."""

    def __init__(self, *, status_code: int = 403, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(message, patient_id=None)


class ExperimentConflictApiError(PredictMedApiError):
    """Raised when attempting to reuse an existing experiment_id."""

    status_code = 409
    code = "EXPERIMENT_CONFLICT"

    def __init__(self, message: str) -> None:
        super().__init__(message, patient_id=None)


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

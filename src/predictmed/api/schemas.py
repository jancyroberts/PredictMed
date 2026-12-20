"""Pydantic v2 response schemas aligned with lakehouse.predictmed Iceberg tables."""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, Field, PlainSerializer, field_validator


DecimalTwoPlaces = Annotated[
    Decimal,
    PlainSerializer(lambda v: f"{v:.2f}", return_type=str, when_used="json"),
]


def _parse_json_mapping(value: Any) -> dict[str, Any]:
    """Parse JSON-encoded dictionary columns cleanly while preserving keys verbatim."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return {}
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
        raise ValueError("Expected a JSON object string")
    raise ValueError(f"Unsupported mapping value type: {type(value).__name__}")


class ErrorDetail(BaseModel):
    """Sanitized structured error body."""

    code: str
    message: str
    patient_id: str | None = None


class ErrorResponse(BaseModel):
    """Standardized error envelope."""

    error: ErrorDetail


class PaginationMeta(BaseModel):
    """Pagination metadata for list endpoints."""

    total: int
    limit: int
    offset: int
    returned: int


class HealthResponse(BaseModel):
    """Health status for API process and Iceberg catalog connectivity."""

    status: Literal["ok", "degraded"]
    catalog_reachable: bool
    namespace: str
    tables_available: list[str]


class PatientSummary(BaseModel):
    """Summary row for patient directory listing."""

    patient_id: str
    patient_name: str
    date_of_birth: date
    gender: str
    phone_number: str
    blood_group: str | None
    registration_date: date
    insurance_member_id: str | None
    insurance_provider: str | None
    policy_number: str | None
    clinical_event_count: int
    insurance_event_count: int
    undated_event_count: int
    first_event_date: datetime | None
    last_event_date: datetime | None
    data_quality_warnings_count: int


class PatientListResponse(BaseModel):
    """Paginated response for GET /patients."""

    total: int
    pagination: PaginationMeta
    patients: list[PatientSummary]


class PatientDetailResponse(BaseModel):
    """Detailed patient timeline metadata from patient_timeline."""

    patient_id: str
    insurance_member_id: str | None
    patient_name: str
    date_of_birth: date
    gender: str
    phone_number: str
    address: str
    blood_group: str | None
    registration_date: date
    insurance_provider: str | None
    policy_number: str | None
    clinical_event_count: int
    insurance_event_count: int
    undated_event_count: int
    first_event_date: datetime | None
    last_event_date: datetime | None
    data_quality_warnings: list[str]
    source_traceability: dict[str, Any] = Field(
        validation_alias=AliasChoices("source_traceability", "source_traceability_json")
    )
    source_file: str
    source_row_number: int | None
    updated_at: datetime

    @field_validator("data_quality_warnings", mode="before")
    @classmethod
    def _coerce_warnings(cls, value: Any) -> list[str]:
        if value is None:
            return []
        return list(value)

    @field_validator("source_traceability", mode="before")
    @classmethod
    def _coerce_traceability(cls, value: Any) -> dict[str, Any]:
        return _parse_json_mapping(value)


class ClinicalEventItem(BaseModel):
    """Single chronological event from lakehouse.predictmed.clinical_events."""

    event_id: str
    patient_id: str
    event_type: Literal["clinical"]
    event_category: str
    event_date: datetime | None
    event_date_raw: str | None
    date_precision: str
    source_table: str
    source_record_id: str
    source_file: str
    source_row_number: int | None
    encounter_id: str | None
    title: str
    description: str
    structured_data: dict[str, Any] = Field(
        validation_alias=AliasChoices("structured_data", "structured_data_json")
    )
    original_values: dict[str, Any] = Field(
        validation_alias=AliasChoices("original_values", "original_values_json")
    )
    ingestion_source: str
    ingested_at: datetime

    @field_validator("structured_data", "original_values", mode="before")
    @classmethod
    def _coerce_json_dict(cls, value: Any) -> dict[str, Any]:
        return _parse_json_mapping(value)


class ClinicalTimelineResponse(BaseModel):
    """Clinical-only chronological timeline response."""

    patient_id: str
    pagination: PaginationMeta
    events: list[ClinicalEventItem]


class KidneyObservationItem(BaseModel):
    """Single observation from lakehouse.predictmed.kidney_observations."""

    result_id: str
    event_id: str
    patient_id: str
    lab_report_id: str
    encounter_id: str | None
    observed_at: datetime | None
    observed_at_raw: str | None
    report_datetime: datetime | None = None
    test_code: str
    test_name: str
    result_value: float | None
    result_text: str | None
    unit: str | None
    unit_normalized: str | None
    reference_range: str | None
    result_flag: str | None
    test_method: str | None
    source_table: str
    source_file: str
    source_row_number: int | None
    ingestion_source: str
    ingested_at: datetime


class LatestBiomarkerMeasurement(BaseModel):
    """Most recent available numeric measurement for a core kidney biomarker."""

    test_code: str
    label: str
    available: bool
    result_value: float | None = None
    unit: str | None = None
    observed_at: datetime | None = None
    observed_at_raw: str | None = None


class KidneyHistoryCoverage(BaseModel):
    """Observed history span and adaptive chart range availability."""

    earliest_observed_at: datetime | None = None
    latest_observed_at: datetime | None = None
    dated_observation_count: int = 0
    span_days: int = 0
    span_months: int = 0
    available_ranges: list[Literal["ALL", "3M", "6M", "12M"]] = Field(
        default_factory=lambda: ["ALL"]
    )


class KidneyObservationsSummary(BaseModel):
    """Summary counters for filtered kidney observations."""

    total_observations: int
    distinct_test_codes: list[str]
    qualitative_count: int
    missing_reference_range_count: int
    missing_result_flag_count: int
    latest_measurements: list[LatestBiomarkerMeasurement] | None = None
    history_coverage: KidneyHistoryCoverage | None = None


class KidneyObservationsResponse(BaseModel):
    """Kidney observations response preserving units, literal NA, and nulls."""

    patient_id: str
    summary: KidneyObservationsSummary
    pagination: PaginationMeta
    observations: list[KidneyObservationItem]


class InsuranceEventItem(BaseModel):
    """Single insurance record from lakehouse.predictmed.insurance_events."""

    event_id: str
    patient_id: str
    event_type: Literal["insurance"]
    event_category: str
    event_date: datetime | None
    event_date_raw: str | None
    date_precision: str
    source_table: str
    source_record_id: str
    source_file: str
    source_row_number: int | None
    encounter_id: None = None
    insurance_member_id: str | None
    policy_id: str | None
    claim_id: str | None
    claim_status: str | None
    currency: str | None
    bill_amount: DecimalTwoPlaces | None = None
    approved_amount: DecimalTwoPlaces | None = None
    rejected_amount: DecimalTwoPlaces | None = None
    title: str
    description: str
    structured_data: dict[str, Any] = Field(
        validation_alias=AliasChoices("structured_data", "structured_data_json")
    )
    original_values: dict[str, Any] = Field(
        validation_alias=AliasChoices("original_values", "original_values_json")
    )
    ingestion_source: str
    ingested_at: datetime

    @field_validator("structured_data", "original_values", mode="before")
    @classmethod
    def _coerce_json_dict(cls, value: Any) -> dict[str, Any]:
        return _parse_json_mapping(value)


class InsuranceResponse(BaseModel):
    """Dedicated insurance response strictly separated from clinical encounters."""

    patient_id: str
    has_insurance: bool
    insurance_member_id: str | None
    insurance_provider: str | None
    policy_number: str | None
    pagination: PaginationMeta
    events: list[InsuranceEventItem]

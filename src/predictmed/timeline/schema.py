"""Unified Pydantic schemas for PredictMed longitudinal patient timelines."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ClinicalCategory = Literal[
    "Encounter",
    "Diagnosis",
    "Vital",
    "Laboratory Report",
    "Laboratory Result",
    "Prescription",
]

InsuranceCategory = Literal[
    "Insurance Membership",
    "Policy",
    "Claim",
]

EventCategory = Literal[
    "Encounter",
    "Diagnosis",
    "Vital",
    "Laboratory Report",
    "Laboratory Result",
    "Prescription",
    "Insurance Membership",
    "Policy",
    "Claim",
]

EventType = Literal["clinical", "insurance"]

CLINICAL_CATEGORIES: frozenset[str] = frozenset(
    {
        "Encounter",
        "Diagnosis",
        "Vital",
        "Laboratory Report",
        "Laboratory Result",
        "Prescription",
    }
)

INSURANCE_CATEGORIES: frozenset[str] = frozenset(
    {
        "Insurance Membership",
        "Policy",
        "Claim",
    }
)


def _check_no_non_finite_floats(value: Any, path: str = "structured_data") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"Non-finite float is not allowed at {path}")
    if isinstance(value, dict):
        for k, v in value.items():
            _check_no_non_finite_floats(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _check_no_non_finite_floats(item, f"{path}[{idx}]")


class TimelineEvent(BaseModel):
    """Unified clinical or insurance event in a patient's longitudinal history."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1)
    patient_id: str = Field(min_length=1)
    event_type: EventType
    event_category: EventCategory
    event_date: datetime | date | None = None
    source_table: str = Field(min_length=1)
    source_record_id: str = Field(min_length=1)
    encounter_id: str | None = None
    title: str = Field(min_length=1)
    description: str = ""
    structured_data: dict[str, Any] = Field(default_factory=dict)
    original_values: dict[str, Any] = Field(default_factory=dict)

    @field_validator(
        "event_id",
        "patient_id",
        "source_table",
        "source_record_id",
        "title",
    )
    @classmethod
    def validate_required_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Required identifier or title cannot be blank")
        return value

    @field_validator("encounter_id")
    @classmethod
    def validate_optional_encounter_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("encounter_id must be None or a non-blank string")
        return value

    @field_validator("structured_data")
    @classmethod
    def validate_structured_data_finite(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_no_non_finite_floats(value)
        return value

    @model_validator(mode="after")
    def validate_type_category_alignment(self) -> "TimelineEvent":
        if self.event_type == "clinical" and self.event_category not in CLINICAL_CATEGORIES:
            raise ValueError(
                f"Category {self.event_category!r} is not a clinical event category"
            )
        if self.event_type == "insurance" and self.event_category not in INSURANCE_CATEGORIES:
            raise ValueError(
                f"Category {self.event_category!r} is not an insurance event category"
            )
        return self


class PatientTimeline(BaseModel):
    """Complete chronologically organized longitudinal history for one patient."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str = Field(min_length=1)
    demographics: dict[str, Any]
    clinical_events: list[TimelineEvent] = Field(default_factory=list)
    insurance_events: list[TimelineEvent] = Field(default_factory=list)
    undated_events: list[TimelineEvent] = Field(default_factory=list)
    data_quality_warnings: list[str] = Field(default_factory=list)
    source_traceability: dict[str, list[str]] = Field(default_factory=dict)


from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class LabEvent(BaseModel):
    """Validated laboratory event for the PredictMed pipeline."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1)
    patient_id: str = Field(min_length=1)
    test_code: str = Field(min_length=1)
    test_name: str = Field(min_length=1)

    value: float
    unit: str = Field(min_length=1)

    observed_at: datetime
    source: str = Field(min_length=1)

    @field_validator(
        "event_id",
        "patient_id",
        "test_code",
        "test_name",
        "unit",
        "source",
    )
    @classmethod
    def validate_non_empty_strings(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field cannot be empty")
        return value

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, value: float) -> float:
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("Lab value must be finite")
        return value


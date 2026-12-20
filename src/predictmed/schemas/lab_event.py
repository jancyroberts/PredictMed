
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


TimestampSemantics = Literal[
    "collection_only",
    "report_only",
    "explicit_collection_and_report",
]


class LabEvent(BaseModel):
    """Validated laboratory event for the PredictMed pipeline.

    Timestamp semantics for point-in-time safety:
    - ``observed_at`` is the required event timestamp used by Phase 4 Kafka ingress.
      Because legacy producers may emit only ``observed_at`` without distinguishing
      specimen draw time from lab report release time, PredictMed NEVER silently
      assumes ``observed_at`` equals both ``collection_datetime`` and
      ``report_datetime``.
    - When ``collection_datetime`` and ``report_datetime`` are both supplied,
      point-in-time feature extraction uses ``report_datetime <= t0`` for result
      availability and ``collection_datetime`` for elapsed clinical interval math.
    - When ``report_datetime`` is omitted, ``resolve_point_in_time_timestamps()``
      flags ``report_timestamp_missing=True`` unless ``timestamp_semantics="report_only"``.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1)
    patient_id: str = Field(min_length=1)
    test_code: str = Field(min_length=1)
    test_name: str = Field(min_length=1)

    value: float
    unit: str = Field(min_length=1)

    observed_at: datetime
    collection_datetime: datetime | None = None
    report_datetime: datetime | None = None
    timestamp_semantics: TimestampSemantics | None = None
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

    def resolve_point_in_time_timestamps(
        self,
    ) -> tuple[datetime, datetime | None, bool]:
        """Return ``(collection_dt, report_dt, report_timestamp_missing)`` explicitly."""
        if self.collection_datetime is not None and self.report_datetime is not None:
            return self.collection_datetime, self.report_datetime, False
        if self.timestamp_semantics == "report_only":
            col_dt = self.collection_datetime or self.observed_at
            rep_dt = self.report_datetime or self.observed_at
            return col_dt, rep_dt, False
        col_dt = self.collection_datetime or self.observed_at
        rep_dt = self.report_datetime
        return col_dt, rep_dt, (rep_dt is None)


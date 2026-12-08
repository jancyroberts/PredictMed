
import pytest
from pydantic import ValidationError

from predictmed.schemas.lab_event import LabEvent


def test_valid_lab_event():
    event = LabEvent(
        event_id="demo-001",
        patient_id="SYNTH-001",
        test_code="EGFR",
        test_name="Estimated GFR",
        value=58.2,
        unit="mL/min/1.73m2",
        observed_at="2026-01-15T10:00:00Z",
        source="synthetic_demo",
    )

    assert event.patient_id == "SYNTH-001"
    assert event.value == 58.2


def test_reject_empty_patient_id():
    with pytest.raises(ValidationError):
        LabEvent(
            event_id="demo-002",
            patient_id="",
            test_code="EGFR",
            test_name="Estimated GFR",
            value=58.2,
            unit="mL/min/1.73m2",
            observed_at="2026-01-15T10:00:00Z",
            source="synthetic_demo",
        )


def test_reject_extra_fields():
    with pytest.raises(ValidationError):
        LabEvent(
            event_id="demo-003",
            patient_id="SYNTH-001",
            test_code="EGFR",
            test_name="Estimated GFR",
            value=58.2,
            unit="mL/min/1.73m2",
            observed_at="2026-01-15T10:00:00Z",
            source="synthetic_demo",
            unexpected_field="not_allowed",
        )

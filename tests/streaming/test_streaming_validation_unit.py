"""Unit tests for PredictMed streaming validation, DLQ formatting, config, and retries."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from predictmed.schemas.lab_event import LabEvent
from predictmed.streaming import (
    StreamingConfig,
    build_streaming_table_ddl,
    retry_with_backoff,
    validate_kafka_lab_record,
)


def _base_event(**overrides) -> dict:
    payload = {
        "event_id": "EVT-STREAM-001",
        "patient_id": "HP00001",
        "test_code": "EGFR",
        "test_name": "Estimated GFR",
        "value": 42.5,
        "unit": "mL/min/1.73 m²",
        "observed_at": "2026-06-10T09:15:00Z",
        "source": "streaming_unit_test",
    }
    payload.update(overrides)
    return payload


def test_streaming_validator_matches_pydantic_valid_event_and_pit_semantics():
    raw_explicit = _base_event(
        collection_datetime="2026-06-10T08:00:00+05:30",
        report_datetime="2026-06-10T11:30:00Z",
        timestamp_semantics="explicit_collection_and_report",
    )
    pyd_evt = LabEvent.model_validate(raw_explicit)
    col_expected, rep_expected, miss_expected = pyd_evt.resolve_point_in_time_timestamps()

    valid_row, dlq = validate_kafka_lab_record(
        topic="test.raw",
        partition=1,
        offset=7,
        key_bytes=b"HP00001",
        value_bytes=json.dumps(raw_explicit).encode("utf-8"),
        kafka_timestamp=datetime(2026, 6, 10, 11, 31, tzinfo=timezone.utc),
        batch_id=3,
    )
    assert dlq is None
    assert valid_row is not None
    assert valid_row["event_id"] == "EVT-STREAM-001"
    assert valid_row["patient_id"] == "HP00001"
    assert valid_row["result_value"] == 42.5
    assert valid_row["unit_normalized"] == "ml/min/1.73 m2"
    assert valid_row["report_timestamp_missing"] is miss_expected is False
    assert valid_row["collection_datetime_str"] == col_expected.astimezone(timezone.utc).replace(
        tzinfo=None
    ).strftime("%Y-%m-%d %H:%M:%S.%f")
    assert valid_row["report_datetime_str"] == rep_expected.astimezone(timezone.utc).replace(
        tzinfo=None
    ).strftime("%Y-%m-%d %H:%M:%S.%f")
    assert valid_row["kafka_partition"] == 1
    assert valid_row["kafka_offset"] == 7
    assert valid_row["batch_id"] == 3

    # Collection-only omits report_datetime and marks report_timestamp_missing=True
    col_only = _base_event(timestamp_semantics="collection_only")
    valid_col_only, dlq2 = validate_kafka_lab_record(
        topic="test.raw",
        partition=0,
        offset=1,
        key_bytes=b"HP00001",
        value_bytes=json.dumps(col_only).encode("utf-8"),
    )
    assert dlq2 is None
    assert valid_col_only is not None
    assert valid_col_only["report_datetime_str"] is None
    assert valid_col_only["report_timestamp_missing"] is True


@pytest.mark.parametrize(
    "bad_bytes,expected_err_types",
    [
        (None, ("ValueError",)),
        (b"\xff\xfe\xfd", ("UnicodeDecodeError",)),
        (b"{not-valid-json", ("JSONDecodeError",)),
        (
            json.dumps(_base_event(patient_id="   ")).encode("utf-8"),
            ("LabValidationError",),
        ),
        (
            json.dumps(_base_event(unexpected_extra="bad")).encode("utf-8"),
            ("LabValidationError",),
        ),
        (
            json.dumps(_base_event(value="not_a_number")).encode("utf-8"),
            ("LabValidationError",),
        ),
        (
            json.dumps(_base_event(observed_at="2026-06-10")).encode("utf-8"),
            ("LabValidationError",),
        ),
    ],
)
def test_streaming_validator_routes_invalid_payloads_to_lossless_dlq(
    bad_bytes: bytes | None,
    expected_err_types: tuple[str, ...],
):
    valid_row, dlq = validate_kafka_lab_record(
        topic="test.raw",
        partition=2,
        offset=99,
        key_bytes=b"KEY-99",
        value_bytes=bad_bytes,
    )
    assert valid_row is None
    assert dlq is not None
    assert dlq["original_topic"] == "test.raw"
    assert dlq["original_partition"] == 2
    assert dlq["original_offset"] == 99
    assert dlq["original_key"] == "KEY-99"
    assert dlq["error_type"] in expected_err_types
    assert dlq["failed_at"]
    if bad_bytes is not None:
        assert base64.b64decode(dlq["original_payload_base64"]) == bad_bytes
    else:
        assert dlq["original_payload_base64"] is None


def test_non_finite_float_rejected_by_both_lab_event_and_streaming_validator():
    bad = _base_event(value=float("nan"))
    with pytest.raises((ValidationError, ValueError)):
        LabEvent.model_validate(bad)

    raw_nan = b'{"event_id":"E1","patient_id":"P1","test_code":"EGFR","test_name":"eGFR","value":NaN,"unit":"u","observed_at":"2026-01-01T00:00:00Z","source":"s"}'
    valid_row, dlq = validate_kafka_lab_record(
        topic="t", partition=0, offset=0, key_bytes=None, value_bytes=raw_nan
    )
    assert valid_row is None
    assert dlq is not None
    assert dlq["error_type"] == "LabValidationError"


def test_retry_with_backoff_recovers_and_exhausts_cleanly():
    attempts = {"n": 0}

    def _flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise ConnectionError("transient catalog error")
        return "recovered"

    assert (
        retry_with_backoff(_flaky, operation_name="flaky", max_retries=3, backoff_seconds=0.01)
        == "recovered"
    )
    assert attempts["n"] == 3

    def _always_fail():
        raise TimeoutError("hard outage")

    with pytest.raises(TimeoutError):
        retry_with_backoff(_always_fail, operation_name="hard_outage", max_retries=2, backoff_seconds=0.01)


def test_streaming_config_and_ddl_preserve_schema():
    cfg = StreamingConfig()
    assert cfg.raw_topic == "lab.results.raw"
    assert cfg.dlq_topic == "lab.results.dlq"
    assert cfg.target_table == "lakehouse.predictmed.streaming_lab_events"

    ddl = build_streaming_table_ddl("lakehouse.predictmed.streaming_lab_events")
    for required_col in (
        "event_id STRING NOT NULL",
        "patient_id STRING NOT NULL",
        "observed_at TIMESTAMP_NTZ NOT NULL",
        "report_timestamp_missing BOOLEAN NOT NULL",
        "kafka_topic STRING NOT NULL",
        "kafka_offset BIGINT NOT NULL",
        "ingestion_source STRING NOT NULL",
    ):
        assert required_col in ddl

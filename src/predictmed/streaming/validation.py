"""Stdlib-only LabEvent validator and lossless DLQ envelope builder for Spark.

Compatible with Python 3.10 inside ``predictmed-spark`` (no Pydantic or
third-party dependencies) while preserving the exact field rules and timestamp
semantics of ``predictmed.schemas.lab_event.LabEvent`` and DLQ envelope shape of
``predictmed.kafka.consumer.build_dlq_message``.
"""

from __future__ import annotations

import base64
import json
import math
from datetime import datetime, timezone
from typing import Any


REQUIRED_NON_EMPTY_STR_FIELDS: tuple[str, ...] = (
    "event_id",
    "patient_id",
    "test_code",
    "test_name",
    "unit",
    "source",
)

ALLOWED_LAB_EVENT_FIELDS: frozenset[str] = frozenset(
    {
        *REQUIRED_NON_EMPTY_STR_FIELDS,
        "value",
        "observed_at",
        "collection_datetime",
        "report_datetime",
        "timestamp_semantics",
        "source",
    }
)

ALLOWED_TIMESTAMP_SEMANTICS: frozenset[str] = frozenset(
    {"collection_only", "report_only", "explicit_collection_and_report"}
)


class LabValidationError(ValueError):
    """Raised when a Kafka payload fails LabEvent schema validation."""


def normalize_unit_text_stdlib(unit: str | None) -> str | None:
    """Normalize unit whitespace, superscript '²', and case for comparison."""
    if unit is None:
        return None
    stripped = unit.strip()
    if not stripped:
        return None
    normalized = stripped.replace("²", "2").replace("µ", "u").replace("μ", "u")
    return " ".join(normalized.split()).lower()


def _decode_bytes(raw: bytes | bytearray | memoryview | str | None) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw).decode("utf-8", errors="replace")
    return str(raw)


def _to_raw_bytes(raw: bytes | bytearray | memoryview | str | None) -> bytes | None:
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return bytes(raw)
    if isinstance(raw, str):
        return raw.encode("utf-8")
    return json.dumps(raw).encode("utf-8")


def _parse_iso_datetime_naive_utc(raw_val: Any, field_name: str) -> datetime:
    """Parse ISO-8601 datetime string (Python 3.10 safe) into naive UTC."""
    if isinstance(raw_val, datetime):
        dt = raw_val
    elif isinstance(raw_val, str):
        text = raw_val.strip()
        # Require a full datetime (date + time), matching Pydantic datetime rules.
        if len(text) < 11 or ("T" not in text and " " not in text):
            raise LabValidationError(f"Field '{field_name}' must be an ISO-8601 datetime string")
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError as exc:
            raise LabValidationError(
                f"Field '{field_name}' has invalid datetime format: {raw_val!r}"
            ) from exc
    else:
        raise LabValidationError(f"Field '{field_name}' must be a valid datetime string")

    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def _format_timestamp_ntz(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


def _validate_finite_float(raw_val: Any) -> float:
    if raw_val is None or isinstance(raw_val, (list, dict)):
        raise LabValidationError("Field 'value' must be a valid finite number")
    try:
        numeric = float(raw_val)
    except (TypeError, ValueError) as exc:
        raise LabValidationError(f"Field 'value' cannot be parsed as float: {raw_val!r}") from exc
    if not math.isfinite(numeric):
        raise LabValidationError("Lab value must be finite")
    return numeric


def _validate_lab_event_dict(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise LabValidationError(f"Input should be a valid JSON object, got {type(payload).__name__}")

    extra_keys = sorted(set(payload.keys()) - ALLOWED_LAB_EVENT_FIELDS)
    if extra_keys:
        raise LabValidationError(f"Extra inputs are not permitted: {extra_keys}")

    cleaned: dict[str, Any] = {}
    for field_name in REQUIRED_NON_EMPTY_STR_FIELDS:
        if field_name not in payload:
            raise LabValidationError(f"Field required: {field_name}")
        val = payload[field_name]
        if not isinstance(val, str):
            raise LabValidationError(f"Field '{field_name}' must be a string")
        if not val.strip():
            raise LabValidationError(f"Field '{field_name}' cannot be empty")
        cleaned[field_name] = val

    if "value" not in payload:
        raise LabValidationError("Field required: value")
    cleaned["value"] = _validate_finite_float(payload["value"])

    if "observed_at" not in payload:
        raise LabValidationError("Field required: observed_at")
    observed_raw = payload["observed_at"]
    observed_dt = _parse_iso_datetime_naive_utc(observed_raw, "observed_at")

    collection_dt: datetime | None = None
    if payload.get("collection_datetime") is not None:
        collection_dt = _parse_iso_datetime_naive_utc(
            payload["collection_datetime"], "collection_datetime"
        )

    report_dt: datetime | None = None
    if payload.get("report_datetime") is not None:
        report_dt = _parse_iso_datetime_naive_utc(
            payload["report_datetime"], "report_datetime"
        )

    ts_semantics = payload.get("timestamp_semantics")
    if ts_semantics is not None and ts_semantics not in ALLOWED_TIMESTAMP_SEMANTICS:
        raise LabValidationError(
            f"Invalid timestamp_semantics={ts_semantics!r}; expected one of {sorted(ALLOWED_TIMESTAMP_SEMANTICS)}"
        )

    # Mirror LabEvent.resolve_point_in_time_timestamps()
    if collection_dt is not None and report_dt is not None:
        resolved_col, resolved_rep, missing_rep = collection_dt, report_dt, False
    elif ts_semantics == "report_only":
        resolved_col = collection_dt or observed_dt
        resolved_rep = report_dt or observed_dt
        missing_rep = False
    else:
        resolved_col = collection_dt or observed_dt
        resolved_rep = report_dt
        missing_rep = resolved_rep is None

    return {
        "event_id": cleaned["event_id"],
        "patient_id": cleaned["patient_id"],
        "test_code": cleaned["test_code"],
        "test_name": cleaned["test_name"],
        "result_value": cleaned["value"],
        "unit": cleaned["unit"],
        "unit_normalized": normalize_unit_text_stdlib(cleaned["unit"]),
        "observed_at_str": _format_timestamp_ntz(observed_dt),
        "observed_at_raw": str(observed_raw),
        "collection_datetime_str": _format_timestamp_ntz(resolved_col),
        "report_datetime_str": _format_timestamp_ntz(resolved_rep),
        "report_timestamp_missing": bool(missing_rep),
        "timestamp_semantics": ts_semantics,
        "event_source": cleaned["source"],
    }


def build_dlq_envelope(
    *,
    topic: str,
    partition: int,
    offset: int,
    raw_key: bytes | bytearray | memoryview | str | None,
    raw_bytes: bytes | None,
    error: Exception,
    parsed_payload: Any = None,
) -> dict[str, Any]:
    """Build a lossless DLQ envelope matching predictmed.kafka.consumer.build_dlq_message."""
    return {
        "original_topic": topic,
        "original_partition": int(partition),
        "original_offset": int(offset),
        "original_key": _decode_bytes(raw_key),
        "original_payload_base64": (
            base64.b64encode(raw_bytes).decode("ascii") if raw_bytes is not None else None
        ),
        "original_payload_text": (
            raw_bytes.decode("utf-8", errors="replace") if raw_bytes is not None else None
        ),
        "original_message": parsed_payload,
        "error_type": type(error).__name__,
        "error_message": str(error),
        "failed_at": datetime.now(timezone.utc).isoformat(),
    }


def _try_parse_json_for_dlq(raw_bytes: bytes | None) -> Any:
    if raw_bytes is None:
        return None
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def validate_kafka_lab_record(
    *,
    topic: str,
    partition: int,
    offset: int,
    key_bytes: bytes | bytearray | memoryview | str | None,
    value_bytes: bytes | bytearray | memoryview | str | None,
    kafka_timestamp: datetime | None = None,
    ingestion_source: str = "kafka_structured_streaming",
    batch_id: int = 0,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Validate one raw Kafka record into `(valid_row, dlq_envelope)`."""
    raw_bytes = _to_raw_bytes(value_bytes)
    key_text = _decode_bytes(key_bytes)

    try:
        if value_bytes is None:
            raise ValueError("Kafka message value is empty (None)")
        if isinstance(value_bytes, (bytes, bytearray, memoryview)):
            parsed = json.loads(bytes(value_bytes).decode("utf-8"))
        elif isinstance(value_bytes, str):
            parsed = json.loads(value_bytes)
        else:
            parsed = value_bytes

        validated = _validate_lab_event_dict(parsed)
    except (UnicodeDecodeError, json.JSONDecodeError, LabValidationError, ValueError, TypeError) as exc:
        dlq = build_dlq_envelope(
            topic=topic,
            partition=partition,
            offset=offset,
            raw_key=key_bytes,
            raw_bytes=raw_bytes,
            error=exc,
            parsed_payload=_try_parse_json_for_dlq(raw_bytes),
        )
        return None, dlq

    kafka_ts_str = (
        _format_timestamp_ntz(
            kafka_timestamp.astimezone(timezone.utc).replace(tzinfo=None)
            if kafka_timestamp.tzinfo is not None
            else kafka_timestamp
        )
        if kafka_timestamp is not None
        else None
    )

    valid_row = {
        **validated,
        "kafka_topic": topic,
        "kafka_partition": int(partition),
        "kafka_offset": int(offset),
        "kafka_key": key_text,
        "kafka_timestamp_str": kafka_ts_str,
        "ingestion_source": ingestion_source,
        "batch_id": int(batch_id),
    }
    return valid_row, None

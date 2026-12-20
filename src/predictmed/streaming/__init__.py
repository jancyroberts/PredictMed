"""PySpark Structured Streaming persistence from Kafka into Apache Iceberg.

Package root intentionally avoids eager PySpark imports so host environments
without ``pyspark`` installed can inspect config, schema DDL, and validation rules.
"""

from predictmed.streaming.common import (
    STREAMING_INGESTION_SOURCE,
    STREAMING_LAB_EVENTS_TABLE,
    build_streaming_table_ddl,
    retry_with_backoff,
)
from predictmed.streaming.config import StreamingConfig
from predictmed.streaming.validation import (
    LabValidationError,
    build_dlq_envelope,
    normalize_unit_text_stdlib,
    validate_kafka_lab_record,
)

__all__ = [
    "LabValidationError",
    "STREAMING_INGESTION_SOURCE",
    "STREAMING_LAB_EVENTS_TABLE",
    "StreamingConfig",
    "build_dlq_envelope",
    "build_streaming_table_ddl",
    "normalize_unit_text_stdlib",
    "retry_with_backoff",
    "validate_kafka_lab_record",
]

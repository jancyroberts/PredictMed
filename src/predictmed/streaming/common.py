"""Dependency-light constants, DDL, and retry helpers for PredictMed streaming."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar


logger = logging.getLogger(__name__)

STREAMING_LAB_EVENTS_TABLE = "lakehouse.predictmed.streaming_lab_events"
STREAMING_INGESTION_SOURCE = "kafka_structured_streaming"

T = TypeVar("T")


def build_streaming_table_ddl(target_table: str = STREAMING_LAB_EVENTS_TABLE) -> str:
    """Return Iceberg v2 DDL for the append-only, deduplicated streaming lab table."""
    return f"""
        CREATE TABLE IF NOT EXISTS {target_table} (
            event_id STRING NOT NULL,
            patient_id STRING NOT NULL,
            test_code STRING NOT NULL,
            test_name STRING NOT NULL,
            result_value DOUBLE NOT NULL,
            unit STRING NOT NULL,
            unit_normalized STRING,
            observed_at TIMESTAMP_NTZ NOT NULL,
            observed_at_raw STRING NOT NULL,
            collection_datetime TIMESTAMP_NTZ,
            report_datetime TIMESTAMP_NTZ,
            report_timestamp_missing BOOLEAN NOT NULL,
            timestamp_semantics STRING,
            event_source STRING NOT NULL,
            kafka_topic STRING NOT NULL,
            kafka_partition INT NOT NULL,
            kafka_offset BIGINT NOT NULL,
            kafka_key STRING,
            kafka_timestamp TIMESTAMP,
            ingestion_source STRING NOT NULL,
            batch_id BIGINT NOT NULL,
            ingested_at TIMESTAMP NOT NULL
        ) USING iceberg
        PARTITIONED BY (months(observed_at))
        TBLPROPERTIES (
            'format-version'='2',
            'write.upsert.enabled'='true'
        )
    """


def retry_with_backoff(
    operation: Callable[[], T],
    *,
    operation_name: str,
    max_retries: int = 3,
    backoff_seconds: float = 2.0,
) -> T:
    """Execute a side-effecting catalog/sink operation with exponential backoff."""
    attempt = 0
    while True:
        try:
            return operation()
        except Exception as exc:
            attempt += 1
            if attempt > max_retries:
                logger.error(
                    "Operation %s failed after %d retries: %s",
                    operation_name,
                    max_retries,
                    exc,
                )
                raise
            sleep_for = backoff_seconds * (2 ** (attempt - 1))
            logger.warning(
                "Transient failure during %s (attempt %d/%d); retrying in %.1fs: %s",
                operation_name,
                attempt,
                max_retries,
                sleep_for,
                exc,
            )
            time.sleep(sleep_for)

"""Configuration for Kafka-to-Iceberg Structured Streaming ingestion."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class StreamingConfig:
    """Immutable runtime settings for PredictMed Kafka-to-Iceberg streaming."""

    bootstrap_servers: str = "kafka:29092"
    raw_topic: str = "lab.results.raw"
    dlq_topic: str = "lab.results.dlq"
    target_table: str = "lakehouse.predictmed.streaming_lab_events"
    checkpoint_location: str = "/opt/spark/checkpoints/streaming_lab_events"
    group_id_prefix: str = "predictmed-streaming-iceberg"
    starting_offsets: str = "earliest"
    trigger_seconds: int = 5
    available_now: bool = False
    max_offsets_per_trigger: int | None = 1000
    fail_on_data_loss: bool = False
    ingestion_source: str = "kafka_structured_streaming"
    max_transient_retries: int = 3
    retry_backoff_seconds: float = 2.0

    @classmethod
    def from_env(cls) -> "StreamingConfig":
        """Build configuration from environment variables with safe defaults."""
        max_offsets_raw = os.getenv("SPARK_MAX_OFFSETS_PER_TRIGGER", "1000").strip()
        max_offsets = int(max_offsets_raw) if max_offsets_raw else None
        return cls(
            bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:29092"),
            raw_topic=os.getenv("KAFKA_RAW_TOPIC", "lab.results.raw"),
            dlq_topic=os.getenv("KAFKA_DLQ_TOPIC", "lab.results.dlq"),
            target_table=os.getenv(
                "ICEBERG_STREAMING_TABLE",
                "lakehouse.predictmed.streaming_lab_events",
            ),
            checkpoint_location=os.getenv(
                "SPARK_STREAMING_CHECKPOINT_DIR",
                "/opt/spark/checkpoints/streaming_lab_events",
            ),
            group_id_prefix=os.getenv(
                "KAFKA_CONSUMER_GROUP_PREFIX",
                "predictmed-streaming-iceberg",
            ),
            starting_offsets=os.getenv("KAFKA_STARTING_OFFSETS", "earliest"),
            trigger_seconds=int(os.getenv("SPARK_TRIGGER_INTERVAL_SECONDS", "5")),
            available_now=os.getenv("SPARK_AVAILABLE_NOW", "false").lower() == "true",
            max_offsets_per_trigger=max_offsets,
            fail_on_data_loss=os.getenv("KAFKA_FAIL_ON_DATA_LOSS", "false").lower() == "true",
            ingestion_source=os.getenv("STREAMING_INGESTION_SOURCE", "kafka_structured_streaming"),
            max_transient_retries=int(os.getenv("STREAMING_MAX_RETRIES", "3")),
            retry_backoff_seconds=float(os.getenv("STREAMING_RETRY_BACKOFF_SECONDS", "2.0")),
        )

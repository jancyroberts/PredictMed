"""PySpark Structured Streaming job persisting Kafka lab events to Iceberg."""

from __future__ import annotations

import argparse
import json
import logging
from typing import Any

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from predictmed.streaming.config import StreamingConfig
from predictmed.streaming.iceberg_sink import (
    VALID_STREAMING_JSON_SCHEMA,
    ensure_streaming_table,
    merge_valid_events_to_iceberg,
    retry_with_backoff,
)
from predictmed.streaming.validation import validate_kafka_lab_record


logger = logging.getLogger("predictmed.streaming.job")

DLQ_RECORD_SCHEMA = StructType(
    [
        StructField("key", StringType(), True),
        StructField("value", StringType(), False),
    ]
)


def _log_structured(level: int, event_name: str, **fields: Any) -> None:
    payload = {"event": event_name, **fields}
    logger.log(level, json.dumps(payload, sort_keys=True, default=str))


def _partition_validate(
    rows: Any,
    *,
    ingestion_source: str,
    batch_id: int,
) -> Any:
    for row in rows:
        valid_row, dlq_envelope = validate_kafka_lab_record(
            topic=row.topic,
            partition=row.partition,
            offset=row.offset,
            key_bytes=row.key,
            value_bytes=row.value,
            kafka_timestamp=row.timestamp,
            ingestion_source=ingestion_source,
            batch_id=batch_id,
        )
        if valid_row is not None:
            yield ("valid", json.dumps(valid_row))
        elif dlq_envelope is not None:
            yield (
                "dlq",
                json.dumps(
                    {
                        "key": dlq_envelope.get("original_key"),
                        "value": json.dumps(dlq_envelope),
                    }
                ),
            )


def process_micro_batch(
    spark: SparkSession,
    batch_df: DataFrame,
    batch_id: int,
    config: StreamingConfig,
) -> dict[str, int]:
    """Validate one Kafka micro-batch, route invalid records to DLQ, MERGE valid to Iceberg."""
    total_records = batch_df.count()
    if total_records == 0:
        return {"batch_id": batch_id, "total": 0, "valid_merged": 0, "dlq_sent": 0}

    ingestion_source = config.ingestion_source
    tagged_rdd = batch_df.select(
        "topic", "partition", "offset", "key", "value", "timestamp"
    ).rdd.mapPartitions(
        lambda part: _partition_validate(
            part, ingestion_source=ingestion_source, batch_id=batch_id
        )
    )
    tagged_rdd.cache()

    dlq_sent = 0
    valid_merged = 0
    try:
        valid_json_rdd = tagged_rdd.filter(lambda item: item[0] == "valid").map(lambda x: x[1])
        dlq_json_rdd = tagged_rdd.filter(lambda item: item[0] == "dlq").map(lambda x: x[1])

        if not dlq_json_rdd.isEmpty():
            dlq_parsed = spark.read.schema(DLQ_RECORD_SCHEMA).json(dlq_json_rdd)
            dlq_out = dlq_parsed.select(
                F.col("key").cast("string").alias("key"),
                F.col("value").cast("string").alias("value"),
            )
            dlq_sent = dlq_out.count()

            def _send_dlq() -> None:
                (
                    dlq_out.write.format("kafka")
                    .option("kafka.bootstrap.servers", config.bootstrap_servers)
                    .option("topic", config.dlq_topic)
                    .save()
                )

            retry_with_backoff(
                _send_dlq,
                operation_name=f"write_dlq({config.dlq_topic}, batch={batch_id})",
                max_retries=config.max_transient_retries,
                backoff_seconds=config.retry_backoff_seconds,
            )

        if not valid_json_rdd.isEmpty():
            valid_df = spark.read.schema(VALID_STREAMING_JSON_SCHEMA).json(valid_json_rdd)
            valid_merged = merge_valid_events_to_iceberg(
                spark,
                valid_df,
                target_table=config.target_table,
                max_retries=config.max_transient_retries,
                backoff_seconds=config.retry_backoff_seconds,
            )
    finally:
        tagged_rdd.unpersist(blocking=False)

    summary = {
        "batch_id": int(batch_id),
        "total": int(total_records),
        "valid_merged": int(valid_merged),
        "dlq_sent": int(dlq_sent),
    }
    _log_structured(logging.INFO, "streaming_batch_committed", **summary)
    return summary


def run_streaming_job(
    spark: SparkSession,
    config: StreamingConfig,
) -> None:
    """Create target table if missing and start Structured Streaming from Kafka."""
    ensure_streaming_table(
        spark,
        config.target_table,
        max_retries=config.max_transient_retries,
        backoff_seconds=config.retry_backoff_seconds,
    )

    _log_structured(
        logging.INFO,
        "streaming_job_starting",
        bootstrap_servers=config.bootstrap_servers,
        raw_topic=config.raw_topic,
        dlq_topic=config.dlq_topic,
        target_table=config.target_table,
        checkpoint_location=config.checkpoint_location,
        group_id_prefix=config.group_id_prefix,
        starting_offsets=config.starting_offsets,
        available_now=config.available_now,
    )

    reader = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", config.bootstrap_servers)
        .option("subscribe", config.raw_topic)
        .option("startingOffsets", config.starting_offsets)
        .option("groupIdPrefix", config.group_id_prefix)
        .option("failOnDataLoss", str(config.fail_on_data_loss).lower())
    )
    if config.max_offsets_per_trigger is not None:
        reader = reader.option("maxOffsetsPerTrigger", str(config.max_offsets_per_trigger))

    kafka_stream = reader.load()

    writer = (
        kafka_stream.writeStream.foreachBatch(
            lambda df, bid: process_micro_batch(spark, df, bid, config)
        )
        .option("checkpointLocation", config.checkpoint_location)
        .queryName(f"predictmed_streaming_{config.raw_topic}")
    )

    if config.available_now:
        query = writer.trigger(availableNow=True).start()
    else:
        query = writer.trigger(processingTime=f"{config.trigger_seconds} seconds").start()

    query.awaitTermination()


def parse_args(argv: list[str] | None = None) -> StreamingConfig:
    defaults = StreamingConfig.from_env()
    parser = argparse.ArgumentParser(
        description="PredictMed Kafka-to-Iceberg Structured Streaming persistence job."
    )
    parser.add_argument("--bootstrap-servers", default=defaults.bootstrap_servers)
    parser.add_argument("--raw-topic", default=defaults.raw_topic)
    parser.add_argument("--dlq-topic", default=defaults.dlq_topic)
    parser.add_argument("--target-table", default=defaults.target_table)
    parser.add_argument("--checkpoint-location", default=defaults.checkpoint_location)
    parser.add_argument("--group-id-prefix", default=defaults.group_id_prefix)
    parser.add_argument("--starting-offsets", default=defaults.starting_offsets)
    parser.add_argument("--trigger-seconds", type=int, default=defaults.trigger_seconds)
    parser.add_argument("--available-now", action="store_true", default=defaults.available_now)
    parser.add_argument(
        "--max-offsets-per-trigger",
        type=int,
        default=defaults.max_offsets_per_trigger,
    )
    args = parser.parse_args(argv)
    return StreamingConfig(
        bootstrap_servers=args.bootstrap_servers,
        raw_topic=args.raw_topic,
        dlq_topic=args.dlq_topic,
        target_table=args.target_table,
        checkpoint_location=args.checkpoint_location,
        group_id_prefix=args.group_id_prefix,
        starting_offsets=args.starting_offsets,
        trigger_seconds=args.trigger_seconds,
        available_now=args.available_now,
        max_offsets_per_trigger=args.max_offsets_per_trigger,
        fail_on_data_loss=defaults.fail_on_data_loss,
        ingestion_source=defaults.ingestion_source,
        max_transient_retries=defaults.max_transient_retries,
        retry_backoff_seconds=defaults.retry_backoff_seconds,
    )


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = parse_args(argv)
    spark = SparkSession.builder.appName("PredictMedKafkaIcebergStreaming").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    try:
        run_streaming_job(spark, config)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

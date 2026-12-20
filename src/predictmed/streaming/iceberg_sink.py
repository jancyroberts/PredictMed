"""Iceberg sink, deduplication, retry helper, and DLQ writer for Spark streaming."""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)
from pyspark.sql.window import Window

from predictmed.streaming.common import (
    STREAMING_INGESTION_SOURCE,
    STREAMING_LAB_EVENTS_TABLE,
    build_streaming_table_ddl,
    retry_with_backoff,
)


VALID_STREAMING_JSON_SCHEMA = StructType(
    [
        StructField("event_id", StringType(), False),
        StructField("patient_id", StringType(), False),
        StructField("test_code", StringType(), False),
        StructField("test_name", StringType(), False),
        StructField("result_value", DoubleType(), False),
        StructField("unit", StringType(), False),
        StructField("unit_normalized", StringType(), True),
        StructField("observed_at_str", StringType(), False),
        StructField("observed_at_raw", StringType(), False),
        StructField("collection_datetime_str", StringType(), True),
        StructField("report_datetime_str", StringType(), True),
        StructField("report_timestamp_missing", BooleanType(), False),
        StructField("timestamp_semantics", StringType(), True),
        StructField("event_source", StringType(), False),
        StructField("kafka_topic", StringType(), False),
        StructField("kafka_partition", IntegerType(), False),
        StructField("kafka_offset", LongType(), False),
        StructField("kafka_key", StringType(), True),
        StructField("kafka_timestamp_str", StringType(), True),
        StructField("ingestion_source", StringType(), False),
        StructField("batch_id", LongType(), False),
    ]
)


def ensure_streaming_table(
    spark: SparkSession,
    target_table: str = STREAMING_LAB_EVENTS_TABLE,
    *,
    max_retries: int = 3,
    backoff_seconds: float = 2.0,
) -> None:
    """Ensure the target Iceberg namespace and streaming table exist."""
    parts = target_table.split(".")
    if len(parts) < 2:
        raise ValueError(f"Expected catalog.namespace.table name, got {target_table!r}")
    namespace = ".".join(parts[:-1])

    def _create() -> None:
        if len(parts) == 3:
            catalog_name, ns_name = parts[0], parts[1]
            existing_ns = {
                row[0] for row in spark.sql(f"SHOW NAMESPACES IN {catalog_name}").collect()
            }
            if ns_name not in existing_ns:
                spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {namespace}")
        if not spark.catalog.tableExists(target_table):
            spark.sql(build_streaming_table_ddl(target_table))

    retry_with_backoff(
        _create,
        operation_name=f"ensure_streaming_table({target_table})",
        max_retries=max_retries,
        backoff_seconds=backoff_seconds,
    )


def deduplicate_intra_batch(df: DataFrame) -> DataFrame:
    """Keep the earliest Kafka `(partition, offset)` record per `event_id` in a batch."""
    window = Window.partitionBy("event_id").orderBy(
        F.col("kafka_partition").asc(),
        F.col("kafka_offset").asc(),
    )
    return (
        df.withColumn("_rn", F.row_number().over(window))
        .filter(F.col("_rn") == 1)
        .drop("_rn")
    )


def merge_valid_events_to_iceberg(
    spark: SparkSession,
    valid_df: DataFrame,
    *,
    target_table: str = STREAMING_LAB_EVENTS_TABLE,
    max_retries: int = 3,
    backoff_seconds: float = 2.0,
) -> int:
    """Deduplicate within the batch and idempotently MERGE new `event_id` rows."""
    typed_df = (
        valid_df.withColumn("observed_at", F.col("observed_at_str").cast("timestamp_ntz"))
        .withColumn(
            "collection_datetime",
            F.col("collection_datetime_str").cast("timestamp_ntz"),
        )
        .withColumn(
            "report_datetime",
            F.col("report_datetime_str").cast("timestamp_ntz"),
        )
        .withColumn(
            "kafka_timestamp",
            F.col("kafka_timestamp_str").cast("timestamp"),
        )
        .withColumn("ingested_at", F.current_timestamp())
        .drop(
            "observed_at_str",
            "collection_datetime_str",
            "report_datetime_str",
            "kafka_timestamp_str",
        )
    )

    dedup_df = deduplicate_intra_batch(typed_df)
    staging_view = f"stg_streaming_lab_events_{abs(hash(target_table)) % 100000}"
    dedup_df.createOrReplaceTempView(staging_view)

    def _run_merge() -> int:
        spark.sql(
            f"""
            MERGE INTO {target_table} AS t
            USING {staging_view} AS s
            ON t.event_id = s.event_id
            WHEN NOT MATCHED THEN INSERT *
            """
        )
        return dedup_df.count()

    return retry_with_backoff(
        _run_merge,
        operation_name=f"merge_into({target_table})",
        max_retries=max_retries,
        backoff_seconds=backoff_seconds,
    )

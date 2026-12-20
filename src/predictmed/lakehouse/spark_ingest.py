"""PySpark job creating Stage 4A Iceberg tables and merging Phase 3 JSONL exports.

Executed inside the ``predictmed-spark`` container via ``spark-submit``; uses
only PySpark and Python standard library modules (compatible with Python 3.10).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)


CATALOG_NAMESPACE = "lakehouse.predictmed"

DDL_STATEMENTS: dict[str, str] = {
    "patient_timeline": f"""
        CREATE TABLE IF NOT EXISTS {CATALOG_NAMESPACE}.patient_timeline (
            patient_id STRING NOT NULL,
            insurance_member_id STRING,
            patient_name STRING NOT NULL,
            date_of_birth DATE NOT NULL,
            gender STRING,
            phone_number STRING,
            address STRING,
            blood_group STRING,
            registration_date DATE NOT NULL,
            insurance_provider STRING,
            policy_number STRING,
            clinical_event_count INT NOT NULL,
            insurance_event_count INT NOT NULL,
            undated_event_count INT NOT NULL,
            first_event_date TIMESTAMP_NTZ,
            last_event_date TIMESTAMP_NTZ,
            data_quality_warnings ARRAY<STRING>,
            source_traceability_json STRING NOT NULL,
            source_file STRING NOT NULL,
            source_row_number BIGINT,
            updated_at TIMESTAMP NOT NULL
        ) USING iceberg
        TBLPROPERTIES ('format-version'='2')
    """,
    "clinical_events": f"""
        CREATE TABLE IF NOT EXISTS {CATALOG_NAMESPACE}.clinical_events (
            event_id STRING NOT NULL,
            patient_id STRING NOT NULL,
            event_type STRING NOT NULL,
            event_category STRING NOT NULL,
            event_date TIMESTAMP_NTZ,
            event_date_raw STRING,
            date_precision STRING NOT NULL,
            source_table STRING NOT NULL,
            source_record_id STRING NOT NULL,
            source_file STRING NOT NULL,
            source_row_number BIGINT,
            encounter_id STRING,
            title STRING NOT NULL,
            description STRING,
            structured_data_json STRING NOT NULL,
            original_values_json STRING NOT NULL,
            ingestion_source STRING NOT NULL,
            ingested_at TIMESTAMP NOT NULL
        ) USING iceberg
        PARTITIONED BY (months(event_date))
        TBLPROPERTIES ('format-version'='2', 'write.upsert.enabled'='true')
    """,
    "insurance_events": f"""
        CREATE TABLE IF NOT EXISTS {CATALOG_NAMESPACE}.insurance_events (
            event_id STRING NOT NULL,
            patient_id STRING NOT NULL,
            event_type STRING NOT NULL,
            event_category STRING NOT NULL,
            event_date TIMESTAMP_NTZ,
            event_date_raw STRING,
            date_precision STRING NOT NULL,
            source_table STRING NOT NULL,
            source_record_id STRING NOT NULL,
            source_file STRING NOT NULL,
            source_row_number BIGINT,
            encounter_id STRING,
            insurance_member_id STRING NOT NULL,
            policy_id STRING,
            claim_id STRING,
            claim_status STRING,
            currency STRING,
            bill_amount DECIMAL(12, 2),
            approved_amount DECIMAL(12, 2),
            rejected_amount DECIMAL(12, 2),
            title STRING NOT NULL,
            description STRING,
            structured_data_json STRING NOT NULL,
            original_values_json STRING NOT NULL,
            ingestion_source STRING NOT NULL,
            ingested_at TIMESTAMP NOT NULL
        ) USING iceberg
        PARTITIONED BY (years(event_date))
        TBLPROPERTIES ('format-version'='2', 'write.upsert.enabled'='true')
    """,
    "kidney_observations": f"""
        CREATE TABLE IF NOT EXISTS {CATALOG_NAMESPACE}.kidney_observations (
            result_id STRING NOT NULL,
            event_id STRING NOT NULL,
            patient_id STRING NOT NULL,
            lab_report_id STRING NOT NULL,
            encounter_id STRING,
            observed_at TIMESTAMP_NTZ,
            observed_at_raw STRING,
            report_datetime TIMESTAMP_NTZ,
            test_code STRING NOT NULL,
            test_name STRING NOT NULL,
            result_value DOUBLE,
            result_text STRING,
            unit STRING,
            unit_normalized STRING,
            reference_range STRING,
            result_flag STRING,
            test_method STRING,
            source_table STRING NOT NULL,
            source_file STRING NOT NULL,
            source_row_number BIGINT,
            ingestion_source STRING NOT NULL,
            ingested_at TIMESTAMP NOT NULL
        ) USING iceberg
        PARTITIONED BY (months(observed_at))
        TBLPROPERTIES ('format-version'='2', 'write.upsert.enabled'='true')
    """,
}

PATIENT_JSON_SCHEMA = StructType(
    [
        StructField("patient_id", StringType(), False),
        StructField("insurance_member_id", StringType(), True),
        StructField("patient_name", StringType(), False),
        StructField("date_of_birth", StringType(), False),
        StructField("gender", StringType(), True),
        StructField("phone_number", StringType(), True),
        StructField("address", StringType(), True),
        StructField("blood_group", StringType(), True),
        StructField("registration_date", StringType(), False),
        StructField("insurance_provider", StringType(), True),
        StructField("policy_number", StringType(), True),
        StructField("clinical_event_count", IntegerType(), False),
        StructField("insurance_event_count", IntegerType(), False),
        StructField("undated_event_count", IntegerType(), False),
        StructField("first_event_date", StringType(), True),
        StructField("last_event_date", StringType(), True),
        StructField("data_quality_warnings", ArrayType(StringType()), True),
        StructField("source_traceability_json", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("source_row_number", LongType(), True),
    ]
)

CLINICAL_JSON_SCHEMA = StructType(
    [
        StructField("event_id", StringType(), False),
        StructField("patient_id", StringType(), False),
        StructField("event_type", StringType(), False),
        StructField("event_category", StringType(), False),
        StructField("event_date", StringType(), True),
        StructField("event_date_raw", StringType(), True),
        StructField("date_precision", StringType(), False),
        StructField("source_table", StringType(), False),
        StructField("source_record_id", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("source_row_number", LongType(), True),
        StructField("encounter_id", StringType(), True),
        StructField("title", StringType(), False),
        StructField("description", StringType(), True),
        StructField("structured_data_json", StringType(), False),
        StructField("original_values_json", StringType(), False),
        StructField("ingestion_source", StringType(), False),
    ]
)

INSURANCE_JSON_SCHEMA = StructType(
    [
        StructField("event_id", StringType(), False),
        StructField("patient_id", StringType(), False),
        StructField("event_type", StringType(), False),
        StructField("event_category", StringType(), False),
        StructField("event_date", StringType(), True),
        StructField("event_date_raw", StringType(), True),
        StructField("date_precision", StringType(), False),
        StructField("source_table", StringType(), False),
        StructField("source_record_id", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("source_row_number", LongType(), True),
        StructField("encounter_id", StringType(), True),
        StructField("insurance_member_id", StringType(), False),
        StructField("policy_id", StringType(), True),
        StructField("claim_id", StringType(), True),
        StructField("claim_status", StringType(), True),
        StructField("currency", StringType(), True),
        StructField("bill_amount", StringType(), True),
        StructField("approved_amount", StringType(), True),
        StructField("rejected_amount", StringType(), True),
        StructField("title", StringType(), False),
        StructField("description", StringType(), True),
        StructField("structured_data_json", StringType(), False),
        StructField("original_values_json", StringType(), False),
        StructField("ingestion_source", StringType(), False),
    ]
)

KIDNEY_JSON_SCHEMA = StructType(
    [
        StructField("result_id", StringType(), False),
        StructField("event_id", StringType(), False),
        StructField("patient_id", StringType(), False),
        StructField("lab_report_id", StringType(), False),
        StructField("encounter_id", StringType(), True),
        StructField("observed_at", StringType(), True),
        StructField("observed_at_raw", StringType(), True),
        StructField("report_datetime", StringType(), True),
        StructField("test_code", StringType(), False),
        StructField("test_name", StringType(), False),
        StructField("result_value", DoubleType(), True),
        StructField("result_text", StringType(), True),
        StructField("unit", StringType(), True),
        StructField("unit_normalized", StringType(), True),
        StructField("reference_range", StringType(), True),
        StructField("result_flag", StringType(), True),
        StructField("test_method", StringType(), True),
        StructField("source_table", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("source_row_number", LongType(), True),
        StructField("ingestion_source", StringType(), False),
    ]
)


def _ensure_tables(spark: SparkSession) -> None:
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG_NAMESPACE}")
    for ddl in DDL_STATEMENTS.values():
        spark.sql(ddl)
    existing_cols = {
        field.name for field in spark.table(f"{CATALOG_NAMESPACE}.kidney_observations").schema.fields
    }
    if "report_datetime" not in existing_cols:
        spark.sql(
            f"ALTER TABLE {CATALOG_NAMESPACE}.kidney_observations "
            "ADD COLUMNS (report_datetime TIMESTAMP_NTZ)"
        )


def _assert_no_conflicts(
    spark: SparkSession,
    target_table: str,
    src_view: str,
    join_condition: str,
    conflict_predicate: str,
    key_expr: str,
) -> None:
    conflicts = spark.sql(
        f"""
        SELECT {key_expr} AS conflict_key
        FROM {target_table} AS t
        JOIN {src_view} AS s
          ON {join_condition}
        WHERE {conflict_predicate}
        LIMIT 10
        """
    ).collect()
    if conflicts:
        keys = [r.conflict_key for r in conflicts]
        raise RuntimeError(
            f"Conflicting historical records detected in {target_table} for keys {keys}; "
            "refusing to overwrite existing records silently."
        )


def _merge_insert_only(
    spark: SparkSession,
    target_table: str,
    src_df: DataFrame,
    src_view: str,
    join_condition: str,
    conflict_predicate: str,
    key_expr: str,
) -> int:
    src_df.createOrReplaceTempView(src_view)
    _assert_no_conflicts(
        spark=spark,
        target_table=target_table,
        src_view=src_view,
        join_condition=join_condition,
        conflict_predicate=conflict_predicate,
        key_expr=key_expr,
    )
    spark.sql(
        f"""
        MERGE INTO {target_table} AS t
        USING {src_view} AS s
        ON {join_condition}
        WHEN NOT MATCHED THEN INSERT *
        """
    )
    return spark.table(target_table).count()


def ingest_from_jsonl_dir(spark: SparkSession, input_dir: str | Path) -> dict[str, int]:
    """Create tables if needed and idempotently ingest all 4 staged JSONL files."""
    base = Path(input_dir)
    _ensure_tables(spark)

    # 1. patient_timeline
    pt_raw = spark.read.schema(PATIENT_JSON_SCHEMA).json(str(base / "patient_timeline.jsonl"))
    pt_df = (
        pt_raw.withColumn("date_of_birth", F.to_date("date_of_birth", "yyyy-MM-dd"))
        .withColumn("registration_date", F.to_date("registration_date", "yyyy-MM-dd"))
        .withColumn("first_event_date", F.col("first_event_date").cast("timestamp_ntz"))
        .withColumn("last_event_date", F.col("last_event_date").cast("timestamp_ntz"))
        .withColumn("updated_at", F.current_timestamp())
    )
    pt_count = _merge_insert_only(
        spark,
        f"{CATALOG_NAMESPACE}.patient_timeline",
        pt_df,
        "stg_patient_timeline",
        "t.patient_id = s.patient_id",
        "NOT (t.source_traceability_json <=> s.source_traceability_json "
        "AND t.clinical_event_count <=> s.clinical_event_count "
        "AND t.insurance_event_count <=> s.insurance_event_count)",
        "s.patient_id",
    )

    # 2. clinical_events
    cl_raw = spark.read.schema(CLINICAL_JSON_SCHEMA).json(str(base / "clinical_events.jsonl"))
    cl_df = cl_raw.withColumn(
        "event_date", F.col("event_date").cast("timestamp_ntz")
    ).withColumn("ingested_at", F.current_timestamp())
    cl_count = _merge_insert_only(
        spark,
        f"{CATALOG_NAMESPACE}.clinical_events",
        cl_df,
        "stg_clinical_events",
        "t.patient_id = s.patient_id AND t.event_id = s.event_id",
        "NOT (t.original_values_json <=> s.original_values_json)",
        "s.event_id",
    )

    # 3. insurance_events
    ins_raw = spark.read.schema(INSURANCE_JSON_SCHEMA).json(str(base / "insurance_events.jsonl"))
    ins_df = (
        ins_raw.withColumn("event_date", F.col("event_date").cast("timestamp_ntz"))
        .withColumn("bill_amount", F.col("bill_amount").cast("decimal(12, 2)"))
        .withColumn("approved_amount", F.col("approved_amount").cast("decimal(12, 2)"))
        .withColumn("rejected_amount", F.col("rejected_amount").cast("decimal(12, 2)"))
        .withColumn("ingested_at", F.current_timestamp())
    )
    ins_count = _merge_insert_only(
        spark,
        f"{CATALOG_NAMESPACE}.insurance_events",
        ins_df,
        "stg_insurance_events",
        "t.patient_id = s.patient_id AND t.event_id = s.event_id",
        "NOT (t.original_values_json <=> s.original_values_json)",
        "s.event_id",
    )

    # 4. kidney_observations
    ko_raw = spark.read.schema(KIDNEY_JSON_SCHEMA).json(str(base / "kidney_observations.jsonl"))
    ko_df = (
        ko_raw.withColumn("observed_at", F.col("observed_at").cast("timestamp_ntz"))
        .withColumn("report_datetime", F.col("report_datetime").cast("timestamp_ntz"))
        .withColumn("ingested_at", F.current_timestamp())
    )
    ko_df.createOrReplaceTempView("stg_kidney_observations")
    _assert_no_conflicts(
        spark=spark,
        target_table=f"{CATALOG_NAMESPACE}.kidney_observations",
        src_view="stg_kidney_observations",
        join_condition="t.patient_id = s.patient_id AND t.result_id = s.result_id",
        conflict_predicate=(
            "NOT (t.result_value <=> s.result_value AND t.result_text <=> s.result_text "
            "AND t.unit <=> s.unit AND t.observed_at_raw <=> s.observed_at_raw)"
        ),
        key_expr="s.result_id",
    )
    spark.sql(
        f"""
        MERGE INTO {CATALOG_NAMESPACE}.kidney_observations AS t
        USING stg_kidney_observations AS s
        ON t.patient_id = s.patient_id AND t.result_id = s.result_id
        WHEN MATCHED AND t.report_datetime IS NULL AND s.report_datetime IS NOT NULL
            THEN UPDATE SET t.report_datetime = s.report_datetime
        WHEN NOT MATCHED THEN INSERT *
        """
    )
    ko_count = spark.table(f"{CATALOG_NAMESPACE}.kidney_observations").count()

    return {
        "patient_timeline": pt_count,
        "clinical_events": cl_count,
        "insurance_events": ins_count,
        "kidney_observations": ko_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest PredictMed historical JSONL into Iceberg.")
    parser.add_argument("--input-dir", required=True, help="Directory containing staged JSONL files.")
    args = parser.parse_args()

    spark = SparkSession.builder.appName("PredictMedHistoricalIngestion").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    try:
        counts = ingest_from_jsonl_dir(spark, args.input_dir)
        print("HISTORICAL_INGESTION_COUNTS:" + json.dumps(counts, sort_keys=True))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

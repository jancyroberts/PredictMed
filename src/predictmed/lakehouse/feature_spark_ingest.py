"""PySpark job creating and merging lakehouse.predictmed.patient_lab_features.

Executed inside ``predictmed-spark`` via ``spark-submit`` using only PySpark
and Python standard library modules (compatible with Python 3.10).
"""

from __future__ import annotations

import argparse
import json

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)


CATALOG_NAMESPACE = "lakehouse.predictmed"
FEATURE_TABLE = f"{CATALOG_NAMESPACE}.patient_lab_features"

TREND_PREFIXES: tuple[str, ...] = (
    "egfr",
    "creat",
    "uacr",
    "hba1c",
    "sbp",
    "dbp",
    "bmi",
)

DOUBLE_TREND_SUFFIXES: tuple[str, ...] = (
    "latest",
    "prev",
    "abs_change_last",
    "pct_change_last",
    "abs_change_earliest",
    "pct_change_earliest",
    "pairwise_annualized_rate",
    "ols_slope_per_year",
    "ols_r2",
    "mean_90d",
    "mean_180d",
    "mean_365d",
    "tw_mean_90d",
    "tw_mean_180d",
    "tw_mean_365d",
    "min_365d",
    "max_365d",
    "std_365d",
    "days_since_latest",
    "days_between_last_two",
)


def _trend_ddl_columns() -> str:
    lines: list[str] = []
    for prefix in TREND_PREFIXES:
        for suffix in DOUBLE_TREND_SUFFIXES:
            lines.append(f"{prefix}_{suffix} DOUBLE")
        lines.append(f"{prefix}_obs_count INT NOT NULL")
        lines.append(f"{prefix}_is_missing BOOLEAN NOT NULL")
    return ",\n            ".join(lines)


FEATURE_TABLE_DDL = f"""
    CREATE TABLE IF NOT EXISTS {FEATURE_TABLE} (
        patient_id STRING NOT NULL,
        index_date TIMESTAMP_NTZ NOT NULL,
        lookback_days INT NOT NULL,
        lookback_start TIMESTAMP_NTZ NOT NULL,
        age_at_index_years DOUBLE,
        gender STRING,
        confirmed_ckd_at_index BOOLEAN NOT NULL,
        ckd_stage_at_index STRING,
        diabetes_at_index BOOLEAN NOT NULL,
        hypertension_at_index BOOLEAN NOT NULL,
        {_trend_ddl_columns()},
        uprot_ds_latest_ordinal DOUBLE,
        uprot_ds_max_ordinal DOUBLE,
        uprot_ds_obs_count INT NOT NULL,
        uprot_ds_is_missing BOOLEAN NOT NULL,
        egfr_historical_min DOUBLE,
        egfr_historical_max DOUBLE,
        egfr_rebound_from_min DOUBLE,
        egfr_rebound_pct_from_min DOUBLE,
        egfr_chronological_max_drop_pct DOUBLE,
        egfr_prior_drop_with_recovery_flag BOOLEAN NOT NULL,
        egfr_long_term_direction STRING NOT NULL,
        renal_panel_trends_json STRING NOT NULL,
        additional_clinical_trends_json STRING NOT NULL,
        unit_conversion_error_count INT NOT NULL,
        invalid_value_count INT NOT NULL,
        duplicate_observation_count INT NOT NULL,
        missing_report_timestamp_count INT NOT NULL,
        excluded_future_count INT NOT NULL,
        excluded_delayed_report_count INT NOT NULL,
        sufficient_egfr_history_flag BOOLEAN NOT NULL,
        source_observation_ids_json STRING NOT NULL,
        feature_schema_version STRING NOT NULL,
        computed_at TIMESTAMP NOT NULL,
        ingestion_source STRING NOT NULL
    ) USING iceberg
    PARTITIONED BY (months(index_date))
    TBLPROPERTIES ('format-version'='2', 'write.upsert.enabled'='true')
"""


def _build_feature_json_schema() -> StructType:
    fields: list[StructField] = [
        StructField("patient_id", StringType(), False),
        StructField("index_date", StringType(), False),
        StructField("lookback_days", IntegerType(), False),
        StructField("lookback_start", StringType(), False),
        StructField("age_at_index_years", DoubleType(), True),
        StructField("gender", StringType(), True),
        StructField("confirmed_ckd_at_index", BooleanType(), False),
        StructField("ckd_stage_at_index", StringType(), True),
        StructField("diabetes_at_index", BooleanType(), False),
        StructField("hypertension_at_index", BooleanType(), False),
    ]
    for prefix in TREND_PREFIXES:
        for suffix in DOUBLE_TREND_SUFFIXES:
            fields.append(StructField(f"{prefix}_{suffix}", DoubleType(), True))
        fields.append(StructField(f"{prefix}_obs_count", IntegerType(), False))
        fields.append(StructField(f"{prefix}_is_missing", BooleanType(), False))

    fields.extend(
        [
            StructField("uprot_ds_latest_ordinal", DoubleType(), True),
            StructField("uprot_ds_max_ordinal", DoubleType(), True),
            StructField("uprot_ds_obs_count", IntegerType(), False),
            StructField("uprot_ds_is_missing", BooleanType(), False),
            StructField("egfr_historical_min", DoubleType(), True),
            StructField("egfr_historical_max", DoubleType(), True),
            StructField("egfr_rebound_from_min", DoubleType(), True),
            StructField("egfr_rebound_pct_from_min", DoubleType(), True),
            StructField("egfr_chronological_max_drop_pct", DoubleType(), True),
            StructField("egfr_prior_drop_with_recovery_flag", BooleanType(), False),
            StructField("egfr_long_term_direction", StringType(), False),
            StructField("renal_panel_trends_json", StringType(), False),
            StructField("additional_clinical_trends_json", StringType(), False),
            StructField("unit_conversion_error_count", IntegerType(), False),
            StructField("invalid_value_count", IntegerType(), False),
            StructField("duplicate_observation_count", IntegerType(), False),
            StructField("missing_report_timestamp_count", IntegerType(), False),
            StructField("excluded_future_count", IntegerType(), False),
            StructField("excluded_delayed_report_count", IntegerType(), False),
            StructField("sufficient_egfr_history_flag", BooleanType(), False),
            StructField("source_observation_ids_json", StringType(), False),
            StructField("feature_schema_version", StringType(), False),
            StructField("computed_at", StringType(), False),
            StructField("ingestion_source", StringType(), False),
        ]
    )
    return StructType(fields)


FEATURE_JSON_SCHEMA = _build_feature_json_schema()


def ingest_features_from_jsonl(spark: SparkSession, input_path: str) -> int:
    """Create patient_lab_features Iceberg table if missing and idempotently MERGE."""
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {CATALOG_NAMESPACE}")
    spark.sql(FEATURE_TABLE_DDL)

    raw_df = spark.read.schema(FEATURE_JSON_SCHEMA).json(input_path)
    typed_df = (
        raw_df.withColumn("index_date", F.col("index_date").cast("timestamp_ntz"))
        .withColumn("lookback_start", F.col("lookback_start").cast("timestamp_ntz"))
        .withColumn("computed_at", F.col("computed_at").cast("timestamp"))
    )
    typed_df.createOrReplaceTempView("stg_patient_lab_features")

    spark.sql(
        f"""
        MERGE INTO {FEATURE_TABLE} AS t
        USING stg_patient_lab_features AS s
        ON t.patient_id = s.patient_id
           AND t.index_date = s.index_date
           AND t.lookback_days = s.lookback_days
        WHEN MATCHED AND t.feature_schema_version <> s.feature_schema_version
            THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
        """
    )
    sources = [r[0] for r in spark.sql("SELECT DISTINCT ingestion_source FROM stg_patient_lab_features").collect()]
    if sources:
        source_list = ", ".join(repr(s) for s in sources)
        source_count = (
            spark.table(FEATURE_TABLE)
            .filter(f"ingestion_source IN ({source_list})")
            .count()
        )
    else:
        source_count = spark.table(FEATURE_TABLE).count()
    return source_count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest PredictMed patient_lab_features JSONL into Iceberg."
    )
    parser.add_argument("--input-file", required=True, help="Path to staged feature JSONL file.")
    args = parser.parse_args()

    spark = SparkSession.builder.appName("PredictMedFeatureStoreIngestion").getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    try:
        total = ingest_features_from_jsonl(spark, args.input_file)
        print("FEATURE_STORE_INGESTION_COUNT:" + json.dumps({"patient_lab_features": total}))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

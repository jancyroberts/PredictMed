"""PySpark + Iceberg batch ingestion for PredictMed Dataset v1.1 (isolated from dev-20)."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

from pyspark.sql import SparkSession, functions as F
from pyspark.sql.types import (
    DateType,
    DecimalType,
    DoubleType,
    StringType,
    StructField,
    StructType,
    TimestampNTZType,
)


def _load_feature_ingest_module():
    path = Path(__file__).with_name("feature_spark_ingest.py")
    spec = importlib.util.spec_from_file_location("predictmed_feature_spark_ingest", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

V1_1_NAMESPACE = "lakehouse.predictmed_v1_1"
V1_1_DATASET_VERSION = "v1.1"
V1_1_CANONICAL_SOURCE = "v1.1_canonical_batch"

CANONICAL_SPARK_SCHEMAS: dict[str, tuple[str, StructType, str | None]] = {
    "patients": (
        "Hospital/patients.csv",
        StructType(
            [
                StructField("patient_id", StringType(), False),
                StructField("insurance_member_id", StringType(), True),
                StructField("patient_name", StringType(), True),
                StructField("date_of_birth", DateType(), True),
                StructField("gender", StringType(), True),
                StructField("phone_number", StringType(), True),
                StructField("address", StringType(), True),
                StructField("blood_group", StringType(), True),
                StructField("registration_date", DateType(), True),
                StructField("insurance_provider", StringType(), True),
                StructField("policy_number", StringType(), True),
            ]
        ),
        None,
    ),
    "encounters": (
        "Hospital/encounters.csv",
        StructType(
            [
                StructField("encounter_id", StringType(), False),
                StructField("patient_id", StringType(), False),
                StructField("encounter_date", DateType(), True),
                StructField("encounter_type", StringType(), True),
                StructField("department", StringType(), True),
                StructField("doctor_id", StringType(), True),
                StructField("visit_reason", StringType(), True),
                StructField("clinical_notes", StringType(), True),
                StructField("discharge_date", DateType(), True),
            ]
        ),
        "years(encounter_date)",
    ),
    "diagnoses": (
        "Hospital/diagnoses.csv",
        StructType(
            [
                StructField("diagnosis_id", StringType(), False),
                StructField("patient_id", StringType(), False),
                StructField("encounter_id", StringType(), False),
                StructField("diagnosis_code", StringType(), True),
                StructField("diagnosis_name", StringType(), True),
                StructField("diagnosis_status", StringType(), True),
                StructField("diagnosis_date", DateType(), True),
                StructField("ckd_stage", StringType(), True),
                StructField("diabetes_type", StringType(), True),
                StructField("source_type", StringType(), True),
                StructField("notes", StringType(), True),
            ]
        ),
        "years(diagnosis_date)",
    ),
    "vitals": (
        "Hospital/vitals.csv",
        StructType(
            [
                StructField("vital_id", StringType(), False),
                StructField("patient_id", StringType(), False),
                StructField("encounter_id", StringType(), False),
                StructField("measured_at", TimestampNTZType(), True),
                StructField("systolic_bp", DoubleType(), True),
                StructField("diastolic_bp", DoubleType(), True),
                StructField("heart_rate", DoubleType(), True),
                StructField("respiratory_rate", DoubleType(), True),
                StructField("temperature", DoubleType(), True),
                StructField("spo2", DoubleType(), True),
                StructField("height_cm", DoubleType(), True),
                StructField("weight_kg", DoubleType(), True),
                StructField("bmi", DoubleType(), True),
            ]
        ),
        "years(measured_at)",
    ),
    "lab_reports": (
        "Hospital/lab_reports.csv",
        StructType(
            [
                StructField("lab_report_id", StringType(), False),
                StructField("patient_id", StringType(), False),
                StructField("encounter_id", StringType(), False),
                StructField("lab_order_id", StringType(), True),
                StructField("sample_id", StringType(), True),
                StructField("laboratory_name", StringType(), True),
                StructField("referring_doctor", StringType(), True),
                StructField("specimen_type", StringType(), True),
                StructField("collection_datetime", TimestampNTZType(), True),
                StructField("received_datetime", TimestampNTZType(), True),
                StructField("report_datetime", TimestampNTZType(), True),
                StructField("report_status", StringType(), True),
            ]
        ),
        "months(collection_datetime)",
    ),
    "lab_results": (
        "Hospital/lab_results.csv",
        StructType(
            [
                StructField("result_id", StringType(), False),
                StructField("lab_report_id", StringType(), False),
                StructField("test_code", StringType(), False),
                StructField("test_name", StringType(), True),
                StructField("result_value", DoubleType(), True),
                StructField("result_text", StringType(), True),
                StructField("unit", StringType(), True),
                StructField("reference_range", StringType(), True),
                StructField("result_flag", StringType(), True),
                StructField("test_method", StringType(), True),
            ]
        ),
        "bucket(16, lab_report_id)",
    ),
    "prescriptions": (
        "Hospital/prescriptions.csv",
        StructType(
            [
                StructField("prescription_id", StringType(), False),
                StructField("patient_id", StringType(), False),
                StructField("encounter_id", StringType(), False),
                StructField("prescription_date", DateType(), True),
                StructField("doctor_id", StringType(), True),
                StructField("medication_name", StringType(), True),
                StructField("dosage", StringType(), True),
                StructField("frequency", StringType(), True),
                StructField("route", StringType(), True),
                StructField("duration", StringType(), True),
                StructField("medication_status", StringType(), True),
            ]
        ),
        "years(prescription_date)",
    ),
    "insurance_members": (
        "Insurance/insurance_members.csv",
        StructType(
            [
                StructField("insurance_member_id", StringType(), False),
                StructField("customer_name", StringType(), True),
                StructField("date_of_birth", DateType(), True),
                StructField("gender", StringType(), True),
                StructField("phone_number", StringType(), True),
                StructField("enrollment_date", DateType(), True),
                StructField("pre_existing_disease_disclosure", StringType(), True),
            ]
        ),
        None,
    ),
    "insurance_policies": (
        "Insurance/insurance_policies.csv",
        StructType(
            [
                StructField("policy_id", StringType(), False),
                StructField("insurance_member_id", StringType(), False),
                StructField("policy_type", StringType(), True),
                StructField("policy_start_date", DateType(), True),
                StructField("policy_end_date", DateType(), True),
                StructField("sum_insured", DecimalType(12, 2), True),
                StructField("premium_amount", DecimalType(12, 2), True),
                StructField("policy_status", StringType(), True),
            ]
        ),
        None,
    ),
    "insurance_claims": (
        "Insurance/insurance_claims.csv",
        StructType(
            [
                StructField("claim_id", StringType(), False),
                StructField("insurance_member_id", StringType(), False),
                StructField("policy_id", StringType(), False),
                StructField("claim_submission_date", DateType(), True),
                StructField("hospital_name", StringType(), True),
                StructField("hospital_id", StringType(), True),
                StructField("admission_date", DateType(), True),
                StructField("discharge_date", DateType(), True),
                StructField("claim_type", StringType(), True),
                StructField("diagnosis_code", StringType(), True),
                StructField("diagnosis_description", StringType(), True),
                StructField("procedure_code", StringType(), True),
                StructField("treatment_description", StringType(), True),
                StructField("bill_amount", DecimalType(12, 2), True),
                StructField("approved_amount", DecimalType(12, 2), True),
                StructField("rejected_amount", DecimalType(12, 2), True),
                StructField("claim_status", StringType(), True),
                StructField("settlement_date", DateType(), True),
                StructField("supporting_document_reference", StringType(), True),
            ]
        ),
        "years(claim_submission_date)",
    ),
}


def ingest_v1_1_canonical_tables(
    spark: SparkSession,
    dataset_root: str | Path,
) -> dict[str, int]:
    """Ingest all 10 canonical v1.1 CSV tables into lakehouse.predictmed_v1_1.*."""
    root = Path(dataset_root)
    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {V1_1_NAMESPACE}")
    counts: dict[str, int] = {}

    for table_name, (rel_path, schema, partition_expr) in CANONICAL_SPARK_SCHEMAS.items():
        csv_path = str(root / rel_path)
        df = (
            spark.read.option("header", "true")
            .option("nullValue", "")
            .option("timestampFormat", "yyyy-MM-dd HH:mm:ss")
            .option("dateFormat", "yyyy-MM-dd")
            .schema(schema)
            .csv(csv_path)
            .withColumn("dataset_version", F.lit(V1_1_DATASET_VERSION))
            .withColumn("ingestion_source", F.lit(V1_1_CANONICAL_SOURCE))
            .withColumn("ingested_at", F.current_timestamp())
        )
        if table_name == "lab_results":
            df = df.repartition(8, "lab_report_id")

        full_table = f"{V1_1_NAMESPACE}.{table_name}"
        writer = df.writeTo(full_table).using("iceberg").tableProperty("format-version", "2")
        if partition_expr == "years(encounter_date)":
            writer = writer.partitionedBy(F.years("encounter_date"))
        elif partition_expr == "years(diagnosis_date)":
            writer = writer.partitionedBy(F.years("diagnosis_date"))
        elif partition_expr == "years(measured_at)":
            writer = writer.partitionedBy(F.years("measured_at"))
        elif partition_expr == "months(collection_datetime)":
            writer = writer.partitionedBy(F.months("collection_datetime"))
        elif partition_expr == "bucket(16, lab_report_id)":
            writer = writer.partitionedBy(F.bucket(16, "lab_report_id"))
        elif partition_expr == "years(prescription_date)":
            writer = writer.partitionedBy(F.years("prescription_date"))
        elif partition_expr == "years(claim_submission_date)":
            writer = writer.partitionedBy(F.years("claim_submission_date"))

        writer.createOrReplace()
        counts[table_name] = spark.table(full_table).count()

    return counts


def ingest_v1_1_features_isolated(
    spark: SparkSession,
    features_jsonl_path: str | Path,
) -> dict[str, int]:
    """Idempotently MERGE v1.1 features into lakehouse.predictmed.patient_lab_features.

    Isolates v1.1 records by ``ingestion_source = 'v1.1_independent_pipeline'`` so
    prior dev-20 records (``ingestion_source = 'phase6_feature_engine'``) are untouched.
    """
    feat_mod = _load_feature_ingest_module()
    FEATURE_CATALOG_NAMESPACE = feat_mod.CATALOG_NAMESPACE
    FEATURE_TABLE = feat_mod.FEATURE_TABLE
    FEATURE_TABLE_DDL = feat_mod.FEATURE_TABLE_DDL
    FEATURE_JSON_SCHEMA = feat_mod.FEATURE_JSON_SCHEMA

    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {FEATURE_CATALOG_NAMESPACE}")
    spark.sql(FEATURE_TABLE_DDL)

    raw_df = spark.read.schema(FEATURE_JSON_SCHEMA).json(str(features_jsonl_path))
    typed_df = (
        raw_df.withColumn("index_date", F.col("index_date").cast("timestamp_ntz"))
        .withColumn("lookback_start", F.col("lookback_start").cast("timestamp_ntz"))
        .withColumn("computed_at", F.col("computed_at").cast("timestamp"))
        .repartition(4, F.date_trunc("month", "index_date"))
    )
    typed_df.createOrReplaceTempView("stg_v1_1_patient_lab_features")

    spark.sql(
        f"""
        MERGE INTO {FEATURE_TABLE} AS t
        USING stg_v1_1_patient_lab_features AS s
        ON t.patient_id = s.patient_id
           AND t.index_date = s.index_date
           AND t.lookback_days = s.lookback_days
           AND t.ingestion_source = s.ingestion_source
        WHEN MATCHED THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
        """
    )

    total_rows = spark.table(FEATURE_TABLE).count()
    v1_1_rows = (
        spark.table(FEATURE_TABLE)
        .filter(F.col("ingestion_source") == "v1.1_independent_pipeline")
        .count()
    )
    dev_rows = (
        spark.table(FEATURE_TABLE)
        .filter(F.col("ingestion_source") == "phase6_feature_engine")
        .count()
    )
    return {
        "total_patient_lab_features": total_rows,
        "v1_1_independent_pipeline": v1_1_rows,
        "dev_20_phase6_feature_engine": dev_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest v1.1 canonical tables & features into Iceberg.")
    parser.add_argument(
        "--dataset-root",
        default="/workspace/data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1",
    )
    parser.add_argument(
        "--features-jsonl",
        default="/workspace/data/processed/v1.1/independent_features/patient_lab_features_v1_1.jsonl",
    )
    parser.add_argument("--skip-canonical", action="store_true")
    parser.add_argument("--skip-features", action="store_true")
    args = parser.parse_args()

    spark = (
        SparkSession.builder.appName("predictmed-v1-1-iceberg-ingest")
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.sql.autoBroadcastJoinThreshold", "-1")
        .config("spark.sql.files.maxPartitionBytes", "67108864")
        .getOrCreate()
    )
    try:
        out: dict[str, object] = {}
        if not args.skip_canonical:
            out["canonical_tables"] = ingest_v1_1_canonical_tables(spark, args.dataset_root)
        if not args.skip_features:
            out["feature_store"] = ingest_v1_1_features_isolated(spark, args.features_jsonl)
        print("V1_1_ICEBERG_INGEST_RESULT:" + json.dumps(out))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()

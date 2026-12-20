"""Shared read-only validation, readiness, and batch task helpers for PredictMed DAGs.

Kept free of top-level `DAG` objects so Airflow's DagBag never discovers
duplicate DAG definitions when imported by multiple DAG modules.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


PROJECT_ROOT = Path(os.getenv("PREDICTMED_PROJECT_ROOT", "/opt/predictmed"))
MINIO_HEALTH_URL = os.getenv("PREDICTMED_MINIO_HEALTH_URL", "http://minio:9000/minio/health/live")
ICEBERG_REST_CONFIG_URL = os.getenv("PREDICTMED_ICEBERG_REST_CONFIG_URL", "http://iceberg-rest:8181/v1/config")
ICEBERG_REST_BASE_URL = os.getenv("PREDICTMED_ICEBERG_REST_BASE_URL", "http://iceberg-rest:8181")
SPARK_CONTAINER = os.getenv("PREDICTMED_SPARK_CONTAINER", "predictmed-spark")
AUDIT_LOG_DIR = Path(os.getenv("AIRFLOW__LOGGING__BASE_LOG_FOLDER", "/opt/airflow/logs")) / "predictmed_batch_audit"

EXPECTED_PREDICTMED_TABLES: tuple[str, ...] = (
    "patient_timeline",
    "clinical_events",
    "insurance_events",
    "kidney_observations",
    "patient_lab_features",
)

EXPECTED_V1_1_HOSPITAL_TABLES: tuple[str, ...] = (
    "patients",
    "encounters",
    "diagnoses",
    "vitals",
    "lab_reports",
    "lab_results",
    "prescriptions",
)

EXPECTED_V1_1_INSURANCE_TABLES: tuple[str, ...] = (
    "insurance_members",
    "insurance_policies",
    "insurance_claims",
)

EXPECTED_V1_1_TABLES: tuple[str, ...] = (
    *EXPECTED_V1_1_HOSPITAL_TABLES,
    *EXPECTED_V1_1_INSURANCE_TABLES,
)


def check_infrastructure_readiness() -> dict[str, Any]:
    """Verify MinIO, Iceberg REST Catalog, and Spark container health before running tasks."""
    minio_resp = requests.get(MINIO_HEALTH_URL, timeout=10)
    minio_resp.raise_for_status()

    rest_resp = requests.get(ICEBERG_REST_CONFIG_URL, timeout=10)
    rest_resp.raise_for_status()

    spark_proc = subprocess.run(
        ["docker", "inspect", SPARK_CONTAINER, "--format", "{{.State.Running}}"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if spark_proc.returncode != 0 or spark_proc.stdout.strip() != "true":
        raise RuntimeError(
            f"Spark container {SPARK_CONTAINER!r} is not running: rc={spark_proc.returncode} {spark_proc.stderr.strip()}"
        )

    return {
        "minio_status": minio_resp.status_code,
        "iceberg_rest_status": rest_resp.status_code,
        "spark_container": SPARK_CONTAINER,
        "spark_running": True,
    }


def validate_source_datasets() -> dict[str, Any]:
    """Verify dev-20 and Dataset v1.1 source directories and canonical CSV files exist."""
    dev_dir = PROJECT_ROOT / "data/raw/PredictMed_Initial_Development_Dataset/data"
    v11_root = PROJECT_ROOT / "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
    v11_features = PROJECT_ROOT / "data/processed/v1.1/independent_features/patient_lab_features_v1_1.jsonl"

    missing: list[str] = []
    for table in EXPECTED_V1_1_TABLES:
        csv_p = dev_dir / f"{table}.csv"
        if not csv_p.is_file():
            missing.append(str(csv_p))

    for table in EXPECTED_V1_1_HOSPITAL_TABLES:
        csv_p = v11_root / "Hospital" / f"{table}.csv"
        if not csv_p.is_file():
            missing.append(str(csv_p))
    for table in EXPECTED_V1_1_INSURANCE_TABLES:
        csv_p = v11_root / "Insurance" / f"{table}.csv"
        if not csv_p.is_file():
            missing.append(str(csv_p))

    if not v11_features.is_file():
        missing.append(str(v11_features))

    if missing:
        raise FileNotFoundError(f"Missing required source files: {missing}")

    return {"dev_dir": str(dev_dir), "v11_root": str(v11_root), "v11_features_present": True}


def validate_source_schemas(**context: Any) -> dict[str, Any]:
    """Run non-destructive schema & CSV validation via predictmed.data.loader."""
    from predictmed.data.loader import load_predictmed_dataset

    dev_dir = PROJECT_ROOT / "data/raw/PredictMed_Initial_Development_Dataset/data"
    bundle = load_predictmed_dataset(dev_dir)
    if len(bundle.patients) != 20:
        raise RuntimeError(f"Unexpected dev dataset state: patients={len(bundle.patients)}")

    params = context.get("params") or {}
    run_full_v11_validator = bool(params.get("run_full_v11_validator", False))
    v11_summary: dict[str, Any] = {"mode": "header_check_only"}

    if run_full_v11_validator:
        from predictmed.data.v1_1_validator import validate_v1_1_dataset

        v11_root = PROJECT_ROOT / "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
        report = validate_v1_1_dataset(v11_root)
        if report["summary"]["failed"] > 0:
            raise RuntimeError(f"Dataset v1.1 validation failed: {report['summary']}")
        v11_summary = report["summary"]

    return {
        "dev_patients": len(bundle.patients),
        "dev_invalid_dates_flagged": len(bundle.date_issues),
        "v11_validation": v11_summary,
    }


def evaluate_execution_mode(**context: Any) -> str | list[str]:
    """Enforce explicit safeguard gate before running any write-enabled batch ingestion."""
    params = context.get("params") or {}
    mode = str(params.get("execution_mode", "dry_run")).strip()
    confirmed = bool(params.get("confirm_historical_write", False))
    v11_overwrite_ok = bool(params.get("enable_v1_1_canonical_overwrite", False))

    if mode == "dry_run" or not confirmed:
        return "dry_run_plan_summary"
    if mode == "dev20_ingest":
        return "run_dev20_historical_ingestion"
    if mode == "v1_1_ingest":
        if not v11_overwrite_ok:
            raise ValueError(
                "Refusing v1.1 ingestion: enable_v1_1_canonical_overwrite=True is required "
                "because v1_1_spark_ingest uses createOrReplace() on canonical tables."
            )
        return "run_v1_1_batch_ingestion"
    if mode == "all_ingest":
        if not v11_overwrite_ok:
            raise ValueError(
                "Refusing all_ingest: enable_v1_1_canonical_overwrite=True is required for v1.1 canonical tables."
            )
        return ["run_dev20_historical_ingestion", "run_v1_1_batch_ingestion"]
    raise ValueError(f"Unsupported execution_mode={mode!r}")


def log_dry_run_plan(**context: Any) -> dict[str, Any]:
    """Log the guarded no-write execution plan when dry_run or unconfirmed."""
    params = context.get("params") or {}
    return {
        "execution_mode": params.get("execution_mode", "dry_run"),
        "confirm_historical_write": bool(params.get("confirm_historical_write", False)),
        "write_executed": False,
        "planned_commands": [
            "python -m predictmed.lakehouse.pipeline",
            "python -m predictmed.lakehouse.feature_pipeline",
            "python -m predictmed.lakehouse.v1_1_pipeline",
        ],
    }


def verify_iceberg_tables() -> dict[str, list[str]]:
    """Verify both predictmed and predictmed_v1_1 tables exist in Iceberg REST Catalog."""
    ns_tables: dict[str, list[str]] = {}
    for ns in ("predictmed", "predictmed_v1_1"):
        resp = requests.get(f"{ICEBERG_REST_BASE_URL}/v1/namespaces/{ns}/tables", timeout=15)
        resp.raise_for_status()
        ns_tables[ns] = sorted(item["name"] for item in resp.json().get("identifiers", []))

    missing_dev = set(EXPECTED_PREDICTMED_TABLES) - set(ns_tables["predictmed"])
    missing_v11 = set(EXPECTED_V1_1_TABLES) - set(ns_tables["predictmed_v1_1"])
    if missing_dev or missing_v11:
        raise RuntimeError(
            f"Missing Iceberg tables: predictmed={sorted(missing_dev)}, predictmed_v1_1={sorted(missing_v11)}"
        )
    return ns_tables


def run_data_quality_checks() -> dict[str, int]:
    """Run read-only Spark SQL row count checks on key Iceberg target tables."""
    sql = (
        "SELECT 'patient_timeline', count(*) FROM lakehouse.predictmed.patient_timeline "
        "UNION ALL SELECT 'clinical_events', count(*) FROM lakehouse.predictmed.clinical_events "
        "UNION ALL SELECT 'insurance_events', count(*) FROM lakehouse.predictmed.insurance_events "
        "UNION ALL SELECT 'kidney_observations', count(*) FROM lakehouse.predictmed.kidney_observations "
        "UNION ALL SELECT 'patient_lab_features', count(*) FROM lakehouse.predictmed.patient_lab_features "
        "UNION ALL SELECT 'v11_patients', count(*) FROM lakehouse.predictmed_v1_1.patients;"
    )
    proc = subprocess.run(
        [
            "docker",
            "exec",
            SPARK_CONTAINER,
            "/opt/spark/bin/spark-sql",
            "-S",
            "-e",
            sql,
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        parts = line.strip().split("\t")
        if len(parts) == 2 and parts[1].isdigit():
            counts[parts[0]] = int(parts[1])

    if not counts or counts.get("patient_timeline", 0) < 20 or counts.get("v11_patients", 0) < 10000:
        raise RuntimeError(
            f"Data quality count verification failed: counts={counts} rc={proc.returncode} err={proc.stderr[-500:]}"
        )
    return counts


def record_execution_summary(**context: Any) -> str:
    """Persist structured JSON audit summary into Airflow logs directory."""
    ti = context["ti"]
    summary = {
        "dag_id": context["dag"].dag_id,
        "run_id": context["run_id"],
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "params": dict(context.get("params") or {}),
        "infra": ti.xcom_pull(task_ids="check_infrastructure_readiness"),
        "schemas": ti.xcom_pull(task_ids="validate_source_schemas"),
        "dry_run": ti.xcom_pull(task_ids="dry_run_plan_summary"),
        "iceberg_tables": ti.xcom_pull(task_ids="verify_iceberg_tables"),
        "quality_counts": ti.xcom_pull(task_ids="run_data_quality_checks"),
    }
    AUDIT_LOG_DIR.mkdir(parents=True, exist_ok=True)
    out_file = AUDIT_LOG_DIR / f"{context['dag'].dag_id}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    out_file.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return str(out_file)

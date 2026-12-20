"""Read-only scheduled data quality & Iceberg integrity audit DAG."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.operators.python import PythonOperator

from common_tasks import (
    check_infrastructure_readiness,
    run_data_quality_checks,
    validate_source_datasets,
    verify_iceberg_tables,
)


default_args = {
    "owner": "predictmed-data-engineering",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(seconds=30),
    "execution_timeout": timedelta(minutes=15),
}

with DAG(
    dag_id="predictmed_scheduled_data_quality_audit",
    description="Read-only scheduled validation of PredictMed datasets, Iceberg REST Catalog, and table row counts.",
    default_args=default_args,
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule="@daily",
    catchup=False,
    is_paused_upon_creation=True,
    max_active_runs=1,
    tags=["predictmed", "validation", "read-only"],
) as dag:
    t_infra = PythonOperator(
        task_id="check_infrastructure_readiness",
        python_callable=check_infrastructure_readiness,
    )
    t_sources = PythonOperator(
        task_id="validate_source_datasets",
        python_callable=validate_source_datasets,
    )
    t_tables = PythonOperator(
        task_id="verify_iceberg_tables",
        python_callable=verify_iceberg_tables,
    )
    t_counts = PythonOperator(
        task_id="run_data_quality_checks",
        python_callable=run_data_quality_checks,
    )

    t_infra >> t_sources >> t_tables >> t_counts

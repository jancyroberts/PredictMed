"""Airflow DAG for safeguarded PredictMed historical batch ingestion.

Local development orchestration using SequentialExecutor + SQLite metadata.
- Defaults to `execution_mode="dry_run"` and `confirm_historical_write=False` so an
  accidental trigger validates readiness and schemas without modifying Iceberg.
- Never starts, stops, resets, or writes to Step 2B streaming checkpoints or
  `lakehouse.predictmed.streaming_lab_events`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator
from airflow.operators.python import BranchPythonOperator, PythonOperator

from common_tasks import (
    check_infrastructure_readiness,
    evaluate_execution_mode,
    log_dry_run_plan,
    record_execution_summary,
    run_data_quality_checks,
    validate_source_datasets,
    validate_source_schemas,
    verify_iceberg_tables,
)


default_args = {
    "owner": "predictmed-data-engineering",
    "depends_on_past": False,
    "retries": 1,
    "retry_delay": timedelta(seconds=30),
    "execution_timeout": timedelta(minutes=30),
}

with DAG(
    dag_id="predictmed_historical_batch_ingestion",
    description="Safeguarded orchestration for PredictMed dev-20 & v1.1 historical batch Spark/Iceberg ingestion.",
    default_args=default_args,
    start_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    is_paused_upon_creation=True,
    max_active_runs=1,
    tags=["predictmed", "batch", "iceberg", "spark"],
    params={
        "execution_mode": Param(
            "dry_run",
            type="string",
            enum=["dry_run", "dev20_ingest", "v1_1_ingest", "all_ingest"],
            description="Select 'dry_run' (default safe validation) or an explicit ingestion mode.",
        ),
        "confirm_historical_write": Param(
            False,
            type="boolean",
            description="Must be True to execute write-enabled Spark/Iceberg ingestion tasks.",
        ),
        "enable_v1_1_canonical_overwrite": Param(
            False,
            type="boolean",
            description="Explicit guard required before running v1.1 createOrReplace canonical ingestion.",
        ),
        "run_full_v11_validator": Param(
            False,
            type="boolean",
            description="Set True to run full 145-check Dataset v1.1 validation (slow, read-only).",
        ),
    },
) as dag:
    t_infra = PythonOperator(
        task_id="check_infrastructure_readiness",
        python_callable=check_infrastructure_readiness,
    )
    t_sources = PythonOperator(
        task_id="validate_source_datasets",
        python_callable=validate_source_datasets,
    )
    t_schemas = PythonOperator(
        task_id="validate_source_schemas",
        python_callable=validate_source_schemas,
    )
    t_gate = BranchPythonOperator(
        task_id="evaluate_execution_mode",
        python_callable=evaluate_execution_mode,
    )
    t_dry_run = PythonOperator(
        task_id="dry_run_plan_summary",
        python_callable=log_dry_run_plan,
    )
    t_dev20_hist = BashOperator(
        task_id="run_dev20_historical_ingestion",
        bash_command="cd /opt/predictmed && python -m predictmed.lakehouse.pipeline",
    )
    t_dev20_feat = BashOperator(
        task_id="run_dev20_feature_ingestion",
        bash_command="cd /opt/predictmed && python -m predictmed.lakehouse.feature_pipeline",
    )
    t_v11_ingest = BashOperator(
        task_id="run_v1_1_batch_ingestion",
        bash_command="cd /opt/predictmed && python -m predictmed.lakehouse.v1_1_pipeline",
        execution_timeout=timedelta(minutes=90),
    )
    t_verify_tables = PythonOperator(
        task_id="verify_iceberg_tables",
        python_callable=verify_iceberg_tables,
        trigger_rule="none_failed_min_one_success",
    )
    t_quality = PythonOperator(
        task_id="run_data_quality_checks",
        python_callable=run_data_quality_checks,
    )
    t_record = PythonOperator(
        task_id="record_execution_summary",
        python_callable=record_execution_summary,
    )

    t_infra >> t_sources >> t_schemas >> t_gate
    t_gate >> t_dry_run >> t_verify_tables
    t_gate >> t_dev20_hist >> t_dev20_feat >> t_verify_tables
    t_gate >> t_v11_ingest >> t_verify_tables
    t_verify_tables >> t_quality >> t_record

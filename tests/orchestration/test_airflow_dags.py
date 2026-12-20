"""Tests for PredictMed Airflow DAG safeguard gates, validation helpers, and isolation."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest


DAGS_DIR = Path(__file__).resolve().parents[2] / "infra" / "airflow" / "dags"


def _load_common_tasks():
    spec = importlib.util.spec_from_file_location("predictmed_airflow_common_tasks", DAGS_DIR / "common_tasks.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_execution_mode_safeguards_block_accidental_writes():
    ct = _load_common_tasks()

    # Default dry-run never triggers ingestion
    assert ct.evaluate_execution_mode(params={}) == "dry_run_plan_summary"
    assert (
        ct.evaluate_execution_mode(params={"execution_mode": "dev20_ingest", "confirm_historical_write": False})
        == "dry_run_plan_summary"
    )
    assert (
        ct.evaluate_execution_mode(params={"execution_mode": "v1_1_ingest", "confirm_historical_write": False})
        == "dry_run_plan_summary"
    )

    # Explicit confirmation enables dev20 branch
    assert (
        ct.evaluate_execution_mode(params={"execution_mode": "dev20_ingest", "confirm_historical_write": True})
        == "run_dev20_historical_ingestion"
    )

    # v1.1 requires second explicit overwrite confirmation
    with pytest.raises(ValueError, match="enable_v1_1_canonical_overwrite=True"):
        ct.evaluate_execution_mode(
            params={
                "execution_mode": "v1_1_ingest",
                "confirm_historical_write": True,
                "enable_v1_1_canonical_overwrite": False,
            }
        )

    assert (
        ct.evaluate_execution_mode(
            params={
                "execution_mode": "v1_1_ingest",
                "confirm_historical_write": True,
                "enable_v1_1_canonical_overwrite": True,
            }
        )
        == "run_v1_1_batch_ingestion"
    )

    assert ct.evaluate_execution_mode(
        params={
            "execution_mode": "all_ingest",
            "confirm_historical_write": True,
            "enable_v1_1_canonical_overwrite": True,
        }
    ) == ["run_dev20_historical_ingestion", "run_v1_1_batch_ingestion"]

    with pytest.raises(ValueError, match="Unsupported execution_mode"):
        ct.evaluate_execution_mode(params={"execution_mode": "invalid", "confirm_historical_write": True})


def test_source_validation_and_dry_run_plan_on_repo(monkeypatch):
    ct = _load_common_tasks()
    repo_root = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(ct, "PROJECT_ROOT", repo_root)

    src_res = ct.validate_source_datasets()
    assert src_res["v11_features_present"] is True

    schema_res = ct.validate_source_schemas(params={"run_full_v11_validator": False})
    assert schema_res["dev_patients"] == 20
    assert schema_res["v11_validation"] == {"mode": "header_check_only"}

    plan = ct.log_dry_run_plan(params={})
    assert plan["write_executed"] is False
    assert plan["execution_mode"] == "dry_run"


def test_dag_files_syntax_schedule_and_streaming_isolation():
    batch_src = (DAGS_DIR / "predictmed_historical_batch_dag.py").read_text(encoding="utf-8")
    audit_src = (DAGS_DIR / "predictmed_data_quality_audit_dag.py").read_text(encoding="utf-8")

    ast.parse(batch_src)
    ast.parse(audit_src)

    # Historical batch DAG is manual-only (schedule=None), paused upon creation, and dry_run default
    assert "schedule=None" in batch_src
    assert "is_paused_upon_creation=True" in batch_src
    assert '"dry_run"' in batch_src

    # Scheduled audit DAG is paused upon creation and strictly read-only
    assert 'schedule="@daily"' in audit_src
    assert "is_paused_upon_creation=True" in audit_src

    # Neither DAG ever manages or writes to streaming checkpoints or streaming_lab_events
    for src in (batch_src, audit_src):
        assert "streaming-lab-ingest" not in src
        assert "predictmed-streaming" not in src
        assert "predictmed_streaming_checkpoints" not in src
        assert "INSERT INTO lakehouse.predictmed.streaming_lab_events" not in src

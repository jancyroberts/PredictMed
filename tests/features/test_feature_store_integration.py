"""Live Iceberg feature-store persistence and retrieval integration test."""

from __future__ import annotations

import socket
import subprocess

import pytest
from pyiceberg.catalog import load_catalog
from pyiceberg.expressions import EqualTo

from predictmed.api.config import ApiSettings
from predictmed.lakehouse.feature_pipeline import run_feature_store_ingestion
from predictmed.lakehouse.pipeline import run_historical_ingestion


pytestmark = pytest.mark.integration


def _spark_running(container: str = "predictmed-spark") -> bool:
    proc = subprocess.run(
        ["docker", "inspect", container, "--format", "{{.State.Running}}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def test_patient_lab_features_iceberg_persistence_and_retrieval():
    if not (_spark_running() and _port_open("127.0.0.1", 8181) and _port_open("127.0.0.1", 9000)):
        pytest.skip("predictmed-spark, Iceberg REST (:8181), or MinIO (:9000) is not running")

    # 1. Verify backward-compatible historical ingestion propagates report_datetime
    hist = run_historical_ingestion()
    assert hist["iceberg"] == {
        "patient_timeline": 20,
        "clinical_events": 3366,
        "insurance_events": 80,
        "kidney_observations": 2134,
    }

    # 2. Run feature-store ingestion twice to prove idempotency
    first = run_feature_store_ingestion()
    second = run_feature_store_ingestion()
    assert first == {"exported": 134, "iceberg": 134}
    assert second == {"exported": 134, "iceberg": 134}

    # 3. Verify retrieval from Iceberg via PyIceberg REST catalog
    settings = ApiSettings()
    catalog = load_catalog(settings.iceberg_catalog, **settings.to_pyiceberg_catalog_properties())

    kidney_tbl = catalog.load_table("predictmed.kidney_observations")
    kidney_rows = kidney_tbl.scan().to_arrow().to_pylist()
    assert len(kidney_rows) == 2134
    assert all(r.get("report_datetime") is not None for r in kidney_rows)

    feat_tbl = catalog.load_table("predictmed.patient_lab_features")
    feat_rows = (
        feat_tbl.scan(row_filter=EqualTo("ingestion_source", "phase6_feature_engine"))
        .to_arrow()
        .to_pylist()
    )
    assert len(feat_rows) == 134
    assert len({r["patient_id"] for r in feat_rows}) == 20
    # Verify zero PII / zero insurance columns
    col_names = {field.name for field in feat_tbl.schema().fields}
    for forbidden in ("patient_name", "phone_number", "address", "insurance_member_id", "policy_number"):
        assert forbidden not in col_names

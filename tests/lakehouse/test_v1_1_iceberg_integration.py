"""Live Iceberg persistence & isolation tests for Dataset v1.1."""

from __future__ import annotations

import socket
import subprocess

import pytest
from pyiceberg.catalog import load_catalog
from pyiceberg.expressions import EqualTo

from predictmed.api.config import ApiSettings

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


def test_v1_1_canonical_and_isolated_feature_store_iceberg():
    if not (_spark_running() and _port_open("127.0.0.1", 8181) and _port_open("127.0.0.1", 9000)):
        pytest.skip("predictmed-spark, Iceberg REST (:8181), or MinIO (:9000) is not running")

    settings = ApiSettings()
    catalog = load_catalog(settings.iceberg_catalog, **settings.to_pyiceberg_catalog_properties())

    # 1. Existing 20-patient dev tables remain untouched
    dev_pt = catalog.load_table("predictmed.patient_timeline").scan().to_arrow().to_pylist()
    assert len(dev_pt) == 20
    assert all(str(r["patient_id"]).startswith("HP") for r in dev_pt)

    # 2. v1.1 canonical tables exist in isolated namespace predictmed_v1_1
    expected_v1_1_counts = {
        "patients": 10_000,
        "encounters": 138_134,
        "diagnoses": 56_831,
        "vitals": 139_522,
        "lab_reports": 447_795,
        "lab_results": 3_793_908,
        "prescriptions": 282_502,
        "insurance_members": 6_030,
        "insurance_policies": 32_091,
        "insurance_claims": 5_070,
    }
    for tbl_name, exp_count in expected_v1_1_counts.items():
        tbl = catalog.load_table(f"predictmed_v1_1.{tbl_name}")
        assert tbl.scan().count() == exp_count

    # 3. patient_lab_features isolates dev-20 (134) and v1.1 (49,843)
    feat_tbl = catalog.load_table("predictmed.patient_lab_features")
    dev_rows = feat_tbl.scan(row_filter=EqualTo("ingestion_source", "phase6_feature_engine")).to_arrow().to_pylist()
    assert len(dev_rows) == 134
    v1_1_count = feat_tbl.scan(row_filter=EqualTo("ingestion_source", "v1.1_independent_pipeline")).count()
    assert v1_1_count == 49_843

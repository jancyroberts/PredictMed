"""Tests for Phase 5 Stage 4B historical exporter and Iceberg reconciliation."""

from __future__ import annotations

import json
import subprocess

import pytest

from predictmed.data.loader import DEFAULT_DATASET_DIR, load_predictmed_dataset
from predictmed.lakehouse.exporter import export_phase3_to_jsonl


def _read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_export_phase3_to_jsonl_exact_counts_and_preservation(tmp_path):
    counts = export_phase3_to_jsonl(tmp_path, dataset_dir=DEFAULT_DATASET_DIR)

    assert counts == {
        "patient_timeline": 20,
        "clinical_events": 3366,
        "insurance_events": 80,
        "kidney_observations": 2134,
    }

    patients = _read_jsonl(tmp_path / "patient_timeline.jsonl")
    clinical = _read_jsonl(tmp_path / "clinical_events.jsonl")
    insurance = _read_jsonl(tmp_path / "insurance_events.jsonl")
    kidney = _read_jsonl(tmp_path / "kidney_observations.jsonl")

    assert len(patients) == 20
    assert all(p["phone_number"].startswith("0") and len(p["phone_number"]) == 10 for p in patients)
    assert sum(1 for p in patients if p["insurance_member_id"] is None) == 5
    assert all(p["source_file"] == "patients.csv" and p["source_row_number"] >= 1 for p in patients)

    assert len(clinical) == 3366
    assert all(c["event_type"] == "clinical" for c in clinical)
    assert sum(1 for c in clinical if c["event_category"] == "Laboratory Report" and c["encounter_id"] is None) == 6

    assert len(insurance) == 80
    assert all(i["event_type"] == "insurance" and i["encounter_id"] is None for i in insurance)

    na_rows = [k for k in kidney if k["test_code"] == "NA"]
    assert len(na_rows) == 127
    uprot_ds = [k for k in kidney if k["test_code"] == "UPROT_DS"]
    assert len(uprot_ds) == 61
    assert all(k["result_value"] is None and k["unit"] is None and k["result_text"] for k in uprot_ds)
    egfr = [k for k in kidney if k["test_code"] == "EGFR"]
    assert len(egfr) == 134
    assert all(k["unit"] == "mL/min/1.73 m2" for k in egfr)


def _spark_container_running(container: str = "predictmed-spark") -> bool:
    proc = subprocess.run(
        ["docker", "inspect", container, "--format", "{{.State.Running}}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


@pytest.mark.integration
def test_iceberg_historical_tables_reconciled():
    if not _spark_container_running():
        pytest.skip("predictmed-spark container is not running")

    dataset = load_predictmed_dataset(DEFAULT_DATASET_DIR)
    expected_patients = sorted(dataset.patients["patient_id"].tolist())

    spark_check = """
import json
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.appName('PredictMedStage4BPytest').getOrCreate()
spark.sparkContext.setLogLevel('WARN')

summary = {
    'counts': {
        tbl: spark.table(f'lakehouse.predictmed.{tbl}').count()
        for tbl in ('patient_timeline', 'clinical_events', 'insurance_events', 'kidney_observations')
    },
    'patient_ids': [
        r.patient_id for r in spark.table('lakehouse.predictmed.patient_timeline').select('patient_id').orderBy('patient_id').collect()
    ],
    'clinical_categories': {
        r.event_category: r['count']
        for r in spark.table('lakehouse.predictmed.clinical_events').groupBy('event_category').count().collect()
    },
    'insurance_categories': {
        r.event_category: r['count']
        for r in spark.table('lakehouse.predictmed.insurance_events').groupBy('event_category').count().collect()
    },
    'na_count': spark.table('lakehouse.predictmed.kidney_observations').filter(F.col('test_code') == 'NA').count(),
    'uprot_ds_qual': spark.table('lakehouse.predictmed.kidney_observations').filter(
        (F.col('test_code') == 'UPROT_DS') & F.col('result_value').isNull() & F.col('unit').isNull() & F.col('result_text').isNotNull()
    ).count(),
}
print('PYTEST_ICEBERG_SUMMARY:' + json.dumps(summary, sort_keys=True))
spark.stop()
"""
    proc = subprocess.run(
        ["docker", "exec", "-i", "predictmed-spark", "tee", "/tmp/pytest_stage4b.py"],
        input=spark_check,
        text=True,
        capture_output=True,
        check=True,
    )
    try:
        run = subprocess.run(
            ["docker", "exec", "predictmed-spark", "/opt/spark/bin/spark-submit", "/tmp/pytest_stage4b.py"],
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        subprocess.run(
            ["docker", "exec", "predictmed-spark", "rm", "-f", "/tmp/pytest_stage4b.py"],
            check=False,
        )

    payload = None
    for line in run.stdout.splitlines():
        if line.startswith("PYTEST_ICEBERG_SUMMARY:"):
            payload = json.loads(line.split(":", 1)[1])
            break
    assert payload is not None, f"Missing summary output:\n{run.stdout}\n{run.stderr}"

    assert payload["counts"] == {
        "patient_timeline": 20,
        "clinical_events": 3366,
        "insurance_events": 80,
        "kidney_observations": 2134,
    }
    assert payload["patient_ids"] == expected_patients
    assert payload["clinical_categories"] == {
        "Encounter": 156,
        "Diagnosis": 64,
        "Vital": 156,
        "Laboratory Report": 284,
        "Laboratory Result": 2294,
        "Prescription": 412,
    }
    assert payload["insurance_categories"] == {
        "Insurance Membership": 15,
        "Policy": 49,
        "Claim": 16,
    }
    assert payload["na_count"] == 127
    assert payload["uprot_ds_qual"] == 61

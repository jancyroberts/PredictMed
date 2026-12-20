"""Isolated end-to-end Kafka -> Spark Structured Streaming -> Iceberg integration test.

Uses ONLY unique temporary Kafka topics, temporary Iceberg tables, and a
temporary Spark checkpoint directory inside ``predictmed-spark``, cleaning up all
temporary test resources afterward. Never touches ``lab.results.raw`` or any
historical / canonical / feature-store Iceberg tables.
"""

from __future__ import annotations

import json
import socket
import subprocess
import uuid

import pytest
from kafka import KafkaAdminClient, KafkaConsumer, KafkaProducer
from kafka.admin import NewTopic
from pyiceberg.catalog import load_catalog

from predictmed.api.config import ApiSettings


pytestmark = pytest.mark.integration


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def _spark_running(container: str = "predictmed-spark") -> bool:
    proc = subprocess.run(
        ["docker", "inspect", container, "--format", "{{.State.Running}}"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _run_spark_streaming_once(
    *,
    raw_topic: str,
    dlq_topic: str,
    target_table: str,
    checkpoint_dir: str,
    group_prefix: str,
    bootstrap_servers: str = "kafka:29092",
    extra_conf: list[str] | None = None,
    timeout_seconds: int = 180,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "exec",
        "predictmed-spark",
        "/opt/spark/bin/spark-submit",
        "--conf",
        "spark.driver.extraJavaOptions=-Dderby.system.home=/tmp",
        *(extra_conf or []),
        "/workspace/src/predictmed/streaming/job.py",
        "--bootstrap-servers",
        bootstrap_servers,
        "--raw-topic",
        raw_topic,
        "--dlq-topic",
        dlq_topic,
        "--target-table",
        target_table,
        "--checkpoint-location",
        checkpoint_dir,
        "--group-id-prefix",
        group_prefix,
        "--starting-offsets",
        "earliest",
        "--available-now",
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_seconds)


def test_isolated_kafka_spark_streaming_dlq_dedup_checkpoint_and_preservation():
    if not (
        _spark_running()
        and _port_open("127.0.0.1", 9092)
        and _port_open("127.0.0.1", 8181)
        and _port_open("127.0.0.1", 9000)
    ):
        pytest.skip("Kafka (:9092), predictmed-spark, Iceberg REST (:8181), or MinIO (:9000) unavailable")

    run_id = uuid.uuid4().hex[:8]
    raw_topic = f"predictmed.streaming.test.raw.{run_id}"
    dlq_topic = f"predictmed.streaming.test.dlq.{run_id}"
    iceberg_table_name = f"streaming_test_events_{run_id}"
    iceberg_full_table = f"lakehouse.predictmed.{iceberg_table_name}"
    checkpoint_dir = f"/tmp/predictmed_streaming_chk_{run_id}"
    group_prefix = f"predictmed-streamtest-{run_id}"

    settings = ApiSettings()
    catalog = load_catalog(settings.iceberg_catalog, **settings.to_pyiceberg_catalog_properties())
    admin = KafkaAdminClient(bootstrap_servers=["localhost:9092"])

    # Snapshot historical table counts before streaming test to prove zero side effects
    historical_tables = (
        "predictmed.patient_timeline",
        "predictmed.clinical_events",
        "predictmed.insurance_events",
        "predictmed.kidney_observations",
        "predictmed.patient_lab_features",
        "predictmed_v1_1.patients",
    )
    baseline_counts = {
        tbl: catalog.load_table(tbl).scan().count() for tbl in historical_tables
    }

    try:
        admin.create_topics(
            [
                NewTopic(name=raw_topic, num_partitions=2, replication_factor=1),
                NewTopic(name=dlq_topic, num_partitions=1, replication_factor=1),
            ]
        )

        # --- Phase A: Batch 1 (2 unique valid, 1 duplicate valid, 1 invalid JSON, 1 schema failure) ---
        producer = KafkaProducer(bootstrap_servers=["localhost:9092"])
        valid_1 = {
            "event_id": f"EVT-{run_id}-1",
            "patient_id": "SYNTH-STREAM-01",
            "test_code": "EGFR",
            "test_name": "Estimated GFR",
            "value": 44.2,
            "unit": "mL/min/1.73 m²",
            "observed_at": "2026-07-01T10:00:00Z",
            "collection_datetime": "2026-07-01T09:00:00Z",
            "report_datetime": "2026-07-01T10:00:00Z",
            "timestamp_semantics": "explicit_collection_and_report",
            "source": "isolated_streaming_test",
        }
        valid_2 = {
            "event_id": f"EVT-{run_id}-2",
            "patient_id": "SYNTH-STREAM-02",
            "test_code": "CREAT",
            "test_name": "Serum Creatinine",
            "value": 1.85,
            "unit": "mg/dL",
            "observed_at": "2026-07-01T12:00:00Z",
            "timestamp_semantics": "collection_only",
            "source": "isolated_streaming_test",
        }
        # Intra-batch duplicate of valid_1
        valid_1_dup = {**valid_1, "value": 99.9}
        # Schema failure (extra field + missing required fields)
        schema_bad = {"event_id": f"EVT-{run_id}-BAD", "patient_id": "SYNTH-STREAM-03", "extra": 1}

        for key, payload in [
            (b"SYNTH-STREAM-01", json.dumps(valid_1).encode("utf-8")),
            (b"SYNTH-STREAM-02", json.dumps(valid_2).encode("utf-8")),
            (b"SYNTH-STREAM-01", json.dumps(valid_1_dup).encode("utf-8")),
            (b"SYNTH-STREAM-03", json.dumps(schema_bad).encode("utf-8")),
            (b"SYNTH-RAW-BAD", b"{malformed-json"),
        ]:
            producer.send(raw_topic, key=key, value=payload).get(timeout=10)
        producer.flush()

        proc1 = _run_spark_streaming_once(
            raw_topic=raw_topic,
            dlq_topic=dlq_topic,
            target_table=iceberg_full_table,
            checkpoint_dir=checkpoint_dir,
            group_prefix=group_prefix,
        )
        assert proc1.returncode == 0, f"Batch 1 failed:\nSTDOUT:\n{proc1.stdout}\nSTDERR:\n{proc1.stderr}"

        tbl = catalog.load_table(f"predictmed.{iceberg_table_name}")
        rows1 = tbl.scan().to_arrow().to_pylist()
        assert len(rows1) == 2
        by_id1 = {r["event_id"]: r for r in rows1}
        assert set(by_id1.keys()) == {f"EVT-{run_id}-1", f"EVT-{run_id}-2"}
        # Intra-batch deduplication keeps first offset (value=44.2, not 99.9)
        assert by_id1[f"EVT-{run_id}-1"]["result_value"] == pytest.approx(44.2)
        assert by_id1[f"EVT-{run_id}-1"]["unit_normalized"] == "ml/min/1.73 m2"
        assert by_id1[f"EVT-{run_id}-1"]["report_timestamp_missing"] is False
        assert by_id1[f"EVT-{run_id}-2"]["report_timestamp_missing"] is True
        assert by_id1[f"EVT-{run_id}-2"]["ingestion_source"] == "kafka_structured_streaming"

        # --- Phase B: Restart & Checkpoint Recovery + Cross-Batch Duplicate + New Event ---
        valid_3 = {
            "event_id": f"EVT-{run_id}-3",
            "patient_id": "SYNTH-STREAM-04",
            "test_code": "UACR",
            "test_name": "Urine Albumin-to-Creatinine Ratio",
            "value": 120.0,
            "unit": "mg/g",
            "observed_at": "2026-07-02T08:30:00Z",
            "source": "isolated_streaming_test",
        }
        # Cross-batch duplicate of EVT-...-2 must be ignored by Iceberg MERGE
        valid_2_replay = {**valid_2, "value": 8.88}
        producer.send(raw_topic, key=b"SYNTH-STREAM-02", value=json.dumps(valid_2_replay).encode("utf-8")).get(timeout=10)
        producer.send(raw_topic, key=b"SYNTH-STREAM-04", value=json.dumps(valid_3).encode("utf-8")).get(timeout=10)
        producer.flush()
        producer.close()

        proc2 = _run_spark_streaming_once(
            raw_topic=raw_topic,
            dlq_topic=dlq_topic,
            target_table=iceberg_full_table,
            checkpoint_dir=checkpoint_dir,
            group_prefix=group_prefix,
        )
        assert proc2.returncode == 0, f"Batch 2 restart failed:\nSTDOUT:\n{proc2.stdout}\nSTDERR:\n{proc2.stderr}"

        tbl.refresh()
        rows2 = tbl.scan().to_arrow().to_pylist()
        assert len(rows2) == 3
        by_id2 = {r["event_id"]: r for r in rows2}
        assert set(by_id2.keys()) == {f"EVT-{run_id}-1", f"EVT-{run_id}-2", f"EVT-{run_id}-3"}
        # Original value preserved across duplicate replay
        assert by_id2[f"EVT-{run_id}-2"]["result_value"] == pytest.approx(1.85)

        # Verify DLQ received both Phase A errors
        dlq_consumer = KafkaConsumer(
            dlq_topic,
            bootstrap_servers=["localhost:9092"],
            auto_offset_reset="earliest",
            consumer_timeout_ms=5000,
        )
        dlq_records = [json.loads(m.value.decode("utf-8")) for m in dlq_consumer]
        dlq_consumer.close()
        assert len(dlq_records) == 2
        assert {rec["error_type"] for rec in dlq_records} == {"LabValidationError", "JSONDecodeError"}

        # --- Phase C: Catalog Unavailability Fails Loudly After Retries Without Corrupting State ---
        bad_proc = _run_spark_streaming_once(
            raw_topic=raw_topic,
            dlq_topic=dlq_topic,
            target_table=iceberg_full_table,
            checkpoint_dir=checkpoint_dir,
            group_prefix=group_prefix,
            extra_conf=["--conf", "spark.sql.catalog.lakehouse.uri=http://nonexistent-rest:8181"],
            timeout_seconds=120,
        )
        assert bad_proc.returncode != 0

        # Resume after simulated catalog recovery preserves checkpoint and existing rows cleanly
        proc3 = _run_spark_streaming_once(
            raw_topic=raw_topic,
            dlq_topic=dlq_topic,
            target_table=iceberg_full_table,
            checkpoint_dir=checkpoint_dir,
            group_prefix=group_prefix,
        )
        assert proc3.returncode == 0
        tbl.refresh()
        assert tbl.scan().count() == 3

        # Verify all historical tables untouched
        for tbl_name, expected_cnt in baseline_counts.items():
            assert catalog.load_table(tbl_name).scan().count() == expected_cnt

    finally:
        # Clean up temporary topics, temporary Iceberg table, and container temp checkpoint
        try:
            admin.delete_topics([raw_topic, dlq_topic])
        except Exception:
            pass
        admin.close()
        try:
            catalog.drop_table(f"predictmed.{iceberg_table_name}")
        except Exception:
            pass
        subprocess.run(["docker", "exec", "predictmed-spark", "rm", "-rf", checkpoint_dir], check=False)

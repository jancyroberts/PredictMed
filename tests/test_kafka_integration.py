import base64
import json
import socket
import uuid

import pytest
from kafka import KafkaConsumer, KafkaProducer
from kafka.structs import TopicPartition

from predictmed.kafka.consumer import (
    DLQ_TOPIC,
    KAFKA_SERVER,
    RAW_TOPIC,
    LabEventConsumer,
    create_consumer,
)
from predictmed.kafka.producer import LabEventProducer


def _kafka_reachable(host: str = "localhost", port: int = 9092, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.integration


def _require_kafka() -> None:
    if not _kafka_reachable():
        pytest.skip("Kafka broker on localhost:9092 is not reachable")


def _position_at_end_manual(consumer: KafkaConsumer, topic: str) -> None:
    partitions = consumer.partitions_for_topic(topic)
    assert partitions, f"Topic {topic} has no partitions or does not exist"
    tps = [TopicPartition(topic, p) for p in sorted(partitions)]
    consumer.assign(tps)
    for tp, end_offset in consumer.end_offsets(tps).items():
        consumer.seek(tp, end_offset)


def test_real_kafka_end_to_end_valid_invalid_malformed_and_dlq():
    _require_kafka()

    run_id = uuid.uuid4().hex[:8]
    group_id = f"predictmed-inttest-{run_id}"

    # 1. Prepare raw consumer (at end) and DLQ reader (at end) BEFORE publishing.
    raw_kafka_consumer = create_consumer(
        raw_topic=RAW_TOPIC,
        bootstrap_servers=KAFKA_SERVER,
        group_id=group_id,
        auto_offset_reset="latest",
    )
    dlq_reader = KafkaConsumer(
        bootstrap_servers=KAFKA_SERVER,
        auto_offset_reset="latest",
        enable_auto_commit=False,
        value_deserializer=None,
    )

    valid_events = []
    consumer_service = LabEventConsumer(
        bootstrap_servers=KAFKA_SERVER,
        raw_topic=RAW_TOPIC,
        dlq_topic=DLQ_TOPIC,
        group_id=group_id,
        consumer=raw_kafka_consumer,
        on_valid_event=lambda event, _rec: valid_events.append(event),
        poll_timeout_ms=300,
    )

    try:
        while not raw_kafka_consumer.assignment():
            raw_kafka_consumer.poll(timeout_ms=200)
        for tp, end_off in raw_kafka_consumer.end_offsets(raw_kafka_consumer.assignment()).items():
            raw_kafka_consumer.seek(tp, end_off)

        _position_at_end_manual(dlq_reader, DLQ_TOPIC)

        # 2. Publish two valid synthetic events for the same patient_id -> verify partition ordering.
        valid_1 = {
            "event_id": f"synth-valid-1-{run_id}",
            "patient_id": f"SYNTH-PT-{run_id}",
            "test_code": "EGFR",
            "test_name": "Estimated GFR",
            "value": 56.4,
            "unit": "mL/min/1.73m2",
            "observed_at": "2026-01-15T10:00:00Z",
            "source": "synthetic_integration_test",
        }
        valid_2 = {
            "event_id": f"synth-valid-2-{run_id}",
            "patient_id": f"SYNTH-PT-{run_id}",
            "test_code": "CREAT",
            "test_name": "Serum Creatinine",
            "value": 1.4,
            "unit": "mg/dL",
            "observed_at": "2026-01-16T10:00:00Z",
            "source": "synthetic_integration_test",
        }

        with LabEventProducer(bootstrap_servers=KAFKA_SERVER, topic=RAW_TOPIC) as producer:
            meta_v1 = producer.publish(valid_1)
            meta_v2 = producer.publish(valid_2)

        assert meta_v1.partition == meta_v2.partition

        # 3. Publish raw invalid schema, malformed JSON, and invalid UTF-8 bytes.
        invalid_schema_bytes = json.dumps(
            {
                "event_id": f"synth-invalid-{run_id}",
                "patient_id": "",
                "test_code": "EGFR",
                "test_name": "Estimated GFR",
                "value": 45.0,
                "unit": "mL/min/1.73m2",
                "observed_at": "2026-01-15T10:00:00Z",
                "source": "synthetic_integration_test",
            }
        ).encode("utf-8")
        malformed_json_bytes = f'{{"event_id": "synth-malformed-{run_id}", "value": '.encode("utf-8")
        invalid_utf8_bytes = b"\xff\xfe\xfd" + f"-{run_id}".encode("utf-8")

        raw_producer = KafkaProducer(bootstrap_servers=KAFKA_SERVER)
        try:
            meta_invalid = raw_producer.send(
                RAW_TOPIC, key=f"bad-{run_id}".encode("utf-8"), value=invalid_schema_bytes
            ).get(timeout=10)
            meta_malformed = raw_producer.send(
                RAW_TOPIC, key=f"mal-{run_id}".encode("utf-8"), value=malformed_json_bytes
            ).get(timeout=10)
            meta_utf8 = raw_producer.send(
                RAW_TOPIC, key=f"utf8-{run_id}".encode("utf-8"), value=invalid_utf8_bytes
            ).get(timeout=10)
        finally:
            raw_producer.close()

        # 4. Run consumer over the 5 published records.
        processed = consumer_service.run(max_records=5, max_idle_polls=20)
        assert processed == 5
        assert [e.event_id for e in valid_events] == [
            f"synth-valid-1-{run_id}",
            f"synth-valid-2-{run_id}",
        ]

        # 5. Read from lab.results.dlq and verify all 3 rejected records by (topic, partition, offset).
        expected_dlq = {
            (meta_invalid.topic, meta_invalid.partition, meta_invalid.offset): (
                "ValidationError",
                invalid_schema_bytes,
            ),
            (meta_malformed.topic, meta_malformed.partition, meta_malformed.offset): (
                "JSONDecodeError",
                malformed_json_bytes,
            ),
            (meta_utf8.topic, meta_utf8.partition, meta_utf8.offset): (
                "UnicodeDecodeError",
                invalid_utf8_bytes,
            ),
        }

        found_dlq = {}
        for _ in range(20):
            polled = dlq_reader.poll(timeout_ms=300)
            for records in polled.values():
                for rec in records:
                    payload = json.loads(rec.value.decode("utf-8"))
                    key = (
                        payload.get("original_topic"),
                        payload.get("original_partition"),
                        payload.get("original_offset"),
                    )
                    if key in expected_dlq:
                        found_dlq[key] = payload
            if len(found_dlq) == len(expected_dlq):
                break

        assert set(found_dlq.keys()) == set(expected_dlq.keys())
        for key, (expected_error_type, expected_bytes) in expected_dlq.items():
            dlq_item = found_dlq[key]
            assert dlq_item["error_type"] == expected_error_type
            assert dlq_item["error_message"]
            assert base64.b64decode(dlq_item["original_payload_base64"]) == expected_bytes
    finally:
        consumer_service.close()
        dlq_reader.close(autocommit=False)

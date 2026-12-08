import base64
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from kafka.errors import KafkaError
from kafka.structs import OffsetAndMetadata, TopicPartition

from predictmed.kafka.consumer import (
    DLQ_TOPIC,
    RAW_TOPIC,
    DLQPublishError,
    LabEventConsumer,
)
from predictmed.kafka.producer import (
    TOPIC_NAME,
    LabEventProducer,
    ProducerDeliveryError,
    publish_lab_event,
)


def _valid_event_dict(**overrides):
    data = {
        "event_id": "synth-evt-001",
        "patient_id": "SYNTH-100",
        "test_code": "EGFR",
        "test_name": "Estimated GFR",
        "value": 54.0,
        "unit": "mL/min/1.73m2",
        "observed_at": "2026-01-15T10:00:00Z",
        "source": "synthetic_unit_test",
    }
    data.update(overrides)
    return data


def _make_record(
    value,
    *,
    topic=RAW_TOPIC,
    partition=0,
    offset=42,
    key=b"SYNTH-100",
):
    return SimpleNamespace(
        topic=topic,
        partition=partition,
        offset=offset,
        key=key,
        value=value,
    )


def _make_mock_dlq_producer(*, error=None):
    producer = MagicMock()
    future = MagicMock()
    if error is not None:
        future.get.side_effect = error
    else:
        future.get.return_value = SimpleNamespace(topic=DLQ_TOPIC, partition=0, offset=1)
    producer.send.return_value = future
    return producer


def test_valid_event_processing():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    received = []

    raw_bytes = json.dumps(_valid_event_dict()).encode("utf-8")
    record = _make_record(raw_bytes, partition=1, offset=7)

    service = LabEventConsumer(
        consumer=mock_consumer,
        dlq_producer=mock_dlq_producer,
        on_valid_event=lambda event, rec: received.append((event, rec)),
    )

    result = service.process_record(record)

    assert result is True
    assert len(received) == 1
    assert received[0][0].patient_id == "SYNTH-100"
    assert received[0][0].value == 54.0
    mock_dlq_producer.send.assert_not_called()
    mock_consumer.commit.assert_called_once_with(
        offsets={TopicPartition(RAW_TOPIC, 1): OffsetAndMetadata(8, "")}
    )


@pytest.mark.parametrize(
    "payload_override,expected_error_type",
    [
        ({"patient_id": ""}, "ValidationError"),
        ({"patient_id": "   "}, "ValidationError"),
    ],
)
def test_invalid_patient_id_routes_to_dlq(payload_override, expected_error_type):
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    raw_bytes = json.dumps(_valid_event_dict(**payload_override)).encode("utf-8")
    record = _make_record(raw_bytes, partition=2, offset=11)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    result = service.process_record(record)

    assert result is False
    mock_dlq_producer.send.assert_called_once()
    sent_kwargs = mock_dlq_producer.send.call_args.kwargs
    dlq_payload = sent_kwargs["value"]
    assert dlq_payload["error_type"] == expected_error_type
    assert dlq_payload["original_topic"] == RAW_TOPIC
    assert dlq_payload["original_partition"] == 2
    assert dlq_payload["original_offset"] == 11
    assert base64.b64decode(dlq_payload["original_payload_base64"]) == raw_bytes
    mock_consumer.commit.assert_called_once_with(
        offsets={TopicPartition(RAW_TOPIC, 2): OffsetAndMetadata(12, "")}
    )


def test_missing_required_fields_routes_to_dlq():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    incomplete = _valid_event_dict()
    del incomplete["test_code"]
    del incomplete["observed_at"]
    raw_bytes = json.dumps(incomplete).encode("utf-8")
    record = _make_record(raw_bytes, partition=0, offset=3)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    result = service.process_record(record)

    assert result is False
    dlq_payload = mock_dlq_producer.send.call_args.kwargs["value"]
    assert dlq_payload["error_type"] == "ValidationError"
    assert "test_code" in dlq_payload["error_message"]
    assert base64.b64decode(dlq_payload["original_payload_base64"]) == raw_bytes
    mock_consumer.commit.assert_called_once()


def test_unexpected_fields_routes_to_dlq():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    raw_bytes = json.dumps(_valid_event_dict(unexpected_field="bad")).encode("utf-8")
    record = _make_record(raw_bytes, partition=0, offset=4)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    result = service.process_record(record)

    assert result is False
    dlq_payload = mock_dlq_producer.send.call_args.kwargs["value"]
    assert dlq_payload["error_type"] == "ValidationError"
    assert "unexpected_field" in dlq_payload["error_message"]
    assert base64.b64decode(dlq_payload["original_payload_base64"]) == raw_bytes
    mock_consumer.commit.assert_called_once()


def test_malformed_json_routes_to_dlq_preserving_bytes():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    malformed_bytes = b'{"event_id": "bad-json", "value": '
    record = _make_record(malformed_bytes, partition=1, offset=19)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    result = service.process_record(record)

    assert result is False
    mock_dlq_producer.send.assert_called_once()
    dlq_payload = mock_dlq_producer.send.call_args.kwargs["value"]
    assert dlq_payload["original_topic"] == RAW_TOPIC
    assert dlq_payload["original_partition"] == 1
    assert dlq_payload["original_offset"] == 19
    assert dlq_payload["error_type"] == "JSONDecodeError"
    assert dlq_payload["error_message"]
    assert dlq_payload["original_message"] is None
    assert base64.b64decode(dlq_payload["original_payload_base64"]) == malformed_bytes
    mock_consumer.commit.assert_called_once_with(
        offsets={TopicPartition(RAW_TOPIC, 1): OffsetAndMetadata(20, "")}
    )


def test_invalid_utf8_routes_to_dlq_preserving_bytes():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    invalid_utf8_bytes = b"\xff\xfe\x80\x99invalid-utf8"
    record = _make_record(invalid_utf8_bytes, partition=2, offset=25)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    result = service.process_record(record)

    assert result is False
    mock_dlq_producer.send.assert_called_once()
    dlq_payload = mock_dlq_producer.send.call_args.kwargs["value"]
    assert dlq_payload["original_topic"] == RAW_TOPIC
    assert dlq_payload["original_partition"] == 2
    assert dlq_payload["original_offset"] == 25
    assert dlq_payload["error_type"] == "UnicodeDecodeError"
    assert dlq_payload["error_message"]
    assert base64.b64decode(dlq_payload["original_payload_base64"]) == invalid_utf8_bytes
    mock_consumer.commit.assert_called_once_with(
        offsets={TopicPartition(RAW_TOPIC, 2): OffsetAndMetadata(26, "")}
    )


def test_dlq_publishing_success_waits_for_ack_before_commit():
    call_order = []
    mock_consumer = MagicMock()
    mock_consumer.commit.side_effect = lambda **kwargs: call_order.append("commit")

    mock_dlq_producer = MagicMock()
    future = MagicMock()
    future.get.side_effect = lambda timeout=None: call_order.append("dlq_ack")
    mock_dlq_producer.send.return_value = future

    record = _make_record(b"{not-json", partition=0, offset=5)
    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)

    assert service.process_record(record) is False
    assert call_order == ["dlq_ack", "commit"]


def test_dlq_publishing_failure_does_not_commit_offset():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer(error=KafkaError("broker down"))
    record = _make_record(b"{not-json", partition=0, offset=9)

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)

    with pytest.raises(DLQPublishError):
        service.process_record(record)

    mock_consumer.commit.assert_not_called()


def test_offset_not_committed_when_valid_event_handler_fails():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    raw_bytes = json.dumps(_valid_event_dict()).encode("utf-8")
    record = _make_record(raw_bytes, partition=0, offset=15)

    def failing_handler(_event, _record):
        raise RuntimeError("downstream failure")

    service = LabEventConsumer(
        consumer=mock_consumer,
        dlq_producer=mock_dlq_producer,
        on_valid_event=failing_handler,
    )

    with pytest.raises(RuntimeError, match="downstream failure"):
        service.process_record(record)

    mock_consumer.commit.assert_not_called()
    mock_dlq_producer.send.assert_not_called()


def test_consumer_run_stops_cleanly_and_closes_without_autocommit():
    mock_consumer = MagicMock()
    mock_dlq_producer = _make_mock_dlq_producer()
    raw_bytes = json.dumps(_valid_event_dict()).encode("utf-8")
    record = _make_record(raw_bytes, partition=0, offset=1)

    mock_consumer.poll.side_effect = [
        {TopicPartition(RAW_TOPIC, 0): [record]},
        {},
    ]

    service = LabEventConsumer(consumer=mock_consumer, dlq_producer=mock_dlq_producer)
    processed = service.run(max_records=1)

    assert processed == 1
    mock_consumer.close.assert_called_once_with(autocommit=False)
    mock_dlq_producer.flush.assert_called_once()
    mock_dlq_producer.close.assert_called_once()


def test_producer_reuses_instance_and_keys_by_patient_id():
    mock_kafka_producer = MagicMock()
    future = MagicMock()
    future.get.return_value = SimpleNamespace(topic=TOPIC_NAME, partition=1, offset=10)
    mock_kafka_producer.send.return_value = future

    with LabEventProducer(producer=mock_kafka_producer) as producer:
        publish_lab_event(_valid_event_dict(event_id="e1", patient_id="SYNTH-P1"), producer=producer)
        publish_lab_event(_valid_event_dict(event_id="e2", patient_id="SYNTH-P1"), producer=producer)
        # Should not have closed between publishes
        mock_kafka_producer.close.assert_not_called()

    assert mock_kafka_producer.send.call_count == 2
    for call in mock_kafka_producer.send.call_args_list:
        assert call.args[0] == TOPIC_NAME
        assert call.kwargs["key"] == "SYNTH-P1"

    mock_kafka_producer.flush.assert_called_once()
    mock_kafka_producer.close.assert_called_once()


def test_producer_publishing_failure_raises_and_closes_safely():
    mock_kafka_producer = MagicMock()
    future = MagicMock()
    future.get.side_effect = KafkaError("send failed")
    mock_kafka_producer.send.return_value = future

    with pytest.raises(ProducerDeliveryError):
        with LabEventProducer(producer=mock_kafka_producer) as producer:
            producer.publish(_valid_event_dict())

    mock_kafka_producer.flush.assert_called_once()
    mock_kafka_producer.close.assert_called_once()

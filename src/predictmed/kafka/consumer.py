import base64
import json
import logging
import signal
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from kafka import KafkaConsumer, KafkaProducer
from kafka.errors import KafkaError
from kafka.serializer import DefaultSerializer, JsonSerializer
from kafka.structs import OffsetAndMetadata, TopicPartition
from pydantic import ValidationError

from predictmed.schemas.lab_event import LabEvent


logger = logging.getLogger(__name__)

KAFKA_SERVER = "localhost:9092"
RAW_TOPIC = "lab.results.raw"
DLQ_TOPIC = "lab.results.dlq"
DEFAULT_GROUP_ID = "predictmed-validation-group"


class DLQPublishError(RuntimeError):
    """Raised when publishing a rejected event to the dead-letter queue fails."""


def create_consumer(
    raw_topic: str = RAW_TOPIC,
    bootstrap_servers: str | list[str] = KAFKA_SERVER,
    group_id: str = DEFAULT_GROUP_ID,
    auto_offset_reset: str = "earliest",
    **kwargs: Any,
) -> KafkaConsumer:
    """Create a manual-commit KafkaConsumer that preserves raw message bytes."""
    return KafkaConsumer(
        raw_topic,
        bootstrap_servers=bootstrap_servers,
        auto_offset_reset=auto_offset_reset,
        enable_auto_commit=False,
        group_id=group_id,
        value_deserializer=None,
        **kwargs,
    )


def create_dlq_producer(
    bootstrap_servers: str | list[str] = KAFKA_SERVER,
    **kwargs: Any,
) -> KafkaProducer:
    """Create a KafkaProducer for JSON-formatted DLQ envelopes."""
    return KafkaProducer(
        bootstrap_servers=bootstrap_servers,
        key_serializer=DefaultSerializer(),
        value_serializer=JsonSerializer(),
        **kwargs,
    )


def _extract_raw_bytes(raw_value: Any) -> bytes | None:
    if raw_value is None:
        return None
    if isinstance(raw_value, (bytes, bytearray, memoryview)):
        return bytes(raw_value)
    if isinstance(raw_value, str):
        return raw_value.encode("utf-8")
    return json.dumps(raw_value).encode("utf-8")


def _decode_key(raw_key: Any) -> str | None:
    if raw_key is None:
        return None
    if isinstance(raw_key, (bytes, bytearray, memoryview)):
        return bytes(raw_key).decode("utf-8", errors="replace")
    return str(raw_key)


def build_dlq_message(
    record: Any,
    error: Exception,
    raw_bytes: bytes | None,
    parsed_payload: Any = None,
) -> dict[str, Any]:
    """Build a lossless DLQ envelope preserving original payload bytes and metadata."""
    return {
        "original_topic": record.topic,
        "original_partition": record.partition,
        "original_offset": record.offset,
        "original_key": _decode_key(getattr(record, "key", None)),
        "original_payload_base64": (
            base64.b64encode(raw_bytes).decode("ascii")
            if raw_bytes is not None
            else None
        ),
        "original_payload_text": (
            raw_bytes.decode("utf-8", errors="replace")
            if raw_bytes is not None
            else None
        ),
        "original_message": parsed_payload,
        "error_type": type(error).__name__,
        "error_message": str(error),
        "failed_at": datetime.now(timezone.utc).isoformat(),
    }


def parse_and_validate_record(raw_value: Any) -> tuple[LabEvent, Any]:
    """Decode raw Kafka bytes (UTF-8 + JSON) and validate against LabEvent."""
    if raw_value is None:
        raise ValueError("Kafka message value is empty (None)")

    parsed_payload: Any
    if isinstance(raw_value, (bytes, bytearray, memoryview)):
        text = bytes(raw_value).decode("utf-8")
        parsed_payload = json.loads(text)
    elif isinstance(raw_value, str):
        parsed_payload = json.loads(raw_value)
    else:
        parsed_payload = raw_value

    event = LabEvent.model_validate(parsed_payload)
    return event, parsed_payload


def _try_parse_json_for_dlq(raw_bytes: bytes | None) -> Any:
    if raw_bytes is None:
        return None
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


class LabEventConsumer:
    """Manual-commit consumer providing at-least-once ingestion with DLQ routing.

    Delivery semantics:
        Provides at-least-once processing. Offsets are committed manually only
        after valid event handling succeeds or after Kafka acknowledges delivery
        to ``lab.results.dlq``. If a failure occurs after processing/DLQ send
        but before the offset commit succeeds, the message may be redelivered
        and duplicated on restart. This pipeline is NOT exactly-once.
    """

    def __init__(
        self,
        bootstrap_servers: str | list[str] = KAFKA_SERVER,
        raw_topic: str = RAW_TOPIC,
        dlq_topic: str = DLQ_TOPIC,
        group_id: str = DEFAULT_GROUP_ID,
        consumer: KafkaConsumer | None = None,
        dlq_producer: KafkaProducer | None = None,
        on_valid_event: Callable[[LabEvent, Any], None] | None = None,
        dlq_timeout_seconds: float = 10.0,
        poll_timeout_ms: int = 500,
    ) -> None:
        self.bootstrap_servers = bootstrap_servers
        self.raw_topic = raw_topic
        self.dlq_topic = dlq_topic
        self.group_id = group_id
        self.dlq_timeout_seconds = dlq_timeout_seconds
        self.poll_timeout_ms = poll_timeout_ms
        self.on_valid_event = on_valid_event

        self._consumer = (
            consumer
            if consumer is not None
            else create_consumer(
                raw_topic=raw_topic,
                bootstrap_servers=bootstrap_servers,
                group_id=group_id,
            )
        )
        self._dlq_producer = (
            dlq_producer
            if dlq_producer is not None
            else create_dlq_producer(bootstrap_servers=bootstrap_servers)
        )
        self._stop_requested = False
        self._closed = False

    def request_stop(self) -> None:
        """Signal the polling loop to stop cleanly after the current record."""
        self._stop_requested = True

    def process_record(self, record: Any) -> bool:
        """Validate one Kafka record, routing invalid payloads to the DLQ.

        Returns True when the record was valid, False when routed to the DLQ.
        Raises DLQPublishError without committing if DLQ delivery fails.
        """
        raw_bytes = _extract_raw_bytes(record.value)

        try:
            event, _ = parse_and_validate_record(record.value)
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
            TypeError,
        ) as error:
            parsed_payload = _try_parse_json_for_dlq(raw_bytes)
            dlq_message = build_dlq_message(
                record=record,
                error=error,
                raw_bytes=raw_bytes,
                parsed_payload=parsed_payload,
            )
            self._publish_to_dlq(record=record, dlq_message=dlq_message)
            self._commit_record(record)
            return False

        if self.on_valid_event is not None:
            self.on_valid_event(event, record)
        else:
            logger.info(
                "Valid LabEvent event_id=%s patient_id=%s partition=%s offset=%s",
                event.event_id,
                event.patient_id,
                record.partition,
                record.offset,
            )

        self._commit_record(record)
        return True

    def _publish_to_dlq(self, record: Any, dlq_message: dict[str, Any]) -> None:
        dlq_key = dlq_message.get("original_key")
        try:
            future = self._dlq_producer.send(
                self.dlq_topic,
                key=dlq_key,
                value=dlq_message,
            )
            future.get(timeout=self.dlq_timeout_seconds)
            logger.warning(
                "Routed invalid message to DLQ topic=%s from %s[%s]@%s (%s: %s)",
                self.dlq_topic,
                record.topic,
                record.partition,
                record.offset,
                dlq_message["error_type"],
                dlq_message["error_message"],
            )
        except (KafkaError, TimeoutError, OSError, Exception) as exc:
            logger.error(
                "DLQ delivery failed for %s[%s]@%s; offset will NOT be committed: %s",
                record.topic,
                record.partition,
                record.offset,
                exc,
            )
            raise DLQPublishError(
                f"Failed to publish record {record.topic}[{record.partition}]@{record.offset} "
                f"to {self.dlq_topic}: {exc}"
            ) from exc

    def _commit_record(self, record: Any) -> None:
        offsets = {
            TopicPartition(record.topic, record.partition): OffsetAndMetadata(
                record.offset + 1,
                "",
            )
        }
        self._consumer.commit(offsets=offsets)

    def run(
        self,
        *,
        max_records: int | None = None,
        max_idle_polls: int | None = None,
    ) -> int:
        """Poll and process records until stopped or optional test bounds are met."""
        processed_count = 0
        idle_polls = 0

        try:
            while not self._stop_requested:
                record_map = self._consumer.poll(timeout_ms=self.poll_timeout_ms)
                if not record_map:
                    idle_polls += 1
                    if max_idle_polls is not None and idle_polls >= max_idle_polls:
                        break
                    continue

                idle_polls = 0
                for records in record_map.values():
                    for record in records:
                        if self._stop_requested:
                            break
                        self.process_record(record)
                        processed_count += 1
                        if max_records is not None and processed_count >= max_records:
                            return processed_count
        except KeyboardInterrupt:
            logger.info("Consumer interrupted; shutting down cleanly.")
        finally:
            self.close()

        return processed_count

    def close(self) -> None:
        """Close the consumer (without auto-committing) and the DLQ producer."""
        if self._closed:
            return
        try:
            self._consumer.close(autocommit=False)
        except Exception as exc:  # pragma: no cover - defensive shutdown
            logger.warning("Error closing Kafka consumer: %s", exc)
        try:
            self._dlq_producer.flush(timeout=self.dlq_timeout_seconds)
        except Exception as exc:  # pragma: no cover - defensive shutdown
            logger.warning("Error flushing DLQ producer: %s", exc)
        try:
            self._dlq_producer.close(timeout=self.dlq_timeout_seconds)
        except Exception as exc:  # pragma: no cover - defensive shutdown
            logger.warning("Error closing DLQ producer: %s", exc)
        self._closed = True


def start_consumer(
    bootstrap_servers: str | list[str] = KAFKA_SERVER,
    raw_topic: str = RAW_TOPIC,
    dlq_topic: str = DLQ_TOPIC,
    group_id: str = DEFAULT_GROUP_ID,
) -> None:
    """Start the long-running PredictMed Kafka validation consumer."""
    consumer_service = LabEventConsumer(
        bootstrap_servers=bootstrap_servers,
        raw_topic=raw_topic,
        dlq_topic=dlq_topic,
        group_id=group_id,
    )

    def _handle_signal(signum: int, _frame: Any) -> None:
        logger.info("Received signal %s; stopping consumer.", signum)
        consumer_service.request_stop()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    logger.info(
        "PredictMed consumer started: raw_topic=%s dlq_topic=%s group_id=%s",
        raw_topic,
        dlq_topic,
        group_id,
    )
    consumer_service.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    start_consumer()

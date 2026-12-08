import logging
from collections.abc import Iterable
from typing import Any

from kafka import KafkaProducer
from kafka.errors import KafkaError
from kafka.serializer import DefaultSerializer, JsonSerializer

from predictmed.schemas.lab_event import LabEvent


logger = logging.getLogger(__name__)

KAFKA_SERVER = "localhost:9092"
TOPIC_NAME = "lab.results.raw"


class ProducerDeliveryError(RuntimeError):
    """Raised when publishing a laboratory event to Kafka fails."""


def create_producer(
    bootstrap_servers: str | list[str] = KAFKA_SERVER,
    **kwargs: Any,
) -> KafkaProducer:
    """Create a KafkaProducer configured with Kafka-native serializers."""
    return KafkaProducer(
        bootstrap_servers=bootstrap_servers,
        key_serializer=DefaultSerializer(),
        value_serializer=JsonSerializer(),
        **kwargs,
    )


class LabEventProducer:
    """Reusable Kafka producer for validated PredictMed laboratory events."""

    def __init__(
        self,
        bootstrap_servers: str | list[str] = KAFKA_SERVER,
        topic: str = TOPIC_NAME,
        producer: KafkaProducer | None = None,
        send_timeout_seconds: float = 10.0,
    ) -> None:
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self.send_timeout_seconds = send_timeout_seconds
        self._producer = producer if producer is not None else create_producer(bootstrap_servers)
        self._closed = False

    def __enter__(self) -> "LabEventProducer":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def publish(
        self,
        event_data: dict[str, Any] | LabEvent,
        *,
        key: str | None = None,
        wait: bool = True,
    ) -> Any:
        """Validate and publish a single lab event keyed by patient_id by default."""
        if self._closed:
            raise ProducerDeliveryError("Cannot publish using a closed LabEventProducer.")

        event = (
            event_data
            if isinstance(event_data, LabEvent)
            else LabEvent.model_validate(event_data)
        )
        message_key = key if key is not None else event.patient_id
        payload = event.model_dump(mode="json")

        try:
            future = self._producer.send(
                self.topic,
                key=message_key,
                value=payload,
            )
            if not wait:
                return future
            return future.get(timeout=self.send_timeout_seconds)
        except (KafkaError, TimeoutError, OSError) as exc:
            logger.error(
                "Failed to deliver event_id=%s patient_id=%s to topic=%s: %s",
                event.event_id,
                event.patient_id,
                self.topic,
                exc,
            )
            raise ProducerDeliveryError(
                f"Failed to publish event {event.event_id} to {self.topic}: {exc}"
            ) from exc

    def publish_batch(
        self,
        events: Iterable[dict[str, Any] | LabEvent],
    ) -> list[Any]:
        """Validate and publish multiple events using the same producer instance."""
        futures = [self.publish(event, wait=False) for event in events]
        results = []
        try:
            for future in futures:
                results.append(future.get(timeout=self.send_timeout_seconds))
            return results
        except (KafkaError, TimeoutError, OSError) as exc:
            logger.error("Batch delivery failed on topic=%s: %s", self.topic, exc)
            raise ProducerDeliveryError(
                f"Failed to publish batch to {self.topic}: {exc}"
            ) from exc

    def flush(self, timeout: float | None = None) -> None:
        """Flush buffered messages to the Kafka broker."""
        if not self._closed:
            self._producer.flush(timeout=timeout)

    def close(self, timeout: float | None = 10.0) -> None:
        """Safely flush and close the underlying Kafka producer."""
        if self._closed:
            return
        try:
            self._producer.flush(timeout=timeout)
        except Exception as exc:  # pragma: no cover - defensive shutdown
            logger.warning("Error flushing producer during shutdown: %s", exc)
        finally:
            try:
                self._producer.close(timeout=timeout)
            finally:
                self._closed = True


def publish_lab_event(
    event_data: dict[str, Any] | LabEvent,
    *,
    producer: LabEventProducer | None = None,
    bootstrap_servers: str | list[str] = KAFKA_SERVER,
    topic: str = TOPIC_NAME,
    key: str | None = None,
) -> Any:
    """Publish one lab event, reusing `producer` if provided or managing one safely."""
    if producer is not None:
        result = producer.publish(event_data, key=key)
        _log_publish_result(result)
        return result

    with LabEventProducer(bootstrap_servers=bootstrap_servers, topic=topic) as managed_producer:
        result = managed_producer.publish(event_data, key=key)
        _log_publish_result(result)
        return result


def _log_publish_result(result: Any) -> None:
    if result is not None and hasattr(result, "topic"):
        logger.info(
            "Published event to topic=%s partition=%s offset=%s",
            result.topic,
            result.partition,
            result.offset,
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    demo_event = {
        "event_id": "python-demo-001",
        "patient_id": "SYNTH-001",
        "test_code": "EGFR",
        "test_name": "Estimated GFR",
        "value": 58.2,
        "unit": "mL/min/1.73m2",
        "observed_at": "2026-01-15T10:00:00Z",
        "source": "synthetic_demo",
    }

    metadata = publish_lab_event(demo_event)
    print("Event published successfully!")
    print(f"Topic: {metadata.topic}")
    print(f"Partition: {metadata.partition}")
    print(f"Offset: {metadata.offset}")

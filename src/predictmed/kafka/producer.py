
import json

from kafka import KafkaProducer

from predictmed.schemas.lab_event import LabEvent


KAFKA_SERVER = "localhost:9092"
TOPIC_NAME = "lab.results.raw"


def create_producer():
    return KafkaProducer(
        bootstrap_servers=KAFKA_SERVER,
        value_serializer=lambda value: json.dumps(value).encode("utf-8"),
    )


def publish_lab_event(event_data: dict):
    # Validate before publishing
    event = LabEvent.model_validate(event_data)

    producer = create_producer()

    try:
        future = producer.send(
            TOPIC_NAME,
            event.model_dump(mode="json"),
        )

        result = future.get(timeout=10)

        print("Event published successfully!")
        print(f"Topic: {result.topic}")
        print(f"Partition: {result.partition}")
        print(f"Offset: {result.offset}")

    finally:
        producer.close()


if __name__ == "__main__":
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

    publish_lab_event(demo_event)

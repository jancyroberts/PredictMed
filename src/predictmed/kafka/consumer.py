
import json

from kafka import KafkaConsumer, KafkaProducer
from pydantic import ValidationError

from predictmed.schemas.lab_event import LabEvent


KAFKA_SERVER = "localhost:9092"
RAW_TOPIC = "lab.results.raw"
DLQ_TOPIC = "lab.results.dlq"


def start_consumer():
    consumer = KafkaConsumer(
        RAW_TOPIC,
        bootstrap_servers=KAFKA_SERVER,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        group_id="predictmed-validation-group",
        value_deserializer=lambda message: json.loads(
            message.decode("utf-8")
        ),
    )

    producer = KafkaProducer(
        bootstrap_servers=KAFKA_SERVER,
        value_serializer=lambda value: json.dumps(value).encode("utf-8"),
    )

    print("PredictMed consumer started...")
    print(f"Reading: {RAW_TOPIC}")
    print(f"Invalid events go to: {DLQ_TOPIC}")

    try:
        for message in consumer:
            try:
                event = LabEvent.model_validate(message.value)

                print("\nVALID EVENT:")
                print(event.model_dump_json(indent=2))

            except (ValidationError, ValueError, TypeError) as error:
                print("\nINVALID EVENT — forwarding to DLQ")

                dlq_message = {
                    "original_topic": message.topic,
                    "original_partition": message.partition,
                    "original_offset": message.offset,
                    "original_message": message.value,
                    "error": str(error),
                }

                # Wait for Kafka to acknowledge DLQ publishing.
                producer.send(DLQ_TOPIC, dlq_message).get(timeout=10)

                print("Invalid event successfully sent to DLQ.")

            # Commit only after valid processing or successful DLQ publishing.
            consumer.commit()

    except KeyboardInterrupt:
        print("\nConsumer stopped.")

    finally:
        consumer.close()
        producer.close()


if __name__ == "__main__":
    start_consumer()

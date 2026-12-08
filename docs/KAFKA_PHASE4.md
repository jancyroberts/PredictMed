# PredictMed — Phase 4: Kafka Ingestion Architecture & Operations

## 1. Architecture Overview

Phase 4 implements reliable, schema-validated ingestion of longitudinal laboratory events over Apache Kafka (`apache/kafka:4.4.0` running in KRaft mode via `infra/kafka/compose.yaml` on `localhost:9092`):

```text
Synthetic Producer (LabEventProducer)
   │  validates via LabEvent (Pydantic)
   │  key = patient_id (UTF-8), value = JSON
   ▼
Kafka Topic: lab.results.raw (3 partitions)
   │
   ▼
Validation Consumer (LabEventConsumer)
   ├──► Valid UTF-8 + JSON + LabEvent ──► downstream handler/logging ──► manual offset commit
   └──► Invalid UTF-8 / malformed JSON / Pydantic error
           │  preserves exact raw payload bytes (base64) + metadata
           ▼
        Kafka Topic: lab.results.dlq (3 partitions)
           │  wait for broker ack (.get(timeout=...))
           └──► ack confirmed ──► manual offset commit
                ack failed    ──► raise DLQPublishError (offset NOT committed)
```

## 2. Topic Design

Both topics are provisioned with 3 partitions and replication factor 1 (local single-broker development):

| Topic | Purpose | Partitioning Key | Value Format |
| --- | --- | --- | --- |
| `lab.results.raw` | Raw incoming laboratory result events | `patient_id` (for valid producer events) | UTF-8 JSON (consumer accepts arbitrary raw bytes safely) |
| `lab.results.dlq` | Dead-letter queue for rejected messages | `original_key` (when present) | UTF-8 JSON DLQ envelope preserving raw bytes |

Keying `lab.results.raw` messages by `patient_id` routes all events for a given patient to the same partition, preserving per-patient ordering within Kafka.

## 3. Producer (`src/predictmed/kafka/producer.py`)

- **`LabEventProducer`**: Reusable producer supporting context-manager lifecycle (`with LabEventProducer() as producer:`), single-event `publish()`, and batch `publish_batch()`.
- **Validation & Keying**: Validates input dictionaries against `LabEvent` before sending, serializes via `kafka.serializer.JsonSerializer`, and uses `event.patient_id` (via `kafka.serializer.DefaultSerializer`) as the default Kafka message key.
- **Error Handling & Shutdown**: Synchronous `publish()` waits on `future.get(timeout=send_timeout_seconds)` and wraps broker/timeout/OS errors in `ProducerDeliveryError`. `close()` flushes buffered records and closes the underlying `KafkaProducer` idempotently.
- **Convenience Wrapper**: `publish_lab_event(...)` reuses a caller-supplied `LabEventProducer` when provided or opens and closes a managed instance safely.

## 4. Consumer & Raw-Byte Safety (`src/predictmed/kafka/consumer.py`)

- **No Iterator-Level Deserializer Crash**: `create_consumer()` sets `value_deserializer=None` so `KafkaConsumer` yields raw `bytes` (or `None`). Invalid UTF-8 and malformed JSON cannot crash the consumer iterator before entering exception handling.
- **Per-Record Validation Pipeline (`parse_and_validate_record`)**:
  1. Rejects `None` payloads (`ValueError`).
  2. Decodes `bytes` as UTF-8 (`UnicodeDecodeError` caught and routed to DLQ).
  3. Parses JSON via `json.loads` (`json.JSONDecodeError` caught and routed to DLQ).
  4. Validates schema via `LabEvent.model_validate` (`pydantic.ValidationError` caught and routed to DLQ).
- **Clean Shutdown**: `LabEventConsumer.run()` polls with `poll_timeout_ms`, checks `_stop_requested` (triggered via `request_stop()` or `SIGINT`/`SIGTERM` in `start_consumer()`), closes the consumer with `autocommit=False`, and flushes/closes the DLQ producer in `finally`.

## 5. Dead-Letter Queue (DLQ) Envelope

When a message fails UTF-8 decoding, JSON parsing, or `LabEvent` validation, `LabEventConsumer` constructs a DLQ envelope (`build_dlq_message`) and sends it to `lab.results.dlq`:

- `original_topic`: Source topic name (`lab.results.raw`)
- `original_partition`: Source partition integer
- `original_offset`: Source offset integer
- `original_key`: Decoded message key (UTF-8 with replacement) or `null`
- `original_payload_base64`: Exact base64-encoded original Kafka payload bytes (lossless even for invalid UTF-8 or truncated JSON)
- `original_payload_text`: UTF-8 replacement-decoded preview for human inspection
- `original_message`: Parsed JSON object when JSON parsing succeeded, otherwise `null`
- `error_type`: Exception class name (`UnicodeDecodeError`, `JSONDecodeError`, `ValidationError`, etc.)
- `error_message`: Exception description
- `failed_at`: UTC ISO-8601 timestamp

`LabEventConsumer._publish_to_dlq()` waits on `future.get(timeout=dlq_timeout_seconds)` for broker acknowledgement. If DLQ publishing fails, `DLQPublishError` is raised and the original source offset is **not** committed, ensuring rejected messages are never silently discarded.

## 6. Offset Handling & Delivery Guarantees

- **Manual Offsets Only**: `enable_auto_commit=False` and `consumer.close(autocommit=False)` are used throughout.
- **Commit Timing**: `_commit_record()` commits `{TopicPartition(topic, partition): OffsetAndMetadata(offset + 1, "")}` **only after**:
  - `on_valid_event` (or default valid logging) completes without raising, OR
  - `lab.results.dlq` acknowledges receipt of the DLQ envelope.
- **At-Least-Once Semantics (Not Exactly-Once)**:
  - PredictMed Phase 4 provides **at-least-once** delivery.
  - Duplicate messages (or duplicate DLQ entries) are possible if a crash, rebalance, or network error occurs after valid processing or DLQ delivery succeeds but before `consumer.commit()` completes.
  - Downstream consumers/storage built in later phases must therefore handle duplicates idempotently (e.g., deduplicating on `event_id`).
  - **This implementation does not provide or claim exactly-once processing.**

## 7. Running & Testing Commands

Run from the repository root (`/home/jancy/predictmed`) with the virtual environment active:

```bash
# Run all unit and integration tests
.venv/bin/pytest -v

# Run unit tests only (no running Kafka broker required)
.venv/bin/pytest -v -m "not integration"

# Python bytecode compilation check
.venv/bin/python -m compileall src tests

# Run demo producer (publishes one synthetic event)
PYTHONPATH=src .venv/bin/python -m predictmed.kafka.producer

# Run long-lived validation consumer
PYTHONPATH=src .venv/bin/python -m predictmed.kafka.consumer
```

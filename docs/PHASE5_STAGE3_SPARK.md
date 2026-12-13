# PredictMed — Phase 5, Stage 3: Apache Spark Integration

## 1. Architecture & Data Flow

Stage 3 integrates Apache Spark with the existing Kafka broker, Iceberg REST Catalog, and MinIO object storage without modifying Phase 3 timeline code, Phase 4 Kafka services, or source datasets:

```text
  Kafka (predictmed-kafka, apache/kafka:4.4.0)
     │  kafka_default network: kafka:29092
     ▼
  Apache Spark 3.5.7 (predictmed-spark, local[2])
     │  spark-sql-kafka-0-10_2.12:3.5.7 + iceberg-spark-runtime-3.5_2.12:1.10.0 + iceberg-aws-bundle:1.10.0
     ├──► Iceberg REST Catalog (predictmed-iceberg-rest:8181)  [phase5_default]
     └──► MinIO S3 Object Storage (predictmed-minio:9000)      [S3FileIO, path-style, s3://predictmed-warehouse/]
```

---

## 2. Exact Versions & Dependencies

| Component | Version / Artifact |
| --- | --- |
| **Spark Container Image** | `apache/spark:3.5.7-java17-python3` (`sha256:7897b9a69efa94caccc52579e310a2fe68fb75b88a3d55b97b31568e5e233176`) |
| **Apache Spark** | `3.5.7` |
| **Java Runtime** | OpenJDK `17.0.16+8` (Temurin) |
| **Scala** | `2.12.18` |
| **Python (inside Spark container)** | `3.10.12` |
| **Iceberg Spark Runtime** | `org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.10.0` |
| **Iceberg AWS Bundle** | `org.apache.iceberg:iceberg-aws-bundle:1.10.0` |
| **Spark Kafka Connector** | `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.7` (bundles `kafka-clients:3.4.1`) |
| **Catalog & Storage (Stages 1–2)** | `apache/iceberg-rest-fixture:1.10.0` + `coollabsio/minio:latest` |
| **Kafka Broker (Phase 4)** | `apache/kafka:4.4.0` (untouched) |

---

## 3. Spark, Iceberg & MinIO Configuration

Configured in [spark-defaults.conf](file:///wsl.localhost/Ubuntu-24.04/home/jancy/predictmed/infra/phase5/spark/spark-defaults.conf) and [compose.yaml](file:///wsl.localhost/Ubuntu-24.04/home/jancy/predictmed/infra/phase5/compose.yaml):

- **Execution & Memory (`local[2]`):**
  - `spark.master=local[2]`
  - `spark.driver.memory=1024m`, `spark.executor.memory=1024m`, `spark.sql.shuffle.partitions=4`
  - `spark.jars.ivy=/opt/spark/work-dir/.ivy2` persisted in named volume `predictmed_spark_ivy_cache` (owned by `spark` UID `185`)
- **Iceberg Catalog & MinIO `S3FileIO`:**
  - `spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions`
  - `spark.sql.defaultCatalog=lakehouse`
  - `spark.sql.catalog.lakehouse=org.apache.iceberg.spark.SparkCatalog`
  - `spark.sql.catalog.lakehouse.type=rest`
  - `spark.sql.catalog.lakehouse.uri=http://iceberg-rest:8181`
  - `spark.sql.catalog.lakehouse.warehouse=s3://predictmed-warehouse/`
  - `spark.sql.catalog.lakehouse.io-impl=org.apache.iceberg.aws.s3.S3FileIO`
  - `spark.sql.catalog.lakehouse.s3.endpoint=http://minio:9000`
  - `spark.sql.catalog.lakehouse.s3.path-style-access=true`
- **Credentials:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_REGION` are injected from gitignored `infra/phase5/.env` via Docker environment variables; zero secrets are stored in `spark-defaults.conf` or `compose.yaml`.

---

## 4. Kafka Connectivity & Resource Limits

- **Networking:** `predictmed-spark` attaches to both `phase5_default` (MinIO + Iceberg REST) and the existing external `kafka_default` network, reaching `predictmed-kafka` via `KAFKA_BOOTSTRAP_SERVERS=kafka:29092`.
- **Container Resource Limits (7.6 GiB WSL2 RAM constraint):**
  - `predictmed-spark`: `mem_limit: 2048m`, `cpus: "2.0"`, port `4040:4040`
  - `predictmed-iceberg-rest`: `mem_limit: 512m`, `cpus: "1.0"`, port `8181:8181`
  - `predictmed-minio`: `mem_limit: 512m`, `cpus: "1.0"`, ports `9000-9001`

---

## 5. Verification Results

1. **Container & Runtime Checks:**
   - `predictmed-spark` started cleanly and reported `healthy` (`OpenJDK 17.0.16`, `Spark 3.5.7`, `Scala 2.12.18`).
   - `predictmed-minio`, `predictmed-iceberg-rest`, and `predictmed-kafka` remained running and healthy without interruption.
2. **PySpark → Iceberg REST Catalog → MinIO End-to-End Check:**
   - Created `SparkSession` with `defaultCatalog=lakehouse` (`local[2]`), resolved and cached all 13 Maven JARs into `predictmed_spark_ivy_cache`.
   - Created temporary namespace `lakehouse.stage3_smoke` and table `lakehouse.stage3_smoke.test_events`, inserted 2 synthetic rows (`EGFR` and literal `'NA'`), and read both rows back cleanly.
   - Confirmed `1` Iceberg snapshot and `2` Parquet data files in `test_events.files` (`s3://predictmed-warehouse/stage3_smoke/test_events/data/*.parquet`), plus `.metadata.json` and `.avro` manifest/snapshot files inside MinIO via `mc ls --recursive`.
   - Dropped `lakehouse.stage3_smoke.test_events PURGE` and `lakehouse.stage3_smoke` after verification; confirmed `predictmed-warehouse` returned empty.
3. **Spark → Kafka Connectivity (`kafka:29092`):**
   - Verified `spark.read.format("kafka")` against `lab.results.raw` using exact end offsets (`0:19`, `1:20`, `2:30`) for both `startingOffsets` and `endingOffsets`: confirmed Spark Kafka schema discovery (`key`, `value`, `topic`, `partition`, `offset`, `timestamp`, `timestampType`) with `count() == 0` (zero patient events consumed) and confirmed `kafka-consumer-groups.sh --list` remained identical before and after.

---

## 6. Known Limitations & Next Steps

1. **Spark Batch `startingOffsets` Restriction:** Spark's Kafka batch source rejects `startingOffsets="latest"` (`IllegalArgumentException`); batch connectivity checks or bounded micro-batches must use `"earliest"` or explicit offset JSON maps.
2. **Python Version Skew Between Host `.venv` and Spark Container:** Host `.venv` uses Python `3.12.3`, while `apache/spark:3.5.7-java17-python3` bundles Python `3.10.12` (without `pydantic`/`pandas` preinstalled). In Stage 4+, batch timeline exports can either run via `.venv` into staged JSONL/Parquet for Spark ingestion or install minimal pure-Python dependencies cleanly if PySpark UDFs need them.
3. **Next Step (Stage 4):** Create the Iceberg tables (`clinical_events`, `insurance_events`, `kidney_observations`, `patient_timeline`) and run verified ingestion from the Phase 3 20-patient dataset and incremental Kafka stream (pending approval).

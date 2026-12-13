# PredictMed — Phase 5, Stage 2: Iceberg REST Catalog

## 1. Selected Image & Version Compatibility

- **Image:** `apache/iceberg-rest-fixture:1.10.0` (Digest `sha256:df2e9dd421928b7aab01557678ce8e2bb73064d0e253baebd72adad3439ffc2e`)
- **Runtime:** Java `17.0.16+8-LTS` (`eclipse-jetty 11.0.26`), running as non-root `iceberg:iceberg` (`uid=1000`, `gid=1000`).
- **Compatibility:** Exact Iceberg `1.10.0` release matching the planned Spark `3.5.7` (`org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.10.0` + `org.apache.iceberg:iceberg-aws-bundle:1.10.0`) integration in Stage 3.
- **MinIO Storage Service (Stage 1, retained):** `coollabsio/minio:latest` (`predictmed-minio` on `phase5_default`, bucket `predictmed-warehouse`).

---

## 2. Compose & Environment Configuration

Configured in [compose.yaml](file:///wsl.localhost/Ubuntu-24.04/home/jancy/predictmed/infra/phase5/compose.yaml) alongside `minio` and `minio-init`:

- **Service / Container:** `iceberg-rest` / `predictmed-iceberg-rest`
- **Port:** `8181:8181` (`REST_PORT=8181`)
- **Dependencies:** `minio` (`condition: service_healthy`) and `minio-init` (`condition: service_completed_successfully`)
- **Warehouse & S3A/S3FileIO Config:**
  - `CATALOG_WAREHOUSE=s3://predictmed-warehouse/` (parameterized via `MINIO_WAREHOUSE_BUCKET`)
  - `CATALOG_IO__IMPL=org.apache.iceberg.aws.s3.S3FileIO`
  - `CATALOG_S3_ENDPOINT=http://minio:9000` (internal Docker DNS on `phase5_default`)
  - `CATALOG_S3_PATH__STYLE__ACCESS=true`
  - `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` sourced from gitignored `infra/phase5/.env`
- **Persistent Catalog Backend:**
  - `CATALOG_CATALOG__IMPL=org.apache.iceberg.jdbc.JdbcCatalog`
  - `CATALOG_URI=jdbc:sqlite:/home/iceberg/iceberg_catalog.db`
  - `CATALOG_JDBC_STRICT__MODE=true`
  - `CATALOG_JDBC_USER` & `CATALOG_JDBC_PASSWORD` sourced from gitignored `infra/phase5/.env`
  - Named Docker volume `predictmed_iceberg_catalog_data` mounted at `/home/iceberg` (preserving `iceberg:iceberg` UID 1000 ownership).
- **Resource & Health Settings (7.6 GiB WSL2 RAM constraint):**
  - `mem_limit: 512m`, `cpus: "1.0"`, `JAVA_TOOL_OPTIONS: "-Xmx256m"`
  - Healthcheck: `curl --fail http://localhost:8181/v1/config || exit 1` (`interval: 10s`, `timeout: 5s`, `retries: 5`, `start_period: 15s`)
- **Credential Hygiene:** Template documented in [.env.example](file:///wsl.localhost/Ubuntu-24.04/home/jancy/predictmed/infra/phase5/.env.example); actual secrets remain solely in `infra/phase5/.env` (ignored by `.gitignore`).

---

## 3. Verification Results

1. **Health & Readiness:**
   - `predictmed-iceberg-rest`: `Up (healthy)` on `0.0.0.0:8181->8181/tcp`.
   - `predictmed-minio`: remained `Up (healthy)` without interruption.
   - `predictmed-kafka`: untouched (`infra/kafka/compose.yaml` unmodified).
2. **REST API & S3FileIO End-to-End Smoke Test:**
   - `GET http://localhost:8181/v1/config` -> `200 OK`
   - `POST /v1/namespaces` (`predictmed_test`) -> `200 OK` with location `s3://predictmed-warehouse/predictmed_test`
   - `POST /v1/namespaces/predictmed_test/tables` (`stage2_smoke_test`) -> `200 OK`, writing `s3://predictmed-warehouse/predictmed_test/stage2_smoke_test/metadata/00000-c0cbcb04-6cb5-43c1-8d2d-4468ea8251a2.metadata.json` (`761 B`) directly into MinIO via `S3FileIO` (verified with `mc ls --recursive`).
3. **Persistence Across Restart:**
   - Executed `docker compose -f infra/phase5/compose.yaml restart iceberg-rest`.
   - Verified `GET /v1/namespaces` returned `[['predictmed_test']]` and `GET /v1/namespaces/predictmed_test/tables/stage2_smoke_test` returned the exact `metadata-location` after restart, backed by `/home/iceberg/iceberg_catalog.db` (`20,480 B`) inside volume `predictmed_iceberg_catalog_data`.
   - Cleaned up temporary test table (`DELETE ...?purgeRequested=true` -> `200`) and test namespace (`DELETE` -> `200`).

---

## 4. Known Limitations & Unresolved Issues

1. **Parquet Data Writes Pending Stage 3 (Spark):** The REST catalog creates Iceberg table metadata (`*.metadata.json`) directly in MinIO, while writing actual Parquet data files and executing `MERGE INTO` / SQL queries requires Apache Spark (to be added in Stage 3).
2. **SQLite Concurrency Bound:** `JdbcCatalog` over SQLite is appropriate for single-node local development; if multiple concurrent Spark writers or Airflow tasks write simultaneously in future phases, migrating the catalog JDBC backend to PostgreSQL can be done via `CATALOG_URI` without changing client Spark/REST code.
3. **Network Bridging for Spark + Kafka:** In Stage 3, the Spark service will connect to both `phase5_default` (MinIO + Iceberg REST) and `kafka_default` (`predictmed-kafka` at `kafka:29092`).

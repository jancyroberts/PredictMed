"""Host-side orchestrator for running Phase 5 historical ingestion into Spark/Iceberg."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from predictmed.data.loader import DEFAULT_DATASET_DIR
from predictmed.lakehouse.exporter import export_phase3_to_jsonl


CONTAINER_STAGING_DIR = "/opt/spark/work-dir/staging"
SPARK_INGEST_SCRIPT = "/workspace/src/predictmed/lakehouse/spark_ingest.py"


def run_historical_ingestion(
    *,
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
    spark_container: str = "predictmed-spark",
) -> dict[str, dict[str, int]]:
    """Export Phase 3 records, stage in Spark container, and run Iceberg MERGE ingestion."""
    with tempfile.TemporaryDirectory(prefix="predictmed_stage4b_") as tmpdir:
        exported_counts = export_phase3_to_jsonl(tmpdir, dataset_dir=dataset_dir)

        subprocess.run(
            ["docker", "exec", spark_container, "rm", "-rf", CONTAINER_STAGING_DIR],
            check=True,
        )
        subprocess.run(
            ["docker", "exec", spark_container, "mkdir", "-p", CONTAINER_STAGING_DIR],
            check=True,
        )
        for jsonl_file in sorted(Path(tmpdir).glob("*.jsonl")):
            jsonl_file.chmod(0o644)
            subprocess.run(
                [
                    "docker",
                    "cp",
                    str(jsonl_file),
                    f"{spark_container}:{CONTAINER_STAGING_DIR}/{jsonl_file.name}",
                ],
                check=True,
            )

    try:
        proc = subprocess.run(
            [
                "docker",
                "exec",
                spark_container,
                "/opt/spark/bin/spark-submit",
                SPARK_INGEST_SCRIPT,
                "--input-dir",
                CONTAINER_STAGING_DIR,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        subprocess.run(
            ["docker", "exec", spark_container, "rm", "-rf", CONTAINER_STAGING_DIR],
            check=False,
        )

    ingested_counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("HISTORICAL_INGESTION_COUNTS:"):
            ingested_counts = json.loads(line.split(":", 1)[1])
            break

    if not ingested_counts:
        raise RuntimeError(
            "Spark ingestion finished without reporting HISTORICAL_INGESTION_COUNTS.\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    return {
        "exported": exported_counts,
        "iceberg": ingested_counts,
    }


if __name__ == "__main__":
    result = run_historical_ingestion()
    print(json.dumps(result, indent=2))

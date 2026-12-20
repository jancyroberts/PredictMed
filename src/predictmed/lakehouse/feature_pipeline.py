"""Host-side runner for exporting and persisting patient_lab_features into Iceberg."""

from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from predictmed.data.loader import DEFAULT_DATASET_DIR
from predictmed.lakehouse.exporter import export_patient_lab_features_to_jsonl


CONTAINER_FEATURE_STAGING = "/opt/spark/work-dir/feature_staging"
FEATURE_SPARK_SCRIPT = "/workspace/src/predictmed/lakehouse/feature_spark_ingest.py"


def run_feature_store_ingestion(
    *,
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
    lookback_days: int = 365,
    computed_at: datetime | None = None,
    spark_container: str = "predictmed-spark",
) -> dict[str, int]:
    """Export point-in-time lab features and MERGE into lakehouse.predictmed.patient_lab_features."""
    with tempfile.TemporaryDirectory(prefix="predictmed_features_") as tmpdir:
        jsonl_path = Path(tmpdir) / "patient_lab_features.jsonl"
        exported_count = export_patient_lab_features_to_jsonl(
            jsonl_path,
            dataset_dir=dataset_dir,
            lookback_days=lookback_days,
            computed_at=computed_at,
        )
        jsonl_path.chmod(0o644)

        subprocess.run(
            ["docker", "exec", spark_container, "rm", "-rf", CONTAINER_FEATURE_STAGING],
            check=True,
        )
        subprocess.run(
            ["docker", "exec", spark_container, "mkdir", "-p", CONTAINER_FEATURE_STAGING],
            check=True,
        )
        container_file = f"{CONTAINER_FEATURE_STAGING}/patient_lab_features.jsonl"
        subprocess.run(
            ["docker", "cp", str(jsonl_path), f"{spark_container}:{container_file}"],
            check=True,
        )

    try:
        proc = subprocess.run(
            [
                "docker",
                "exec",
                spark_container,
                "/opt/spark/bin/spark-submit",
                FEATURE_SPARK_SCRIPT,
                "--input-file",
                container_file,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        subprocess.run(
            ["docker", "exec", spark_container, "rm", "-rf", CONTAINER_FEATURE_STAGING],
            check=False,
        )

    ingested: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("FEATURE_STORE_INGESTION_COUNT:"):
            ingested = json.loads(line.split(":", 1)[1])
            break

    if not ingested:
        raise RuntimeError(
            "Feature store Spark ingestion finished without reporting count.\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )

    return {
        "exported": exported_count,
        "iceberg": ingested["patient_lab_features"],
    }


if __name__ == "__main__":
    result = run_feature_store_ingestion()
    print(json.dumps(result, indent=2))

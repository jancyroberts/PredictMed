"""Host-side runner for v1.1 canonical and feature-store Spark/Iceberg ingestion."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any


CONTAINER_V1_1_STAGING = "/opt/spark/work-dir/v1_1_staging"
V1_1_SPARK_INGEST_SCRIPT = "/workspace/src/predictmed/lakehouse/v1_1_spark_ingest.py"
DEFAULT_LOCAL_V1_1_ROOT = Path(
    "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
)
DEFAULT_LOCAL_V1_1_FEATURES_JSONL = Path(
    "data/processed/v1.1/independent_features/patient_lab_features_v1_1.jsonl"
)


def _exec_spark_ingest(
    spark_container: str,
    args: list[str],
) -> dict[str, Any]:
    cmd = [
        "docker",
        "exec",
        spark_container,
        "/opt/spark/bin/spark-submit",
        V1_1_SPARK_INGEST_SCRIPT,
        *args,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"v1.1 Spark ingestion failed (exit {exc.returncode}).\n"
            f"STDOUT:\n{exc.stdout}\nSTDERR:\n{exc.stderr}"
        ) from exc

    for line in proc.stdout.splitlines():
        if line.startswith("V1_1_ICEBERG_INGEST_RESULT:"):
            return json.loads(line.split(":", 1)[1])

    raise RuntimeError(
        "v1.1 Spark ingestion finished without reporting V1_1_ICEBERG_INGEST_RESULT.\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )


def run_v1_1_iceberg_ingestion(
    *,
    spark_container: str = "predictmed-spark",
    dataset_root: str | Path = DEFAULT_LOCAL_V1_1_ROOT,
    features_jsonl: str | Path = DEFAULT_LOCAL_V1_1_FEATURES_JSONL,
    skip_canonical: bool = False,
    skip_features: bool = False,
    feature_chunk_lines: int = 10_000,
) -> dict[str, Any]:
    """Stage v1.1 CSVs/JSONL inside predictmed-spark and run Iceberg ingestion."""
    root = Path(dataset_root)
    feat_path = Path(features_jsonl)
    container_dataset_dir = f"{CONTAINER_V1_1_STAGING}/dataset"
    container_feat_dir = f"{CONTAINER_V1_1_STAGING}/feature_parts"

    subprocess.run(["docker", "exec", spark_container, "rm", "-rf", CONTAINER_V1_1_STAGING], check=True)
    subprocess.run(
        ["docker", "exec", spark_container, "mkdir", "-p", container_dataset_dir, container_feat_dir],
        check=True,
    )

    combined: dict[str, Any] = {}
    try:
        if not skip_canonical:
            subprocess.run(
                ["docker", "cp", str(root / "Hospital"), f"{spark_container}:{container_dataset_dir}/Hospital"],
                check=True,
            )
            subprocess.run(
                ["docker", "cp", str(root / "Insurance"), f"{spark_container}:{container_dataset_dir}/Insurance"],
                check=True,
            )
            res = _exec_spark_ingest(
                spark_container,
                ["--dataset-root", container_dataset_dir, "--skip-features"],
            )
            combined.update(res)

        if not skip_features:
            with tempfile.TemporaryDirectory(prefix="predictmed_v1_1_feat_") as tmpdir:
                tmp = Path(tmpdir)
                part_idx = 0
                line_idx = 0
                out_f = None
                part_paths: list[Path] = []
                with feat_path.open("r", encoding="utf-8") as src_f:
                    for line in src_f:
                        if line_idx % feature_chunk_lines == 0:
                            if out_f is not None:
                                out_f.close()
                            p = tmp / f"part_{part_idx:03d}.jsonl"
                            part_paths.append(p)
                            out_f = p.open("w", encoding="utf-8")
                            part_idx += 1
                        assert out_f is not None
                        out_f.write(line)
                        line_idx += 1
                if out_f is not None:
                    out_f.close()

                for p in part_paths:
                    p.chmod(0o644)
                    c_part = f"{container_feat_dir}/{p.name}"
                    subprocess.run(
                        ["docker", "cp", str(p), f"{spark_container}:{c_part}"],
                        check=True,
                    )
                    res = _exec_spark_ingest(
                        spark_container,
                        ["--features-jsonl", c_part, "--skip-canonical"],
                    )
                    subprocess.run(
                        ["docker", "exec", spark_container, "rm", "-f", c_part],
                        check=False,
                    )
                    combined.update(res)
    finally:
        subprocess.run(
            ["docker", "exec", spark_container, "rm", "-rf", CONTAINER_V1_1_STAGING],
            check=False,
        )

    return combined


if __name__ == "__main__":
    print(json.dumps(run_v1_1_iceberg_ingestion(), indent=2))

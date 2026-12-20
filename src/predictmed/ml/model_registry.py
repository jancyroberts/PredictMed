"""Versioned, checksum-verified model manifest builder and thread-safe registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any

import joblib

from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.evaluation import EXPECTED_TEST_SHA256, sha256_file
from predictmed.ml.prediction_schema import (
    CLINICAL_VALIDATION_STATUS,
    DEPLOYMENT_STATUS,
    STATUS_SYNTHETIC_ONLY,
)
from predictmed.ml.training import DEFAULT_MODELS_DIR

DEFAULT_MODEL_MANIFEST_PATH = Path("docs/module11/MODULE_11_MODEL_MANIFEST.json")
MODEL_VERSION = "module11-v1.1.0"
TRAINING_DATASET_VERSION = "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"


class ModelRegistryError(RuntimeError):
    """Raised when a frozen model artifact or manifest is missing or corrupted."""


def compute_feature_manifest_sha256() -> str:
    payload = json.dumps(list(MODEL_FEATURES), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_model_manifest(
    *,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    manifest_out_path: Path | str | None = DEFAULT_MODEL_MANIFEST_PATH,
    horizons: tuple[int, ...] = (90, 180),
) -> dict[str, Any]:
    """Build and optionally write the canonical Module 11 packaged model manifest."""
    m_root = Path(models_dir)
    models_meta: dict[str, Any] = {}

    for h in horizons:
        hk = f"{h}d"
        h_dir = m_root / f"horizon_{h}d"
        train_cfg_p = h_dir / "training_config.json"
        cal_cfg_p = h_dir / "calibration_config.json"
        thresh_p = h_dir / "thresholds.json"
        for p in (train_cfg_p, cal_cfg_p, thresh_p):
            if not p.exists():
                raise ModelRegistryError(f"Missing configuration artifact: {p}")

        cal_cfg = json.loads(cal_cfg_p.read_text(encoding="utf-8"))
        thresh_cfg = json.loads(thresh_p.read_text(encoding="utf-8"))
        selected_model = str(cal_cfg["selected_final_model"])
        cal_method = str(cal_cfg["selected_calibration_per_model"][selected_model])

        cal_art_p = h_dir / f"calibrated_{selected_model}.joblib"
        base_art_p = h_dir / f"{selected_model}.joblib"
        for p in (cal_art_p, base_art_p):
            if not p.exists():
                raise ModelRegistryError(f"Missing model artifact: {p}")

        m_thresh = thresh_cfg[selected_model]
        models_meta[hk] = {
            "model_name": f"predictmed_ckd_deterioration_{hk}_{selected_model}_{cal_method}",
            "model_version": MODEL_VERSION,
            "prediction_horizon_days": h,
            "algorithm": "XGBoost" if selected_model == "xgboost" else selected_model,
            "selected_model_key": selected_model,
            "calibration_method": cal_method,
            "model_artifact_path": str(cal_art_p),
            "model_artifact_sha256": sha256_file(cal_art_p),
            "base_model_artifact_path": str(base_art_p),
            "base_model_artifact_sha256": sha256_file(base_art_p),
            "training_config_path": str(train_cfg_p),
            "training_config_sha256": sha256_file(train_cfg_p),
            "calibration_config_path": str(cal_cfg_p),
            "calibration_config_sha256": sha256_file(cal_cfg_p),
            "thresholds_config_path": str(thresh_p),
            "thresholds_config_sha256": sha256_file(thresh_p),
            "feature_count": len(MODEL_FEATURES),
            "selected_thresholds": {
                "default_0_50": 0.5,
                "max_f1": float(m_thresh["max_f1"]["threshold"]),
                "high_sensitivity_screening": float(m_thresh["high_sensitivity_screening"]["threshold"]),
            },
            "locked_test_parquet_sha256_ref": EXPECTED_TEST_SHA256.get(h),
        }

    manifest: dict[str, Any] = {
        "manifest_version": "1.0.0",
        "model_version": MODEL_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
        "training_dataset_version": TRAINING_DATASET_VERSION,
        "status": STATUS_SYNTHETIC_ONLY,
        "clinical_validation_status": CLINICAL_VALIDATION_STATUS,
        "deployment_status": DEPLOYMENT_STATUS,
        "feature_count": len(MODEL_FEATURES),
        "feature_names": list(MODEL_FEATURES),
        "feature_manifest_sha256": compute_feature_manifest_sha256(),
        "evaluation_report_references": {
            "step1_dataset_verification": "docs/MODULE_11_STEP_1_DATASET_VERIFICATION.json",
            "step2_training_metrics": "docs/MODULE_11_STEP_2_TRAINING_METRICS.json",
            "step3_calibration_metrics": "docs/MODULE_11_STEP_3_CALIBRATION_METRICS.json",
            "step4_final_test_metrics": "docs/MODULE_11_STEP_4_FINAL_TEST_METRICS.json",
            "step5_comprehensive_comparison": "docs/module11/MODULE_11_STEP_5_COMPREHENSIVE_MODEL_COMPARISON.md",
            "step5_final_selection": "docs/module11/MODULE_11_STEP_5_FINAL_MODEL_SELECTION.json",
        },
        "models": models_meta,
    }
    if manifest_out_path is not None:
        out_p = Path(manifest_out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


@dataclass(slots=True)
class LoadedHorizonBundle:
    """Thread-safe container holding one frozen calibrated model + threshold config."""

    horizon_days: int
    metadata: dict[str, Any]
    pipeline: Any
    screening_threshold: float
    max_f1_threshold: float
    default_threshold: float


class ModelRegistry:
    """Thread-safe, lazy-caching registry that strictly validates checksums before serving."""

    def __init__(
        self,
        *,
        models_dir: Path | str = DEFAULT_MODELS_DIR,
        manifest_path: Path | str = DEFAULT_MODEL_MANIFEST_PATH,
    ) -> None:
        self._models_dir = Path(models_dir)
        self._manifest_path = Path(manifest_path)
        self._lock = threading.Lock()
        self._manifest: dict[str, Any] | None = None
        self._bundles: dict[int, LoadedHorizonBundle] = {}
        self._cold_load_ms: float | None = None

    @property
    def cold_load_ms(self) -> float | None:
        return self._cold_load_ms

    def _load_and_verify_manifest(self) -> dict[str, Any]:
        if not self._manifest_path.exists():
            raise ModelRegistryError(f"Model manifest missing: {self._manifest_path}")
        manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))
        if manifest.get("feature_manifest_sha256") != compute_feature_manifest_sha256():
            raise ModelRegistryError("Feature manifest checksum mismatch against MODEL_FEATURES")
        if list(manifest.get("feature_names", [])) != list(MODEL_FEATURES):
            raise ModelRegistryError("Feature names mismatch against MODEL_FEATURES")
        return manifest

    def ensure_loaded(self) -> dict[int, LoadedHorizonBundle]:
        if len(self._bundles) == 2 and self._manifest is not None:
            return self._bundles

        with self._lock:
            if len(self._bundles) == 2 and self._manifest is not None:
                return self._bundles

            t0 = time.perf_counter()
            manifest = self._load_and_verify_manifest()
            loaded: dict[int, LoadedHorizonBundle] = {}

            for h in (90, 180):
                hk = f"{h}d"
                meta = manifest["models"].get(hk)
                if not meta:
                    raise ModelRegistryError(f"Missing horizon {hk} in model manifest")

                # Verify artifact & threshold checksums strictly inside self._models_dir (never silently substitute!)
                horizon_dir = self._models_dir / f"horizon_{h}d"
                art_path = horizon_dir / Path(meta["model_artifact_path"]).name
                thresh_path = horizon_dir / Path(meta["thresholds_config_path"]).name
                cal_cfg_path = horizon_dir / Path(meta["calibration_config_path"]).name
                for p in (art_path, thresh_path, cal_cfg_path):
                    if not p.exists():
                        raise ModelRegistryError(f"Required model artifact missing: {p}")

                if sha256_file(art_path) != meta["model_artifact_sha256"]:
                    raise ModelRegistryError(f"Corrupted model artifact SHA-256 mismatch for {art_path}")
                if sha256_file(thresh_path) != meta["thresholds_config_sha256"]:
                    raise ModelRegistryError(f"Thresholds SHA-256 mismatch for {thresh_path}")
                if sha256_file(cal_cfg_path) != meta["calibration_config_sha256"]:
                    raise ModelRegistryError(f"Calibration config SHA-256 mismatch for {cal_cfg_path}")

                try:
                    pipeline = joblib.load(art_path)
                except Exception as exc:
                    raise ModelRegistryError(f"Failed to load frozen model artifact {art_path}: {exc}") from exc

                if not hasattr(pipeline, "predict_proba"):
                    raise ModelRegistryError(f"Loaded artifact {art_path} lacks predict_proba()")

                thresh_json = json.loads(thresh_path.read_text(encoding="utf-8"))
                m_key = str(meta["selected_model_key"])
                loaded[h] = LoadedHorizonBundle(
                    horizon_days=h,
                    metadata=meta,
                    pipeline=pipeline,
                    screening_threshold=float(thresh_json[m_key]["high_sensitivity_screening"]["threshold"]),
                    max_f1_threshold=float(thresh_json[m_key]["max_f1"]["threshold"]),
                    default_threshold=0.5,
                )

            self._manifest = manifest
            self._bundles = loaded
            self._cold_load_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            return self._bundles

    def get_manifest(self) -> dict[str, Any]:
        self.ensure_loaded()
        assert self._manifest is not None
        return self._manifest

    def get_bundle(self, horizon_days: int) -> LoadedHorizonBundle:
        bundles = self.ensure_loaded()
        if horizon_days not in bundles:
            raise ModelRegistryError(f"Horizon {horizon_days}d is not available in registry")
        return bundles[horizon_days]


if __name__ == "__main__":
    manifest = build_model_manifest()
    print(json.dumps({"model_version": manifest["model_version"], "feature_count": manifest["feature_count"], "models": {k: v["model_artifact_sha256"] for k, v in manifest["models"].items()}}, indent=2))

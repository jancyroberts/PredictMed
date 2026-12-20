"""Integrity-verified model manifest and thread-safe registry for Module 13 forecasting."""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib

from predictmed.forecasting.config import (
    DEFAULT_FORECASTING_OUT_DIR,
    FORECASTING_MODEL_FEATURES,
    SUPPORTED_HORIZONS,
)
from predictmed.forecasting.quality import sha256_file
from predictmed.forecasting.schemas import (
    CLINICAL_APPROVAL_STATUS,
    CLINICAL_VALIDATION_STATUS,
    DATASET_VERSION,
    FORECAST_MODEL_VERSION,
    FORECAST_SCHEMA_VERSION,
    STATUS_SYNTHETIC_ONLY,
)
from predictmed.forecasting.train_advanced import DEFAULT_M13_ADVANCED_MODELS_DIR


DEFAULT_FORECAST_MODELS_STEP5_DIR = Path("models/module13/step5_final_evaluation")
DEFAULT_FORECAST_PACKAGING_DIR = Path("models/module13/step6_packaging")
DEFAULT_FORECAST_MANIFEST_PATH = DEFAULT_FORECAST_PACKAGING_DIR / "MODULE_13_FORECAST_MODEL_MANIFEST.json"


class ForecastRegistryError(RuntimeError):
    """Raised when a packaged Module 13 artifact or manifest is missing or corrupted."""


def compute_forecast_feature_manifest_sha256() -> str:
    payload = json.dumps(list(FORECASTING_MODEL_FEATURES), separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_forecast_model_manifest(
    *,
    advanced_models_dir: Path | str = DEFAULT_M13_ADVANCED_MODELS_DIR,
    final_eval_dir: Path | str = DEFAULT_FORECAST_MODELS_STEP5_DIR,
    forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
    manifest_out_path: Path | str | None = DEFAULT_FORECAST_MANIFEST_PATH,
    horizons: tuple[int, ...] = SUPPORTED_HORIZONS,
) -> dict[str, Any]:
    """Assemble and verify the canonical Module 13 packaged forecasting model manifest."""
    adv_root = Path(advanced_models_dir)
    ev_root = Path(final_eval_dir)
    data_root = Path(forecasting_dir)

    split_man_path = data_root / "patient_split_manifest.json"
    split_man = (
        json.loads(split_man_path.read_text(encoding="utf-8"))
        if split_man_path.exists()
        else {}
    )

    models_entry: dict[str, Any] = {}
    for h in horizons:
        hk = f"{h}d"
        h_adv = adv_root / f"horizon_{hk}"
        h_ev = ev_root / f"horizon_{hk}"

        model_art = h_adv / "hist_gradient_boosting.joblib"
        adv_meta_p = h_adv / "model_metadata.json"
        adv_val_p = h_adv / "validation_evaluation_report.json"
        feat_man_p = h_adv / "feature_manifest.json"
        cal_p = h_ev / "conformal_calibrator.json"
        ev_meta_p = h_ev / "evaluation_metadata.json"
        ev_rep_p = h_ev / "locked_test_evaluation_report.json"

        for req in (model_art, adv_meta_p, adv_val_p, feat_man_p, cal_p, ev_meta_p, ev_rep_p):
            if not req.exists():
                raise ForecastRegistryError(f"Missing required Module 13 artifact: {req}")

        adv_meta = json.loads(adv_meta_p.read_text(encoding="utf-8"))
        feat_man = json.loads(feat_man_p.read_text(encoding="utf-8"))
        ev_meta = json.loads(ev_meta_p.read_text(encoding="utf-8"))

        if adv_meta.get("selected_model") != "hist_gradient_boosting":
            raise ForecastRegistryError(
                f"Expected selected_model='hist_gradient_boosting' in {adv_meta_p}"
            )
        if feat_man.get("feature_count") != 67 or tuple(feat_man.get("features", [])) != FORECASTING_MODEL_FEATURES:
            raise ForecastRegistryError(f"Feature manifest contract mismatch in {feat_man_p}")

        model_sha = sha256_file(model_art)
        if model_sha != ev_meta.get("frozen_model_artifact_sha256"):
            raise ForecastRegistryError(
                f"Model SHA mismatch between {model_art} and {ev_meta_p}"
            )

        models_entry[hk] = {
            "model_name": f"predictmed_egfr_forecast_{hk}_hist_gradient_boosting",
            "model_version": FORECAST_MODEL_VERSION,
            "inference_schema_version": FORECAST_SCHEMA_VERSION,
            "horizon_days": h,
            "horizon_role": "PRIMARY" if h == 180 else "SECONDARY",
            "model_family": "HistGradientBoostingRegressor",
            "inference_mode": "residual_delta",
            "clip_bounds": [1.0, 150.0],
            "model_artifact_path": str(model_art).replace("\\", "/"),
            "model_artifact_sha256": model_sha,
            "feature_manifest_path": str(feat_man_p).replace("\\", "/"),
            "feature_manifest_sha256": sha256_file(feat_man_p),
            "calibrator_artifact_path": str(cal_p).replace("\\", "/"),
            "calibrator_artifact_sha256": sha256_file(cal_p),
            "training_validation_report_ref": str(adv_val_p).replace("\\", "/"),
            "locked_test_evaluation_report_ref": str(ev_rep_p).replace("\\", "/"),
            "evaluation_metadata_path": str(ev_meta_p).replace("\\", "/"),
            "locked_test_parquet_sha256_ref": (
                split_man.get("artifact_sha256", {}).get(f"horizon_{hk}/test.parquet")
            ),
            "feature_count": len(FORECASTING_MODEL_FEATURES),
            "dataset_version": DATASET_VERSION,
            "status": STATUS_SYNTHETIC_ONLY,
            "clinical_validation_status": CLINICAL_VALIDATION_STATUS,
            "clinical_approval_status": CLINICAL_APPROVAL_STATUS,
        }

    manifest: dict[str, Any] = {
        "manifest_version": "1.0.0",
        "inference_schema_version": FORECAST_SCHEMA_VERSION,
        "model_version": FORECAST_MODEL_VERSION,
        "dataset_version": DATASET_VERSION,
        "created_at": datetime.now(UTC).isoformat(),
        "feature_count": len(FORECASTING_MODEL_FEATURES),
        "feature_names": list(FORECASTING_MODEL_FEATURES),
        "feature_list_sha256": compute_forecast_feature_manifest_sha256(),
        "status": STATUS_SYNTHETIC_ONLY,
        "clinical_validation_status": CLINICAL_VALIDATION_STATUS,
        "clinical_approval_status": CLINICAL_APPROVAL_STATUS,
        "models": models_entry,
    }

    if manifest_out_path is not None:
        out_p = Path(manifest_out_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return manifest


@dataclass(frozen=True)
class LoadedForecastBundle:
    """Integrity-verified model + conformal calibrator bundle for one horizon."""

    horizon_days: int
    model: Any
    calibrator: dict[str, Any]
    metadata: dict[str, Any]


class ForecastModelRegistry:
    """Thread-safe lazy loader verifying SHA-256 checksums before loading artifacts."""

    def __init__(
        self,
        manifest_path: Path | str = DEFAULT_FORECAST_MANIFEST_PATH,
        *,
        project_root: Path | str = Path("."),
    ) -> None:
        self._manifest_path = Path(manifest_path)
        self._project_root = Path(project_root)
        self._lock = threading.Lock()
        self._bundles: dict[int, LoadedForecastBundle] | None = None
        self._manifest: dict[str, Any] | None = None

    def get_manifest(self) -> dict[str, Any]:
        self.ensure_loaded()
        assert self._manifest is not None
        return self._manifest

    def ensure_loaded(self) -> dict[int, LoadedForecastBundle]:
        if self._bundles is not None:
            return self._bundles

        with self._lock:
            if self._bundles is not None:
                return self._bundles

            if not self._manifest_path.exists():
                raise ForecastRegistryError(
                    f"Missing Module 13 forecast manifest: {self._manifest_path}"
                )
            manifest = json.loads(self._manifest_path.read_text(encoding="utf-8"))

            if manifest.get("feature_list_sha256") != compute_forecast_feature_manifest_sha256():
                raise ForecastRegistryError(
                    "Forecast feature list SHA-256 mismatch against FORECASTING_MODEL_FEATURES"
                )

            bundles: dict[int, LoadedForecastBundle] = {}
            for _, entry in manifest.get("models", {}).items():
                h = int(entry["horizon_days"])
                model_p = self._project_root / entry["model_artifact_path"]
                feat_p = self._project_root / entry["feature_manifest_path"]
                cal_p = self._project_root / entry["calibrator_artifact_path"]

                for p, exp_key in (
                    (model_p, "model_artifact_sha256"),
                    (feat_p, "feature_manifest_sha256"),
                    (cal_p, "calibrator_artifact_sha256"),
                ):
                    if not p.exists():
                        raise ForecastRegistryError(f"Missing packaged artifact: {p}")
                    actual = sha256_file(p)
                    if actual != entry[exp_key]:
                        raise ForecastRegistryError(
                            f"Artifact SHA-256 verification failed for {p}: "
                            f"expected={entry[exp_key]}, actual={actual}"
                        )

                model = joblib.load(model_p)
                if getattr(model, "target_mode", None) != "residual_delta":
                    raise ForecastRegistryError(
                        f"Expected residual_delta estimator for horizon {h}d, got {getattr(model, 'target_mode', None)!r}"
                    )
                calibrator = json.loads(cal_p.read_text(encoding="utf-8"))
                bundles[h] = LoadedForecastBundle(
                    horizon_days=h,
                    model=model,
                    calibrator=calibrator,
                    metadata=entry,
                )

            self._manifest = manifest
            self._bundles = bundles
            return self._bundles

    def get_bundle(self, horizon_days: int) -> LoadedForecastBundle:
        bundles = self.ensure_loaded()
        if horizon_days not in bundles:
            raise ForecastRegistryError(f"Unsupported forecast horizon {horizon_days}d")
        return bundles[horizon_days]

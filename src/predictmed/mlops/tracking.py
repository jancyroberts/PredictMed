"""Reusable, failure-resilient MLflow live experiment tracking helper for PredictMed.

Designed so future training and evaluation executions can record parameters, CV fold/trial
metrics, validation metrics, reports, and run-scoped model artifacts without ever blocking
offline workflows or mutating frozen production/backfilled Model Registry entries.
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator, Mapping
from urllib.parse import urlparse
import socket

logger = logging.getLogger(__name__)

PROVENANCE_LIVE_TRAINING = "live_training_run"
PROVENANCE_LIVE_EVALUATION = "live_evaluation_run"
PROVENANCE_FEATURE_SELECTION = "autonomous_feature_selection_run"
GOVERNANCE_SYNTHETIC_ONLY = "synthetic_data_validation_only"
VALID_LIVE_PROVENANCE: frozenset[str] = frozenset(
    {
        PROVENANCE_LIVE_TRAINING,
        PROVENANCE_LIVE_EVALUATION,
        PROVENANCE_FEATURE_SELECTION,
    }
)

_LOCKED_TEST_METRIC_PREFIXES: tuple[str, ...] = ("locked_test.", "test.")


def _env_truthy(val: str | None) -> bool | None:
    if val is None:
        return None
    norm = val.strip().lower()
    if norm in {"1", "true", "yes", "on", "enabled"}:
        return True
    if norm in {"0", "false", "no", "off", "disabled"}:
        return False
    return None


def resolve_tracking_config(
    *,
    enabled: bool | None = None,
    tracking_uri: str | None = None,
    connect_timeout_seconds: float = 2.0,
) -> tuple[bool, str | None]:
    """Determine whether live MLflow tracking should activate and which URI to target.

    Precedence:
    1. Explicit ``enabled=False`` always disables tracking.
    2. Explicit ``enabled=True`` enables tracking using ``tracking_uri``, ``MLFLOW_TRACKING_URI``,
       or ``http://127.0.0.1:5000``.
    3. When ``enabled is None``, ``PREDICTMED_MLFLOW_ENABLED`` or an explicit
       ``tracking_uri`` / ``MLFLOW_TRACKING_URI`` env var activates tracking; otherwise it stays
       off so unit tests and offline pipelines remain zero-side-effect.
    """
    env_flag = _env_truthy(os.environ.get("PREDICTMED_MLFLOW_ENABLED"))
    env_uri = os.environ.get("MLFLOW_TRACKING_URI")

    if enabled is False or (enabled is None and env_flag is False):
        return False, None

    chosen_uri = tracking_uri or env_uri
    if enabled is True or env_flag is True:
        return True, chosen_uri or "http://127.0.0.1:5000"
    if chosen_uri:
        return True, chosen_uri
    return False, None


def _is_http_endpoint_reachable(uri: str, timeout_seconds: float = 2.0) -> bool:
    """Fast TCP probe for http(s) tracking servers so unavailable hosts fail open in ~2s."""
    parsed = urlparse(uri)
    if parsed.scheme not in {"http", "https"}:
        return True
    host = parsed.hostname
    if not host:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return True
    except OSError:
        return False


def build_live_run_tags(
    *,
    provenance_origin: str,
    predictmed_module: str,
    horizon_days: int,
    model_version: str,
    feature_contract_count: int,
    feature_contract_sha256: str | None = None,
    dataset_version: str = "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1",
    extra_tags: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """Construct standardized provenance and feature-contract tags for live MLflow runs."""
    if provenance_origin not in VALID_LIVE_PROVENANCE:
        raise ValueError(
            f"provenance_origin must be one of {sorted(VALID_LIVE_PROVENANCE)}, got {provenance_origin!r}"
        )
    tags: dict[str, str] = {
        "provenance_origin": provenance_origin,
        "artifact_origin": "live_pipeline_output",
        "mlflow_live_tracked": "true",
        "governance_status": GOVERNANCE_SYNTHETIC_ONLY,
        "clinical_validation": "NOT_CLINICALLY_VALIDATED",
        "approved_for_clinical_use": "false",
        "predictmed_module": str(predictmed_module),
        "horizon_days": str(int(horizon_days)),
        "predictmed_model_version": str(model_version),
        "feature_contract_count": str(int(feature_contract_count)),
        "dataset_version": str(dataset_version),
        "logged_at_utc": datetime.now(UTC).isoformat(),
    }
    if feature_contract_sha256:
        tags["feature_contract_sha256"] = str(feature_contract_sha256)
    if extra_tags:
        for k, v in extra_tags.items():
            if v is not None:
                tags[str(k)] = str(v)
    return tags


def validate_metric_names(
    metrics: Mapping[str, Any],
    *,
    allow_locked_test: bool,
) -> dict[str, float]:
    """Filter finite numeric metrics and forbid logging locked test metrics in tuning runs."""
    clean: dict[str, float] = {}
    for key, raw_val in metrics.items():
        name = str(key)
        if not allow_locked_test and name.startswith(_LOCKED_TEST_METRIC_PREFIXES):
            raise ValueError(
                f"Metric {name!r} is forbidden during training/tuning/selection runs "
                "(set allow_locked_test=True only inside dedicated locked test evaluation)."
            )
        if raw_val is None or isinstance(raw_val, bool):
            continue
        try:
            fval = float(raw_val)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fval):
            clean[name] = fval
    return clean


def _coerce_params(params: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in params.items():
        if v is None:
            continue
        if isinstance(v, (dict, list, tuple)):
            text = json.dumps(v, separators=(",", ":"))
        else:
            text = str(v)
        if len(text) > 500:
            text = text[:497] + "..."
        out[str(k)] = text
    return out


@dataclass
class TrackingRunHandle:
    """Handle returned by ``MlflowTracker.start_run`` (active or graceful no-op)."""

    tracker: "MlflowTracker"
    active: bool
    experiment_id: str | None = None
    run_id: str | None = None
    allow_locked_test: bool = False
    warnings: list[str] = field(default_factory=list)

    def log_params(self, params: Mapping[str, Any]) -> None:
        if not self.active or not params:
            return
        self.tracker._safe_call("log_params", self.tracker._mlflow.log_params, _coerce_params(params))

    def log_metrics(
        self,
        metrics: Mapping[str, Any],
        *,
        step: int | None = None,
        allow_locked_test: bool | None = None,
    ) -> None:
        allowed = self.allow_locked_test if allow_locked_test is None else allow_locked_test
        cleaned = validate_metric_names(metrics, allow_locked_test=allowed)
        if not self.active or not cleaned:
            return
        self.tracker._safe_call(
            "log_metrics",
            self.tracker._mlflow.log_metrics,
            cleaned,
            step=step,
        )

    def set_tags(self, tags: Mapping[str, Any]) -> None:
        if not self.active or not tags:
            return
        str_tags = {str(k): str(v) for k, v in tags.items() if v is not None}
        if str_tags:
            self.tracker._safe_call("set_tags", self.tracker._mlflow.set_tags, str_tags)

    def log_artifact(self, local_path: Path | str, artifact_path: str | None = None) -> None:
        if not self.active:
            return
        p = Path(local_path)
        if not p.exists():
            return
        self.tracker._safe_call(
            "log_artifact",
            self.tracker._mlflow.log_artifact,
            str(p),
            artifact_path=artifact_path,
        )

    def log_dict_artifact(
        self,
        payload: Any,
        filename: str,
        artifact_path: str | None = None,
    ) -> None:
        if not self.active:
            return
        with tempfile.TemporaryDirectory(prefix="predictmed_mlflow_art_") as tmpdir:
            dest = Path(tmpdir) / filename
            dest.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            self.log_artifact(dest, artifact_path=artifact_path)


class MlflowTracker:
    """Thread-independent, graceful-fallback MLflow experiment tracker."""

    def __init__(
        self,
        *,
        enabled: bool | None = None,
        tracking_uri: str | None = None,
        connect_timeout_seconds: float = 2.0,
    ) -> None:
        should_enable, resolved_uri = resolve_tracking_config(
            enabled=enabled,
            tracking_uri=tracking_uri,
            connect_timeout_seconds=connect_timeout_seconds,
        )
        self.requested_enabled = should_enable
        self.tracking_uri = resolved_uri
        self.connect_timeout_seconds = connect_timeout_seconds
        self.available = False
        self.degraded_reason: str | None = None
        self._mlflow: Any = None
        self._client: Any = None

        if not should_enable or not resolved_uri:
            return

        if not _is_http_endpoint_reachable(resolved_uri, timeout_seconds=connect_timeout_seconds):
            self.degraded_reason = f"Tracking server unreachable at {resolved_uri}"
            logger.warning("MLflow degraded to no-op: %s", self.degraded_reason)
            return

        try:
            import mlflow
            from mlflow.tracking import MlflowClient

            mlflow.set_tracking_uri(resolved_uri)
            self._mlflow = mlflow
            self._client = MlflowClient(tracking_uri=resolved_uri)
            self.available = True
        except Exception as exc:  # pragma: no cover - defensive fallback
            self.degraded_reason = f"MLflow client initialization failed: {exc}"
            logger.warning("MLflow degraded to no-op: %s", self.degraded_reason)

    def _safe_call(self, op_name: str, fn: Any, *args: Any, **kwargs: Any) -> Any:
        if not self.available:
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            self.degraded_reason = f"{op_name} failed: {exc}"
            logger.warning("MLflow operation degraded (%s): %s", op_name, exc)
            return None

    def ensure_experiment(
        self,
        experiment_name: str,
        *,
        tags: Mapping[str, Any] | None = None,
    ) -> str | None:
        if not self.available or self._client is None:
            return None
        try:
            existing = self._client.get_experiment_by_name(experiment_name)
            if existing is not None:
                if existing.lifecycle_stage != "active":
                    self._client.restore_experiment(existing.experiment_id)
                if tags:
                    for k, v in tags.items():
                        if v is not None:
                            self._client.set_experiment_tag(existing.experiment_id, str(k), str(v))
                return existing.experiment_id
            str_tags = {str(k): str(v) for k, v in (tags or {}).items() if v is not None}
            return self._client.create_experiment(name=experiment_name, tags=str_tags)
        except Exception as exc:
            self.degraded_reason = f"ensure_experiment failed: {exc}"
            logger.warning("MLflow ensure_experiment degraded: %s", exc)
            return None

    @contextmanager
    def start_run(
        self,
        *,
        experiment_name: str,
        run_name: str,
        tags: Mapping[str, Any] | None = None,
        nested: bool = False,
        allow_locked_test: bool = False,
        experiment_tags: Mapping[str, Any] | None = None,
    ) -> Iterator[TrackingRunHandle]:
        """Start an MLflow run (or parent/nested run), degrading to no-op on outage."""
        if not self.available or self._mlflow is None:
            yield TrackingRunHandle(
                tracker=self,
                active=False,
                allow_locked_test=allow_locked_test,
            )
            return

        exp_id = self.ensure_experiment(experiment_name, tags=experiment_tags)
        if exp_id is None:
            yield TrackingRunHandle(
                tracker=self,
                active=False,
                allow_locked_test=allow_locked_test,
            )
            return

        str_tags = {str(k): str(v) for k, v in (tags or {}).items() if v is not None}
        run_cm = None
        entered = False
        try:
            run_cm = self._mlflow.start_run(
                experiment_id=exp_id,
                run_name=run_name,
                tags=str_tags,
                nested=nested,
            )
            active_run = run_cm.__enter__()
            entered = True
            handle = TrackingRunHandle(
                tracker=self,
                active=True,
                experiment_id=exp_id,
                run_id=active_run.info.run_id,
                allow_locked_test=allow_locked_test,
            )
        except Exception as exc:
            self.degraded_reason = f"start_run failed: {exc}"
            logger.warning("MLflow start_run degraded: %s", exc)
            yield TrackingRunHandle(
                tracker=self,
                active=False,
                allow_locked_test=allow_locked_test,
            )
            return

        try:
            yield handle
        except BaseException as exc:
            if entered and run_cm is not None:
                try:
                    run_cm.__exit__(type(exc), exc, exc.__traceback__)
                except Exception:  # pragma: no cover - preserve caller exception
                    pass
            raise
        else:
            if entered and run_cm is not None:
                try:
                    run_cm.__exit__(None, None, None)
                except Exception as exc:
                    self.degraded_reason = f"end_run failed: {exc}"
                    logger.warning("MLflow end_run degraded: %s", exc)

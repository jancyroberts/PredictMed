"""Durable and in-memory storage for Module 17.1 candidate experiment evaluations."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Literal

from predictmed.agents.experiments.schemas import CandidateExperimentResult
from predictmed.agents.orchestration.workflow_store import (
    IN_MEMORY_PERSISTENCE_MODE,
    JSON_FILE_PERSISTENCE_MODE,
    WorkflowRecordCorruptedError,
    WorkflowStorageIOError,
    _assert_no_pii_payload,
)

DEFAULT_EXPERIMENT_STORAGE_DIR = Path("data/orchestration/experiments")


class ExperimentStore(ABC):
    """Persistence interface for Module 17.1 experimental comparison results."""

    backend_type: Literal["in_memory", "json_file"]
    persistence_mode: str

    @abstractmethod
    def save_experiment(self, result: CandidateExperimentResult) -> None:
        """Persist an experiment evaluation result."""

    @abstractmethod
    def get_experiment(self, experiment_id: str) -> CandidateExperimentResult | None:
        """Load one experiment result by ID or return None."""

    @abstractmethod
    def exists(self, experiment_id: str) -> bool:
        """Return True if experiment_id is already stored."""

    @abstractmethod
    def list_experiments(
        self,
        *,
        workflow_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[CandidateExperimentResult], int]:
        """List stored experiments newest-first."""


class InMemoryExperimentStore(ExperimentStore):
    """Ephemeral thread-safe store for isolated unit tests."""

    backend_type: Literal["in_memory", "json_file"] = "in_memory"
    persistence_mode: str = IN_MEMORY_PERSISTENCE_MODE

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, CandidateExperimentResult] = {}

    def save_experiment(self, result: CandidateExperimentResult) -> None:
        _assert_no_pii_payload(result.model_dump(mode="json"))
        with self._lock:
            self._items[result.experiment_id] = result.model_copy(deep=True)

    def get_experiment(self, experiment_id: str) -> CandidateExperimentResult | None:
        with self._lock:
            rec = self._items.get(experiment_id)
            return rec.model_copy(deep=True) if rec is not None else None

    def exists(self, experiment_id: str) -> bool:
        with self._lock:
            return experiment_id in self._items

    def list_experiments(
        self,
        *,
        workflow_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[CandidateExperimentResult], int]:
        with self._lock:
            items = [
                rec.model_copy(deep=True)
                for rec in self._items.values()
                if workflow_id is None or rec.workflow_id == workflow_id
            ]
        items.sort(key=lambda r: (r.created_at_utc, r.experiment_id), reverse=True)
        return items[offset : offset + limit], len(items)


class JsonFileExperimentStore(ExperimentStore):
    """Atomic JSON-file experiment store under configured storage directory."""

    backend_type: Literal["in_memory", "json_file"] = "json_file"
    persistence_mode: str = JSON_FILE_PERSISTENCE_MODE

    def __init__(
        self,
        storage_dir: Path | str = DEFAULT_EXPERIMENT_STORAGE_DIR,
        *,
        strict_init: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self._root = Path(storage_dir)
        try:
            if self._root.exists() and not self._root.is_dir():
                raise WorkflowStorageIOError(
                    f"Experiment storage path exists and is not a directory: {self._root}"
                )
            self._root.mkdir(parents=True, exist_ok=True)
        except WorkflowStorageIOError:
            if strict_init:
                raise
        except OSError as exc:
            if strict_init:
                raise WorkflowStorageIOError(
                    f"Failed initializing experiment storage {self._root}: {exc}"
                ) from exc

    def _path_for(self, experiment_id: str) -> Path:
        safe = experiment_id.replace("/", "_").replace("\\", "_").replace("..", "_")
        return self._root / f"{safe}.json"

    @staticmethod
    def _atomic_write_json(target: Path, payload: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2)
        tmp_path: Path | None = None
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=f".{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, target)
        except Exception as exc:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise WorkflowStorageIOError(
                f"Atomic experiment write failed for {target}: {exc}"
            ) from exc

    def save_experiment(self, result: CandidateExperimentResult) -> None:
        payload = result.model_dump(mode="json")
        _assert_no_pii_payload(payload)
        with self._lock:
            self._atomic_write_json(self._path_for(result.experiment_id), payload)

    def get_experiment(self, experiment_id: str) -> CandidateExperimentResult | None:
        path = self._path_for(experiment_id)
        with self._lock:
            if not path.exists():
                return None
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                return CandidateExperimentResult.model_validate(raw)
            except json.JSONDecodeError as exc:
                raise WorkflowRecordCorruptedError(
                    f"Corrupted JSON in experiment record {path}: {exc}"
                ) from exc
            except Exception as exc:
                raise WorkflowRecordCorruptedError(
                    f"Invalid experiment record schema in {path}: {exc}"
                ) from exc

    def exists(self, experiment_id: str) -> bool:
        with self._lock:
            return self._path_for(experiment_id).exists()

    def list_experiments(
        self,
        *,
        workflow_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[CandidateExperimentResult], int]:
        with self._lock:
            if not self._root.exists():
                return [], 0
            items: list[CandidateExperimentResult] = []
            for p in sorted(self._root.glob("*.json")):
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    rec = CandidateExperimentResult.model_validate(raw)
                except Exception as exc:
                    raise WorkflowRecordCorruptedError(
                        f"Invalid experiment record in {p}: {exc}"
                    ) from exc
                if workflow_id is None or rec.workflow_id == workflow_id:
                    items.append(rec)
        items.sort(key=lambda r: (r.created_at_utc, r.experiment_id), reverse=True)
        return items[offset : offset + limit], len(items)


def build_experiment_store(
    *,
    backend: Literal["json", "memory"] = "json",
    storage_dir: Path | str | None = None,
    strict_init: bool = True,
) -> ExperimentStore:
    """Construct configured experiment store cleanly without silent fallback."""
    if backend == "memory":
        return InMemoryExperimentStore()
    if backend == "json":
        resolved = Path(storage_dir) if storage_dir is not None else DEFAULT_EXPERIMENT_STORAGE_DIR
        return JsonFileExperimentStore(resolved, strict_init=strict_init)
    raise ValueError(f"Unsupported experiment store backend: {backend!r}")

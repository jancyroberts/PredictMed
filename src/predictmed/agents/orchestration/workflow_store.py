"""Durable and in-memory workflow-state persistence abstractions (Module 16.2)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field

from predictmed.agents.orchestration.schemas import (
    DataValidationResult,
    HumanReviewRecord,
    RankedCandidateSnapshot,
    StateTransitionEntry,
    WorkflowEventsResponse,
    WorkflowExecutionStatus,
    WorkflowRunRequest,
    WorkflowStatusResponse,
)
from predictmed.agents.orchestration.workflow_events import (
    WorkflowEvent,
    WorkflowEventType,
    create_workflow_event,
)
from predictmed.agents.orchestration.workflow_state import (
    TERMINAL_WORKFLOW_STATES,
    WorkflowState,
)
from predictmed.mlops.feature_selection_contract import (
    AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME,
    CandidateExperimentRecord,
    TargetModule,
    TaskType,
)

WORKFLOW_STORAGE_SCHEMA_VERSION = "1.0.0"
DEFAULT_WORKFLOW_STORAGE_DIR = Path("data/orchestration/workflows")

IN_MEMORY_PERSISTENCE_MODE = "in_memory_process_local"
JSON_FILE_PERSISTENCE_MODE = "json_file_atomic_local"

IN_MEMORY_PERSISTENCE_LIMITATION = (
    "In-memory workflow store keeps state strictly inside active Python process memory "
    "(non-durable across restarts; intended for isolated tests or ephemeral dev runs)."
)
JSON_FILE_PERSISTENCE_LIMITATION = (
    "Versioned atomic JSON files under workflow_storage_dir persist workflow records, "
    "events, and idempotency keys across single-host restarts without PostgreSQL; "
    "multi-writer distributed locking across hosts is not supported."
)

_FORBIDDEN_PII_KEYS: frozenset[str] = frozenset(
    {
        "patient_name",
        "phone_number",
        "address",
        "date_of_birth",
        "insurance_member_id",
        "patient_ids",
        "patient_id_list",
    }
)

_ACTIVE_PRE_REVIEW_STATES: frozenset[WorkflowState] = frozenset(
    {
        WorkflowState.WORKFLOW_CREATED,
        WorkflowState.DATA_VALIDATION,
        WorkflowState.FEATURE_SELECTION,
        WorkflowState.CANDIDATE_EVALUATION,
        WorkflowState.CANDIDATE_RANKING,
        WorkflowState.RECOMMENDATION_GENERATED,
    }
)

_SAFE_RESUMABLE_STATES: frozenset[WorkflowState] = frozenset(
    {
        WorkflowState.WORKFLOW_CREATED,
        WorkflowState.DATA_VALIDATION,
        WorkflowState.FEATURE_SELECTION,
    }
)


class WorkflowStoreError(RuntimeError):
    """Base error raised by durable/in-memory workflow store operations."""


class WorkflowStorageIOError(WorkflowStoreError):
    """Raised when durable persistent storage cannot be initialized, read, or written."""


class WorkflowRecordCorruptedError(WorkflowStoreError):
    """Raised when a persisted workflow or event JSON payload fails validation."""


class WorkflowIdempotencyConflictError(WorkflowStoreError):
    """Raised when an idempotency_key is reused with mismatched workflow parameters."""


class WorkflowResumeError(WorkflowStoreError):
    """Raised when an interrupted workflow fails safety/resume eligibility checks."""


def compute_request_fingerprint(request: WorkflowRunRequest) -> str:
    """Compute canonical SHA-256 fingerprint for idempotency conflict detection."""
    payload = {
        "target_module": request.target_module,
        "target_horizon_days": request.target_horizon_days,
        "model_family": request.resolved_model_family(),
        "strategies": [s.value for s in request.strategies],
        "expected_feature_contract_sha256": request.expected_feature_contract_sha256,
        "dataset_manifest_path": request.dataset_manifest_path,
        "split_manifest_path": request.split_manifest_path,
        "train_path": request.train_path,
        "validation_path": request.validation_path,
        "selection_split": request.selection_split,
        "dataset_version": request.dataset_version,
        "n_splits": request.n_splits,
        "random_seed": request.random_seed,
        "max_missing_rate_pct": request.max_missing_rate_pct,
        "min_target_abs_corr": request.min_target_abs_corr,
        "redundancy_corr_threshold": request.redundancy_corr_threshold,
        "importance_min_cum_weight": request.importance_min_cum_weight,
        "importance_top_k": request.importance_top_k,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _assert_no_pii_payload(obj: Any, *, path: str = "root") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_lower = str(k).strip().lower()
            if key_lower in _FORBIDDEN_PII_KEYS:
                raise WorkflowStoreError(
                    f"Forbidden patient-identifiable metadata key {k!r} detected at {path}"
                )
            _assert_no_pii_payload(v, path=f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_pii_payload(item, path=f"{path}[{idx}]")


class StorageHealthInfo(BaseModel):
    """Explicit health status for the active workflow persistence backend."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    storage_backend: str
    storage_healthy: bool
    is_durable: bool
    persistence_mode: str
    persistence_limitation: str
    storage_location: str | None = None
    storage_error: str | None = None


class WorkflowRecoveryItem(BaseModel):
    """Summary of one interrupted workflow inspected during restart recovery."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workflow_id: str
    interrupted_execution_id: str | None
    interrupted_from_state: WorkflowState
    resume_eligible: bool
    reason: str


class StoredWorkflowRecord(BaseModel):
    """Versioned durable record persisted for each orchestrated workflow."""

    model_config = ConfigDict(extra="forbid")

    storage_schema_version: str = WORKFLOW_STORAGE_SCHEMA_VERSION
    workflow_id: str
    execution_id: str
    execution_attempt: int = Field(default=1, ge=1)
    execution_status: WorkflowExecutionStatus = WorkflowExecutionStatus.ACTIVE
    idempotency_key: str | None = None
    request_fingerprint: str
    request: WorkflowRunRequest
    target_module: TargetModule
    target_horizon_days: Literal[90, 180]
    task_type: TaskType
    model_family: str
    current_state: WorkflowState
    is_terminal: bool = False
    interrupted: bool = False
    interrupted_from_state: WorkflowState | None = None
    resume_eligible: bool = False
    resume_ineligible_reason: str | None = None
    created_at_utc: datetime
    updated_at_utc: datetime
    completed_at_utc: datetime | None = None
    state_history: list[StateTransitionEntry] = Field(default_factory=list)
    data_validation: DataValidationResult | None = None
    feature_contract_sha256: str
    dataset_manifest_sha256: str | None = None
    split_manifest_sha256: str | None = None
    recommended_candidate_id: str | None = None
    recommended_candidate_score: float | None = None
    candidate_count: int = Field(default=0, ge=0)
    ranked_candidates: list[RankedCandidateSnapshot] = Field(default_factory=list)
    recommended_candidate_record: CandidateExperimentRecord | None = None
    recommendation_explanation: str | None = None
    human_review: HumanReviewRecord | None = None
    mlflow_experiment_name: str = AUTONOMOUS_FEATURE_SELECTION_EXPERIMENT_NAME
    mlflow_orchestration_run_id: str | None = None
    mlflow_agent_workflow_run_id: str | None = None
    mlflow_candidate_run_ids: dict[str, str | None] = Field(default_factory=dict)
    mlflow_degraded_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    validation_limitations: list[str] = Field(default_factory=list)

    def to_status_response(
        self,
        *,
        storage_backend: str,
        persistence_mode: str,
        deduplicated: bool = False,
    ) -> WorkflowStatusResponse:
        """Convert persisted record into public API ``WorkflowStatusResponse``."""
        snaps: list[RankedCandidateSnapshot] = []
        for snap in self.ranked_candidates:
            if (
                self.human_review is not None
                and self.recommended_candidate_id is not None
                and snap.candidate_id == self.recommended_candidate_id
            ):
                snaps.append(
                    snap.model_copy(
                        update={"approval_status": self.human_review.candidate_approval_status}
                    )
                )
            else:
                snaps.append(snap)

        return WorkflowStatusResponse(
            workflow_id=self.workflow_id,
            execution_id=self.execution_id,
            execution_attempt=self.execution_attempt,
            execution_status=self.execution_status,
            idempotency_key=self.idempotency_key,
            deduplicated_from_idempotency_key=deduplicated,
            target_module=self.target_module,
            target_horizon_days=self.target_horizon_days,
            task_type=self.task_type,
            model_family=self.model_family,
            current_state=self.current_state,
            is_terminal=self.current_state in TERMINAL_WORKFLOW_STATES,
            interrupted=self.interrupted,
            interrupted_from_state=self.interrupted_from_state,
            resume_eligible=self.resume_eligible,
            resume_ineligible_reason=self.resume_ineligible_reason,
            created_at_utc=self.created_at_utc,
            updated_at_utc=self.updated_at_utc,
            completed_at_utc=self.completed_at_utc,
            state_history=list(self.state_history),
            data_validation=self.data_validation,
            feature_contract_sha256=self.feature_contract_sha256,
            dataset_manifest_sha256=self.dataset_manifest_sha256,
            split_manifest_sha256=self.split_manifest_sha256,
            recommended_candidate_id=self.recommended_candidate_id,
            recommended_candidate_score=self.recommended_candidate_score,
            candidate_count=self.candidate_count,
            ranked_candidates=snaps,
            recommendation_explanation=self.recommendation_explanation,
            human_review=self.human_review,
            mlflow_experiment_name=self.mlflow_experiment_name,
            mlflow_orchestration_run_id=self.mlflow_orchestration_run_id,
            mlflow_agent_workflow_run_id=self.mlflow_agent_workflow_run_id,
            mlflow_candidate_run_ids=dict(self.mlflow_candidate_run_ids),
            mlflow_degraded_reason=self.mlflow_degraded_reason,
            warnings=list(self.warnings),
            errors=list(self.errors),
            validation_limitations=list(self.validation_limitations),
            storage_backend=storage_backend,
            persistence_mode=persistence_mode,
        )


def evaluate_resume_eligibility(record: StoredWorkflowRecord) -> tuple[bool, str | None]:
    """Determine strictly whether a workflow record may be safely resumed."""
    if record.current_state in TERMINAL_WORKFLOW_STATES:
        return (
            False,
            f"Workflow '{record.workflow_id}' is in terminal state {record.current_state.value}.",
        )
    if record.current_state == WorkflowState.HUMAN_REVIEW_PENDING:
        return (
            False,
            f"Workflow '{record.workflow_id}' is already awaiting human review (HUMAN_REVIEW_PENDING).",
        )
    if record.execution_status != WorkflowExecutionStatus.INTERRUPTED:
        return (
            False,
            f"Workflow '{record.workflow_id}' has execution_status={record.execution_status.value}; "
            "only INTERRUPTED workflows may be resumed.",
        )
    if record.current_state not in _SAFE_RESUMABLE_STATES:
        return (
            False,
            f"Interrupted in downstream aggregation state {record.current_state.value} without "
            "persisted intermediate candidate artifacts; cannot fabricate stages during recovery.",
        )
    return True, None


class WorkflowStore(ABC):
    """Storage abstraction supporting in-memory testing and durable atomic JSON persistence."""

    backend_type: Literal["in_memory", "json_file"]
    persistence_mode: str
    is_durable: bool

    @abstractmethod
    def save_workflow(self, record: StoredWorkflowRecord) -> None:
        """Save or atomically replace a workflow record."""

    @abstractmethod
    def get_workflow(self, workflow_id: str) -> StoredWorkflowRecord | None:
        """Load one workflow record by ID or return None."""

    @abstractmethod
    def exists(self, workflow_id: str) -> bool:
        """Return True if ``workflow_id`` exists in storage."""

    @abstractmethod
    def list_workflows(
        self,
        *,
        state: WorkflowState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[StoredWorkflowRecord], int]:
        """List stored workflows sorted newest-first with pagination counts."""

    @abstractmethod
    def update_workflow_state(
        self,
        workflow_id: str,
        *,
        current_state: WorkflowState,
        execution_status: WorkflowExecutionStatus,
        transition: StateTransitionEntry | None = None,
        completed_at_utc: datetime | None = None,
        interrupted: bool | None = None,
        interrupted_from_state: WorkflowState | None = None,
        resume_eligible: bool | None = None,
        resume_ineligible_reason: str | None = None,
    ) -> StoredWorkflowRecord:
        """Atomically update workflow state fields and optional transition history."""

    @abstractmethod
    def append_events(
        self,
        workflow_id: str,
        events: Sequence[WorkflowEvent],
    ) -> list[WorkflowEvent]:
        """Append events preserving strict chronological order without duplicates."""

    @abstractmethod
    def get_events(self, workflow_id: str) -> list[WorkflowEvent]:
        """Retrieve ordered workflow events for ``workflow_id``."""

    @abstractmethod
    def save_human_review(
        self,
        workflow_id: str,
        review: HumanReviewRecord,
        *,
        candidate_record: CandidateExperimentRecord | None = None,
    ) -> StoredWorkflowRecord:
        """Persist human review metadata cleanly without altering approval invariants."""

    @abstractmethod
    def register_idempotency_key(
        self,
        idempotency_key: str,
        *,
        workflow_id: str,
        request_fingerprint: str,
    ) -> None:
        """Bind an idempotency key to ``workflow_id``."""

    @abstractmethod
    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        request_fingerprint: str | None = None,
    ) -> StoredWorkflowRecord | None:
        """Look up existing workflow by idempotency key and reject mismatched parameters."""

    @abstractmethod
    def recover_interrupted_workflows(self) -> list[WorkflowRecoveryItem]:
        """Scan stored workflows after startup/restart to detect interrupted active runs."""

    @abstractmethod
    def check_storage_health(self) -> StorageHealthInfo:
        """Verify storage readability/writability accurately without silent fallback."""

    @abstractmethod
    def counts(self) -> dict[str, int]:
        """Return total, active, and interrupted workflow counts."""


class InMemoryWorkflowStore(WorkflowStore):
    """Thread-safe ephemeral process-local workflow store (kept for isolated unit tests)."""

    backend_type: Literal["in_memory", "json_file"] = "in_memory"
    persistence_mode: str = IN_MEMORY_PERSISTENCE_MODE
    is_durable: bool = False

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._workflows: dict[str, StoredWorkflowRecord] = {}
        self._events: dict[str, list[WorkflowEvent]] = {}
        self._idempotency: dict[str, tuple[str, str]] = {}

    def save_workflow(self, record: StoredWorkflowRecord) -> None:
        payload = record.model_dump(mode="json")
        _assert_no_pii_payload(payload)
        with self._lock:
            self._workflows[record.workflow_id] = record.model_copy(deep=True)
            self._events.setdefault(record.workflow_id, [])

    def get_workflow(self, workflow_id: str) -> StoredWorkflowRecord | None:
        with self._lock:
            rec = self._workflows.get(workflow_id)
            return rec.model_copy(deep=True) if rec is not None else None

    def exists(self, workflow_id: str) -> bool:
        with self._lock:
            return workflow_id in self._workflows

    def list_workflows(
        self,
        *,
        state: WorkflowState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[StoredWorkflowRecord], int]:
        with self._lock:
            items = [
                rec.model_copy(deep=True)
                for rec in self._workflows.values()
                if state is None or rec.current_state == state
            ]
        items.sort(key=lambda r: (r.created_at_utc, r.workflow_id), reverse=True)
        total = len(items)
        return items[offset : offset + limit], total

    def update_workflow_state(
        self,
        workflow_id: str,
        *,
        current_state: WorkflowState,
        execution_status: WorkflowExecutionStatus,
        transition: StateTransitionEntry | None = None,
        completed_at_utc: datetime | None = None,
        interrupted: bool | None = None,
        interrupted_from_state: WorkflowState | None = None,
        resume_eligible: bool | None = None,
        resume_ineligible_reason: str | None = None,
    ) -> StoredWorkflowRecord:
        with self._lock:
            existing = self._workflows.get(workflow_id)
            if existing is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            history = list(existing.state_history)
            if transition is not None:
                history.append(transition)
            updated = existing.model_copy(
                update={
                    "current_state": current_state,
                    "is_terminal": current_state in TERMINAL_WORKFLOW_STATES,
                    "execution_status": execution_status,
                    "updated_at_utc": datetime.now(UTC),
                    "completed_at_utc": (
                        completed_at_utc if completed_at_utc is not None else existing.completed_at_utc
                    ),
                    "interrupted": existing.interrupted if interrupted is None else interrupted,
                    "interrupted_from_state": (
                        existing.interrupted_from_state
                        if interrupted_from_state is None
                        else interrupted_from_state
                    ),
                    "resume_eligible": (
                        existing.resume_eligible if resume_eligible is None else resume_eligible
                    ),
                    "resume_ineligible_reason": resume_ineligible_reason,
                    "state_history": history,
                }
            )
            self._workflows[workflow_id] = updated
            return updated.model_copy(deep=True)

    def append_events(
        self,
        workflow_id: str,
        events: Sequence[WorkflowEvent],
    ) -> list[WorkflowEvent]:
        with self._lock:
            if workflow_id not in self._workflows:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            existing = self._events.setdefault(workflow_id, [])
            seen = {evt.event_id for evt in existing}
            for evt in events:
                _assert_no_pii_payload(evt.model_dump(mode="json"))
                if evt.event_id not in seen:
                    existing.append(evt)
                    seen.add(evt.event_id)
            existing.sort(key=lambda e: e.timestamp_utc)
            return list(existing)

    def get_events(self, workflow_id: str) -> list[WorkflowEvent]:
        with self._lock:
            return list(self._events.get(workflow_id, []))

    def save_human_review(
        self,
        workflow_id: str,
        review: HumanReviewRecord,
        *,
        candidate_record: CandidateExperimentRecord | None = None,
    ) -> StoredWorkflowRecord:
        with self._lock:
            existing = self._workflows.get(workflow_id)
            if existing is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            updates: dict[str, Any] = {
                "human_review": review,
                "updated_at_utc": datetime.now(UTC),
            }
            if candidate_record is not None:
                updates["recommended_candidate_record"] = candidate_record
            updated = existing.model_copy(update=updates)
            self._workflows[workflow_id] = updated
            return updated.model_copy(deep=True)

    def register_idempotency_key(
        self,
        idempotency_key: str,
        *,
        workflow_id: str,
        request_fingerprint: str,
    ) -> None:
        with self._lock:
            existing = self._idempotency.get(idempotency_key)
            if existing is not None and existing != (workflow_id, request_fingerprint):
                if existing[1] != request_fingerprint:
                    raise WorkflowIdempotencyConflictError(
                        f"idempotency_key={idempotency_key!r} already bound to different request parameters."
                    )
            self._idempotency[idempotency_key] = (workflow_id, request_fingerprint)

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        request_fingerprint: str | None = None,
    ) -> StoredWorkflowRecord | None:
        with self._lock:
            entry = self._idempotency.get(idempotency_key)
            if entry is None:
                return None
            wf_id, bound_fp = entry
            if request_fingerprint is not None and bound_fp != request_fingerprint:
                raise WorkflowIdempotencyConflictError(
                    f"idempotency_key={idempotency_key!r} was previously used with different parameters."
                )
            return self.get_workflow(wf_id)

    def recover_interrupted_workflows(self) -> list[WorkflowRecoveryItem]:
        recovered: list[WorkflowRecoveryItem] = []
        with self._lock:
            for wf_id, rec in list(self._workflows.items()):
                if (
                    rec.current_state in _ACTIVE_PRE_REVIEW_STATES
                    and rec.execution_status == WorkflowExecutionStatus.ACTIVE
                ):
                    interrupted_rec = rec.model_copy(
                        update={
                            "execution_status": WorkflowExecutionStatus.INTERRUPTED,
                            "interrupted": True,
                            "interrupted_from_state": rec.current_state,
                            "updated_at_utc": datetime.now(UTC),
                        }
                    )
                    eligible, reason = evaluate_resume_eligibility(interrupted_rec)
                    interrupted_rec = interrupted_rec.model_copy(
                        update={
                            "resume_eligible": eligible,
                            "resume_ineligible_reason": reason,
                        }
                    )
                    self._workflows[wf_id] = interrupted_rec
                    self.append_events(
                        wf_id,
                        [
                            create_workflow_event(
                                workflow_id=wf_id,
                                execution_id=rec.execution_id,
                                event_type=WorkflowEventType.WORKFLOW_INTERRUPTION_DETECTED,
                                stage=rec.current_state,
                                from_state=rec.current_state,
                                to_state=rec.current_state,
                                message=(
                                    f"Interrupted execution detected in state {rec.current_state.value}; "
                                    f"resume_eligible={eligible}."
                                ),
                                details={
                                    "interrupted_from_state": rec.current_state.value,
                                    "resume_eligible": eligible,
                                    "reason": reason,
                                },
                            )
                        ],
                    )
                    recovered.append(
                        WorkflowRecoveryItem(
                            workflow_id=wf_id,
                            interrupted_execution_id=rec.execution_id,
                            interrupted_from_state=rec.current_state,
                            resume_eligible=eligible,
                            reason=reason or "Safe to resume via DATA_VALIDATION re-check",
                        )
                    )
        return recovered

    def check_storage_health(self) -> StorageHealthInfo:
        return StorageHealthInfo(
            storage_backend=self.backend_type,
            storage_healthy=True,
            is_durable=False,
            persistence_mode=self.persistence_mode,
            persistence_limitation=IN_MEMORY_PERSISTENCE_LIMITATION,
            storage_location=None,
            storage_error=None,
        )

    def counts(self) -> dict[str, int]:
        with self._lock:
            total = len(self._workflows)
            active = sum(
                1
                for r in self._workflows.values()
                if r.current_state not in TERMINAL_WORKFLOW_STATES
            )
            interrupted = sum(1 for r in self._workflows.values() if r.interrupted)
            return {"total": total, "active": active, "interrupted": interrupted}


class JsonFileWorkflowStore(WorkflowStore):
    """Durable atomic JSON-file workflow persistence store (no PostgreSQL, no silent fallback)."""

    backend_type: Literal["in_memory", "json_file"] = "json_file"
    persistence_mode: str = JSON_FILE_PERSISTENCE_MODE
    is_durable: bool = True

    def __init__(
        self,
        storage_dir: Path | str = DEFAULT_WORKFLOW_STORAGE_DIR,
        *,
        strict_init: bool = True,
    ) -> None:
        self._lock = threading.RLock()
        self._root = Path(storage_dir)
        self._workflows_dir = self._root / "workflows"
        self._events_dir = self._root / "events"
        self._idempotency_dir = self._root / "idempotency"
        try:
            self._ensure_directories()
        except WorkflowStorageIOError:
            if strict_init:
                raise

    @property
    def storage_dir(self) -> Path:
        return self._root

    def _ensure_directories(self) -> None:
        try:
            for d in (self._root, self._workflows_dir, self._events_dir, self._idempotency_dir):
                if d.exists() and not d.is_dir():
                    raise WorkflowStorageIOError(
                        f"Workflow storage path exists and is not a directory: {d}"
                    )
                d.mkdir(parents=True, exist_ok=True)
        except WorkflowStorageIOError:
            raise
        except OSError as exc:
            raise WorkflowStorageIOError(
                f"Unable to initialize persistent workflow storage directory {self._root}: {exc}"
            ) from exc

    def _safe_workflow_path(self, workflow_id: str) -> Path:
        safe_id = workflow_id.replace("/", "_").replace("\\", "_").replace("..", "_")
        return self._workflows_dir / f"{safe_id}.json"

    def _safe_events_path(self, workflow_id: str) -> Path:
        safe_id = workflow_id.replace("/", "_").replace("\\", "_").replace("..", "_")
        return self._events_dir / f"{safe_id}.events.json"

    def _safe_idempotency_path(self, idempotency_key: str) -> Path:
        digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
        return self._idempotency_dir / f"{digest}.json"

    @staticmethod
    def _atomic_write_json(target: Path, payload: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, sort_keys=False)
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
                f"Atomic write failed for {target}: {exc}"
            ) from exc

    @staticmethod
    def _read_json(path: Path) -> Any:
        try:
            raw = path.read_text(encoding="utf-8")
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise WorkflowRecordCorruptedError(
                f"Corrupted JSON in persistent workflow file {path}: {exc}"
            ) from exc
        except OSError as exc:
            raise WorkflowStorageIOError(
                f"Failed reading persistent workflow file {path}: {exc}"
            ) from exc

    def save_workflow(self, record: StoredWorkflowRecord) -> None:
        payload = record.model_dump(mode="json")
        _assert_no_pii_payload(payload)
        with self._lock:
            self._ensure_directories()
            wf_path = self._safe_workflow_path(record.workflow_id)
            self._atomic_write_json(wf_path, payload)
            ev_path = self._safe_events_path(record.workflow_id)
            if not ev_path.exists():
                self._atomic_write_json(
                    ev_path,
                    {
                        "storage_schema_version": WORKFLOW_STORAGE_SCHEMA_VERSION,
                        "workflow_id": record.workflow_id,
                        "events": [],
                    },
                )

    def get_workflow(self, workflow_id: str) -> StoredWorkflowRecord | None:
        wf_path = self._safe_workflow_path(workflow_id)
        with self._lock:
            if not wf_path.exists():
                return None
            raw = self._read_json(wf_path)
            try:
                return StoredWorkflowRecord.model_validate(raw)
            except Exception as exc:
                raise WorkflowRecordCorruptedError(
                    f"Invalid StoredWorkflowRecord schema in {wf_path}: {exc}"
                ) from exc

    def exists(self, workflow_id: str) -> bool:
        with self._lock:
            return self._safe_workflow_path(workflow_id).exists()

    def list_workflows(
        self,
        *,
        state: WorkflowState | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[StoredWorkflowRecord], int]:
        with self._lock:
            if not self._workflows_dir.exists():
                return [], 0
            records: list[StoredWorkflowRecord] = []
            for file_path in sorted(self._workflows_dir.glob("*.json")):
                raw = self._read_json(file_path)
                try:
                    rec = StoredWorkflowRecord.model_validate(raw)
                except Exception as exc:
                    raise WorkflowRecordCorruptedError(
                        f"Invalid StoredWorkflowRecord schema in {file_path}: {exc}"
                    ) from exc
                if state is None or rec.current_state == state:
                    records.append(rec)
        records.sort(key=lambda r: (r.created_at_utc, r.workflow_id), reverse=True)
        total = len(records)
        return records[offset : offset + limit], total

    def update_workflow_state(
        self,
        workflow_id: str,
        *,
        current_state: WorkflowState,
        execution_status: WorkflowExecutionStatus,
        transition: StateTransitionEntry | None = None,
        completed_at_utc: datetime | None = None,
        interrupted: bool | None = None,
        interrupted_from_state: WorkflowState | None = None,
        resume_eligible: bool | None = None,
        resume_ineligible_reason: str | None = None,
    ) -> StoredWorkflowRecord:
        with self._lock:
            existing = self.get_workflow(workflow_id)
            if existing is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            history = list(existing.state_history)
            if transition is not None:
                history.append(transition)
            updated = existing.model_copy(
                update={
                    "current_state": current_state,
                    "is_terminal": current_state in TERMINAL_WORKFLOW_STATES,
                    "execution_status": execution_status,
                    "updated_at_utc": datetime.now(UTC),
                    "completed_at_utc": (
                        completed_at_utc if completed_at_utc is not None else existing.completed_at_utc
                    ),
                    "interrupted": existing.interrupted if interrupted is None else interrupted,
                    "interrupted_from_state": (
                        existing.interrupted_from_state
                        if interrupted_from_state is None
                        else interrupted_from_state
                    ),
                    "resume_eligible": (
                        existing.resume_eligible if resume_eligible is None else resume_eligible
                    ),
                    "resume_ineligible_reason": resume_ineligible_reason,
                    "state_history": history,
                }
            )
            self.save_workflow(updated)
            return updated

    def append_events(
        self,
        workflow_id: str,
        events: Sequence[WorkflowEvent],
    ) -> list[WorkflowEvent]:
        with self._lock:
            if not self.exists(workflow_id):
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            current_events = self.get_events(workflow_id)
            seen = {evt.event_id for evt in current_events}
            for evt in events:
                _assert_no_pii_payload(evt.model_dump(mode="json"))
                if evt.event_id not in seen:
                    current_events.append(evt)
                    seen.add(evt.event_id)
            current_events.sort(key=lambda e: e.timestamp_utc)
            ev_path = self._safe_events_path(workflow_id)
            self._atomic_write_json(
                ev_path,
                {
                    "storage_schema_version": WORKFLOW_STORAGE_SCHEMA_VERSION,
                    "workflow_id": workflow_id,
                    "events": [e.model_dump(mode="json") for e in current_events],
                },
            )
            return current_events

    def get_events(self, workflow_id: str) -> list[WorkflowEvent]:
        ev_path = self._safe_events_path(workflow_id)
        with self._lock:
            if not ev_path.exists():
                return []
            raw = self._read_json(ev_path)
            raw_list = raw.get("events") if isinstance(raw, dict) else None
            if not isinstance(raw_list, list):
                raise WorkflowRecordCorruptedError(
                    f"Malformed event envelope in {ev_path}: expected list under 'events'."
                )
            try:
                parsed = [WorkflowEvent.model_validate(item) for item in raw_list]
            except Exception as exc:
                raise WorkflowRecordCorruptedError(
                    f"Invalid WorkflowEvent schema in {ev_path}: {exc}"
                ) from exc
            parsed.sort(key=lambda e: e.timestamp_utc)
            return parsed

    def save_human_review(
        self,
        workflow_id: str,
        review: HumanReviewRecord,
        *,
        candidate_record: CandidateExperimentRecord | None = None,
    ) -> StoredWorkflowRecord:
        with self._lock:
            existing = self.get_workflow(workflow_id)
            if existing is None:
                raise KeyError(f"Workflow '{workflow_id}' not found.")
            updates: dict[str, Any] = {
                "human_review": review,
                "updated_at_utc": datetime.now(UTC),
            }
            if candidate_record is not None:
                updates["recommended_candidate_record"] = candidate_record
            updated = existing.model_copy(update=updates)
            self.save_workflow(updated)
            return updated

    def register_idempotency_key(
        self,
        idempotency_key: str,
        *,
        workflow_id: str,
        request_fingerprint: str,
    ) -> None:
        key_path = self._safe_idempotency_path(idempotency_key)
        with self._lock:
            self._ensure_directories()
            if key_path.exists():
                raw = self._read_json(key_path)
                if raw.get("request_fingerprint") != request_fingerprint:
                    raise WorkflowIdempotencyConflictError(
                        f"idempotency_key={idempotency_key!r} already bound to different parameters."
                    )
                if raw.get("workflow_id") == workflow_id:
                    return
            self._atomic_write_json(
                key_path,
                {
                    "idempotency_key": idempotency_key,
                    "workflow_id": workflow_id,
                    "request_fingerprint": request_fingerprint,
                    "recorded_at_utc": datetime.now(UTC).isoformat(),
                },
            )

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        request_fingerprint: str | None = None,
    ) -> StoredWorkflowRecord | None:
        key_path = self._safe_idempotency_path(idempotency_key)
        with self._lock:
            if not key_path.exists():
                return None
            raw = self._read_json(key_path)
            if not isinstance(raw, dict) or "workflow_id" not in raw:
                raise WorkflowRecordCorruptedError(
                    f"Malformed idempotency record in {key_path}."
                )
            if request_fingerprint is not None and raw.get("request_fingerprint") != request_fingerprint:
                raise WorkflowIdempotencyConflictError(
                    f"idempotency_key={idempotency_key!r} was previously used with different parameters."
                )
            return self.get_workflow(str(raw["workflow_id"]))

    def recover_interrupted_workflows(self) -> list[WorkflowRecoveryItem]:
        recovered: list[WorkflowRecoveryItem] = []
        with self._lock:
            all_records, _ = self.list_workflows(limit=10_000, offset=0)
            for rec in all_records:
                if (
                    rec.current_state in _ACTIVE_PRE_REVIEW_STATES
                    and rec.execution_status == WorkflowExecutionStatus.ACTIVE
                ):
                    interrupted_rec = rec.model_copy(
                        update={
                            "execution_status": WorkflowExecutionStatus.INTERRUPTED,
                            "interrupted": True,
                            "interrupted_from_state": rec.current_state,
                            "updated_at_utc": datetime.now(UTC),
                        }
                    )
                    eligible, reason = evaluate_resume_eligibility(interrupted_rec)
                    interrupted_rec = interrupted_rec.model_copy(
                        update={
                            "resume_eligible": eligible,
                            "resume_ineligible_reason": reason,
                        }
                    )
                    self.save_workflow(interrupted_rec)
                    self.append_events(
                        rec.workflow_id,
                        [
                            create_workflow_event(
                                workflow_id=rec.workflow_id,
                                execution_id=rec.execution_id,
                                event_type=WorkflowEventType.WORKFLOW_INTERRUPTION_DETECTED,
                                stage=rec.current_state,
                                from_state=rec.current_state,
                                to_state=rec.current_state,
                                message=(
                                    f"Interrupted execution detected on restart in state "
                                    f"{rec.current_state.value}; resume_eligible={eligible}."
                                ),
                                details={
                                    "interrupted_from_state": rec.current_state.value,
                                    "resume_eligible": eligible,
                                    "reason": reason,
                                },
                            )
                        ],
                    )
                    recovered.append(
                        WorkflowRecoveryItem(
                            workflow_id=rec.workflow_id,
                            interrupted_execution_id=rec.execution_id,
                            interrupted_from_state=rec.current_state,
                            resume_eligible=eligible,
                            reason=reason or "Safe to resume via DATA_VALIDATION re-check",
                        )
                    )
        return recovered

    def check_storage_health(self) -> StorageHealthInfo:
        try:
            self._ensure_directories()
            probe_fd, probe_name = tempfile.mkstemp(
                prefix=".health_probe_",
                suffix=".tmp",
                dir=str(self._workflows_dir),
            )
            os.close(probe_fd)
            Path(probe_name).unlink(missing_ok=True)
            return StorageHealthInfo(
                storage_backend=self.backend_type,
                storage_healthy=True,
                is_durable=True,
                persistence_mode=self.persistence_mode,
                persistence_limitation=JSON_FILE_PERSISTENCE_LIMITATION,
                storage_location=str(self._root),
                storage_error=None,
            )
        except Exception as exc:
            return StorageHealthInfo(
                storage_backend=self.backend_type,
                storage_healthy=False,
                is_durable=True,
                persistence_mode=self.persistence_mode,
                persistence_limitation=JSON_FILE_PERSISTENCE_LIMITATION,
                storage_location=str(self._root),
                storage_error=str(exc),
            )

    def counts(self) -> dict[str, int]:
        try:
            records, total = self.list_workflows(limit=100_000, offset=0)
        except WorkflowStoreError:
            return {"total": 0, "active": 0, "interrupted": 0}
        active = sum(1 for r in records if r.current_state not in TERMINAL_WORKFLOW_STATES)
        interrupted = sum(1 for r in records if r.interrupted)
        return {"total": total, "active": active, "interrupted": interrupted}


def build_workflow_store(
    *,
    backend: Literal["json", "memory"] = "json",
    storage_dir: Path | str | None = None,
    strict_init: bool = True,
) -> WorkflowStore:
    """Instantiate configured workflow store strictly without silent fallback."""
    if backend == "memory":
        return InMemoryWorkflowStore()
    if backend == "json":
        resolved_dir = Path(storage_dir) if storage_dir is not None else DEFAULT_WORKFLOW_STORAGE_DIR
        return JsonFileWorkflowStore(resolved_dir, strict_init=strict_init)
    raise ValueError(f"Unsupported workflow store backend: {backend!r}")

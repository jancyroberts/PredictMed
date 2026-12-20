"""Explicit human-approval gate and integrity checks for Module 17.1 experiments."""

from __future__ import annotations

from predictmed.agents.experiments.schemas import (
    ApprovalAuthorizationProvenance,
    CandidateExperimentRunRequest,
)
from predictmed.agents.orchestration.workflow_state import WorkflowState
from predictmed.agents.orchestration.workflow_store import StoredWorkflowRecord
from predictmed.forecasting.config import FORECASTING_MODEL_FEATURES
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.mlops.feature_selection_contract import (
    CandidateExperimentRecord,
    CandidateStatus,
    compute_feature_subset_sha256,
    detect_forbidden_future_features,
)

_AUTHORIZED_CANDIDATE_STATUSES: frozenset[CandidateStatus] = frozenset(
    {
        CandidateStatus.APPROVED_FOR_EXPERIMENT,
        CandidateStatus.FINAL_EVALUATION_PENDING,
    }
)


class ApprovalGateError(PermissionError):
    """Base error raised when an experimental candidate fails authorization or safety checks."""

    def __init__(self, code: str, message: str, *, status_code: int = 403) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def authorize_candidate_experiment(
    request: CandidateExperimentRunRequest,
    stored_workflow: StoredWorkflowRecord,
) -> tuple[CandidateExperimentRecord, ApprovalAuthorizationProvenance]:
    """Verify all 7 mandatory human-approval and safety gates before experimental training."""
    # 1. Verify workflow did not fail / cancel and has passed data validation
    if stored_workflow.current_state in {WorkflowState.FAILED, WorkflowState.CANCELLED}:
        raise ApprovalGateError(
            "EXPERIMENT_WORKFLOW_TERMINAL_FAILURE",
            f"Workflow '{stored_workflow.workflow_id}' ended in {stored_workflow.current_state.value}; "
            "cannot run candidate experiment.",
            status_code=409,
        )
    if stored_workflow.data_validation is None or not stored_workflow.data_validation.passed:
        raise ApprovalGateError(
            "EXPERIMENT_VALIDATION_MISSING",
            f"Workflow '{stored_workflow.workflow_id}' has no passed DataValidationResult.",
            status_code=409,
        )

    # 2. Verify candidate record exists and candidate_id matches
    cand_rec = stored_workflow.recommended_candidate_record
    if cand_rec is None or cand_rec.metadata.candidate_id != request.candidate_id:
        raise ApprovalGateError(
            "EXPERIMENT_CANDIDATE_NOT_FOUND",
            f"Approved candidate '{request.candidate_id}' was not found on workflow "
            f"'{stored_workflow.workflow_id}'.",
            status_code=404,
        )

    # 3. Verify explicit module and horizon compatibility
    if request.target_module is not None and request.target_module != stored_workflow.target_module:
        raise ApprovalGateError(
            "EXPERIMENT_MODULE_MISMATCH",
            f"Requested target_module={request.target_module!r} mismatches workflow "
            f"target_module={stored_workflow.target_module!r}.",
            status_code=409,
        )
    if (
        request.target_horizon_days is not None
        and request.target_horizon_days != stored_workflow.target_horizon_days
    ):
        raise ApprovalGateError(
            "EXPERIMENT_HORIZON_MISMATCH",
            f"Requested target_horizon_days={request.target_horizon_days} mismatches workflow "
            f"horizon={stored_workflow.target_horizon_days}.",
            status_code=409,
        )

    expected_task = "classification" if stored_workflow.target_module == "module11" else "regression"
    if cand_rec.evaluation.task_type != expected_task:
        raise ApprovalGateError(
            "EXPERIMENT_TASK_TYPE_MISMATCH",
            f"Candidate task_type={cand_rec.evaluation.task_type!r} is incompatible with {stored_workflow.target_module}.",
            status_code=409,
        )

    allowed_features = (
        frozenset(MODEL_FEATURES)
        if stored_workflow.target_module == "module11"
        else frozenset(FORECASTING_MODEL_FEATURES)
    )
    outside_contract = sorted(set(cand_rec.metadata.selected_features) - allowed_features)
    if outside_contract:
        raise ApprovalGateError(
            "EXPERIMENT_CONTRACT_VIOLATION",
            f"Candidate contains features outside frozen {stored_workflow.target_module} contract: {outside_contract}",
            status_code=409,
        )

    # 4. Verify feature subset hash integrity
    computed_hash = compute_feature_subset_sha256(cand_rec.metadata.selected_features)
    if computed_hash != cand_rec.metadata.feature_subset_sha256:
        raise ApprovalGateError(
            "EXPERIMENT_CANDIDATE_HASH_CORRUPTED",
            f"Candidate feature_subset_sha256 integrity check failed "
            f"(stored={cand_rec.metadata.feature_subset_sha256}, computed={computed_hash}).",
            status_code=409,
        )
    if (
        request.expected_feature_subset_sha256 is not None
        and request.expected_feature_subset_sha256 != computed_hash
    ):
        raise ApprovalGateError(
            "EXPERIMENT_HASH_MISMATCH",
            f"Requested expected_feature_subset_sha256={request.expected_feature_subset_sha256} "
            f"mismatches approved candidate hash={computed_hash}.",
            status_code=409,
        )

    # 5. Verify leakage audit passed & zero forbidden future features
    if not cand_rec.metadata.leakage_audit.passed or cand_rec.metadata.leakage_audit.flagged_features:
        raise ApprovalGateError(
            "EXPERIMENT_LEAKAGE_AUDIT_FAILED",
            f"Candidate '{request.candidate_id}' failed leakage audit and cannot be evaluated.",
            status_code=403,
        )
    future_cols = detect_forbidden_future_features(cand_rec.metadata.selected_features)
    if future_cols:
        raise ApprovalGateError(
            "EXPERIMENT_FUTURE_FEATURE_DETECTED",
            f"Forbidden future features in candidate: {future_cols}",
            status_code=403,
        )

    # 6. Verify candidate validation evaluation metrics exist and candidate is not rejected
    if not cand_rec.evaluation.validation_metrics:
        raise ApprovalGateError(
            "EXPERIMENT_VALIDATION_STATUS_MISSING",
            f"Candidate '{request.candidate_id}' lacks baseline validation metrics.",
            status_code=409,
        )
    if cand_rec.approval.status == CandidateStatus.REJECTED or (
        stored_workflow.human_review is not None
        and stored_workflow.human_review.review_status == "REJECTED"
    ):
        raise ApprovalGateError(
            "EXPERIMENT_CANDIDATE_REJECTED",
            f"Candidate '{request.candidate_id}' was explicitly REJECTED and is blocked from experiment execution.",
            status_code=403,
        )

    # 7. Explicit human authorization check (recommendation alone NEVER authorizes)
    review = stored_workflow.human_review
    if review is None or review.review_status != "APPROVED_FOR_EXPERIMENT":
        current_review_status = review.review_status if review is not None else "NONE"
        raise ApprovalGateError(
            "EXPERIMENT_HUMAN_APPROVAL_REQUIRED",
            f"Candidate '{request.candidate_id}' lacks explicit human authorization "
            f"(human_review.review_status={current_review_status!r}; recommendation alone does not authorize training).",
            status_code=403,
        )
    if cand_rec.approval.status not in _AUTHORIZED_CANDIDATE_STATUSES:
        raise ApprovalGateError(
            "EXPERIMENT_CANDIDATE_NOT_AUTHORIZED",
            f"Candidate approval status is {cand_rec.approval.status.value!r}; expected APPROVED_FOR_EXPERIMENT.",
            status_code=403,
        )
    reviewer_id = (cand_rec.approval.reviewer_id or review.reviewer_id or "").strip()
    if not reviewer_id:
        raise ApprovalGateError(
            "EXPERIMENT_REVIEWER_MISSING",
            "Explicit reviewer_id provenance is required for experimental authorization.",
            status_code=403,
        )

    provenance = ApprovalAuthorizationProvenance(
        workflow_id=stored_workflow.workflow_id,
        candidate_id=cand_rec.metadata.candidate_id,
        candidate_version=cand_rec.metadata.candidate_version,
        feature_subset_sha256=computed_hash,
        approval_record_id=review.review_id,
        reviewer_id=reviewer_id,
        approval_status=cand_rec.approval.status,
        human_review_status=review.review_status,
        approved_for_experiment=True,
        authorized_at_utc=cand_rec.approval.decision_timestamp_utc or review.reviewed_at_utc,
        approval_reason=cand_rec.approval.approval_reason,
    )
    return cand_rec, provenance

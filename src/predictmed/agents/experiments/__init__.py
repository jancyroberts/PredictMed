"""Approval-gated Candidate ML Experiment Evaluation package (Module 17.1)."""

from predictmed.agents.experiments.approval_gate import (
    ApprovalGateError,
    authorize_candidate_experiment,
)
from predictmed.agents.experiments.runner import (
    MODULE_11_XGBOOST_CONFIG,
    MODULE_13_HGBR_CONFIG,
    CandidateExperimentRunner,
)
from predictmed.agents.experiments.schemas import (
    CLASSIFICATION_PR_AUC_COMPARABILITY_BAND,
    EXPERIMENT_GOVERNANCE_DISCLAIMER,
    EXPERIMENT_SCHEMA_VERSION,
    REGRESSION_MAE_COMPARABILITY_BAND,
    ApprovalAuthorizationProvenance,
    CandidateExperimentResult,
    CandidateExperimentRunRequest,
    ExperimentDecision,
    ExperimentListResponse,
    ModelRunMetricsBundle,
)
from predictmed.agents.experiments.service import (
    MODULE_11_EXISTING_EXPERIMENT,
    MODULE_13_EXISTING_EXPERIMENT,
    CandidateExperimentService,
    DuplicateExperimentIdError,
    ExperimentNotFoundError,
    WorkflowReferenceNotFoundError,
)
from predictmed.agents.experiments.store import (
    DEFAULT_EXPERIMENT_STORAGE_DIR,
    ExperimentStore,
    InMemoryExperimentStore,
    JsonFileExperimentStore,
    build_experiment_store,
)

__all__ = [
    "ApprovalAuthorizationProvenance",
    "ApprovalGateError",
    "CLASSIFICATION_PR_AUC_COMPARABILITY_BAND",
    "CandidateExperimentResult",
    "CandidateExperimentRunRequest",
    "CandidateExperimentRunner",
    "CandidateExperimentService",
    "DEFAULT_EXPERIMENT_STORAGE_DIR",
    "DuplicateExperimentIdError",
    "EXPERIMENT_GOVERNANCE_DISCLAIMER",
    "EXPERIMENT_SCHEMA_VERSION",
    "ExperimentDecision",
    "ExperimentListResponse",
    "ExperimentNotFoundError",
    "ExperimentStore",
    "InMemoryExperimentStore",
    "JsonFileExperimentStore",
    "MODULE_11_EXISTING_EXPERIMENT",
    "MODULE_11_XGBOOST_CONFIG",
    "MODULE_13_EXISTING_EXPERIMENT",
    "MODULE_13_HGBR_CONFIG",
    "ModelRunMetricsBundle",
    "REGRESSION_MAE_COMPARABILITY_BAND",
    "WorkflowReferenceNotFoundError",
    "authorize_candidate_experiment",
    "build_experiment_store",
]

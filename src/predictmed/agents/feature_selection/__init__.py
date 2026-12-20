"""Autonomous Feature Selection Agent package (Module 15.1)."""

from predictmed.agents.feature_selection.agent import FeatureSelectionAgent
from predictmed.agents.feature_selection.candidate_evaluator import evaluate_candidate_subset
from predictmed.agents.feature_selection.candidate_generator import (
    GeneratedCandidateSpec,
    generate_candidate_subsets,
)
from predictmed.agents.feature_selection.feature_analyzer import (
    analyze_training_features,
    assert_no_locked_test_rows,
    build_subset_preprocessor,
)
from predictmed.agents.feature_selection.schemas import (
    CLINICAL_GOVERNANCE_DISCLAIMER,
    DEFAULT_STRATEGIES,
    DataAnalysisReport,
    FeatureSelectionRequest,
    FeatureSelectionResponse,
    FeatureSelectionStrategy,
    RankedCandidateSummary,
)

__all__ = [
    "CLINICAL_GOVERNANCE_DISCLAIMER",
    "DEFAULT_STRATEGIES",
    "DataAnalysisReport",
    "FeatureSelectionAgent",
    "FeatureSelectionRequest",
    "FeatureSelectionResponse",
    "FeatureSelectionStrategy",
    "GeneratedCandidateSpec",
    "RankedCandidateSummary",
    "analyze_training_features",
    "assert_no_locked_test_rows",
    "build_subset_preprocessor",
    "evaluate_candidate_subset",
    "generate_candidate_subsets",
]

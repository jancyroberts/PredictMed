"""Pydantic contracts for Module 18.4 Risk-Based Member Prioritization & Care Management."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from predictmed.ml.prediction_schema import (
    CLINICAL_VALIDATION_STATUS,
    CkdStageCategory,
    DEPLOYMENT_STATUS,
    OPERATIONAL_DISCLAIMER,
    OperationalRiskTier,
    STATUS_SYNTHETIC_ONLY,
    UacrCategory,
)

CARE_MANAGEMENT_SCHEMA_VERSION = "1.1.0"
REVIEW_TRACKING_NOT_INITIALIZED_NOTE = (
    "Member review record uses persistent operational review workflow tracking (Module 18.5)."
)

RiskCategoryLiteral = Literal["HIGH", "MEDIUM", "LOW"]
ReviewStatusLiteral = Literal[
    "NOT_INITIALIZED",
    "PENDING_REVIEW",
    "IN_REVIEW",
    "COMPLETED",
]
AssignmentStatusLiteral = Literal["ASSIGNED", "UNASSIGNED"]
FollowUpStatusLiteral = Literal["SCHEDULED", "COMPLETED", "CANCELLED"]
FollowUpTypeLiteral = Literal[
    "PHONE_OUTREACH",
    "LAB_COORDINATION",
    "CARE_PLAN_REVIEW",
    "CLINICIAN_REFERRAL",
    "OTHER",
]


class CacheFreshnessMetadata(BaseModel):
    """Transparency metadata describing cached assessment state and freshness."""

    model_config = ConfigDict(extra="forbid")

    cache_hit: bool
    assessment_source: str
    generated_at_utc: datetime
    cache_age_seconds: float = Field(..., ge=0.0)
    ttl_seconds: int = Field(..., ge=0)
    stale: bool
    storage_backend: Literal["in_memory_only", "json_disk_plus_memory"]
    cache_path: str | None = None


class ObservedMeasurementsEvidence(BaseModel):
    """Strictly observed pre-index measurements available for a member."""

    model_config = ConfigDict(extra="forbid")

    confirmed_ckd_stage: CkdStageCategory | None = None
    ckd_diagnosis_status: Literal["Confirmed", "None"]
    latest_egfr: float | None = None
    latest_egfr_category: CkdStageCategory | None = None
    latest_uacr: float | None = None
    latest_uacr_category: UacrCategory | None = None
    egfr_slope_per_year_365d: float | None = None
    egfr_count_365d: int = 0
    uacr_count_365d: int = 0
    aki_history: bool | None = None
    index_datetime: datetime | None = None


class ModelPredictedRiskEvidence(BaseModel):
    """Separate 90-day and 180-day Module 11 calibrated outputs (never mixed with observations)."""

    model_config = ConfigDict(extra="forbid")

    prediction_available: bool
    combined_risk_category: RiskCategoryLiteral | None = None
    combined_category_rule: str
    horizon_90d_probability: float | None = None
    horizon_90d_risk_category: RiskCategoryLiteral | None = None
    horizon_90d_operational_tier: OperationalRiskTier | None = None
    horizon_90d_screening_flag: bool | None = None
    horizon_180d_probability: float | None = None
    horizon_180d_risk_category: RiskCategoryLiteral | None = None
    horizon_180d_operational_tier: OperationalRiskTier | None = None
    horizon_180d_screening_flag: bool | None = None
    horizon_comparison_note: str
    feature_attribution_note: str


class FollowUpGuidance(BaseModel):
    """Conservative care-management prompt aligned to operational priority tier."""

    model_config = ConfigDict(extra="forbid")

    priority_level: Literal["HIGH_PRIORITY", "MEDIUM_PRIORITY", "LOW_PRIORITY", "DATA_REVIEW"]
    recommended_actions: list[str]
    non_autonomous_notice: str


class DataFreshnessAndAvailability(BaseModel):
    """Missingness, provenance, and prediction freshness indicators for a member."""

    model_config = ConfigDict(extra="forbid")

    prediction_timestamp: datetime | None = None
    model_version: str
    dataset_version: str
    calibration_method: str
    cache_age_seconds: float = Field(..., ge=0.0)
    unavailable_fields: list[str]
    missing_optional_labs: list[str]


class MemberRiskExplanation(BaseModel):
    """Structured non-causal evidence separating observed data, predictions, and prompts."""

    model_config = ConfigDict(extra="forbid")

    summary_text: str
    observed_measurements: ObservedMeasurementsEvidence
    model_predicted_risk: ModelPredictedRiskEvidence
    care_manager_guidance: FollowUpGuidance
    data_freshness_and_availability: DataFreshnessAndAvailability


class CareManagementMemberSummary(BaseModel):
    """Prioritized queue row representing one non-test synthetic member."""

    model_config = ConfigDict(extra="forbid")

    member_ref: str
    patient_id: str
    patient_name: str | None = None
    split: Literal["train", "validation"]
    index_datetime: datetime
    prediction_available: bool
    ineligibility_reasons: list[str] = Field(default_factory=list)

    queue_priority_rank: int | None = None
    risk_category: RiskCategoryLiteral | None = None
    horizon_90d_probability: float | None = None
    horizon_90d_risk_category: RiskCategoryLiteral | None = None
    horizon_90d_operational_tier: OperationalRiskTier | None = None
    horizon_180d_probability: float | None = None
    horizon_180d_risk_category: RiskCategoryLiteral | None = None
    horizon_180d_operational_tier: OperationalRiskTier | None = None

    confirmed_ckd_stage: CkdStageCategory | None = None
    latest_egfr: float | None = None
    latest_egfr_category: CkdStageCategory | None = None
    latest_uacr: float | None = None
    latest_uacr_category: UacrCategory | None = None

    review_status: ReviewStatusLiteral = "NOT_INITIALIZED"
    review_status_note: str = REVIEW_TRACKING_NOT_INITIALIZED_NOTE
    care_manager_prompt: str
    prediction_timestamp: datetime | None = None
    unavailable_fields: list[str] = Field(default_factory=list)


class CareManagementMemberDetailResponse(BaseModel):
    """Full member risk assessment, explanation, and provenance payload."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    member: CareManagementMemberSummary
    explanation: MemberRiskExplanation
    freshness: CacheFreshnessMetadata
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    deployment_status: str = DEPLOYMENT_STATUS
    disclaimer: str = OPERATIONAL_DISCLAIMER


class CareManagementSummaryResponse(BaseModel):
    """Aggregated cohort risk breakdown and honest review tracking status."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    total_non_test_cohort_members: int = Field(..., ge=0)
    total_eligible_members_assessed: int = Field(..., ge=0)
    ineligible_or_unavailable_count: int = Field(..., ge=0)
    high_risk_count: int = Field(..., ge=0)
    medium_risk_count: int = Field(..., ge=0)
    low_risk_count: int = Field(..., ge=0)

    review_tracking_initialized: bool = False
    review_tracking_status: Literal["NOT_YET_INITIALIZED", "INITIALIZED"] = "NOT_YET_INITIALIZED"
    members_requiring_review_count: int | None = None
    members_under_review_count: int | None = None
    completed_reviews_count: int | None = None
    review_status_note: str = REVIEW_TRACKING_NOT_INITIALIZED_NOTE

    priority_rule_description: str
    model_version: str
    calibration_method: str
    dataset_version: str
    operating_mode: str
    thresholds: dict[str, float]
    freshness: CacheFreshnessMetadata
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    deployment_status: str = DEPLOYMENT_STATUS
    disclaimer: str = OPERATIONAL_DISCLAIMER


class CareManagementMemberListResponse(BaseModel):
    """Filtered, prioritized, paginated member queue response."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1)
    offset: int = Field(..., ge=0)
    returned: int = Field(..., ge=0)
    applied_filters: dict[str, str | None]
    priority_rule_description: str
    members: list[CareManagementMemberSummary]
    freshness: CacheFreshnessMetadata
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    deployment_status: str = DEPLOYMENT_STATUS
    disclaimer: str = OPERATIONAL_DISCLAIMER


# --- Module 18.5 Persistent Cohort, Assignment, Review, Calendar & Explainability Contracts ---


class OperationalCohortResponse(BaseModel):
    """Deterministic 100-member operational cohort scope and selection provenance."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    selection_rule: str
    operational_cohort_limit: int = Field(..., ge=1)
    cohort_size: int = Field(..., ge=0)
    cohort_sha256: str
    preserved_full_cache_present: bool
    member_refs: list[str]
    patient_ids: list[str]
    freshness: CacheFreshnessMetadata
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    deployment_status: str = DEPLOYMENT_STATUS
    disclaimer: str = OPERATIONAL_DISCLAIMER


class AssignmentHistoryEntry(BaseModel):
    """Immutable audit entry for member care-manager assignment or reassignment."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    previous_care_manager: str | None = None
    new_care_manager: str | None = None
    previous_status: AssignmentStatusLiteral | None = None
    new_status: AssignmentStatusLiteral
    changed_by: str
    changed_at_utc: datetime
    reason: str | None = None


class MemberAssignmentRequest(BaseModel):
    """Request to assign or reassign an operational cohort member to a care manager."""

    model_config = ConfigDict(extra="forbid")

    care_manager_id: str = Field(..., min_length=2, max_length=100)
    assigned_by: str = Field(..., min_length=2, max_length=100)
    reason: str | None = Field(default=None, max_length=500)


class MemberAssignmentRecord(BaseModel):
    """Persistent care-manager assignment state for one operational member."""

    model_config = ConfigDict(extra="forbid")

    member_ref: str
    assigned_care_manager: str | None = None
    assignment_status: AssignmentStatusLiteral
    assigned_by: str
    assigned_at_utc: datetime
    updated_at_utc: datetime
    notes: str | None = None
    reassignment_history: list[AssignmentHistoryEntry] = Field(default_factory=list)


class MemberAssignmentResponse(BaseModel):
    """API response wrapping one member's assignment state and persistence metadata."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    assignment: MemberAssignmentRecord | None = None
    assigned: bool
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class AssignmentListResponse(BaseModel):
    """List of active or historical member assignments within the operational cohort."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    total: int = Field(..., ge=0)
    assignments: list[MemberAssignmentRecord]
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class ReviewAuditEntry(BaseModel):
    """Append-only audit record for every review lifecycle transition or note update."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    action: Literal[
        "START_REVIEW",
        "UPDATE_NOTES",
        "COMPLETE_REVIEW",
        "REOPEN_REVIEW",
    ]
    actor: str
    timestamp_utc: datetime
    previous_status: ReviewStatusLiteral
    new_status: ReviewStatusLiteral
    review_notes: str | None = None
    follow_up_recommendation: str | None = None
    reason: str | None = None


class ReviewActionRequest(BaseModel):
    """Actor metadata and optional notes for lifecycle transitions."""

    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=2, max_length=100)
    review_notes: str | None = Field(default=None, max_length=2000)
    follow_up_recommendation: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)


class ReviewNotesRequest(BaseModel):
    """Save or update care-manager review notes and recommendations without completing."""

    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=2, max_length=100)
    review_notes: str = Field(..., min_length=1, max_length=2000)
    follow_up_recommendation: str | None = Field(default=None, max_length=1000)


class MemberReviewRecord(BaseModel):
    """Persistent care-manager review workflow state and full append-only audit log."""

    model_config = ConfigDict(extra="forbid")

    member_ref: str
    review_status: ReviewStatusLiteral
    review_notes: str | None = None
    follow_up_recommendation: str | None = None
    started_by: str | None = None
    started_at_utc: datetime | None = None
    completed_by: str | None = None
    completed_at_utc: datetime | None = None
    reopened_count: int = Field(default=0, ge=0)
    updated_at_utc: datetime
    last_actor: str | None = None
    history: list[ReviewAuditEntry] = Field(default_factory=list)


class MemberReviewResponse(BaseModel):
    """API response returning persistent review state and audit trail."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    review: MemberReviewRecord
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class MemberReviewHistoryResponse(BaseModel):
    """Audit trail listing all recorded review events for one operational member."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    member_ref: str
    current_status: ReviewStatusLiteral
    event_count: int = Field(..., ge=0)
    history: list[ReviewAuditEntry]
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class FollowUpCreateRequest(BaseModel):
    """Create a timezone-explicit care-manager follow-up appointment/task."""

    model_config = ConfigDict(extra="forbid")

    member_ref: str = Field(..., min_length=2, max_length=128)
    assigned_care_manager: str = Field(..., min_length=2, max_length=100)
    scheduled_at: datetime
    timezone_name: str | None = Field(default=None, max_length=64)
    follow_up_type: FollowUpTypeLiteral
    description: str = Field(..., min_length=3, max_length=500)
    created_by: str = Field(..., min_length=2, max_length=100)


class FollowUpUpdateRequest(BaseModel):
    """Reschedule or edit a scheduled follow-up entry."""

    model_config = ConfigDict(extra="forbid")

    assigned_care_manager: str | None = Field(default=None, min_length=2, max_length=100)
    scheduled_at: datetime | None = None
    timezone_name: str | None = Field(default=None, max_length=64)
    follow_up_type: FollowUpTypeLiteral | None = None
    description: str | None = Field(default=None, min_length=3, max_length=500)
    updated_by: str = Field(..., min_length=2, max_length=100)


class FollowUpStatusActionRequest(BaseModel):
    """Complete or cancel an existing scheduled follow-up entry."""

    model_config = ConfigDict(extra="forbid")

    actor: str = Field(..., min_length=2, max_length=100)
    notes: str | None = Field(default=None, max_length=500)


class FollowUpRecord(BaseModel):
    """Persistent care-manager follow-up calendar entry with explicit timezone provenance."""

    model_config = ConfigDict(extra="forbid")

    follow_up_id: str
    member_ref: str
    assigned_care_manager: str
    scheduled_at: datetime
    scheduled_at_utc: datetime
    scheduled_timezone: str
    follow_up_type: FollowUpTypeLiteral
    description: str
    status: FollowUpStatusLiteral
    created_at_utc: datetime
    updated_at_utc: datetime
    created_by: str
    updated_by: str
    completion_notes: str | None = None
    cancellation_reason: str | None = None


class FollowUpResponse(BaseModel):
    """Single follow-up item API response."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    follow_up: FollowUpRecord
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class FollowUpListResponse(BaseModel):
    """Filtered & paginated follow-up calendar listing."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1)
    offset: int = Field(..., ge=0)
    returned: int = Field(..., ge=0)
    follow_ups: list[FollowUpRecord]
    persistence_limitation: str
    status: str = STATUS_SYNTHETIC_ONLY
    disclaimer: str = OPERATIONAL_DISCLAIMER


class FeatureAttributionItem(BaseModel):
    """Verified per-feature TreeSHAP log-odds contribution paired with actual baseline value."""

    model_config = ConfigDict(extra="forbid")

    feature_name: str
    display_label: str
    observed_value: float | int | str | None = None
    missingness_flag: bool = False
    log_odds_contribution: float
    direction: Literal["increases_raw_risk", "reduces_raw_risk", "neutral"]


class HorizonExplainabilityEvidence(BaseModel):
    """Independent horizon-specific probability and real TreeSHAP evidence."""

    model_config = ConfigDict(extra="forbid")

    horizon_days: Literal[90, 180]
    calibrated_probability: float | None = None
    risk_category: RiskCategoryLiteral | None = None
    operational_tier: OperationalRiskTier | None = None
    screening_threshold: float | None = None
    max_f1_threshold: float | None = None
    attribution_available: bool
    attribution_method: str | None = None
    attribution_unavailable_reason: str | None = None
    base_margin_log_odds: float | None = None
    calibration_mapping_note: str
    top_risk_increasing_factors: list[FeatureAttributionItem] = Field(default_factory=list)
    top_risk_reducing_factors: list[FeatureAttributionItem] = Field(default_factory=list)


class MemberExplainabilityResponse(BaseModel):
    """Understandable member-level AI explanation separating observations, risks, SHAP factors & guidance."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = CARE_MANAGEMENT_SCHEMA_VERSION
    member_ref: str
    patient_id: str
    patient_name: str | None = None
    plain_language_summary: str
    observed_measurements: ObservedMeasurementsEvidence
    horizon_90d_explanation: HorizonExplainabilityEvidence
    horizon_180d_explanation: HorizonExplainabilityEvidence
    care_manager_guidance: FollowUpGuidance
    data_freshness: DataFreshnessAndAvailability
    causal_and_clinical_caveat: str
    status: str = STATUS_SYNTHETIC_ONLY
    clinical_validation_status: str = CLINICAL_VALIDATION_STATUS
    deployment_status: str = DEPLOYMENT_STATUS
    disclaimer: str = OPERATIONAL_DISCLAIMER


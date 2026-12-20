"""Risk categorization, operational priority ordering, and honest evidence builders."""

from __future__ import annotations

from datetime import datetime

from predictmed.care_management.schemas import (
    CareManagementMemberSummary,
    DataFreshnessAndAvailability,
    FollowUpGuidance,
    MemberRiskExplanation,
    ModelPredictedRiskEvidence,
    ObservedMeasurementsEvidence,
    ReviewStatusLiteral,
    RiskCategoryLiteral,
)
from predictmed.ml.prediction_schema import (
    CkdStageCategory,
    OperationalRiskTier,
    UacrCategory,
)

PRIORITY_RULE_DESCRIPTION = (
    "Operational queue sorted by: (1) prediction availability, "
    "(2) combined operational risk category (HIGH > MEDIUM > LOW, taking highest provisional tier across 90d & 180d), "
    "(3) review state once initialized (PENDING_REVIEW / IN_REVIEW before COMPLETED), "
    "(4) higher 90-day deterioration probability, "
    "(5) higher 180-day deterioration probability, "
    "(6) member identifier ascending."
)

COMBINED_CATEGORY_RULE = (
    "Highest provisional operational risk tier across independent 90-day and 180-day Module 11 predictions "
    "(HIGH >= max_f1 threshold, MEDIUM >= screening threshold, LOW < screening threshold)."
)

NON_AUTONOMOUS_NOTICE = (
    "Operational care-management prompt derived from synthetic Module 11 risk stratification only. "
    "Not an autonomous clinical diagnosis, medication order, hospitalization recommendation, or emergency directive."
)

FEATURE_ATTRIBUTION_NOTE = (
    "Individual SHAP or local feature-attribution scores are not produced by the frozen Module 11 pipeline. "
    "Baseline clinical inputs available to the model are presented separately as observed measurements without causal claims."
)

TIER_TO_CATEGORY: dict[OperationalRiskTier, RiskCategoryLiteral] = {
    "ELEVATED_SCREENING_PRIORITY": "HIGH",
    "MODERATE_MONITORING_PRIORITY": "MEDIUM",
    "BASELINE_ROUTINE_MONITORING": "LOW",
}

CATEGORY_RANK: dict[RiskCategoryLiteral, int] = {
    "HIGH": 3,
    "MEDIUM": 2,
    "LOW": 1,
}

REVIEW_PRIORITY_RANK: dict[ReviewStatusLiteral, int] = {
    "PENDING_REVIEW": 3,
    "IN_REVIEW": 2,
    "NOT_INITIALIZED": 1,
    "COMPLETED": 0,
}


def tier_to_risk_category(tier: OperationalRiskTier | None) -> RiskCategoryLiteral | None:
    if tier is None:
        return None
    return TIER_TO_CATEGORY[tier]


def combine_horizon_risk_categories(
    cat_90d: RiskCategoryLiteral | None,
    cat_180d: RiskCategoryLiteral | None,
) -> RiskCategoryLiteral | None:
    if cat_90d is None and cat_180d is None:
        return None
    r90 = CATEGORY_RANK.get(cat_90d, 0) if cat_90d else 0
    r180 = CATEGORY_RANK.get(cat_180d, 0) if cat_180d else 0
    if max(r90, r180) == 3:
        return "HIGH"
    if max(r90, r180) == 2:
        return "MEDIUM"
    return "LOW"


def priority_sort_key(member: CareManagementMemberSummary) -> tuple[int, int, int, float, float, str]:
    """Deterministic operational priority ordering key (lower tuple sorts first when using negatives cleanly)."""
    avail_rank = 0 if member.prediction_available else 1
    cat_rank = -(CATEGORY_RANK[member.risk_category] if member.risk_category else 0)
    rev_rank = -REVIEW_PRIORITY_RANK.get(member.review_status, 1)
    p90 = -(member.horizon_90d_probability if member.horizon_90d_probability is not None else -1.0)
    p180 = -(member.horizon_180d_probability if member.horizon_180d_probability is not None else -1.0)
    return (avail_rank, cat_rank, rev_rank, p90, p180, member.patient_id)


def build_follow_up_guidance(
    risk_category: RiskCategoryLiteral | None,
    *,
    prediction_available: bool,
) -> FollowUpGuidance:
    if not prediction_available or risk_category is None:
        return FollowUpGuidance(
            priority_level="DATA_REVIEW",
            recommended_actions=[
                "Verify baseline laboratory completeness and cohort eligibility criteria.",
                "Review excluded features or unconfirmed CKD staging before assigning risk priority.",
            ],
            non_autonomous_notice=NON_AUTONOMOUS_NOTICE,
        )
    if risk_category == "HIGH":
        return FollowUpGuidance(
            priority_level="HIGH_PRIORITY",
            recommended_actions=[
                "Priority care-manager review.",
                "Recommend appropriate clinician assessment alongside full clinical history.",
                "Confirm timing of upcoming renal monitoring labs.",
            ],
            non_autonomous_notice=NON_AUTONOMOUS_NOTICE,
        )
    if risk_category == "MEDIUM":
        return FollowUpGuidance(
            priority_level="MEDIUM_PRIORITY",
            recommended_actions=[
                "Review available kidney-function trends (eGFR and UACR history).",
                "Coordinate appropriate outpatient follow-up with the care team.",
            ],
            non_autonomous_notice=NON_AUTONOMOUS_NOTICE,
        )
    return FollowUpGuidance(
        priority_level="LOW_PRIORITY",
        recommended_actions=[
            "Continue routine monitoring according to the care plan.",
            "Maintain standard periodic laboratory surveillance.",
        ],
        non_autonomous_notice=NON_AUTONOMOUS_NOTICE,
    )


def build_member_explanation(
    *,
    member: CareManagementMemberSummary,
    confirmed_ckd_stage: CkdStageCategory | None,
    latest_egfr: float | None,
    latest_egfr_category: CkdStageCategory | None,
    latest_uacr: float | None,
    latest_uacr_category: UacrCategory | None,
    egfr_slope_per_year_365d: float | None,
    egfr_count_365d: int,
    uacr_count_365d: int,
    aki_history: bool | None,
    index_datetime: datetime | None,
    horizon_90d_screening_flag: bool | None,
    horizon_180d_screening_flag: bool | None,
    missing_optional_labs: list[str],
    unavailable_fields: list[str],
    model_version: str,
    dataset_version: str,
    calibration_method: str,
    cache_age_seconds: float,
) -> MemberRiskExplanation:
    observed = ObservedMeasurementsEvidence(
        confirmed_ckd_stage=confirmed_ckd_stage,
        ckd_diagnosis_status="Confirmed" if confirmed_ckd_stage is not None else "None",
        latest_egfr=latest_egfr,
        latest_egfr_category=latest_egfr_category,
        latest_uacr=latest_uacr,
        latest_uacr_category=latest_uacr_category,
        egfr_slope_per_year_365d=egfr_slope_per_year_365d,
        egfr_count_365d=egfr_count_365d,
        uacr_count_365d=uacr_count_365d,
        aki_history=aki_history,
        index_datetime=index_datetime,
    )

    if member.prediction_available and member.risk_category is not None:
        p90_pct = (
            f"{member.horizon_90d_probability * 100:.2f}%"
            if member.horizon_90d_probability is not None
            else "Unavailable"
        )
        p180_pct = (
            f"{member.horizon_180d_probability * 100:.2f}%"
            if member.horizon_180d_probability is not None
            else "Unavailable"
        )
        horizon_note = (
            f"Independent model probabilities: 90-day ({p90_pct}, category {member.horizon_90d_risk_category}) "
            f"and 180-day ({p180_pct}, category {member.horizon_180d_risk_category}). "
            "180-day horizons accumulate more potential progression events than 90-day windows."
        )
    else:
        horizon_note = (
            "Module 11 prediction could not be generated because baseline eligibility requirements were not met."
        )

    predicted = ModelPredictedRiskEvidence(
        prediction_available=member.prediction_available,
        combined_risk_category=member.risk_category,
        combined_category_rule=COMBINED_CATEGORY_RULE,
        horizon_90d_probability=member.horizon_90d_probability,
        horizon_90d_risk_category=member.horizon_90d_risk_category,
        horizon_90d_operational_tier=member.horizon_90d_operational_tier,
        horizon_90d_screening_flag=horizon_90d_screening_flag,
        horizon_180d_probability=member.horizon_180d_probability,
        horizon_180d_risk_category=member.horizon_180d_risk_category,
        horizon_180d_operational_tier=member.horizon_180d_operational_tier,
        horizon_180d_screening_flag=horizon_180d_screening_flag,
        horizon_comparison_note=horizon_note,
        feature_attribution_note=FEATURE_ATTRIBUTION_NOTE,
    )

    guidance = build_follow_up_guidance(
        member.risk_category,
        prediction_available=member.prediction_available,
    )

    egfr_str = (
        f"latest observed eGFR {latest_egfr:.1f} mL/min/1.73 m²"
        + (f" ({latest_egfr_category})" if latest_egfr_category else "")
        if latest_egfr is not None
        else "latest observed eGFR unavailable"
    )
    uacr_str = (
        f"latest UACR {latest_uacr:.1f} mg/g"
        if latest_uacr is not None
        else "latest UACR unavailable"
    )
    stage_str = (
        f"confirmed CKD stage {confirmed_ckd_stage}"
        if confirmed_ckd_stage is not None
        else "no confirmed CKD stage recorded"
    )

    if member.prediction_available and member.risk_category is not None:
        summary_text = (
            f"Observed baseline: {stage_str}, {egfr_str}, {uacr_str}. "
            f"Model prediction ({member.risk_category} operational priority): "
            f"90-day risk {member.horizon_90d_probability * 100:.2f}% "  # type: ignore[operator]
            f"and 180-day risk {member.horizon_180d_probability * 100:.2f}%. "  # type: ignore[operator]
            f"Care-management prompt: {guidance.recommended_actions[0]}"
        )
    else:
        reasons = "; ".join(member.ineligibility_reasons) or "Baseline eligibility not met."
        summary_text = (
            f"Observed baseline: {stage_str}, {egfr_str}, {uacr_str}. "
            f"Model prediction unavailable ({reasons}) Care-management prompt: {guidance.recommended_actions[0]}"
        )

    freshness = DataFreshnessAndAvailability(
        prediction_timestamp=member.prediction_timestamp,
        model_version=model_version,
        dataset_version=dataset_version,
        calibration_method=calibration_method,
        cache_age_seconds=round(cache_age_seconds, 2),
        unavailable_fields=unavailable_fields,
        missing_optional_labs=missing_optional_labs,
    )

    return MemberRiskExplanation(
        summary_text=summary_text,
        observed_measurements=observed,
        model_predicted_risk=predicted,
        care_manager_guidance=guidance,
        data_freshness_and_availability=freshness,
    )

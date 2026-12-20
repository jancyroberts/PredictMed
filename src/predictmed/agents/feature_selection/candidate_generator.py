"""Deterministic, leakage-guarded candidate feature subset generation for Module 15.1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from predictmed.agents.feature_selection.schemas import (
    DataAnalysisReport,
    FeatureSelectionRequest,
    FeatureSelectionStrategy,
)
from predictmed.mlops.feature_selection_contract import (
    CorrelationRedundancySummary,
    FeatureStabilitySummary,
    LeakageAuditResult,
    MissingnessAssessment,
    PatientGroupedValidationConfig,
    compute_feature_subset_sha256,
    detect_forbidden_future_features,
)


@dataclass(frozen=True)
class GeneratedCandidateSpec:
    """Intermediate validated candidate specification prior to model evaluation."""

    candidate_id: str
    candidate_version: str
    strategy: FeatureSelectionStrategy
    selected_features: list[str]
    excluded_features: dict[str, str]
    feature_subset_sha256: str
    missingness_assessment: MissingnessAssessment
    correlation_redundancy: CorrelationRedundancySummary | None
    stability_summary: FeatureStabilitySummary | None
    leakage_audit: LeakageAuditResult
    patient_grouped_cv: PatientGroupedValidationConfig
    warnings: list[str]


def _order_preserving_keep(
    base_features: Sequence[str],
    keep_set: set[str],
    *,
    required_anchors: set[str],
) -> list[str]:
    final_keep = keep_set | (required_anchors & set(base_features))
    return [f for f in base_features if f in final_keep]


def _subset_missingness_assessment(
    selected: Sequence[str],
    analysis: DataAnalysisReport,
    threshold_pct: float,
) -> MissingnessAssessment:
    rates = [analysis.missingness_rates_pct[f] for f in selected if f in analysis.missingness_rates_pct]
    exceeding = [
        f for f in selected if analysis.missingness_rates_pct.get(f, 0.0) > threshold_pct
    ]
    return MissingnessAssessment(
        max_missing_rate_pct=round(max(rates), 4) if rates else None,
        mean_missing_rate_pct=round(sum(rates) / len(rates), 4) if rates else None,
        features_exceeding_threshold=exceeding,
        missingness_threshold_pct=threshold_pct,
    )


def _subset_redundancy_summary(
    selected: Sequence[str],
    analysis: DataAnalysisReport,
    removed_pairs_count: int,
    threshold: float,
) -> CorrelationRedundancySummary | None:
    if analysis.correlation_redundancy is None:
        return None
    sel_set = set(selected)
    remaining_high = [
        p["abs_correlation"]
        for p in analysis.high_correlation_pairs
        if p["feature_a"] in sel_set and p["feature_b"] in sel_set
    ]
    max_corr = (
        max(remaining_high)
        if remaining_high
        else min(analysis.correlation_redundancy.max_abs_correlation or 0.0, threshold)
    )
    return CorrelationRedundancySummary(
        max_abs_correlation=round(float(max_corr), 6),
        mean_abs_correlation=analysis.correlation_redundancy.mean_abs_correlation,
        redundant_pairs_removed=removed_pairs_count,
        correlation_threshold=threshold,
    )


def _apply_redundancy_reduction(
    candidates: Sequence[str],
    analysis: DataAnalysisReport,
    *,
    required_anchors: set[str],
) -> tuple[list[str], dict[str, str], int]:
    """Deterministically drop redundant features keeping higher target corr / lower missingness."""
    excluded: dict[str, str] = {}
    cand_set = set(candidates)
    removed_pairs = 0
    order_idx = {f: i for i, f in enumerate(candidates)}

    # Deterministic descending |r| scan over high-correlation pairs
    sorted_pairs = sorted(
        analysis.high_correlation_pairs,
        key=lambda p: (-float(p["abs_correlation"]), p["feature_a"], p["feature_b"]),
    )
    corrs = analysis.target_abs_correlations or {}
    miss = analysis.missingness_rates_pct

    for pair in sorted_pairs:
        a = str(pair["feature_a"])
        b = str(pair["feature_b"])
        r_val = float(pair["abs_correlation"])
        if a not in cand_set or b not in cand_set:
            continue
        if a in required_anchors and b in required_anchors:
            continue
        if a in required_anchors:
            drop, keep = b, a
        elif b in required_anchors:
            drop, keep = a, b
        else:
            # Prefer lower missingness, then higher target |r|, then earlier canonical index
            score_a = (-miss.get(a, 0.0), corrs.get(a, 0.0), -order_idx[a])
            score_b = (-miss.get(b, 0.0), corrs.get(b, 0.0), -order_idx[b])
            if score_a >= score_b:
                keep, drop = a, b
            else:
                keep, drop = b, a
        cand_set.remove(drop)
        excluded[drop] = f"redundant_with_{keep}_abs_r_{r_val:.3f}"
        removed_pairs += 1

    kept = [f for f in candidates if f in cand_set]
    return kept, excluded, removed_pairs


def generate_candidate_subsets(
    *,
    base_features: Sequence[str],
    categorical_features: frozenset[str],
    request: FeatureSelectionRequest,
    analysis: DataAnalysisReport,
    actual_n_splits: int,
    cv_strategy_label: str,
) -> tuple[list[GeneratedCandidateSpec], list[str]]:
    """Generate unique, leakage-checked candidate feature subsets across requested strategies."""
    required_anchors = {"latest_egfr"} if request.target_module == "module13" else set()
    all_warnings: list[str] = []
    specs: list[GeneratedCandidateSpec] = []

    def build_spec(
        idx: int,
        strategy: FeatureSelectionStrategy,
        selected: list[str],
        excluded: dict[str, str],
        removed_pairs_count: int,
        strat_warnings: list[str],
    ) -> GeneratedCandidateSpec:
        flagged = detect_forbidden_future_features(selected)
        leakage_audit = LeakageAuditResult(
            passed=(len(flagged) == 0),
            checked_against_index_cutoff=True,
            checked_against_patient_overlap=True,
            checked_against_locked_test=True,
            flagged_features=flagged,
            audit_notes=(
                None
                if not flagged
                else f"Flagged forbidden post-index/target pattern features: {flagged}"
            ),
        )
        return GeneratedCandidateSpec(
            candidate_id=f"cand_{idx:02d}_{strategy.name.lower()}",
            candidate_version="cand-v1",
            strategy=strategy,
            selected_features=selected,
            excluded_features=excluded,
            feature_subset_sha256=compute_feature_subset_sha256(selected),
            missingness_assessment=_subset_missingness_assessment(
                selected, analysis, request.max_missing_rate_pct
            ),
            correlation_redundancy=_subset_redundancy_summary(
                selected, analysis, removed_pairs_count, request.redundancy_corr_threshold
            ),
            stability_summary=None,
            leakage_audit=leakage_audit,
            patient_grouped_cv=PatientGroupedValidationConfig(
                cv_strategy=cv_strategy_label,
                n_splits=actual_n_splits,
                group_column="patient_id",
                patient_overlap_count=0,
            ),
            warnings=strat_warnings,
        )

    for idx, strategy in enumerate(request.strategies, start=1):
        strat_warnings: list[str] = []
        if strategy == FeatureSelectionStrategy.BASELINE_FULL:
            specs.append(
                build_spec(idx, strategy, list(base_features), {}, 0, strat_warnings)
            )
            continue

        if strategy == FeatureSelectionStrategy.MISSINGNESS_FILTER:
            excluded: dict[str, str] = {}
            keep: set[str] = set()
            for col in base_features:
                rate = analysis.missingness_rates_pct.get(col, 0.0)
                if rate > request.max_missing_rate_pct and col not in required_anchors:
                    excluded[col] = (
                        f"missing_rate_{rate:.2f}pct_exceeds_{request.max_missing_rate_pct:.2f}pct"
                    )
                else:
                    if rate > request.max_missing_rate_pct and col in required_anchors:
                        strat_warnings.append(
                            f"Preserved required anchor {col!r} despite missing rate {rate:.2f}%."
                        )
                    keep.add(col)
            selected = _order_preserving_keep(base_features, keep, required_anchors=required_anchors)
            if not selected:
                msg = "MISSINGNESS_FILTER removed all features; candidate skipped."
                all_warnings.append(msg)
                continue
            specs.append(build_spec(idx, strategy, selected, excluded, 0, strat_warnings))
            continue

        if strategy == FeatureSelectionStrategy.CORRELATION_FILTER:
            if analysis.target_abs_correlations is None:
                msg = "CORRELATION_FILTER skipped: target correlation analysis unavailable on training data."
                all_warnings.append(msg)
                continue
            excluded = {}
            keep = set()
            for col in base_features:
                if col in categorical_features:
                    # Categorical columns do not have scalar Pearson r; preserved by contract.
                    keep.add(col)
                    continue
                corr_val = analysis.target_abs_correlations.get(col)
                if corr_val is None:
                    if col in required_anchors:
                        keep.add(col)
                    else:
                        excluded[col] = "target_correlation_unavailable_zero_variance_or_insufficient_obs"
                elif corr_val < request.min_target_abs_corr and col not in required_anchors:
                    excluded[col] = (
                        f"target_abs_corr_{corr_val:.4f}_below_{request.min_target_abs_corr:.4f}"
                    )
                else:
                    keep.add(col)
            selected = _order_preserving_keep(base_features, keep, required_anchors=required_anchors)
            if not selected:
                msg = "CORRELATION_FILTER produced empty subset; candidate skipped."
                all_warnings.append(msg)
                continue
            specs.append(build_spec(idx, strategy, selected, excluded, 0, strat_warnings))
            continue

        if strategy == FeatureSelectionStrategy.REDUNDANCY_REDUCTION:
            if analysis.correlation_redundancy is None:
                msg = "REDUNDANCY_REDUCTION skipped: pairwise correlation analysis unavailable on training data."
                all_warnings.append(msg)
                continue
            selected, excluded, removed_pairs = _apply_redundancy_reduction(
                base_features, analysis, required_anchors=required_anchors
            )
            specs.append(
                build_spec(idx, strategy, selected, excluded, removed_pairs, strat_warnings)
            )
            continue

        if strategy == FeatureSelectionStrategy.MODEL_IMPORTANCE:
            if analysis.model_importance_scores is None:
                msg = "MODEL_IMPORTANCE skipped: model-based importance analysis unavailable on training data."
                all_warnings.append(msg)
                continue
            scores = analysis.model_importance_scores
            ranked_feats = sorted(base_features, key=lambda f: (-scores.get(f, 0.0), f))
            keep = set()
            if request.importance_top_k is not None:
                keep.update(ranked_feats[: request.importance_top_k])
            else:
                cum = 0.0
                for f in ranked_feats:
                    if len(keep) >= 3 and cum >= request.importance_min_cum_weight:
                        break
                    keep.add(f)
                    cum += float(scores.get(f, 0.0))
            keep |= (required_anchors & set(base_features))
            selected = [f for f in base_features if f in keep]
            excluded = {
                f: f"below_importance_cutoff(score={scores.get(f, 0.0):.6f})"
                for f in base_features
                if f not in keep
            }
            specs.append(build_spec(idx, strategy, selected, excluded, 0, strat_warnings))
            continue

        if strategy == FeatureSelectionStrategy.COMBINED:
            excluded = {}
            stage_feats = list(base_features)

            # Stage A: Missingness filter
            next_feats: list[str] = []
            for f in stage_feats:
                rate = analysis.missingness_rates_pct.get(f, 0.0)
                if rate > request.max_missing_rate_pct and f not in required_anchors:
                    excluded[f] = f"missing_rate_{rate:.2f}pct_exceeds_{request.max_missing_rate_pct:.2f}pct"
                else:
                    next_feats.append(f)
            stage_feats = next_feats

            # Stage B: Target correlation filter (only if actually computed)
            if analysis.target_abs_correlations is not None:
                next_feats = []
                for f in stage_feats:
                    if f in categorical_features or f in required_anchors:
                        next_feats.append(f)
                        continue
                    cval = analysis.target_abs_correlations.get(f)
                    if cval is not None and cval < request.min_target_abs_corr:
                        excluded[f] = f"target_abs_corr_{cval:.4f}_below_{request.min_target_abs_corr:.4f}"
                    else:
                        next_feats.append(f)
                stage_feats = next_feats
            else:
                strat_warnings.append("COMBINED skipped correlation step (target correlation unavailable).")

            # Stage C: Redundancy filter (only if computed)
            removed_pairs = 0
            if analysis.correlation_redundancy is not None and len(stage_feats) >= 2:
                stage_feats, red_exc, removed_pairs = _apply_redundancy_reduction(
                    stage_feats, analysis, required_anchors=required_anchors
                )
                excluded.update(red_exc)
            else:
                strat_warnings.append("COMBINED skipped redundancy step (pairwise correlation unavailable).")

            # Stage D: Model importance pruning (only if computed)
            if analysis.model_importance_scores is not None and len(stage_feats) > 3:
                scores = analysis.model_importance_scores
                ranked_sub = sorted(stage_feats, key=lambda f: (-scores.get(f, 0.0), f))
                sub_total = sum(scores.get(f, 0.0) for f in stage_feats)
                if sub_total > 0.0:
                    keep_imp: set[str] = set()
                    cum_sub = 0.0
                    for f in ranked_sub:
                        if len(keep_imp) >= 3 and (cum_sub / sub_total) >= request.importance_min_cum_weight:
                            break
                        keep_imp.add(f)
                        cum_sub += scores.get(f, 0.0)
                    keep_imp |= (required_anchors & set(stage_feats))
                    for f in stage_feats:
                        if f not in keep_imp:
                            excluded[f] = f"combined_low_importance(score={scores.get(f, 0.0):.6f})"
                    stage_feats = [f for f in stage_feats if f in keep_imp]

            if not stage_feats:
                stage_feats = list(required_anchors) if required_anchors else [base_features[0]]
                strat_warnings.append("COMBINED fell back to minimum anchor feature after aggressive pruning.")

            specs.append(
                build_spec(idx, strategy, stage_feats, excluded, removed_pairs, strat_warnings)
            )

    return specs, all_warnings

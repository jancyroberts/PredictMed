"""Leakage-free forecast target selection, dialysis censoring, and sensitivity audit."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from predictmed.forecasting.config import (
    AKI_PROXIMITY_DAYS,
    EXTREME_CHANGE_THRESHOLD_EGFR,
)


TargetStatus = Literal[
    "observed",
    "censored_dialysis",
    "censored_administrative",
    "missing_followup",
    "chronology_invalid",
    "duplicate_blocked",
]


@dataclass(frozen=True)
class EgfrObservation:
    """Single canonical eGFR measurement with encounter and timestamps."""

    result_id: str
    encounter_id: str
    collection_datetime: datetime
    report_datetime: datetime
    value: float
    is_outpatient: bool


@dataclass(frozen=True)
class WindowSelectionResult:
    """Result of resolving candidate observations inside a target tolerance window."""

    selected: EgfrObservation | None
    obs_count: int
    window_mean: float | None
    has_duplicate_timestamp_collision: bool


@dataclass(frozen=True)
class ForecastTargetRecord:
    """Target value, censoring category, and audit flags for one (index, horizon)."""

    horizon_days: int
    tolerance_days: int
    target_anchor_datetime: datetime
    target_egfr: float | None
    target_delta_egfr: float | None
    target_status: TargetStatus
    eligible_for_forecasting: bool
    target_result_id: str | None
    target_collection_datetime: datetime | None
    target_report_datetime: datetime | None
    target_delta_days: float | None
    target_horizon_elapsed_days: float | None
    target_window_obs_count: int
    target_window_mean_egfr: float | None
    censored_dialysis: bool
    dialysis_date: str | None
    censored_administrative: bool
    lost_to_followup: bool
    index_in_aki_window: bool
    target_in_aki_window: bool
    is_extreme_change_gt30: bool
    is_chronology_valid: bool
    has_duplicate_target_collision: bool


def is_in_aki_episode_or_proximity(
    obs_dt: datetime,
    aki_windows: list[tuple[date, date]],
    aki_diag_dates: list[date],
    proximity_days: int = AKI_PROXIMITY_DAYS,
) -> bool:
    """Check whether observation collection date falls in or near an AKI episode."""
    d = obs_dt.date()
    if any(a0 <= d <= a1 for a0, a1 in aki_windows):
        return True
    return any(abs((d - ad).days) <= proximity_days for ad in aki_diag_dates)


def select_window_target(
    future_outpatient_obs: list[EgfrObservation],
    target_anchor_dt: datetime,
    tolerance_days: int,
    dialysis_dt: datetime | None,
) -> WindowSelectionResult:
    """Select nearest pre-dialysis outpatient eGFR inside [target-tol, target+tol].

    Tie-breaking is strictly deterministic:
      1. Minimum absolute temporal distance |collection_datetime - target_anchor_dt|
      2. Earlier collection_datetime
      3. Lexicographically smallest result_id
    """
    lo = target_anchor_dt - timedelta(days=tolerance_days)
    hi = target_anchor_dt + timedelta(days=tolerance_days)

    candidates = [
        o
        for o in future_outpatient_obs
        if o.is_outpatient
        and lo <= o.collection_datetime <= hi
        and (dialysis_dt is None or o.collection_datetime < dialysis_dt)
    ]
    if not candidates:
        return WindowSelectionResult(
            selected=None,
            obs_count=0,
            window_mean=None,
            has_duplicate_timestamp_collision=False,
        )

    seen_ts: set[datetime] = set()
    has_dup_ts = False
    for o in candidates:
        if o.collection_datetime in seen_ts:
            has_dup_ts = True
            break
        seen_ts.add(o.collection_datetime)

    nearest = min(
        candidates,
        key=lambda o: (
            abs((o.collection_datetime - target_anchor_dt).total_seconds()),
            o.collection_datetime,
            o.result_id,
        ),
    )
    mean_val = sum(o.value for o in candidates) / len(candidates)
    return WindowSelectionResult(
        selected=nearest,
        obs_count=len(candidates),
        window_mean=round(float(mean_val), 4),
        has_duplicate_timestamp_collision=has_dup_ts,
    )


def evaluate_horizon_target_for_index(
    *,
    index_obs: EgfrObservation,
    future_outpatient_obs: list[EgfrObservation],
    horizon_days: int,
    tolerance_days: int,
    dialysis_dt: datetime | None,
    study_max_collection_dt: datetime,
    aki_windows: list[tuple[date, date]],
    aki_diag_dates: list[date],
) -> ForecastTargetRecord:
    """Resolve future eGFR target and explicit censoring/quality state for one index visit."""
    target_anchor_dt = index_obs.collection_datetime + timedelta(days=horizon_days)
    hi = target_anchor_dt + timedelta(days=tolerance_days)
    index_in_aki = is_in_aki_episode_or_proximity(
        index_obs.collection_datetime, aki_windows, aki_diag_dates
    )

    dialysis_date_str = dialysis_dt.date().isoformat() if dialysis_dt is not None else None

    sel = select_window_target(
        future_outpatient_obs=future_outpatient_obs,
        target_anchor_dt=target_anchor_dt,
        tolerance_days=tolerance_days,
        dialysis_dt=dialysis_dt,
    )

    # Dialysis censoring: maintenance dialysis started on/before window close with no
    # pre-dialysis outpatient observation inside the window (never fabricate eGFR post-dialysis).
    if sel.selected is None:
        if dialysis_dt is not None and dialysis_dt <= hi:
            return ForecastTargetRecord(
                horizon_days=horizon_days,
                tolerance_days=tolerance_days,
                target_anchor_datetime=target_anchor_dt,
                target_egfr=None,
                target_delta_egfr=None,
                target_status="censored_dialysis",
                eligible_for_forecasting=False,
                target_result_id=None,
                target_collection_datetime=None,
                target_report_datetime=None,
                target_delta_days=None,
                target_horizon_elapsed_days=None,
                target_window_obs_count=0,
                target_window_mean_egfr=None,
                censored_dialysis=True,
                dialysis_date=dialysis_date_str,
                censored_administrative=False,
                lost_to_followup=False,
                index_in_aki_window=index_in_aki,
                target_in_aki_window=False,
                is_extreme_change_gt30=False,
                is_chronology_valid=True,
                has_duplicate_target_collision=False,
            )

        if target_anchor_dt + timedelta(days=tolerance_days) > study_max_collection_dt:
            return ForecastTargetRecord(
                horizon_days=horizon_days,
                tolerance_days=tolerance_days,
                target_anchor_datetime=target_anchor_dt,
                target_egfr=None,
                target_delta_egfr=None,
                target_status="censored_administrative",
                eligible_for_forecasting=False,
                target_result_id=None,
                target_collection_datetime=None,
                target_report_datetime=None,
                target_delta_days=None,
                target_horizon_elapsed_days=None,
                target_window_obs_count=0,
                target_window_mean_egfr=None,
                censored_dialysis=False,
                dialysis_date=dialysis_date_str,
                censored_administrative=True,
                lost_to_followup=False,
                index_in_aki_window=index_in_aki,
                target_in_aki_window=False,
                is_extreme_change_gt30=False,
                is_chronology_valid=True,
                has_duplicate_target_collision=False,
            )

        return ForecastTargetRecord(
            horizon_days=horizon_days,
            tolerance_days=tolerance_days,
            target_anchor_datetime=target_anchor_dt,
            target_egfr=None,
            target_delta_egfr=None,
            target_status="missing_followup",
            eligible_for_forecasting=False,
            target_result_id=None,
            target_collection_datetime=None,
            target_report_datetime=None,
            target_delta_days=None,
            target_horizon_elapsed_days=None,
            target_window_obs_count=0,
            target_window_mean_egfr=None,
            censored_dialysis=False,
            dialysis_date=dialysis_date_str,
            censored_administrative=False,
            lost_to_followup=True,
            index_in_aki_window=index_in_aki,
            target_in_aki_window=False,
            is_extreme_change_gt30=False,
            is_chronology_valid=True,
            has_duplicate_target_collision=False,
        )

    tgt = sel.selected
    chron_ok = (
        tgt.collection_datetime > index_obs.collection_datetime
        and tgt.collection_datetime > index_obs.report_datetime
        and tgt.report_datetime >= tgt.collection_datetime
        and tgt.report_datetime > index_obs.report_datetime
        and (dialysis_dt is None or tgt.collection_datetime < dialysis_dt)
    )
    if not chron_ok:
        return ForecastTargetRecord(
            horizon_days=horizon_days,
            tolerance_days=tolerance_days,
            target_anchor_datetime=target_anchor_dt,
            target_egfr=None,
            target_delta_egfr=None,
            target_status="chronology_invalid",
            eligible_for_forecasting=False,
            target_result_id=tgt.result_id,
            target_collection_datetime=tgt.collection_datetime,
            target_report_datetime=tgt.report_datetime,
            target_delta_days=None,
            target_horizon_elapsed_days=None,
            target_window_obs_count=sel.obs_count,
            target_window_mean_egfr=sel.window_mean,
            censored_dialysis=False,
            dialysis_date=dialysis_date_str,
            censored_administrative=False,
            lost_to_followup=False,
            index_in_aki_window=index_in_aki,
            target_in_aki_window=False,
            is_extreme_change_gt30=False,
            is_chronology_valid=False,
            has_duplicate_target_collision=sel.has_duplicate_timestamp_collision,
        )

    if sel.has_duplicate_timestamp_collision:
        return ForecastTargetRecord(
            horizon_days=horizon_days,
            tolerance_days=tolerance_days,
            target_anchor_datetime=target_anchor_dt,
            target_egfr=None,
            target_delta_egfr=None,
            target_status="duplicate_blocked",
            eligible_for_forecasting=False,
            target_result_id=tgt.result_id,
            target_collection_datetime=tgt.collection_datetime,
            target_report_datetime=tgt.report_datetime,
            target_delta_days=None,
            target_horizon_elapsed_days=None,
            target_window_obs_count=sel.obs_count,
            target_window_mean_egfr=sel.window_mean,
            censored_dialysis=False,
            dialysis_date=dialysis_date_str,
            censored_administrative=False,
            lost_to_followup=False,
            index_in_aki_window=index_in_aki,
            target_in_aki_window=False,
            is_extreme_change_gt30=False,
            is_chronology_valid=True,
            has_duplicate_target_collision=True,
        )

    delta_days = round(
        (tgt.collection_datetime - target_anchor_dt).total_seconds() / 86400.0, 4
    )
    elapsed_days = round(
        (tgt.collection_datetime - index_obs.collection_datetime).total_seconds() / 86400.0,
        4,
    )
    delta_egfr = round(float(tgt.value - index_obs.value), 4)
    tgt_in_aki = is_in_aki_episode_or_proximity(
        tgt.collection_datetime, aki_windows, aki_diag_dates
    )
    extreme = abs(delta_egfr) > EXTREME_CHANGE_THRESHOLD_EGFR

    return ForecastTargetRecord(
        horizon_days=horizon_days,
        tolerance_days=tolerance_days,
        target_anchor_datetime=target_anchor_dt,
        target_egfr=round(float(tgt.value), 4),
        target_delta_egfr=delta_egfr,
        target_status="observed",
        eligible_for_forecasting=True,
        target_result_id=tgt.result_id,
        target_collection_datetime=tgt.collection_datetime,
        target_report_datetime=tgt.report_datetime,
        target_delta_days=delta_days,
        target_horizon_elapsed_days=elapsed_days,
        target_window_obs_count=sel.obs_count,
        target_window_mean_egfr=sel.window_mean,
        censored_dialysis=False,
        dialysis_date=dialysis_date_str,
        censored_administrative=False,
        lost_to_followup=False,
        index_in_aki_window=index_in_aki,
        target_in_aki_window=tgt_in_aki,
        is_extreme_change_gt30=extreme,
        is_chronology_valid=True,
        has_duplicate_target_collision=False,
    )

"""Time-aware laboratory trend and transient-fluctuation calculations."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import stdev
from typing import Literal

from pydantic import BaseModel, ConfigDict

from predictmed.features.point_in_time import PointInTimeObservation, to_naive_utc


PRIMARY_LOOKBACK_DAYS = 365
SUMMARY_WINDOW_DAYS = (90, 180)
MIN_PAIRWISE_SPAN_DAYS = 30.0
MIN_OLS_COUNT = 3
MIN_OLS_SPAN_DAYS = 90.0
DAYS_PER_YEAR = 365.25


class NumericTrendMetrics(BaseModel):
    """Time-aware longitudinal trend statistics for one numeric parameter."""

    model_config = ConfigDict(extra="forbid")

    latest_value: float | None = None
    previous_value: float | None = None
    abs_change_last: float | None = None
    pct_change_last: float | None = None
    abs_change_from_earliest: float | None = None
    pct_change_from_earliest: float | None = None
    pairwise_annualized_rate: float | None = None
    ols_slope_per_year: float | None = None
    ols_r2: float | None = None
    mean_90d: float | None = None
    mean_180d: float | None = None
    mean_365d: float | None = None
    time_weighted_mean_90d: float | None = None
    time_weighted_mean_180d: float | None = None
    time_weighted_mean_365d: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    std_value: float | None = None
    obs_count: int = 0
    obs_count_90d: int = 0
    obs_count_180d: int = 0
    days_since_latest: float | None = None
    days_between_last_two: float | None = None
    observation_span_days: float = 0.0
    is_missing: bool = True
    has_sufficient_history: bool = False


class EgfrTransientFeatures(BaseModel):
    """Descriptive features capturing prior eGFR drops and subsequent recovery.

    Purely mathematical/descriptive; does NOT assign clinical AKI or CKD labels.
    """

    model_config = ConfigDict(extra="forbid")

    egfr_historical_min: float | None = None
    egfr_historical_max: float | None = None
    egfr_rebound_from_min: float | None = None
    egfr_rebound_pct_from_min: float | None = None
    egfr_chronological_max_drop_pct: float | None = None
    egfr_prior_drop_with_recovery_flag: bool = False
    egfr_long_term_direction: Literal[
        "declining",
        "increasing",
        "stable",
        "insufficient_history",
    ] = "insufficient_history"


def _simple_mean(points: list[tuple[datetime, float]]) -> float | None:
    if not points:
        return None
    return float(sum(v for _, v in points) / len(points))


def _time_weighted_mean(points: list[tuple[datetime, float]]) -> float | None:
    """Compute trapezoidal calendar-time-weighted average over irregular intervals."""
    if not points:
        return None
    if len(points) == 1:
        return float(points[0][1])

    total_area = 0.0
    total_seconds = 0.0
    for idx in range(len(points) - 1):
        t_a, v_a = points[idx]
        t_b, v_b = points[idx + 1]
        dt_sec = (t_b - t_a).total_seconds()
        if dt_sec > 0.0:
            total_area += 0.5 * (v_a + v_b) * dt_sec
            total_seconds += dt_sec

    if total_seconds <= 0.0:
        return _simple_mean(points)
    return float(total_area / total_seconds)


def _ols_slope_and_r2(points: list[tuple[datetime, float]]) -> tuple[float | None, float | None]:
    """Fit ordinary least squares slope (units/year) over actual elapsed collection time."""
    if len(points) < MIN_OLS_COUNT:
        return None, None
    t_first = points[0][0]
    t_last = points[-1][0]
    span_days = (t_last - t_first).total_seconds() / 86400.0
    if span_days < MIN_OLS_SPAN_DAYS:
        return None, None

    xs = [((t - t_first).total_seconds() / 86400.0) / DAYS_PER_YEAR for t, _ in points]
    ys = [v for _, v in points]

    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    sxx = sum((x - x_mean) ** 2 for x in xs)
    if sxx <= 0.0:
        return None, None

    sxy = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    slope = sxy / sxx

    syy = sum((y - y_mean) ** 2 for y in ys)
    if syy <= 0.0:
        r2 = 1.0 if math.isclose(slope, 0.0, abs_tol=1e-12) else None
    else:
        intercept = y_mean - slope * x_mean
        ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))
        r2 = max(0.0, min(1.0, 1.0 - (ss_res / syy)))

    return float(slope), (float(r2) if r2 is not None else None)


def compute_numeric_trends(
    observations: list[PointInTimeObservation],
    index_date: datetime | date,
    lookback_days: int = PRIMARY_LOOKBACK_DAYS,
) -> NumericTrendMetrics:
    """Compute time-aware trend metrics for a single parameter inside [t0-lookback, t0]."""
    t0 = to_naive_utc(index_date)
    window_start = t0 - timedelta(days=lookback_days)

    valid_points = sorted(
        (
            (to_naive_utc(obs.collection_datetime), float(obs.standardized_value))
            for obs in observations
            if obs.standardized_value is not None
            and not obs.is_implausible
            and not obs.unit_conversion_error
            and window_start <= to_naive_utc(obs.collection_datetime) <= t0
        ),
        key=lambda item: item[0],
    )

    if not valid_points:
        return NumericTrendMetrics(obs_count=0, is_missing=True, has_sufficient_history=False)

    n = len(valid_points)
    t_first, v_first = valid_points[0]
    t_latest, v_latest = valid_points[-1]
    span_days = (t_latest - t_first).total_seconds() / 86400.0
    days_since_latest = (t0 - t_latest).total_seconds() / 86400.0

    pts_90 = [(t, v) for t, v in valid_points if t >= (t0 - timedelta(days=90))]
    pts_180 = [(t, v) for t, v in valid_points if t >= (t0 - timedelta(days=180))]
    vals = [v for _, v in valid_points]

    prev_val: float | None = None
    abs_last: float | None = None
    pct_last: float | None = None
    abs_earliest: float | None = None
    pct_earliest: float | None = None
    pairwise_rate: float | None = None
    days_last_two: float | None = None
    std_val: float | None = None

    if n >= 2:
        t_prev, prev_val = valid_points[-2]
        abs_last = v_latest - prev_val
        pct_last = (100.0 * abs_last / prev_val) if prev_val != 0.0 else None

        abs_earliest = v_latest - v_first
        pct_earliest = (100.0 * abs_earliest / v_first) if v_first != 0.0 else None

        days_last_two = (t_latest - t_prev).total_seconds() / 86400.0
        if days_last_two >= MIN_PAIRWISE_SPAN_DAYS:
            pairwise_rate = abs_last / (days_last_two / DAYS_PER_YEAR)

        std_val = float(stdev(vals))

    ols_slope, ols_r2 = _ols_slope_and_r2(valid_points)
    has_sufficient = (n >= MIN_OLS_COUNT) and (span_days >= MIN_OLS_SPAN_DAYS)

    return NumericTrendMetrics(
        latest_value=v_latest,
        previous_value=prev_val,
        abs_change_last=abs_last,
        pct_change_last=pct_last,
        abs_change_from_earliest=abs_earliest,
        pct_change_from_earliest=pct_earliest,
        pairwise_annualized_rate=pairwise_rate,
        ols_slope_per_year=ols_slope,
        ols_r2=ols_r2,
        mean_90d=_simple_mean(pts_90),
        mean_180d=_simple_mean(pts_180),
        mean_365d=_simple_mean(valid_points),
        time_weighted_mean_90d=_time_weighted_mean(pts_90),
        time_weighted_mean_180d=_time_weighted_mean(pts_180),
        time_weighted_mean_365d=_time_weighted_mean(valid_points),
        min_value=float(min(vals)),
        max_value=float(max(vals)),
        std_value=std_val,
        obs_count=n,
        obs_count_90d=len(pts_90),
        obs_count_180d=len(pts_180),
        days_since_latest=days_since_latest,
        days_between_last_two=days_last_two,
        observation_span_days=span_days,
        is_missing=False,
        has_sufficient_history=has_sufficient,
    )


def compute_egfr_transient_features(
    egfr_observations: list[PointInTimeObservation],
    egfr_trends: NumericTrendMetrics,
    index_date: datetime | date,
    lookback_days: int = PRIMARY_LOOKBACK_DAYS,
) -> EgfrTransientFeatures:
    """Compute descriptive eGFR drop/recovery indicators without clinical labels."""
    t0 = to_naive_utc(index_date)
    window_start = t0 - timedelta(days=lookback_days)

    valid_points = sorted(
        (
            (to_naive_utc(obs.collection_datetime), float(obs.standardized_value))
            for obs in egfr_observations
            if obs.standardized_value is not None
            and not obs.is_implausible
            and not obs.unit_conversion_error
            and window_start <= to_naive_utc(obs.collection_datetime) <= t0
        ),
        key=lambda item: item[0],
    )

    if not valid_points:
        return EgfrTransientFeatures()

    vals = [v for _, v in valid_points]
    hist_min = float(min(vals))
    hist_max = float(max(vals))
    latest = vals[-1]

    rebound_abs = float(latest - hist_min)
    rebound_pct = float(100.0 * rebound_abs / hist_min) if hist_min > 0.0 else None

    # Chronological peak-to-subsequent-trough drop (%)
    running_peak = vals[0]
    max_drop_pct = 0.0
    for v in vals[1:]:
        if v > running_peak:
            running_peak = v
        elif running_peak > 0.0:
            drop_pct = 100.0 * (v - running_peak) / running_peak
            if drop_pct < max_drop_pct:
                max_drop_pct = drop_pct

    prior_drop_recovery = (max_drop_pct <= -10.0) and (rebound_abs > 0.0)

    if egfr_trends.ols_slope_per_year is None:
        direction: Literal["declining", "increasing", "stable", "insufficient_history"] = (
            "insufficient_history"
        )
    elif egfr_trends.ols_slope_per_year <= -1.0:
        direction = "declining"
    elif egfr_trends.ols_slope_per_year >= 1.0:
        direction = "increasing"
    else:
        direction = "stable"

    return EgfrTransientFeatures(
        egfr_historical_min=hist_min,
        egfr_historical_max=hist_max,
        egfr_rebound_from_min=rebound_abs,
        egfr_rebound_pct_from_min=rebound_pct,
        egfr_chronological_max_drop_pct=float(max_drop_pct),
        egfr_prior_drop_with_recovery_flag=prior_drop_recovery,
        egfr_long_term_direction=direction,
    )

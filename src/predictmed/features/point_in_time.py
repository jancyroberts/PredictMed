"""Strict point-in-time filtering and duplicate resolution (leakage prevention)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from predictmed.features.validation import aggregate_duplicate_timestamp_values


MissingReportPolicy = Literal["exclude", "fallback_to_collection_with_flag"]


def to_naive_utc(value: datetime | date) -> datetime:
    """Normalize date/datetime values to naive UTC datetime without inventing TZ."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    return datetime(value.year, value.month, value.day)


class PointInTimeObservation(BaseModel):
    """Standardized clinical observation carrying dual collection/report timestamps."""

    model_config = ConfigDict(extra="forbid")

    record_id: str
    patient_id: str
    test_code: str
    collection_datetime: datetime
    report_datetime: datetime | None = None
    standardized_value: float | None = None
    standardized_unit: str | None = None
    qualitative_text: str | None = None
    unit_conversion_error: bool = False
    is_implausible: bool = False
    source_table: str = "lab_results"


class PointInTimeFilterResult(BaseModel):
    """Eligible observations inside [t0 - lookback_days, t0] plus audit counters."""

    model_config = ConfigDict(extra="forbid")

    eligible_observations: list[PointInTimeObservation] = Field(default_factory=list)
    excluded_future_collection_count: int = 0
    excluded_delayed_report_count: int = 0
    excluded_missing_report_count: int = 0
    excluded_outside_lookback_count: int = 0
    missing_report_timestamp_count: int = 0
    duplicate_observation_count: int = 0
    unit_conversion_error_count: int = 0
    invalid_value_count: int = 0
    source_record_ids: list[str] = Field(default_factory=list)


def filter_observations_point_in_time(
    observations: list[PointInTimeObservation],
    index_date: datetime | date,
    lookback_days: int = 365,
    *,
    missing_report_policy: MissingReportPolicy = "fallback_to_collection_with_flag",
) -> PointInTimeFilterResult:
    """Filter observations strictly by availability <= index_date and lookback window.

    Rules enforced:
    1. Any observation with ``collection_datetime > t0`` is excluded.
    2. Any observation with ``report_datetime > t0`` is excluded (even if collected <= t0).
    3. Older/streaming observations lacking ``report_datetime`` are counted explicitly
       and either excluded (``missing_report_policy="exclude"``) or gated by
       ``collection_datetime <= t0`` with ``missing_report_timestamp_count`` incremented.
    4. Observations earlier than ``t0 - lookback_days`` are excluded from the window.
    5. Exact duplicate ``record_id`` rows are collapsed; distinct ``record_id`` rows
       at identical ``(test_code, collection_datetime)`` are flagged and resolved
       deterministically (latest ``report_datetime``, then median numeric value).
    """
    if lookback_days <= 0:
        raise ValueError("lookback_days must be a positive integer")

    t0 = to_naive_utc(index_date)
    from datetime import timedelta

    window_start = t0 - timedelta(days=lookback_days)

    excluded_future_col = 0
    excluded_delayed_rep = 0
    excluded_missing_rep = 0
    excluded_outside_win = 0
    missing_rep_used = 0
    unit_err_count = 0
    invalid_val_count = 0

    seen_record_ids: set[str] = set()
    window_candidates: list[PointInTimeObservation] = []

    for obs in observations:
        col_dt = to_naive_utc(obs.collection_datetime)
        rep_dt = to_naive_utc(obs.report_datetime) if obs.report_datetime is not None else None

        if col_dt > t0:
            excluded_future_col += 1
            continue

        if rep_dt is not None:
            if rep_dt > t0:
                excluded_delayed_rep += 1
                continue
        else:
            if missing_report_policy == "exclude":
                excluded_missing_rep += 1
                continue
            missing_rep_used += 1

        if col_dt < window_start:
            excluded_outside_win += 1
            continue

        dedup_key = f"{obs.source_table}:{obs.record_id}"
        if dedup_key in seen_record_ids:
            continue
        seen_record_ids.add(dedup_key)

        if obs.unit_conversion_error:
            unit_err_count += 1
        if obs.is_implausible:
            invalid_val_count += 1

        normalized_obs = obs.model_copy(
            update={
                "collection_datetime": col_dt,
                "report_datetime": rep_dt,
            }
        )
        window_candidates.append(normalized_obs)

    # Deduplicate same-(test_code, collection_datetime) numeric replicates deterministically
    grouped: dict[tuple[str, datetime], list[PointInTimeObservation]] = defaultdict(list)
    qualitative_kept: list[PointInTimeObservation] = []
    for obs in window_candidates:
        if obs.standardized_value is None:
            qualitative_kept.append(obs)
        else:
            grouped[(obs.test_code.upper(), obs.collection_datetime)].append(obs)

    deduped_numeric: list[PointInTimeObservation] = []
    dup_count = 0
    source_ids: list[str] = [o.record_id for o in qualitative_kept]

    for (_code, _dt), group in sorted(grouped.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        valid_group = [o for o in group if not o.is_implausible and not o.unit_conversion_error]
        if not valid_group:
            continue
        if len(valid_group) == 1:
            chosen = valid_group[0]
            deduped_numeric.append(chosen)
            source_ids.append(chosen.record_id)
            continue

        dup_count += len(valid_group) - 1
        for o in valid_group:
            source_ids.append(o.record_id)

        with_rep = [o for o in valid_group if o.report_datetime is not None]
        if with_rep:
            max_rep = max(o.report_datetime for o in with_rep if o.report_datetime is not None)
            latest_group = [o for o in with_rep if o.report_datetime == max_rep]
        else:
            latest_group = valid_group

        if len(latest_group) == 1:
            deduped_numeric.append(latest_group[0])
        else:
            resolved_val = aggregate_duplicate_timestamp_values(
                o.standardized_value for o in latest_group if o.standardized_value is not None
            )
            template = sorted(latest_group, key=lambda o: o.record_id)[-1]
            deduped_numeric.append(template.model_copy(update={"standardized_value": resolved_val}))

    all_eligible = sorted(
        [*deduped_numeric, *qualitative_kept],
        key=lambda o: (o.collection_datetime, o.test_code, o.record_id),
    )

    return PointInTimeFilterResult(
        eligible_observations=all_eligible,
        excluded_future_collection_count=excluded_future_col,
        excluded_delayed_report_count=excluded_delayed_rep,
        excluded_missing_report_count=excluded_missing_rep,
        excluded_outside_lookback_count=excluded_outside_win,
        missing_report_timestamp_count=missing_rep_used,
        duplicate_observation_count=dup_count,
        unit_conversion_error_count=unit_err_count,
        invalid_value_count=invalid_val_count,
        source_record_ids=sorted(set(source_ids)),
    )

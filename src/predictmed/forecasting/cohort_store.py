"""Read-only non-test Module 13 forecasting cohort & 67-feature retrieval store.

Strictly excludes locked test split records (`split != 'test'`) and never reads
future target columns (`target_egfr`, `target_delta_egfr`, etc.) from disk.
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from predictmed.forecasting.config import (
    DEFAULT_FORECASTING_OUT_DIR,
    DEFAULT_V1_1_ROOT,
    FORECASTING_MODEL_FEATURES,
)
from predictmed.forecasting.schemas import (
    CoverageMode,
    ForecastFeatureInput,
    ForecastPatientHistoryResponse,
    ForecastRequest,
    HistoricalDataQualityInfo,
    HistoricalLabObservation,
    HistoricalSourceMetadata,
)
from predictmed.ml.patient_features import pseudonymize_patient_id


def _to_py_scalar(val: Any) -> Any:
    if pd.isna(val):
        return None
    if hasattr(val, "item"):
        return val.item()
    return val


AUDIT_INPUT_COLUMNS: tuple[str, ...] = (
    "example_id",
    "patient_id",
    "split",
    "index_datetime",
    "latest_source_report_datetime",
    "dialysis_date",
    "index_in_aki_window",
    *FORECASTING_MODEL_FEATURES,
)


class ForecastCohortLookupError(Exception):
    """Domain lookup exception mapped cleanly to sanitized HTTP status codes."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        patient_ref: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.patient_ref = patient_ref


class ForecastingCohortStore:
    """Thread-safe lazy loader serving non-test 67-feature causal records for API inference."""

    def __init__(
        self,
        *,
        forecasting_dir: Path | str = DEFAULT_FORECASTING_OUT_DIR,
        v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
    ) -> None:
        self._forecasting_dir = Path(forecasting_dir)
        self._v1_1_root = Path(v1_1_root)
        self._lock = threading.Lock()
        self._non_test_df: pd.DataFrame | None = None
        self._all_pids: set[str] | None = None
        self._ref_to_pid: dict[str, str] | None = None
        self._split_by_pid: dict[str, str] | None = None
        self._dialysis_pids: set[str] | None = None
        self._history_cache: dict[str, list[dict[str, Any]]] = {}

    def _ensure_loaded(
        self,
    ) -> tuple[pd.DataFrame, set[str], dict[str, str], dict[str, str], set[str]]:
        if (
            self._non_test_df is not None
            and self._all_pids is not None
            and self._ref_to_pid is not None
            and self._split_by_pid is not None
            and self._dialysis_pids is not None
        ):
            return (
                self._non_test_df,
                self._all_pids,
                self._ref_to_pid,
                self._split_by_pid,
                self._dialysis_pids,
            )

        with self._lock:
            if (
                self._non_test_df is not None
                and self._all_pids is not None
                and self._ref_to_pid is not None
                and self._split_by_pid is not None
                and self._dialysis_pids is not None
            ):
                return (
                    self._non_test_df,
                    self._all_pids,
                    self._ref_to_pid,
                    self._split_by_pid,
                    self._dialysis_pids,
                )

            audit_path = (
                self._forecasting_dir / "horizon_180d" / "all_index_events_audit.parquet"
            )
            # Project strictly causal non-target columns; never read future target columns
            df = pd.read_parquet(audit_path, columns=list(AUDIT_INPUT_COLUMNS))
            non_test = df[df["split"].isin(["train", "validation"])].copy()
            non_test["index_dt_parsed"] = pd.to_datetime(non_test["index_datetime"])

            all_pids: set[str] = set()
            ref_to_pid: dict[str, str] = {}
            patients_csv = self._v1_1_root / "Hospital" / "patients.csv"
            if patients_csv.exists():
                pdf = pd.read_csv(
                    patients_csv,
                    usecols=["patient_id"],
                    dtype=str,
                    keep_default_na=False,
                )
                for row in pdf.itertuples():
                    pid = str(row.patient_id).strip()
                    if pid:
                        all_pids.add(pid)
                        ref_to_pid[pseudonymize_patient_id(pid)] = pid
            for pid in non_test["patient_id"].unique():
                spid = str(pid).strip()
                all_pids.add(spid)
                ref_to_pid[pseudonymize_patient_id(spid)] = spid

            split_by_pid: dict[str, str] = {}
            splits_p = self._forecasting_dir / "patient_split_assignments.parquet"
            if splits_p.exists():
                sdf = pd.read_parquet(splits_p, columns=["patient_id", "split"])
                split_by_pid = dict(
                    zip(sdf["patient_id"].astype(str), sdf["split"].astype(str))
                )

            dial_pids: set[str] = set()
            dx_csv = self._v1_1_root / "Hospital" / "diagnoses.csv"
            if dx_csv.exists():
                dxf = pd.read_csv(
                    dx_csv,
                    usecols=["patient_id", "diagnosis_code"],
                    dtype=str,
                    keep_default_na=False,
                )
                dial_pids = set(
                    dxf.loc[dxf["diagnosis_code"] == "N18.6", "patient_id"].astype(str)
                )

            self._non_test_df = non_test
            self._all_pids = all_pids
            self._ref_to_pid = ref_to_pid
            self._split_by_pid = split_by_pid
            self._dialysis_pids = dial_pids
            return non_test, all_pids, ref_to_pid, split_by_pid, dial_pids

    def build_forecast_request(
        self,
        *,
        patient_identifier: str,
        horizon_days: Literal[90, 180],
        interval_level: Literal[80, 90, 95] = 90,
        coverage_mode: CoverageMode = "patient_weighted_marginal",
        index_datetime: datetime | None = None,
    ) -> ForecastRequest:
        """Resolve a patient ID/ref into a strictly point-in-time 67-feature ForecastRequest."""
        non_test, all_pids, ref_to_pid, split_by_pid, dial_pids = self._ensure_loaded()
        raw_ident = patient_identifier.strip()
        if not raw_ident or "@" in raw_ident or " " in raw_ident:
            raise ForecastCohortLookupError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="patient_ref must be a non-empty identifier or pseudonymous reference.",
            )

        # Resolve either direct v1.1 patient_id or PM-... pseudonymous reference
        resolved_pid: str | None = None
        if raw_ident in all_pids:
            resolved_pid = raw_ident
        elif raw_ident in ref_to_pid:
            resolved_pid = ref_to_pid[raw_ident]

        if resolved_pid is None:
            raise ForecastCohortLookupError(
                status_code=404,
                code="PATIENT_NOT_FOUND",
                message=f"Patient '{raw_ident}' was not found.",
                patient_ref=raw_ident,
            )

        patient_ref = pseudonymize_patient_id(resolved_pid)

        # Block sealed test partition patients without exposing any test data
        if split_by_pid.get(resolved_pid) == "test":
            raise ForecastCohortLookupError(
                status_code=422,
                code="PATIENT_OUTSIDE_FORECASTING_COHORT",
                message=(
                    "Requested patient is outside the approved live forecasting cohort."
                ),
                patient_ref=patient_ref,
            )

        pat_rows = non_test[non_test["patient_id"] == resolved_pid]
        if pat_rows.empty:
            if resolved_pid in dial_pids:
                raise ForecastCohortLookupError(
                    status_code=422,
                    code="ACTIVE_OR_POST_DIALYSIS_PATIENT",
                    message=(
                        "Forecasting is prohibited for patients on maintenance dialysis or "
                        "without pre-dialysis outpatient index history."
                    ),
                    patient_ref=patient_ref,
                )
            raise ForecastCohortLookupError(
                status_code=422,
                code="INSUFFICIENT_HISTORICAL_OBSERVATIONS",
                message=(
                    "Patient lacks at least 2 historical outpatient eGFR observations "
                    "spanning at least 60 days prior to a pre-dialysis index date."
                ),
                patient_ref=patient_ref,
            )

        if index_datetime is not None:
            target_ts = pd.Timestamp(index_datetime.replace(tzinfo=None))
            matched = pat_rows[pat_rows["index_dt_parsed"] == target_ts]
            if matched.empty:
                raise ForecastCohortLookupError(
                    status_code=422,
                    code="INVALID_INDEX_DATETIME",
                    message="Requested index_datetime is not an eligible outpatient pre-dialysis visit for this patient.",
                    patient_ref=patient_ref,
                )
            row = matched.iloc[0]
        else:
            row = pat_rows.sort_values("index_dt_parsed", ascending=False).iloc[0]

        feat_dict: dict[str, Any] = {
            col: _to_py_scalar(row[col]) for col in FORECASTING_MODEL_FEATURES
        }
        try:
            validated_features = ForecastFeatureInput(**feat_dict)
        except Exception as exc:
            raise ForecastCohortLookupError(
                status_code=422,
                code="INVALID_FORECAST_FEATURES",
                message=f"Patient historical record failed feature contract validation ({type(exc).__name__}).",
                patient_ref=patient_ref,
            ) from exc

        idx_dt = pd.Timestamp(row["index_datetime"]).to_pydatetime()
        rep_raw = _to_py_scalar(row["latest_source_report_datetime"])
        rep_dt = (
            pd.Timestamp(rep_raw).to_pydatetime() if rep_raw is not None else None
        )
        dial_raw = _to_py_scalar(row["dialysis_date"])
        dial_date = (
            pd.Timestamp(dial_raw).date() if dial_raw is not None else None
        )
        obs_cnt = int(validated_features.egfr_count_365d)
        span_days = float(validated_features.egfr_obs_span_days_365d)

        return ForecastRequest(
            patient_ref=patient_ref,
            index_date=idx_dt,
            latest_source_report_datetime=rep_dt,
            horizon_days=horizon_days,
            interval_level=interval_level,
            coverage_mode=coverage_mode,
            dialysis_status=0,
            dialysis_initiation_date=dial_date,
            is_outpatient_index=True,
            index_in_aki_window=bool(_to_py_scalar(row["index_in_aki_window"]) or False),
            extreme_change_flag=False,
            egfr_history_obs_count=obs_cnt,
            egfr_history_span_days=span_days,
            features=validated_features,
        )

    def _load_patient_raw_renal_rows(self, resolved_pid: str) -> tuple[list[dict[str, Any]], bool]:
        """Load authentic EGFR and UACR lab rows for one non-test patient from v1.1 CSV tables."""
        with self._lock:
            if resolved_pid in self._history_cache:
                return list(self._history_cache[resolved_pid]), True

        reports_csv = self._v1_1_root / "Hospital" / "lab_reports.csv"
        results_csv = self._v1_1_root / "Hospital" / "lab_results.csv"
        encounters_csv = self._v1_1_root / "Hospital" / "encounters.csv"

        if not reports_csv.exists() or not results_csv.exists():
            return [], False

        report_map: dict[str, dict[str, Any]] = {}
        encounter_ids: set[str] = set()
        for chunk in pd.read_csv(
            reports_csv,
            usecols=[
                "lab_report_id",
                "patient_id",
                "encounter_id",
                "collection_datetime",
                "report_datetime",
            ],
            dtype=str,
            keep_default_na=False,
            chunksize=150_000,
        ):
            matched = chunk[chunk["patient_id"] == resolved_pid]
            if matched.empty:
                continue
            for row in matched.itertuples():
                rid = str(row.lab_report_id).strip()
                eid = str(row.encounter_id).strip() or None
                if eid:
                    encounter_ids.add(eid)
                report_map[rid] = {
                    "encounter_id": eid,
                    "collection_datetime": str(row.collection_datetime).strip() or None,
                    "report_datetime": str(row.report_datetime).strip() or None,
                }

        if not report_map:
            with self._lock:
                self._history_cache[resolved_pid] = []
            return [], True

        encounter_types: dict[str, str] = {}
        if encounter_ids and encounters_csv.exists():
            for chunk in pd.read_csv(
                encounters_csv,
                usecols=["encounter_id", "encounter_type"],
                dtype=str,
                keep_default_na=False,
                chunksize=100_000,
            ):
                matched_enc = chunk[chunk["encounter_id"].isin(encounter_ids)]
                for row in matched_enc.itertuples():
                    etype = str(row.encounter_type).strip()
                    if etype:
                        encounter_types[str(row.encounter_id).strip()] = etype

        report_ids = set(report_map.keys())
        collected: list[dict[str, Any]] = []
        for chunk in pd.read_csv(
            results_csv,
            usecols=[
                "result_id",
                "lab_report_id",
                "test_code",
                "test_name",
                "result_value",
                "result_text",
                "unit",
                "reference_range",
                "result_flag",
                "test_method",
            ],
            dtype=str,
            keep_default_na=False,
            chunksize=250_000,
        ):
            subset = chunk[chunk["lab_report_id"].isin(report_ids)]
            if subset.empty:
                continue
            for row in subset.itertuples():
                raw_val = str(row.result_value).strip()
                raw_text = str(row.result_text).strip() or None
                num_val: float | None = None
                if raw_val:
                    try:
                        num_val = float(raw_val)
                    except ValueError:
                        num_val = None
                if num_val is None and raw_text is None:
                    continue
                rid = str(row.lab_report_id).strip()
                rep_meta = report_map[rid]
                eid = rep_meta["encounter_id"]
                collected.append(
                    {
                        "result_id": str(row.result_id).strip(),
                        "lab_report_id": rid,
                        "encounter_id": eid,
                        "encounter_type": encounter_types.get(eid) if eid else None,
                        "collection_datetime": rep_meta["collection_datetime"],
                        "report_datetime": rep_meta["report_datetime"],
                        "test_code": str(row.test_code).strip(),
                        "test_name": str(row.test_name).strip() or None,
                        "value": num_val,
                        "result_text": raw_text,
                        "unit": str(row.unit).strip() or None,
                        "reference_range": str(row.reference_range).strip() or None,
                        "result_flag": str(row.result_flag).strip() or None,
                        "test_method": str(row.test_method).strip() or None,
                    }
                )

        with self._lock:
            self._history_cache[resolved_pid] = collected
        return list(collected), True

    def get_patient_history(
        self,
        *,
        patient_identifier: str,
        index_datetime: datetime | None = None,
    ) -> ForecastPatientHistoryResponse:
        """Retrieve authentic pre-index historical eGFR and UACR observations for a non-test patient."""
        non_test, all_pids, ref_to_pid, split_by_pid, _ = self._ensure_loaded()
        raw_ident = patient_identifier.strip()
        if not raw_ident or "@" in raw_ident or " " in raw_ident:
            raise ForecastCohortLookupError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="patient_ref must be a non-empty identifier or pseudonymous reference.",
            )

        resolved_pid: str | None = None
        if raw_ident in all_pids:
            resolved_pid = raw_ident
        elif raw_ident in ref_to_pid:
            resolved_pid = ref_to_pid[raw_ident]

        if resolved_pid is None:
            raise ForecastCohortLookupError(
                status_code=404,
                code="PATIENT_NOT_FOUND",
                message=f"Patient '{raw_ident}' was not found.",
                patient_ref=raw_ident,
            )

        patient_ref = pseudonymize_patient_id(resolved_pid)

        if split_by_pid.get(resolved_pid) == "test":
            raise ForecastCohortLookupError(
                status_code=422,
                code="PATIENT_OUTSIDE_FORECASTING_COHORT",
                message="Requested patient is outside the approved live forecasting cohort.",
                patient_ref=patient_ref,
            )

        pat_rows = non_test[non_test["patient_id"] == resolved_pid]
        in_cohort = not pat_rows.empty
        anchor_dt: datetime | None = None
        if index_datetime is not None:
            if not pat_rows.empty:
                target_ts = pd.Timestamp(index_datetime.replace(tzinfo=None))
                matched = pat_rows[pat_rows["index_dt_parsed"] == target_ts]
                if matched.empty:
                    raise ForecastCohortLookupError(
                        status_code=422,
                        code="INVALID_INDEX_DATETIME",
                        message="Requested index_datetime is not an eligible outpatient pre-dialysis visit for this patient.",
                        patient_ref=patient_ref,
                    )
                anchor_dt = pd.Timestamp(matched.iloc[0]["index_datetime"]).to_pydatetime()
            else:
                anchor_dt = index_datetime.replace(tzinfo=None)
        elif not pat_rows.empty:
            latest_row = pat_rows.sort_values("index_dt_parsed", ascending=False).iloc[0]
            anchor_dt = pd.Timestamp(latest_row["index_datetime"]).to_pydatetime()

        raw_rows, csv_available = self._load_patient_raw_renal_rows(resolved_pid)
        if not csv_available:
            return ForecastPatientHistoryResponse(
                patient_ref=patient_ref,
                index_date=anchor_dt,
                in_forecasting_cohort=in_cohort,
                history_available=False,
                observed_egfr=[],
                observed_uacr=[],
                source_metadata=HistoricalSourceMetadata(
                    source_tables=[],
                    encounter_scope="unavailable",
                    anchor_cutoff_index_date=anchor_dt,
                    excluded_future_after_index_count=0,
                ),
                data_quality=HistoricalDataQualityInfo(
                    quality_notes=[
                        "Historical Dataset v1.1 CSV tables (lab_reports.csv / lab_results.csv) are unavailable in this runtime environment."
                    ]
                ),
            )

        observed_egfr: list[HistoricalLabObservation] = []
        observed_uacr: list[HistoricalLabObservation] = []
        observed_creatinine: list[HistoricalLabObservation] = []
        observed_additional: list[HistoricalLabObservation] = []
        qualitative_obs: list[HistoricalLabObservation] = []
        excluded_future = 0
        missing_unit_count = 0
        missing_ref_count = 0
        undated_count = 0

        for item in raw_rows:
            coll_raw = item["collection_datetime"]
            rep_raw = item["report_datetime"]
            coll_dt = pd.Timestamp(coll_raw).to_pydatetime() if coll_raw else None
            rep_dt = pd.Timestamp(rep_raw).to_pydatetime() if rep_raw else None
            effective_dt = rep_dt or coll_dt
            if effective_dt is None:
                undated_count += 1
                continue
            if anchor_dt is not None and effective_dt > anchor_dt:
                excluded_future += 1
                continue

            if not item["unit"]:
                missing_unit_count += 1
            if not item["reference_range"]:
                missing_ref_count += 1

            code = str(item["test_code"]).upper()
            obs = HistoricalLabObservation(
                result_id=item["result_id"],
                lab_report_id=item["lab_report_id"],
                encounter_id=item["encounter_id"],
                encounter_type=item["encounter_type"],
                collection_datetime=coll_dt,
                report_datetime=rep_dt,
                test_code=code,
                test_name=item.get("test_name"),
                value=item["value"],
                result_text=item.get("result_text"),
                unit=item["unit"],
                reference_range=item["reference_range"],
                result_flag=item["result_flag"],
                test_method=item["test_method"],
            )
            if obs.value is None or code == "UPROT_DS":
                qualitative_obs.append(obs)
            elif code == "EGFR":
                observed_egfr.append(obs)
            elif code == "UACR":
                observed_uacr.append(obs)
            elif code == "CREAT":
                observed_creatinine.append(obs)
            else:
                observed_additional.append(obs)

        for bucket_list in (
            observed_egfr,
            observed_uacr,
            observed_creatinine,
            observed_additional,
            qualitative_obs,
        ):
            bucket_list.sort(
                key=lambda x: (x.collection_datetime or x.report_datetime or datetime.min, x.result_id)
            )

        additional_codes = sorted({obs.test_code for obs in observed_additional})

        outpatient_egfr = sum(
            1
            for pt in observed_egfr
            if (pt.encounter_type or "").lower() == "outpatient"
        )
        quality_notes: list[str] = [
            "Strictly causal pre-index historical observations only; post-index labs are excluded."
        ]
        if not in_cohort:
            quality_notes.append(
                "Patient is outside the active pre-dialysis outpatient forecasting cohort (check dialysis or <2 obs exclusions)."
            )
        if not observed_uacr:
            quality_notes.append("No pre-index observed UACR measurements recorded for this patient.")

        return ForecastPatientHistoryResponse(
            patient_ref=patient_ref,
            index_date=anchor_dt,
            in_forecasting_cohort=in_cohort,
            history_available=True,
            observed_egfr=observed_egfr,
            observed_uacr=observed_uacr,
            observed_creatinine=observed_creatinine,
            observed_additional_labs=observed_additional,
            qualitative_observations=qualitative_obs,
            available_additional_test_codes=additional_codes,
            source_metadata=HistoricalSourceMetadata(
                source_tables=["Hospital/lab_reports.csv", "Hospital/lab_results.csv", "Hospital/encounters.csv"],
                encounter_scope="all_encounters_report_datetime_lte_index_date",
                anchor_cutoff_index_date=anchor_dt,
                excluded_future_after_index_count=excluded_future,
            ),
            data_quality=HistoricalDataQualityInfo(
                total_egfr_points=len(observed_egfr),
                outpatient_egfr_points=outpatient_egfr,
                total_uacr_points=len(observed_uacr),
                total_creatinine_points=len(observed_creatinine),
                total_additional_points=len(observed_additional),
                total_qualitative_points=len(qualitative_obs),
                missing_unit_count=missing_unit_count,
                missing_reference_range_count=missing_ref_count,
                undated_count=undated_count,
                quality_notes=quality_notes,
            ),
        )

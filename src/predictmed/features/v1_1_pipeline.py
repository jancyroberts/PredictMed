"""Independent point-in-time ML feature pipeline and reconciliation for Dataset v1.1."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
import json
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np
import pandas as pd

from predictmed.features.generator import (
    FEATURE_SCHEMA_VERSION,
    FLATTENED_TREND_CODES,
    PatientLabFeatureRow,
    _flatten_trend_fields,
)
from predictmed.features.point_in_time import (
    PointInTimeObservation,
    filter_observations_point_in_time,
)
from predictmed.features.trends import (
    NumericTrendMetrics,
    compute_egfr_transient_features,
    compute_numeric_trends,
)
from predictmed.features.units import QUALITATIVE_TEST_CODES, standardize_measurement
from predictmed.features.validation import validate_plausible_value

DEFAULT_V1_1_ROOT = Path(
    "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
)
DEFAULT_V1_1_FEATURE_OUT_DIR = Path("data/processed/v1.1/independent_features")
V1_1_INGESTION_SOURCE = "v1.1_independent_pipeline"
V1_1_DATASET_VERSION = "v1.1"

CKD_STAGE_ICD10: dict[str, str] = {
    "N18.1": "G1",
    "N18.2": "G2",
    "N18.31": "G3a",
    "N18.32": "G3b",
    "N18.4": "G4",
    "N18.5": "G5",
}
DIABETES_CODES: frozenset[str] = frozenset({"E10.9", "E11.9", "E10.22", "E11.22"})
HYPERTENSION_CODES: frozenset[str] = frozenset({"I10", "I12.9"})
HEART_FAILURE_CODES: frozenset[str] = frozenset({"I50.9"})
CVD_CODES: frozenset[str] = frozenset({"I25.10"})

RASI_DRUGS: frozenset[str] = frozenset({"Losartan", "Telmisartan", "Ramipril", "Enalapril"})
SGLT2_DRUGS: frozenset[str] = frozenset({"Dapagliflozin", "Empagliflozin"})
INSULIN_DRUGS: frozenset[str] = frozenset({"Insulin glargine", "Insulin aspart"})
ESA_DRUGS: frozenset[str] = frozenset({"Epoetin alfa", "Darbepoetin alfa"})

RENAL_PANEL_TREND_KEYS: tuple[str, ...] = (
    "EGFR",
    "CREAT",
    "UACR",
    "UALB",
    "UCREAT",
    "UPROT",
    "UPCR",
    "BUN",
    "UREA",
    "NA",
    "K",
    "CL",
    "HCO3",
    "PHOS",
    "CA",
    "MG",
    "ALB",
    "URIC",
)
ADDITIONAL_PANEL_TREND_KEYS: tuple[str, ...] = (
    "HBA1C",
    "FBG",
    "RBG",
    "PPBG",
    "EAG",
    "HB",
    "PTH",
    "VITD",
    "FERRITIN",
    "TSAT",
    "SYSTOLIC_BP",
    "DIASTOLIC_BP",
    "HEART_RATE",
    "RESPIRATORY_RATE",
    "TEMPERATURE",
    "SPO2",
    "HEIGHT_CM",
    "WEIGHT_KG",
    "BMI",
)
ALL_FEATURE_TREND_KEYS: tuple[str, ...] = tuple(
    sorted(set(RENAL_PANEL_TREND_KEYS) | set(ADDITIONAL_PANEL_TREND_KEYS))
)
VITAL_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("systolic_bp", "SYSTOLIC_BP", "mmHg"),
    ("diastolic_bp", "DIASTOLIC_BP", "mmHg"),
    ("heart_rate", "HEART_RATE", "bpm"),
    ("respiratory_rate", "RESPIRATORY_RATE", "breaths/min"),
    ("temperature", "TEMPERATURE", "C"),
    ("spo2", "SPO2", "%"),
    ("height_cm", "HEIGHT_CM", "cm"),
    ("weight_kg", "WEIGHT_KG", "kg"),
    ("bmi", "BMI", "kg/m2"),
)


def _gcat_label(egfr: float | None) -> str | None:
    if egfr is None:
        return None
    if egfr >= 90.0:
        return "G1"
    if egfr >= 60.0:
        return "G2"
    if egfr >= 45.0:
        return "G3a"
    if egfr >= 30.0:
        return "G3b"
    if egfr >= 15.0:
        return "G4"
    return "G5"


def _acat_label(uacr: float | None) -> str | None:
    if uacr is None:
        return None
    if uacr < 30.0:
        return "A1"
    if uacr <= 300.0:
        return "A2"
    return "A3"


def _age_years(dob: date, on_date: date) -> int:
    return on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))


def _parse_duration_days(dur: str | None) -> int:
    if not dur:
        return 0
    head = str(dur).strip().split()[0]
    try:
        return int(head)
    except ValueError:
        return 0


def _v1_1_linear_slope_365(
    observations: list[tuple[date, float]],
    lookback_start_d: date,
) -> float | None:
    """Compute eGFR slope with >=2 observations spanning >=60 days (v1.1 candidate rule)."""
    win = [(d, v) for d, v in observations if d >= lookback_start_d]
    if len(win) < 2:
        return None
    span = (win[-1][0] - win[0][0]).days
    if span < 60:
        return None
    xs = [(d - win[0][0]).days / 365.25 for d, _ in win]
    ys = [v for _, v in win]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    if denom <= 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom, 2)


def run_independent_v1_1_feature_pipeline(
    dataset_root: Path | str = DEFAULT_V1_1_ROOT,
    out_dir: Path | str = DEFAULT_V1_1_FEATURE_OUT_DIR,
    lookback_days: int = 365,
    max_examples: int | None = None,
    write_iceberg_jsonl: bool = True,
) -> dict[str, Any]:
    """Independently derive point-in-time v1.1 features from the 10 canonical CSVs.

    Never reads supplied feature CSVs as inputs; reconciles afterwards against
    ``ML_Dataset/model_feature_candidates.csv`` to document discrepancies.
    """
    root = Path(dataset_root)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 1. Load prediction examples (index times t0 & horizon labels)
    examples_df = pd.read_csv(
        root / "ML_Dataset" / "prediction_examples.csv",
        keep_default_na=False,
        na_values=[""],
    )
    if max_examples is not None:
        examples_df = examples_df.head(max_examples).copy()
    target_pids = set(examples_df["patient_id"].unique())

    # 2. Load patients, encounters, diagnoses, prescriptions, vitals
    pat_df = pd.read_csv(root / "Hospital" / "patients.csv", keep_default_na=False, na_values=[""])
    pat_meta: dict[str, tuple[date, str]] = {}
    for row in pat_df.itertuples():
        if row.patient_id in target_pids:
            pat_meta[row.patient_id] = (
                date.fromisoformat(row.date_of_birth),
                str(row.gender)[0].upper(),
            )

    enc_df = pd.read_csv(
        root / "Hospital" / "encounters.csv",
        usecols=["encounter_id", "patient_id", "encounter_type"],
        keep_default_na=False,
        na_values=[""],
    )
    non_outpatient_encs = set(
        enc_df[enc_df["encounter_type"] != "Outpatient"]["encounter_id"]
    )

    dx_df = pd.read_csv(
        root / "Hospital" / "diagnoses.csv",
        usecols=["patient_id", "diagnosis_code", "diagnosis_date", "ckd_stage", "notes"],
        keep_default_na=False,
        na_values=[""],
    )
    dx_by_pat: dict[str, list[tuple[date, str, str | None, tuple[date, date] | None]]] = defaultdict(list)
    for row in dx_df.itertuples():
        if row.patient_id not in target_pids:
            continue
        d_date = date.fromisoformat(row.diagnosis_date)
        aki_win: tuple[date, date] | None = None
        if isinstance(row.notes, str) and "episode_window=" in row.notes:
            a0, a1 = row.notes.split("episode_window=")[1][:22].split("..")
            aki_win = (date.fromisoformat(a0), date.fromisoformat(a1))
        stg = str(row.ckd_stage) if pd.notna(row.ckd_stage) and row.ckd_stage != "" else None
        dx_by_pat[row.patient_id].append((d_date, row.diagnosis_code, stg, aki_win))
    for pid in dx_by_pat:
        dx_by_pat[pid].sort(key=lambda x: x[0])

    rx_df = pd.read_csv(
        root / "Hospital" / "prescriptions.csv",
        usecols=["patient_id", "prescription_date", "medication_name", "duration"],
        keep_default_na=False,
        na_values=[""],
    )
    rx_by_pat: dict[str, list[tuple[date, date, str]]] = defaultdict(list)
    for row in rx_df.itertuples():
        if row.patient_id not in target_pids:
            continue
        d0 = date.fromisoformat(row.prescription_date)
        dur = _parse_duration_days(row.duration)
        rx_by_pat[row.patient_id].append((d0, d0 + timedelta(days=dur), row.medication_name))
    for pid in rx_by_pat:
        rx_by_pat[pid].sort(key=lambda x: x[0])

    vit_df = pd.read_csv(root / "Hospital" / "vitals.csv", keep_default_na=False, na_values=[""])
    # Compact tuple storage: (record_id, coll_dt, rep_dt, std_val, std_unit, unit_err, is_implaus, source_table)
    raw_obs_by_pat: dict[str, dict[str, list[tuple[str, datetime, datetime, float | None, str | None, bool, bool, str]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in vit_df.itertuples():
        if row.patient_id not in target_pids:
            continue
        ts = datetime.fromisoformat(row.measured_at)
        for col_name, code, unit_str in VITAL_COLUMNS:
            raw_v = getattr(row, col_name)
            if raw_v is None or (isinstance(raw_v, float) and np.isnan(raw_v)):
                continue
            val = float(raw_v)
            conv = standardize_measurement(code, val, unit_str)
            plaus = validate_plausible_value(code, conv.standardized_value)
            std_val = conv.standardized_value if plaus.is_valid else None
            raw_obs_by_pat[row.patient_id][code].append(
                (
                    f"{row.vital_id}:{code}",
                    ts,
                    ts,
                    std_val,
                    conv.standardized_unit,
                    conv.conversion_status in ("missing_unit", "unsupported_unit"),
                    not plaus.is_valid,
                    "vitals",
                )
            )
    del vit_df

    # 3. Single chunked pass over lab_reports & lab_results (compact tuples in RAM)
    rep_df = pd.read_csv(
        root / "Hospital" / "lab_reports.csv",
        usecols=[
            "lab_report_id",
            "patient_id",
            "encounter_id",
            "collection_datetime",
            "report_datetime",
        ],
        keep_default_na=False,
        na_values=[""],
    )
    rep_df = rep_df[rep_df["patient_id"].isin(target_pids)]
    rep_lookup: dict[str, tuple[str, bool, datetime, datetime]] = {}
    for row in rep_df.itertuples():
        rep_lookup[row.lab_report_id] = (
            row.patient_id,
            row.encounter_id not in non_outpatient_encs,
            datetime.fromisoformat(row.collection_datetime),
            datetime.fromisoformat(row.report_datetime),
        )
    del rep_df

    needed_codes = set(ALL_FEATURE_TREND_KEYS) | {"EGFR", "CREAT", "UACR"}
    egfr_outpatient_flag: dict[str, bool] = {}

    for chunk in pd.read_csv(
        root / "Hospital" / "lab_results.csv",
        usecols=["result_id", "lab_report_id", "test_code", "result_value", "unit"],
        chunksize=400_000,
        keep_default_na=False,
        na_values=[""],
    ):
        sub = chunk[chunk["lab_report_id"].isin(rep_lookup)]
        if sub.empty:
            continue
        for row in sub.itertuples():
            code = str(row.test_code).strip().upper()
            if code in QUALITATIVE_TEST_CODES or code not in needed_codes:
                continue
            pid, is_outpatient, coll_dt, rep_dt = rep_lookup[row.lab_report_id]
            if code == "EGFR":
                egfr_outpatient_flag[row.result_id] = is_outpatient
            raw_v = row.result_value
            val = None if (raw_v is None or (isinstance(raw_v, float) and np.isnan(raw_v))) else float(raw_v)
            unit_raw = None if (row.unit is None or row.unit == "") else str(row.unit)
            conv = standardize_measurement(code, val, unit_raw)
            unit_err = conv.conversion_status in ("missing_unit", "unsupported_unit")
            plaus = (
                validate_plausible_value(code, conv.standardized_value)
                if conv.standardized_value is not None
                else None
            )
            is_implaus = plaus is not None and not plaus.is_valid
            std_val = conv.standardized_value if (plaus is not None and plaus.is_valid) else None
            raw_obs_by_pat[pid][code].append(
                (
                    row.result_id,
                    coll_dt,
                    rep_dt,
                    std_val,
                    conv.standardized_unit,
                    unit_err,
                    is_implaus,
                    "lab_results",
                )
            )

    # 4. Compute features grouped by patient_id (so Pydantic objects are built once per patient)
    examples_by_pat: dict[str, list[Any]] = defaultdict(list)
    for row in examples_df.itertuples():
        examples_by_pat[row.patient_id].append(row)

    ml_records: list[dict[str, Any]] = []
    feature_jsonl_path = out / "patient_lab_features_v1_1.jsonl"
    jsonl_file = feature_jsonl_path.open("w", encoding="utf-8") if write_iceberg_jsonl else None
    computed_at = datetime.now(UTC)

    # Empty metrics cache for missing tests
    empty_metrics = NumericTrendMetrics(obs_count=0, is_missing=True, has_sufficient_history=False)

    for pid in sorted(examples_by_pat):
        dob, sex = pat_meta[pid]
        pat_dx_all = dx_by_pat.get(pid, [])
        pat_rx_all = rx_by_pat.get(pid, [])
        pat_raw = raw_obs_by_pat.pop(pid, {})

        # Materialize PointInTimeObservation list once for this patient
        pat_obs: dict[str, list[PointInTimeObservation]] = {
            code: sorted(
                (
                    PointInTimeObservation(
                        record_id=rec_id,
                        patient_id=pid,
                        test_code=code,
                        collection_datetime=coll_dt,
                        report_datetime=rep_dt,
                        standardized_value=std_val,
                        standardized_unit=std_unit,
                        unit_conversion_error=u_err,
                        is_implausible=is_imp,
                        source_table=src_tbl,
                    )
                    for rec_id, coll_dt, rep_dt, std_val, std_unit, u_err, is_imp, src_tbl in items
                ),
                key=lambda o: o.collection_datetime,
            )
            for code, items in pat_raw.items()
        }

        for row in examples_by_pat[pid]:
            ex_id = row.example_id
            t0 = datetime.fromisoformat(row.index_datetime)
            t0_d = t0.date()
            lo_d = t0_d - timedelta(days=lookback_days)

            # Diagnoses <= t0_d ONLY (never read diagnosis_status!)
            pat_dx = [d for d in pat_dx_all if d[0] <= t0_d]
            dx_codes = {d[1] for d in pat_dx}
            stage_hist = [d[2] for d in pat_dx if d[1] in CKD_STAGE_ICD10 and d[2] is not None]
            conf_stage = stage_hist[-1] if stage_hist else None
            confirmed_ckd = conf_stage is not None
            has_diabetes = bool(dx_codes & DIABETES_CODES)
            has_htn = bool(dx_codes & HYPERTENSION_CODES)
            has_hf = bool(dx_codes & HEART_FAILURE_CODES)
            has_cvd = bool(dx_codes & CVD_CODES)
            aki_history = "N17.9" in dx_codes
            aki_365d = sum(1 for d in pat_dx if d[1] == "N17.9" and d[0] >= lo_d)
            aki_wins_known = [d[3] for d in pat_dx if d[3] is not None]
            dial_dates = [d[0] for d in pat_dx if d[1] == "N18.6"]
            dial_date = min(dial_dates) if dial_dates else None

            # Prescriptions strictly point-in-time (NO medication_status!)
            pat_rx = [r for r in pat_rx_all if r[0] < t0_d]
            active_drugs = {r[2] for r in pat_rx if r[1] >= t0_d}
            ever_drugs = {r[2] for r in pat_rx}

            # All outpatient non-AKI eGFR known at t0 (report_datetime <= t0)
            all_egfr_filt = filter_observations_point_in_time(
                pat_obs.get("EGFR", []),
                index_date=t0,
                lookback_days=10_000,
            )
            eligible_egfr = [
                o
                for o in all_egfr_filt.eligible_observations
                if egfr_outpatient_flag.get(o.record_id, True)
                and not any(a0 <= o.collection_datetime.date() <= a1 for a0, a1 in aki_wins_known)
            ]

            trends_by_code: dict[str, NumericTrendMetrics] = {}
            total_excl_future = all_egfr_filt.excluded_future_collection_count
            total_excl_delayed = all_egfr_filt.excluded_delayed_report_count
            total_unit_err = all_egfr_filt.unit_conversion_error_count
            total_invalid = all_egfr_filt.invalid_value_count
            total_dup = all_egfr_filt.duplicate_observation_count
            source_ids: set[str] = set(all_egfr_filt.source_record_ids)
            egfr_window_obs: list[PointInTimeObservation] = []

            for code in ALL_FEATURE_TREND_KEYS:
                series_obs = pat_obs.get(code)
                if not series_obs:
                    trends_by_code[code] = empty_metrics
                    continue
                filt = filter_observations_point_in_time(
                    series_obs, index_date=t0, lookback_days=lookback_days
                )
                if code == "EGFR":
                    egfr_window_obs = filt.eligible_observations
                else:
                    total_excl_future += filt.excluded_future_collection_count
                    total_excl_delayed += filt.excluded_delayed_report_count
                    total_unit_err += filt.unit_conversion_error_count
                    total_invalid += filt.invalid_value_count
                    total_dup += filt.duplicate_observation_count
                    source_ids.update(filt.source_record_ids)
                trends_by_code[code] = compute_numeric_trends(
                    filt.eligible_observations,
                    index_date=t0,
                    lookback_days=lookback_days,
                )

            elig_win = [o for o in eligible_egfr if o.collection_datetime.date() >= lo_d]
            latest_elig_egfr = eligible_egfr[-1] if eligible_egfr else None
            prev_elig_egfr = eligible_egfr[-2] if len(eligible_egfr) > 1 else None
            if latest_elig_egfr is not None:
                last_elig_d = latest_elig_egfr.collection_datetime.date()
                rec_3 = [
                    o.standardized_value
                    for o in eligible_egfr
                    if (last_elig_d - o.collection_datetime.date()).days <= 180
                    and o.standardized_value is not None
                ][-3:]
                baseline_egfr = round(float(median(rec_3)), 1) if rec_3 else None
            else:
                baseline_egfr = None

            v1_1_slope = _v1_1_linear_slope_365(
                [
                    (o.collection_datetime.date(), float(o.standardized_value))
                    for o in elig_win
                    if o.standardized_value is not None
                ],
                lo_d,
            )
            egfr_m = trends_by_code["EGFR"]

            # Creatinine paired with newest eligible eGFR collection time (within 365d or latest)
            creat_obs_all = pat_obs.get("CREAT", [])
            creat_filt = (
                filter_observations_point_in_time(
                    creat_obs_all, index_date=t0, lookback_days=lookback_days
                )
                if creat_obs_all
                else None
            )
            if latest_elig_egfr is not None and creat_filt is not None:
                paired_creat = [
                    o.standardized_value
                    for o in creat_filt.eligible_observations
                    if o.collection_datetime == latest_elig_egfr.collection_datetime
                    and o.standardized_value is not None
                ]
                latest_creat_val = paired_creat[-1] if paired_creat else trends_by_code["CREAT"].latest_value
            else:
                latest_creat_val = trends_by_code["CREAT"].latest_value

            # Newest source report datetime across all included labs
            newest_rep: datetime | None = (
                latest_elig_egfr.report_datetime if latest_elig_egfr is not None else None
            )
            for code, series_obs in pat_obs.items():
                if series_obs and series_obs[0].source_table != "lab_results":
                    continue
                for o in series_obs:
                    if (
                        o.report_datetime is not None
                        and o.report_datetime <= t0
                        and o.collection_datetime.date() >= lo_d
                    ):
                        if newest_rep is None or o.report_datetime > newest_rep:
                            newest_rep = o.report_datetime

            elig_vals = [float(o.standardized_value) for o in elig_win if o.standardized_value is not None]
            latest_egfr_val = (
                float(latest_elig_egfr.standardized_value)
                if latest_elig_egfr is not None and latest_elig_egfr.standardized_value is not None
                else None
            )
            latest_uacr_val = trends_by_code["UACR"].latest_value

            ml_records.append(
                {
                    "example_id": ex_id,
                    "patient_id": pid,
                    "index_datetime": row.index_datetime,
                    "latest_source_report_datetime": (
                        newest_rep.strftime("%Y-%m-%d %H:%M:%S") if newest_rep else None
                    ),
                    "age_years": _age_years(dob, t0_d),
                    "sex": sex,
                    "latest_egfr": latest_egfr_val,
                    "latest_creatinine": latest_creat_val,
                    "baseline_egfr": baseline_egfr,
                    "egfr_min_365d": min(elig_vals) if elig_vals else egfr_m.min_value,
                    "egfr_max_365d": max(elig_vals) if elig_vals else egfr_m.max_value,
                    "egfr_slope_per_year_365d": v1_1_slope,
                    "egfr_ols_slope_per_year_90d_3obs": egfr_m.ols_slope_per_year,
                    "egfr_pairwise_annualized_rate": egfr_m.pairwise_annualized_rate,
                    "egfr_abs_change_last": egfr_m.abs_change_last,
                    "egfr_pct_change_last": egfr_m.pct_change_last,
                    "egfr_count_365d": len(elig_vals),
                    "egfr_obs_per_year_365d": round(len(elig_vals) * 365.25 / lookback_days, 4),
                    "latest_uacr": latest_uacr_val,
                    "uacr_slope_per_year_365d": trends_by_code["UACR"].ols_slope_per_year,
                    "uacr_pct_change_last": trends_by_code["UACR"].pct_change_last,
                    "uacr_count_365d": trends_by_code["UACR"].obs_count,
                    "latest_potassium": trends_by_code["K"].latest_value,
                    "latest_sodium": trends_by_code["NA"].latest_value,
                    "latest_bicarbonate": trends_by_code["HCO3"].latest_value,
                    "latest_phosphorus": trends_by_code["PHOS"].latest_value,
                    "latest_calcium": trends_by_code["CA"].latest_value,
                    "latest_hemoglobin": trends_by_code["HB"].latest_value,
                    "latest_hba1c": trends_by_code["HBA1C"].latest_value,
                    "latest_serum_albumin": trends_by_code["ALB"].latest_value,
                    "latest_systolic_bp": trends_by_code["SYSTOLIC_BP"].latest_value,
                    "latest_diastolic_bp": trends_by_code["DIASTOLIC_BP"].latest_value,
                    "latest_bmi": trends_by_code["BMI"].latest_value,
                    "confirmed_ckd_stage": conf_stage,
                    "has_diabetes": int(has_diabetes),
                    "has_hypertension": int(has_htn),
                    "has_heart_failure": int(has_hf),
                    "has_cvd": int(has_cvd),
                    "aki_history": int(aki_history),
                    "aki_episodes_365d": int(aki_365d),
                    "on_rasi": int(bool(active_drugs & RASI_DRUGS)),
                    "on_sglt2i": int(bool(active_drugs & SGLT2_DRUGS)),
                    "on_insulin": int(bool(active_drugs & INSULIN_DRUGS)),
                    "on_esa": int(bool(active_drugs & ESA_DRUGS)),
                    "ever_rasi": int(bool(ever_drugs & RASI_DRUGS)),
                    "ever_sglt2i": int(bool(ever_drugs & SGLT2_DRUGS)),
                    "ever_insulin": int(bool(ever_drugs & INSULIN_DRUGS)),
                    "ever_esa": int(bool(ever_drugs & ESA_DRUGS)),
                    "dialysis_status": int(dial_date is not None),
                    "dialysis_initiation_date": dial_date.isoformat() if dial_date else None,
                    "days_since_previous_egfr": (
                        (
                            latest_elig_egfr.collection_datetime.date()
                            - prev_elig_egfr.collection_datetime.date()
                        ).days
                        if latest_elig_egfr is not None and prev_elig_egfr is not None
                        else None
                    ),
                    "days_since_latest_egfr": egfr_m.days_since_latest,
                    "latest_egfr_category": _gcat_label(latest_egfr_val),
                    "latest_uacr_category": _acat_label(latest_uacr_val),
                    "missing_uacr_365d": int(trends_by_code["UACR"].is_missing),
                    "missing_potassium_365d": int(trends_by_code["K"].is_missing),
                    "missing_bicarbonate_365d": int(trends_by_code["HCO3"].is_missing),
                    "missing_phosphorus_365d": int(trends_by_code["PHOS"].is_missing),
                    "missing_hemoglobin_365d": int(trends_by_code["HB"].is_missing),
                    "missing_hba1c_365d": int(trends_by_code["HBA1C"].is_missing),
                    "missing_albumin_365d": int(trends_by_code["ALB"].is_missing),
                    "split": row.split,
                    "eligible_90d": bool(row.eligible_90d),
                    "label_90d": None if pd.isna(row.label_90d) else int(row.label_90d),
                    "eligible_180d": bool(row.eligible_180d),
                    "label_180d": None if pd.isna(row.label_180d) else int(row.label_180d),
                }
            )

            if jsonl_file is not None:
                transient = compute_egfr_transient_features(
                    egfr_window_obs,
                    egfr_m,
                    index_date=t0,
                    lookback_days=lookback_days,
                )
                renal_panel_map = {
                    c: trends_by_code[c].model_dump() for c in RENAL_PANEL_TREND_KEYS
                }
                additional_panel_map = {
                    c: trends_by_code[c].model_dump() for c in ADDITIONAL_PANEL_TREND_KEYS
                }
                payload: dict[str, Any] = {
                    "patient_id": pid,
                    "index_date": t0.isoformat(),
                    "lookback_days": lookback_days,
                    "lookback_start": (t0 - timedelta(days=lookback_days)).isoformat(),
                    "age_at_index_years": float(_age_years(dob, t0_d)),
                    "gender": "Female" if sex == "F" else "Male",
                    "confirmed_ckd_at_index": confirmed_ckd,
                    "ckd_stage_at_index": conf_stage,
                    "diabetes_at_index": has_diabetes,
                    "hypertension_at_index": has_htn,
                    "uprot_ds_latest_ordinal": None,
                    "uprot_ds_max_ordinal": None,
                    "uprot_ds_obs_count": 0,
                    "uprot_ds_is_missing": True,
                    **transient.model_dump(),
                    "renal_panel_trends_json": json.dumps(renal_panel_map, separators=(",", ":")),
                    "additional_clinical_trends_json": json.dumps(
                        additional_panel_map, separators=(",", ":")
                    ),
                    "unit_conversion_error_count": int(total_unit_err),
                    "invalid_value_count": int(total_invalid),
                    "duplicate_observation_count": int(total_dup),
                    "missing_report_timestamp_count": 0,
                    "excluded_future_count": int(total_excl_future),
                    "excluded_delayed_report_count": int(total_excl_delayed),
                    "sufficient_egfr_history_flag": bool(egfr_m.has_sufficient_history),
                    "source_observation_ids_json": json.dumps(
                        sorted(source_ids), separators=(",", ":")
                    ),
                    "feature_schema_version": FEATURE_SCHEMA_VERSION,
                    "computed_at": computed_at.isoformat(),
                    "ingestion_source": V1_1_INGESTION_SOURCE,
                }
                for src_code, prefix in FLATTENED_TREND_CODES:
                    payload.update(_flatten_trend_fields(prefix, trends_by_code[src_code]))
                validated = PatientLabFeatureRow.model_validate(payload)
                jsonl_file.write(validated.model_dump_json() + "\n")

    if jsonl_file is not None:
        jsonl_file.close()

    ind_df = pd.DataFrame(ml_records)
    # Sort back to prediction_examples order
    ind_df = (
        ind_df.set_index("example_id")
        .loc[examples_df["example_id"]]
        .reset_index()
    )
    ind_parquet = out / "independent_model_feature_candidates.parquet"
    ind_df.to_parquet(ind_parquet, index=False)

    # 5. Reconcile against supplied ML_Dataset/model_feature_candidates.csv
    sup_df = pd.read_csv(
        root / "ML_Dataset" / "model_feature_candidates.csv",
        keep_default_na=False,
        na_values=[""],
    )
    if max_examples is not None:
        sup_df = sup_df.set_index("example_id").loc[ind_df["example_id"]].reset_index()

    reconciliation: dict[str, Any] = {}
    sup_idx = sup_df.set_index("example_id")
    ind_idx = ind_df.set_index("example_id")
    numeric_check_cols = {
        "age_years",
        "latest_egfr",
        "latest_creatinine",
        "baseline_egfr",
        "egfr_min_365d",
        "egfr_max_365d",
        "egfr_slope_per_year_365d",
        "egfr_count_365d",
        "latest_uacr",
        "latest_potassium",
        "latest_bicarbonate",
        "latest_phosphorus",
        "latest_hemoglobin",
        "latest_hba1c",
        "latest_serum_albumin",
        "latest_systolic_bp",
        "latest_diastolic_bp",
        "latest_bmi",
        "has_diabetes",
        "has_hypertension",
        "has_heart_failure",
        "has_cvd",
        "aki_episodes_365d",
        "on_rasi",
        "on_sglt2i",
        "on_insulin",
        "on_esa",
        "days_since_previous_egfr",
    }
    common_cols = [c for c in sup_df.columns if c in ind_df.columns and c != "example_id"]
    for col in common_cols:
        s_col = sup_idx[col]
        i_col = ind_idx[col]
        if col in numeric_check_cols:
            sn = pd.to_numeric(s_col, errors="coerce")
            in_ = pd.to_numeric(i_col, errors="coerce")
            match = (sn.isna() & in_.isna()) | ((sn - in_).abs() <= 0.021)
        else:
            match = (s_col.isna() & i_col.isna()) | (s_col.astype(str) == i_col.astype(str))
        n_diff = int((~match).sum())
        reconciliation[col] = {
            "checked": len(match),
            "exact_or_tol_matches": int(match.sum()),
            "mismatches": n_diff,
            "match_rate_pct": round(100.0 * float(match.mean()), 4),
        }

    missingness = {
        c: round(100.0 * float(ind_df[c].isna().mean()), 3)
        for c in ind_df.columns
        if ind_df[c].isna().any()
    }
    summary = {
        "examples_processed": len(ind_df),
        "feature_parquet_path": str(ind_parquet),
        "feature_jsonl_path": str(feature_jsonl_path) if write_iceberg_jsonl else None,
        "missingness_pct": missingness,
        "reconciliation_vs_supplied_candidates": reconciliation,
    }
    (out / "feature_pipeline_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run independent v1.1 ML feature pipeline.")
    parser.add_argument("--root", type=Path, default=DEFAULT_V1_1_ROOT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_V1_1_FEATURE_OUT_DIR)
    parser.add_argument("--max-examples", type=int, default=None)
    args = parser.parse_args()

    res = run_independent_v1_1_feature_pipeline(
        dataset_root=args.root,
        out_dir=args.out_dir,
        max_examples=args.max_examples,
    )
    print(json.dumps(res, indent=2))

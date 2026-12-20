"""Read-only non-test Dataset v1.1 patient cohort & 55-feature provider.

Strictly isolated from the 20-patient Phase 3 development dataset and from the
locked Dataset v1.1 test partitions (`split != 'test'`).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import threading
from typing import Any

import pandas as pd

from predictmed.api.errors import PatientNotFoundError
from predictmed.features.v1_1_pipeline import _gcat_label
from predictmed.ml.dataset_prep import (
    DEFAULT_INDEPENDENT_FEATURES_PARQUET,
    DEFAULT_V1_1_ROOT,
    MODEL_FEATURES,
)
from predictmed.ml.patient_features import pseudonymize_patient_id
from predictmed.ml.prediction_schema import (
    FeatureInput,
    PatientMlFeatureSummary,
    PatientMlFeaturesResponse,
    V11PatientListResponse,
    V11PatientSummary,
)

DATASET_VERSION_V1_1 = "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"


def _to_py_scalar(val: Any) -> Any:
    if pd.isna(val):
        return None
    if hasattr(val, "item"):
        return val.item()
    return val


class V11FeatureStore:
    """Thread-safe lazy loader for non-test Dataset v1.1 feature candidates and names."""

    def __init__(
        self,
        *,
        features_parquet: Path | str = DEFAULT_INDEPENDENT_FEATURES_PARQUET,
        v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
    ) -> None:
        self._features_parquet = Path(features_parquet)
        self._v1_1_root = Path(v1_1_root)
        self._lock = threading.Lock()
        self._non_test_df: pd.DataFrame | None = None
        self._patient_names: dict[str, str] | None = None
        self._all_patient_ids: set[str] | None = None

    def _ensure_loaded(self) -> tuple[pd.DataFrame, dict[str, str], set[str]]:
        if (
            self._non_test_df is not None
            and self._patient_names is not None
            and self._all_patient_ids is not None
        ):
            return self._non_test_df, self._patient_names, self._all_patient_ids

        with self._lock:
            if (
                self._non_test_df is not None
                and self._patient_names is not None
                and self._all_patient_ids is not None
            ):
                return self._non_test_df, self._patient_names, self._all_patient_ids

            df = pd.read_parquet(self._features_parquet)
            # Strict test-partition lock: drop all split == 'test' rows immediately
            non_test = df[df["split"].isin(["train", "validation"])].copy()
            non_test["index_dt_parsed"] = pd.to_datetime(non_test["index_datetime"])
            non_test["eligible_both"] = non_test["eligible_90d"].astype(bool) & non_test[
                "eligible_180d"
            ].astype(bool)

            patients_csv = self._v1_1_root / "Hospital" / "patients.csv"
            names_map: dict[str, str] = {}
            all_pids: set[str] = set()
            if patients_csv.exists():
                pdf = pd.read_csv(
                    patients_csv,
                    usecols=["patient_id", "patient_name"],
                    dtype=str,
                    keep_default_na=False,
                )
                for row in pdf.itertuples():
                    pid = str(row.patient_id).strip()
                    all_pids.add(pid)
                    if row.patient_name:
                        names_map[pid] = str(row.patient_name).strip()

            self._non_test_df = non_test
            self._patient_names = names_map
            self._all_patient_ids = all_pids
            return non_test, names_map, all_pids

    def list_patients(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        search: str | None = None,
        stage: str | None = None,
        eligibility: str = "all",
    ) -> V11PatientListResponse:
        non_test, names_map, _ = self._ensure_loaded()

        # Select one canonical row per patient: prefer eligible_both=True, then latest index_datetime
        ordered = non_test.sort_values(
            ["split", "eligible_both", "index_dt_parsed"],
            ascending=[False, False, False],
        )
        deduped = ordered.drop_duplicates(subset=["patient_id"], keep="first").copy()

        # Keep validation rows first cleanly, include both eligible and ineligible examples
        deduped = deduped.sort_values(
            ["split", "patient_id"],
            ascending=[False, True],
        )

        if search and search.strip():
            needle = search.strip().lower()
            mask = deduped["patient_id"].str.lower().str.contains(needle, regex=False)
            if names_map:
                mask = mask | deduped["patient_id"].map(
                    lambda pid: needle in names_map.get(str(pid), "").lower()
                )
            deduped = deduped[mask]

        if stage and stage.strip() and stage.strip().upper() != "ALL":
            norm_stage = stage.strip()
            if norm_stage.upper() == "UNCONFIRMED":
                deduped = deduped[deduped["confirmed_ckd_stage"].isna()]
            else:
                deduped = deduped[deduped["confirmed_ckd_stage"].astype(str) == norm_stage]

        norm_elig = eligibility.strip().lower()
        if norm_elig == "eligible":
            deduped = deduped[deduped["eligible_both"].astype(bool)]
        elif norm_elig == "ineligible":
            deduped = deduped[~deduped["eligible_both"].astype(bool)]

        total = int(len(deduped))
        subset = deduped.iloc[offset : offset + limit]

        items: list[V11PatientSummary] = []
        for row in subset.itertuples():
            pid = str(row.patient_id)
            stage_raw = _to_py_scalar(row.confirmed_ckd_stage)
            egfr_raw = _to_py_scalar(row.latest_egfr)
            egfr_val = float(egfr_raw) if egfr_raw is not None else None
            uacr_raw = _to_py_scalar(getattr(row, "latest_uacr", None))
            uacr_val = float(uacr_raw) if uacr_raw is not None else None
            gcat_raw = _to_py_scalar(row.latest_egfr_category)
            gcat_val = str(gcat_raw) if gcat_raw is not None else _gcat_label(egfr_val)
            items.append(
                V11PatientSummary(
                    patient_id=pid,
                    patient_ref=pseudonymize_patient_id(pid),
                    patient_name=names_map.get(pid),
                    split=str(row.split),  # type: ignore[arg-type]
                    index_datetime=row.index_dt_parsed.to_pydatetime(),
                    confirmed_ckd_stage=str(stage_raw) if stage_raw is not None else None,  # type: ignore[arg-type]
                    latest_egfr=egfr_val,
                    latest_egfr_category=gcat_val,  # type: ignore[arg-type]
                    latest_uacr=uacr_val,
                    eligible_90d=bool(row.eligible_90d),
                    eligible_180d=bool(row.eligible_180d),
                    eligible_both=bool(row.eligible_both),
                )
            )

        return V11PatientListResponse(
            dataset_version=DATASET_VERSION_V1_1,
            total=total,
            limit=limit,
            offset=offset,
            returned=len(items),
            patients=items,
        )

    def get_patient_features(
        self,
        patient_id: str,
        *,
        index_datetime: datetime | None = None,
    ) -> PatientMlFeaturesResponse:
        non_test, names_map, all_pids = self._ensure_loaded()
        clean_id = patient_id.strip()

        if clean_id not in all_pids and clean_id not in set(non_test["patient_id"].unique()):
            raise PatientNotFoundError(clean_id)

        patient_rows = non_test[non_test["patient_id"] == clean_id]
        if patient_rows.empty:
            raise PatientNotFoundError(clean_id)

        if index_datetime is not None:
            target_ts = pd.Timestamp(index_datetime.replace(tzinfo=None))
            matched = patient_rows[patient_rows["index_dt_parsed"] == target_ts]
            if matched.empty:
                matched = patient_rows.sort_values("index_dt_parsed", ascending=False)
            selected_row = matched.iloc[0]
        else:
            # Prefer latest dual-horizon eligible row if present; otherwise latest non-test row so we explain why
            ordered = patient_rows.sort_values(
                ["eligible_both", "index_dt_parsed"],
                ascending=[False, False],
            )
            selected_row = ordered.iloc[0]

        patient_ref = pseudonymize_patient_id(clean_id)
        stage_raw = _to_py_scalar(selected_row["confirmed_ckd_stage"])
        confirmed_stage = str(stage_raw) if stage_raw is not None else None
        egfr_raw = _to_py_scalar(selected_row["latest_egfr"])
        latest_egfr = float(egfr_raw) if egfr_raw is not None else None
        gcat_raw = _to_py_scalar(selected_row["latest_egfr_category"])
        latest_egfr_category = str(gcat_raw) if gcat_raw is not None else _gcat_label(latest_egfr)

        ineligibility_reasons: list[str] = []
        if not bool(selected_row["eligible_90d"]):
            ineligibility_reasons.append(
                "Patient does not meet 90-day prediction cohort eligibility at this index date (insufficient follow-up window, unconfirmed CKD criteria, or prior kidney failure/dialysis)."
            )
        if not bool(selected_row["eligible_180d"]):
            ineligibility_reasons.append(
                "Patient does not meet 180-day prediction cohort eligibility at this index date (insufficient 180-day follow-up observation window or exclusion criteria)."
            )
        if confirmed_stage is None:
            ineligibility_reasons.append(
                "No confirmed CKD diagnosis stage (G1–G5) is recorded prior to this index date in Dataset v1.1."
            )

        required_non_null = (
            "age_years",
            "latest_egfr",
            "latest_creatinine",
            "baseline_egfr",
            "egfr_min_365d",
            "egfr_max_365d",
            "egfr_count_365d",
            "egfr_obs_per_year_365d",
            "latest_systolic_bp",
            "latest_diastolic_bp",
            "latest_bmi",
            "days_since_previous_egfr",
            "days_since_latest_egfr",
            "sex",
            "latest_egfr_category",
        )
        missing_req = [c for c in required_non_null if _to_py_scalar(selected_row[c]) is None]
        if missing_req:
            ineligibility_reasons.append(
                f"Missing required baseline clinical inputs in v1.1 feature row ({', '.join(missing_req)})."
            )

        missing_optional = [
            label
            for col, label in (
                ("missing_uacr_365d", "UACR"),
                ("missing_potassium_365d", "K"),
                ("missing_bicarbonate_365d", "HCO3"),
                ("missing_phosphorus_365d", "PHOS"),
                ("missing_hemoglobin_365d", "HB"),
                ("missing_hba1c_365d", "HBA1C"),
                ("missing_albumin_365d", "ALB"),
            )
            if int(_to_py_scalar(selected_row[col]) or 0) == 1
        ]

        summary = PatientMlFeatureSummary(
            egfr_count_365d=int(_to_py_scalar(selected_row["egfr_count_365d"]) or 0),
            uacr_count_365d=int(_to_py_scalar(selected_row["uacr_count_365d"]) or 0),
            vitals_present=(
                _to_py_scalar(selected_row["latest_systolic_bp"]) is not None
                and _to_py_scalar(selected_row["latest_diastolic_bp"]) is not None
                and _to_py_scalar(selected_row["latest_bmi"]) is not None
            ),
            missing_optional_labs=missing_optional,
            excluded_future_count=0,
            excluded_delayed_report_count=0,
        )

        validated_features: FeatureInput | None = None
        if not ineligibility_reasons:
            ordered_dict: dict[str, Any] = {
                col: _to_py_scalar(selected_row[col]) for col in MODEL_FEATURES
            }
            try:
                validated_features = FeatureInput(**ordered_dict)
            except Exception as exc:
                ineligibility_reasons.append(
                    f"Feature vector failed clinical schema constraints ({type(exc).__name__})."
                )

        return PatientMlFeaturesResponse(
            patient_id=clean_id,
            patient_name=names_map.get(clean_id),
            patient_ref=patient_ref,
            index_datetime=selected_row["index_dt_parsed"].to_pydatetime(),
            lookback_days=365,
            eligible=len(ineligibility_reasons) == 0 and validated_features is not None,
            ineligibility_reasons=ineligibility_reasons,
            confirmed_ckd_stage=confirmed_stage,  # type: ignore[arg-type]
            ckd_diagnosis_status="Confirmed" if confirmed_stage is not None else "None",
            latest_egfr=latest_egfr,
            latest_egfr_category=latest_egfr_category,  # type: ignore[arg-type]
            dataset_version=DATASET_VERSION_V1_1,
            split=str(selected_row["split"]),  # type: ignore[arg-type]
            data_summary=summary,
            features=validated_features,
        )

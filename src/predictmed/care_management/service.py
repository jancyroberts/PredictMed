"""Care management member risk assessment, 100-member scope, persistence, prioritization & explainability."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import threading
from typing import Any

import pandas as pd

from predictmed.care_management.explainability import (
    FEATURE_DISPLAY_LABELS,
    explain_single_horizon,
    get_loaded_bundles_safe,
    load_member_raw_features,
)
from predictmed.care_management.priority import (
    FEATURE_ATTRIBUTION_NOTE,
    NON_AUTONOMOUS_NOTICE,
    PRIORITY_RULE_DESCRIPTION,
    build_follow_up_guidance,
    build_member_explanation,
    combine_horizon_risk_categories,
    priority_sort_key,
    tier_to_risk_category,
)
from predictmed.care_management.schemas import (
    AssignmentListResponse,
    CARE_MANAGEMENT_SCHEMA_VERSION,
    CacheFreshnessMetadata,
    CareManagementMemberDetailResponse,
    CareManagementMemberListResponse,
    CareManagementMemberSummary,
    CareManagementSummaryResponse,
    DataFreshnessAndAvailability,
    FollowUpCreateRequest,
    FollowUpListResponse,
    FollowUpResponse,
    FollowUpStatusActionRequest,
    FollowUpUpdateRequest,
    HorizonExplainabilityEvidence,
    MemberAssignmentRequest,
    MemberAssignmentResponse,
    MemberExplainabilityResponse,
    MemberReviewHistoryResponse,
    MemberReviewResponse,
    ObservedMeasurementsEvidence,
    OperationalCohortResponse,
    ReviewActionRequest,
    ReviewNotesRequest,
    ReviewStatusLiteral,
    RiskCategoryLiteral,
)
from predictmed.care_management.store import CareManagementJsonStore
from predictmed.features.v1_1_pipeline import _gcat_label
from predictmed.ml.dataset_prep import (
    DEFAULT_INDEPENDENT_FEATURES_PARQUET,
    DEFAULT_V1_1_ROOT,
    MODEL_FEATURES,
)
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.patient_features import pseudonymize_patient_id
from predictmed.ml.prediction_schema import (
    FeatureInput,
    HorizonPredictionDetail,
    PredictionRequest,
)

DATASET_VERSION_V1_1 = "PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
DEFAULT_CARE_MANAGEMENT_CACHE_DIR = Path("data/care_management")
DEFAULT_CACHE_TTL_SECONDS = 3600
DEFAULT_OPERATIONAL_COHORT_LIMIT = 100
COHORT_100_SELECTION_RULE = (
    "non_test_v1_1_eligible_validation_first_patient_id_asc_excluding_hp_limit_100"
)

CAUSAL_EXPLAINABILITY_CAVEAT = (
    "SYNTHETIC_DATA_VALIDATION_ONLY — NOT_CLINICALLY_VALIDATED. "
    "Listed TreeSHAP factors reflect associations inside the frozen synthetic XGBoost model prior to "
    "Platt probability calibration; they do NOT establish clinical causation, diagnose disease, or "
    "authorize treatment/hospitalization decisions."
)

REQUIRED_BASELINE_COLUMNS: tuple[str, ...] = (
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

OPTIONAL_LAB_LABELS: tuple[tuple[str, str], ...] = (
    ("missing_uacr_365d", "UACR"),
    ("missing_potassium_365d", "K"),
    ("missing_bicarbonate_365d", "HCO3"),
    ("missing_phosphorus_365d", "PHOS"),
    ("missing_hemoglobin_365d", "HB"),
    ("missing_hba1c_365d", "HBA1C"),
    ("missing_albumin_365d", "ALB"),
)


def _to_py_scalar(val: Any) -> Any:
    if pd.isna(val):
        return None
    if hasattr(val, "item"):
        return val.item()
    return val


@dataclass(frozen=True)
class _MemberRecordInternal:
    summary: CareManagementMemberSummary
    egfr_slope_per_year_365d: float | None
    egfr_count_365d: int
    uacr_count_365d: int
    aki_history: bool | None
    horizon_90d_screening_flag: bool | None
    horizon_180d_screening_flag: bool | None
    missing_optional_labs: list[str]
    horizon_90d_detail: HorizonPredictionDetail | None = None
    horizon_180d_detail: HorizonPredictionDetail | None = None
    feature_dict: dict[str, Any] | None = None


@dataclass
class _AssessmentSnapshot:
    generated_at_utc: datetime
    assessment_source: str
    model_version: str
    calibration_method: str
    dataset_version: str
    feature_manifest_sha256: str
    operating_mode: str
    thresholds: dict[str, float]
    ordered_records: list[_MemberRecordInternal]
    by_patient_id: dict[str, _MemberRecordInternal]
    by_member_ref: dict[str, _MemberRecordInternal]
    all_cohort_pids: set[str]
    test_pids: set[str]
    non_test_non_operational_pids: set[str]
    cohort_sha256: str
    preserved_full_cache_present: bool


class CareManagementLookupError(Exception):
    """Domain lookup exception mapped cleanly to HTTP responses."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        patient_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.patient_id = patient_id


class CareManagementService:
    """Assess, aggregate, persist workflows, and prioritize the deterministic 100-member cohort."""

    def __init__(
        self,
        *,
        inference_service: CkdDeteriorationInferenceService | None = None,
        features_parquet: Path | str = DEFAULT_INDEPENDENT_FEATURES_PARQUET,
        v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
        cache_dir: Path | str | None = DEFAULT_CARE_MANAGEMENT_CACHE_DIR,
        cache_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
        operating_mode: str = "screening",
        operational_cohort_limit: int = DEFAULT_OPERATIONAL_COHORT_LIMIT,
    ) -> None:
        self._inference_service = inference_service or CkdDeteriorationInferenceService()
        self._features_parquet = Path(features_parquet)
        self._v1_1_root = Path(v1_1_root)
        self._cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._cache_ttl_seconds = max(0, int(cache_ttl_seconds))
        self._operating_mode = operating_mode
        self._operational_cohort_limit = max(1, int(operational_cohort_limit))
        self._lock = threading.Lock()
        self._snapshot: _AssessmentSnapshot | None = None
        store_dir = self._cache_dir if self._cache_dir is not None else Path("data/care_management")
        self._store = CareManagementJsonStore(store_dir)

    @property
    def store(self) -> CareManagementJsonStore:
        return self._store

    @property
    def _full_assessments_cache_path(self) -> Path | None:
        """Module 18.4 read-only cache path (never deleted or overwritten by Module 18.5)."""
        if self._cache_dir is None:
            return None
        return self._cache_dir / "assessments_cache.json"

    @property
    def _cohort_100_cache_path(self) -> Path | None:
        """Module 18.5 persisted deterministic 100-member operational snapshot path."""
        if self._cache_dir is None:
            return None
        return self._cache_dir / "operational_cohort_100.json"

    def invalidate_cache(self) -> None:
        """Clear in-memory snapshot (for deterministic restart testing without touching disk)."""
        with self._lock:
            self._snapshot = None

    def _freshness_meta(
        self,
        snap: _AssessmentSnapshot,
        *,
        cache_hit: bool,
    ) -> CacheFreshnessMetadata:
        age = max(0.0, (datetime.now(UTC) - snap.generated_at_utc).total_seconds())
        stale = self._cache_ttl_seconds > 0 and age > float(self._cache_ttl_seconds)
        return CacheFreshnessMetadata(
            cache_hit=cache_hit,
            assessment_source=snap.assessment_source,
            generated_at_utc=snap.generated_at_utc,
            cache_age_seconds=round(age, 2),
            ttl_seconds=self._cache_ttl_seconds,
            stale=stale,
            storage_backend="json_disk_plus_memory" if self._cache_dir is not None else "in_memory_only",
            cache_path=str(self._cohort_100_cache_path) if self._cohort_100_cache_path else None,
        )

    @staticmethod
    def _compute_cohort_sha(member_refs: list[str]) -> str:
        encoded = json.dumps(sorted(member_refs), separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _select_operational_order_key(self, split: str, patient_id: str) -> tuple[int, str]:
        return (0 if split == "validation" else 1, patient_id)

    def _try_load_cohort_100_snapshot(
        self,
        *,
        expected_model_version: str,
        expected_manifest_sha: str,
    ) -> _AssessmentSnapshot | None:
        path = self._cohort_100_cache_path
        if path is None or not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if raw.get("schema_version") != CARE_MANAGEMENT_SCHEMA_VERSION:
                return None
            if raw.get("selection_rule") != COHORT_100_SELECTION_RULE:
                return None
            if int(raw.get("operational_cohort_limit", -1)) != self._operational_cohort_limit:
                return None
            if raw.get("model_version") != expected_model_version:
                return None
            if raw.get("feature_manifest_sha256") != expected_manifest_sha:
                return None
            if raw.get("operating_mode") != self._operating_mode:
                return None
            generated_at = datetime.fromisoformat(raw["generated_at_utc"])
            if generated_at.tzinfo is None:
                generated_at = generated_at.replace(tzinfo=UTC)
            age = (datetime.now(UTC) - generated_at).total_seconds()
            if self._cache_ttl_seconds > 0 and age > float(self._cache_ttl_seconds):
                return None

            ordered: list[_MemberRecordInternal] = []
            by_pid: dict[str, _MemberRecordInternal] = {}
            by_ref: dict[str, _MemberRecordInternal] = {}
            for rec in raw["records"]:
                summary = CareManagementMemberSummary.model_validate(rec["summary"])
                d90 = (
                    HorizonPredictionDetail.model_validate(rec["horizon_90d_detail"])
                    if rec.get("horizon_90d_detail") is not None
                    else None
                )
                d180 = (
                    HorizonPredictionDetail.model_validate(rec["horizon_180d_detail"])
                    if rec.get("horizon_180d_detail") is not None
                    else None
                )
                internal = _MemberRecordInternal(
                    summary=summary,
                    egfr_slope_per_year_365d=rec["egfr_slope_per_year_365d"],
                    egfr_count_365d=rec["egfr_count_365d"],
                    uacr_count_365d=rec["uacr_count_365d"],
                    aki_history=rec["aki_history"],
                    horizon_90d_screening_flag=rec["horizon_90d_screening_flag"],
                    horizon_180d_screening_flag=rec["horizon_180d_screening_flag"],
                    missing_optional_labs=list(rec["missing_optional_labs"]),
                    horizon_90d_detail=d90,
                    horizon_180d_detail=d180,
                    feature_dict=rec.get("feature_dict"),
                )
                ordered.append(internal)
                by_pid[summary.patient_id] = internal
                by_ref[summary.member_ref] = internal

            full_cache_exists = bool(
                self._full_assessments_cache_path and self._full_assessments_cache_path.exists()
            )
            return _AssessmentSnapshot(
                generated_at_utc=generated_at,
                assessment_source="persisted_cohort_100_snapshot",
                model_version=raw["model_version"],
                calibration_method=raw["calibration_method"],
                dataset_version=raw["dataset_version"],
                feature_manifest_sha256=raw["feature_manifest_sha256"],
                operating_mode=raw["operating_mode"],
                thresholds={k: float(v) for k, v in raw["thresholds"].items()},
                ordered_records=ordered,
                by_patient_id=by_pid,
                by_member_ref=by_ref,
                all_cohort_pids=set(raw["all_cohort_pids"]),
                test_pids=set(raw["test_pids"]),
                non_test_non_operational_pids=set(raw["non_test_non_operational_pids"]),
                cohort_sha256=raw["cohort_sha256"],
                preserved_full_cache_present=full_cache_exists,
            )
        except Exception:
            return None

    def _try_derive_from_full_cache(
        self,
        *,
        expected_model_version: str,
        expected_manifest_sha: str,
    ) -> _AssessmentSnapshot | None:
        """Read-only slice of Module 18.4 assessments_cache.json without modifying or deleting it."""
        full_path = self._full_assessments_cache_path
        if full_path is None or not full_path.exists():
            return None
        try:
            raw = json.loads(full_path.read_text(encoding="utf-8"))
            if raw.get("model_version") != expected_model_version:
                return None
            if raw.get("feature_manifest_sha256") != expected_manifest_sha:
                return None
            if raw.get("operating_mode") != self._operating_mode:
                return None
            generated_at = datetime.fromisoformat(raw["generated_at_utc"])
            if generated_at.tzinfo is None:
                generated_at = generated_at.replace(tzinfo=UTC)
            age = (datetime.now(UTC) - generated_at).total_seconds()
            if self._cache_ttl_seconds > 0 and age > float(self._cache_ttl_seconds):
                return None

            eligible_recs: list[_MemberRecordInternal] = []
            non_op_pids: set[str] = set()
            for rec in raw["records"]:
                summary = CareManagementMemberSummary.model_validate(rec["summary"])
                pid = summary.patient_id
                if pid.upper().startswith("HP") or not summary.prediction_available:
                    non_op_pids.add(pid)
                    continue
                eligible_recs.append(
                    _MemberRecordInternal(
                        summary=summary,
                        egfr_slope_per_year_365d=rec["egfr_slope_per_year_365d"],
                        egfr_count_365d=rec["egfr_count_365d"],
                        uacr_count_365d=rec["uacr_count_365d"],
                        aki_history=rec["aki_history"],
                        horizon_90d_screening_flag=rec["horizon_90d_screening_flag"],
                        horizon_180d_screening_flag=rec["horizon_180d_screening_flag"],
                        missing_optional_labs=list(rec["missing_optional_labs"]),
                    )
                )

            eligible_recs.sort(
                key=lambda r: self._select_operational_order_key(r.summary.split, r.summary.patient_id)
            )
            selected = eligible_recs[: self._operational_cohort_limit]
            for extra in eligible_recs[self._operational_cohort_limit :]:
                non_op_pids.add(extra.summary.patient_id)

            selected.sort(key=lambda r: priority_sort_key(r.summary))
            final_ordered: list[_MemberRecordInternal] = []
            by_pid: dict[str, _MemberRecordInternal] = {}
            by_ref: dict[str, _MemberRecordInternal] = {}
            for idx, rec in enumerate(selected, start=1):
                s = rec.summary.model_copy(update={"queue_priority_rank": idx})
                upd = _MemberRecordInternal(
                    summary=s,
                    egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
                    egfr_count_365d=rec.egfr_count_365d,
                    uacr_count_365d=rec.uacr_count_365d,
                    aki_history=rec.aki_history,
                    horizon_90d_screening_flag=rec.horizon_90d_screening_flag,
                    horizon_180d_screening_flag=rec.horizon_180d_screening_flag,
                    missing_optional_labs=rec.missing_optional_labs,
                )
                final_ordered.append(upd)
                by_pid[s.patient_id] = upd
                by_ref[s.member_ref] = upd

            cohort_sha = self._compute_cohort_sha([r.summary.member_ref for r in final_ordered])
            snap = _AssessmentSnapshot(
                generated_at_utc=generated_at,
                assessment_source="reused_module18_4_full_cache_read_only",
                model_version=raw["model_version"],
                calibration_method=raw["calibration_method"],
                dataset_version=raw["dataset_version"],
                feature_manifest_sha256=raw["feature_manifest_sha256"],
                operating_mode=raw["operating_mode"],
                thresholds={k: float(v) for k, v in raw["thresholds"].items()},
                ordered_records=final_ordered,
                by_patient_id=by_pid,
                by_member_ref=by_ref,
                all_cohort_pids=set(raw["all_cohort_pids"]),
                test_pids=set(raw["test_pids"]),
                non_test_non_operational_pids=non_op_pids,
                cohort_sha256=cohort_sha,
                preserved_full_cache_present=True,
            )
            self._persist_cohort_100_snapshot(snap)
            return snap
        except Exception:
            return None

    def _persist_cohort_100_snapshot(self, snap: _AssessmentSnapshot) -> None:
        path = self._cohort_100_cache_path
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": CARE_MANAGEMENT_SCHEMA_VERSION,
            "selection_rule": COHORT_100_SELECTION_RULE,
            "operational_cohort_limit": self._operational_cohort_limit,
            "cohort_sha256": snap.cohort_sha256,
            "generated_at_utc": snap.generated_at_utc.isoformat(),
            "model_version": snap.model_version,
            "calibration_method": snap.calibration_method,
            "dataset_version": snap.dataset_version,
            "feature_manifest_sha256": snap.feature_manifest_sha256,
            "operating_mode": snap.operating_mode,
            "thresholds": snap.thresholds,
            "all_cohort_pids": sorted(snap.all_cohort_pids),
            "test_pids": sorted(snap.test_pids),
            "non_test_non_operational_pids": sorted(snap.non_test_non_operational_pids),
            "records": [
                {
                    "summary": rec.summary.model_dump(mode="json"),
                    "egfr_slope_per_year_365d": rec.egfr_slope_per_year_365d,
                    "egfr_count_365d": rec.egfr_count_365d,
                    "uacr_count_365d": rec.uacr_count_365d,
                    "aki_history": rec.aki_history,
                    "horizon_90d_screening_flag": rec.horizon_90d_screening_flag,
                    "horizon_180d_screening_flag": rec.horizon_180d_screening_flag,
                    "missing_optional_labs": rec.missing_optional_labs,
                    "horizon_90d_detail": (
                        rec.horizon_90d_detail.model_dump(mode="json")
                        if rec.horizon_90d_detail is not None
                        else None
                    ),
                    "horizon_180d_detail": (
                        rec.horizon_180d_detail.model_dump(mode="json")
                        if rec.horizon_180d_detail is not None
                        else None
                    ),
                    "feature_dict": rec.feature_dict,
                }
                for rec in snap.ordered_records
            ],
        }
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)

    def _compute_cohort_100_snapshot(self) -> _AssessmentSnapshot:
        """Select deterministic <=100 eligible non-test members FIRST, then run Module 11 inference ONLY on them."""
        models_meta = self._inference_service.list_models()
        bundles_available = bool(models_meta.models.get("90d") and models_meta.models.get("180d"))

        df = pd.read_parquet(self._features_parquet)
        test_pids: set[str] = set(df.loc[df["split"] == "test", "patient_id"].astype(str))
        non_test = df[df["split"].isin(["train", "validation"])].copy()
        non_test["index_dt_parsed"] = pd.to_datetime(non_test["index_datetime"])
        non_test["eligible_both"] = non_test["eligible_90d"].astype(bool) & non_test[
            "eligible_180d"
        ].astype(bool)

        ordered_df = non_test.sort_values(
            ["split", "eligible_both", "index_dt_parsed"],
            ascending=[False, False, False],
        )
        deduped = ordered_df.drop_duplicates(subset=["patient_id"], keep="first").reset_index(
            drop=True
        )

        # Deterministic selection BEFORE inference (never runs full 5,987-member batch)
        eligible_candidates: list[tuple[tuple[int, str], int, dict[str, Any], list[str]]] = []
        non_op_pids: set[str] = set()

        for idx, row in deduped.iterrows():
            pid = str(row["patient_id"]).strip()
            if pid.upper().startswith("HP"):
                non_op_pids.add(pid)
                continue
            reasons_present = (
                not bool(row["eligible_90d"])
                or not bool(row["eligible_180d"])
                or _to_py_scalar(row["confirmed_ckd_stage"]) is None
                or any(_to_py_scalar(row[col]) is None for col in REQUIRED_BASELINE_COLUMNS)
            )
            if reasons_present or not bundles_available:
                non_op_pids.add(pid)
                continue

            feat_dict = {col: _to_py_scalar(row[col]) for col in MODEL_FEATURES}
            try:
                FeatureInput(**feat_dict)
            except Exception:
                non_op_pids.add(pid)
                continue

            missing_opt = [
                label
                for col, label in OPTIONAL_LAB_LABELS
                if int(_to_py_scalar(row[col]) or 0) == 1
            ]
            sort_k = self._select_operational_order_key(str(row["split"]), pid)
            eligible_candidates.append((sort_k, int(idx), feat_dict, missing_opt))

        eligible_candidates.sort(key=lambda item: item[0])
        selected_candidates = eligible_candidates[: self._operational_cohort_limit]
        for _, idx_extra, _, _ in eligible_candidates[self._operational_cohort_limit :]:
            non_op_pids.add(str(deduped.loc[idx_extra, "patient_id"]).strip())

        all_pids: set[str] = set(df["patient_id"].astype(str))
        names_map: dict[str, str] = {}
        patients_csv = self._v1_1_root / "Hospital" / "patients.csv"
        if patients_csv.exists():
            pdf = pd.read_csv(
                patients_csv,
                usecols=["patient_id", "patient_name"],
                dtype=str,
                keep_default_na=False,
            )
            for row in pdf.itertuples():
                pid_c = str(row.patient_id).strip()
                if pid_c:
                    all_pids.add(pid_c)
                    if row.patient_name:
                        names_map[pid_c] = str(row.patient_name).strip()

        internal_records: list[_MemberRecordInternal] = []
        pred_timestamp: datetime | None = None
        calibration_method = models_meta.models["90d"].calibration_method

        if selected_candidates:
            batch_df = pd.DataFrame([c[2] for c in selected_candidates], columns=list(MODEL_FEATURES))
            if hasattr(self._inference_service, "predict_batch_frame") and self._can_batch_predict():
                det_90_list, det_180_list, _, calibration_method, pred_timestamp = (
                    self._inference_service.predict_batch_frame(
                        batch_df, operating_mode=self._operating_mode
                    )
                )
            else:
                det_90_list = []
                det_180_list = []
                for _, row_idx_sel, fdict, _ in selected_candidates:
                    pid_s = str(deduped.loc[row_idx_sel, "patient_id"]).strip()
                    resp = self._inference_service.predict(
                        PredictionRequest(
                            patient_ref=pseudonymize_patient_id(pid_s),
                            operating_mode=self._operating_mode,  # type: ignore[arg-type]
                            features=FeatureInput(**fdict),
                        )
                    )
                    det_90_list.append(resp.horizon_90d)
                    det_180_list.append(resp.horizon_180d)
                    pred_timestamp = resp.prediction_timestamp

            generated_at = pred_timestamp or datetime.now(UTC)
            for (_, row_idx_sel, feat_dict, missing_opt), d90, d180 in zip(
                selected_candidates, det_90_list, det_180_list
            ):
                row = deduped.loc[row_idx_sel]
                pid = str(row["patient_id"]).strip()
                member_ref = pseudonymize_patient_id(pid)
                stage_raw = _to_py_scalar(row["confirmed_ckd_stage"])
                confirmed_stage = str(stage_raw) if stage_raw is not None else None
                egfr_raw = _to_py_scalar(row["latest_egfr"])
                latest_egfr = float(egfr_raw) if egfr_raw is not None else None
                gcat_raw = _to_py_scalar(row["latest_egfr_category"])
                latest_egfr_cat = str(gcat_raw) if gcat_raw is not None else _gcat_label(latest_egfr)
                uacr_raw = _to_py_scalar(row.get("latest_uacr"))
                latest_uacr = float(uacr_raw) if uacr_raw is not None else None
                uacr_cat_raw = _to_py_scalar(row.get("latest_uacr_category"))
                latest_uacr_cat = str(uacr_cat_raw) if uacr_cat_raw is not None else None
                slope_raw = _to_py_scalar(row.get("egfr_slope_per_year_365d"))
                egfr_slope = float(slope_raw) if slope_raw is not None else None
                aki_raw = _to_py_scalar(row.get("aki_history"))
                aki_bool = bool(int(aki_raw)) if aki_raw is not None else None

                unavail_fields: list[str] = list(missing_opt)
                if latest_uacr is None and "UACR" not in unavail_fields:
                    unavail_fields.append("latest_uacr")

                cat90 = tier_to_risk_category(d90.operational_risk_tier)
                cat180 = tier_to_risk_category(d180.operational_risk_tier)
                combined_cat = combine_horizon_risk_categories(cat90, cat180)
                guidance = build_follow_up_guidance(combined_cat, prediction_available=True)

                summary = CareManagementMemberSummary(
                    member_ref=member_ref,
                    patient_id=pid,
                    patient_name=names_map.get(pid),
                    split=str(row["split"]),  # type: ignore[arg-type]
                    index_datetime=row["index_dt_parsed"].to_pydatetime(),
                    prediction_available=True,
                    ineligibility_reasons=[],
                    queue_priority_rank=None,
                    risk_category=combined_cat,
                    horizon_90d_probability=d90.deterioration_probability,
                    horizon_90d_risk_category=cat90,
                    horizon_90d_operational_tier=d90.operational_risk_tier,
                    horizon_180d_probability=d180.deterioration_probability,
                    horizon_180d_risk_category=cat180,
                    horizon_180d_operational_tier=d180.operational_risk_tier,
                    confirmed_ckd_stage=confirmed_stage,  # type: ignore[arg-type]
                    latest_egfr=latest_egfr,
                    latest_egfr_category=latest_egfr_cat,  # type: ignore[arg-type]
                    latest_uacr=latest_uacr,
                    latest_uacr_category=latest_uacr_cat,  # type: ignore[arg-type]
                    review_status="PENDING_REVIEW",
                    review_status_note="Persistent care-manager review state (Module 18.5).",
                    care_manager_prompt=guidance.recommended_actions[0],
                    prediction_timestamp=generated_at,
                    unavailable_fields=unavail_fields,
                )
                internal_records.append(
                    _MemberRecordInternal(
                        summary=summary,
                        egfr_slope_per_year_365d=egfr_slope,
                        egfr_count_365d=int(_to_py_scalar(row["egfr_count_365d"]) or 0),
                        uacr_count_365d=int(_to_py_scalar(row["uacr_count_365d"]) or 0),
                        aki_history=aki_bool,
                        horizon_90d_screening_flag=bool(d90.screening_flag),
                        horizon_180d_screening_flag=bool(d180.screening_flag),
                        missing_optional_labs=missing_opt,
                        horizon_90d_detail=d90,
                        horizon_180d_detail=d180,
                        feature_dict=feat_dict,
                    )
                )
        else:
            generated_at = datetime.now(UTC)

        internal_records.sort(key=lambda r: priority_sort_key(r.summary))
        final_ordered: list[_MemberRecordInternal] = []
        by_pid: dict[str, _MemberRecordInternal] = {}
        by_ref: dict[str, _MemberRecordInternal] = {}
        for idx_rank, rec in enumerate(internal_records, start=1):
            s = rec.summary.model_copy(update={"queue_priority_rank": idx_rank})
            upd = _MemberRecordInternal(
                summary=s,
                egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
                egfr_count_365d=rec.egfr_count_365d,
                uacr_count_365d=rec.uacr_count_365d,
                aki_history=rec.aki_history,
                horizon_90d_screening_flag=rec.horizon_90d_screening_flag,
                horizon_180d_screening_flag=rec.horizon_180d_screening_flag,
                missing_optional_labs=rec.missing_optional_labs,
                horizon_90d_detail=rec.horizon_90d_detail,
                horizon_180d_detail=rec.horizon_180d_detail,
                feature_dict=rec.feature_dict,
            )
            final_ordered.append(upd)
            by_pid[s.patient_id] = upd
            by_ref[s.member_ref] = upd

        m90 = models_meta.models["90d"]
        m180 = models_meta.models["180d"]
        thresholds = {
            "horizon_90d_screening": m90.screening_threshold,
            "horizon_90d_max_f1": m90.max_f1_threshold,
            "horizon_180d_screening": m180.screening_threshold,
            "horizon_180d_max_f1": m180.max_f1_threshold,
        }
        full_cache_exists = bool(
            self._full_assessments_cache_path and self._full_assessments_cache_path.exists()
        )
        snap = _AssessmentSnapshot(
            generated_at_utc=generated_at,
            assessment_source="module11_calibrated_inference_cohort_100",
            model_version=models_meta.model_version,
            calibration_method=calibration_method,
            dataset_version=DATASET_VERSION_V1_1,
            feature_manifest_sha256=models_meta.feature_manifest_sha256,
            operating_mode=self._operating_mode,
            thresholds=thresholds,
            ordered_records=final_ordered,
            by_patient_id=by_pid,
            by_member_ref=by_ref,
            all_cohort_pids=all_pids,
            test_pids=test_pids,
            non_test_non_operational_pids=non_op_pids,
            cohort_sha256=self._compute_cohort_sha([r.summary.member_ref for r in final_ordered]),
            preserved_full_cache_present=full_cache_exists,
        )
        self._persist_cohort_100_snapshot(snap)
        return snap

    def _can_batch_predict(self) -> bool:
        try:
            _ = self._inference_service.registry
            return type(self._inference_service).predict is CkdDeteriorationInferenceService.predict
        except Exception:
            return False

    def _get_or_build_snapshot(self) -> tuple[_AssessmentSnapshot, bool]:
        with self._lock:
            if self._snapshot is not None:
                age = (datetime.now(UTC) - self._snapshot.generated_at_utc).total_seconds()
                if self._cache_ttl_seconds == 0 or age <= float(self._cache_ttl_seconds):
                    return self._snapshot, True

            models_meta = self._inference_service.list_models()

            cohort_snap = self._try_load_cohort_100_snapshot(
                expected_model_version=models_meta.model_version,
                expected_manifest_sha=models_meta.feature_manifest_sha256,
            )
            if cohort_snap is not None:
                self._snapshot = cohort_snap
                return cohort_snap, True

            derived_snap = self._try_derive_from_full_cache(
                expected_model_version=models_meta.model_version,
                expected_manifest_sha=models_meta.feature_manifest_sha256,
            )
            if derived_snap is not None:
                self._snapshot = derived_snap
                return derived_snap, True

            fresh = self._compute_cohort_100_snapshot()
            self._snapshot = fresh
            return fresh, False

    def _overlay_live_review_statuses(
        self,
        records: list[_MemberRecordInternal],
    ) -> list[_MemberRecordInternal]:
        statuses = self._store.get_all_review_statuses()
        out: list[_MemberRecordInternal] = []
        for rec in records:
            live_status: ReviewStatusLiteral = statuses.get(
                rec.summary.member_ref, "PENDING_REVIEW"
            )
            s = rec.summary.model_copy(
                update={
                    "review_status": live_status,
                    "review_status_note": f"Persistent operational review state: {live_status}",
                }
            )
            out.append(
                _MemberRecordInternal(
                    summary=s,
                    egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
                    egfr_count_365d=rec.egfr_count_365d,
                    uacr_count_365d=rec.uacr_count_365d,
                    aki_history=rec.aki_history,
                    horizon_90d_screening_flag=rec.horizon_90d_screening_flag,
                    horizon_180d_screening_flag=rec.horizon_180d_screening_flag,
                    missing_optional_labs=rec.missing_optional_labs,
                    horizon_90d_detail=rec.horizon_90d_detail,
                    horizon_180d_detail=rec.horizon_180d_detail,
                    feature_dict=rec.feature_dict,
                )
            )
        out.sort(key=lambda r: priority_sort_key(r.summary))
        ranked: list[_MemberRecordInternal] = []
        for idx, rec in enumerate(out, start=1):
            s = rec.summary.model_copy(update={"queue_priority_rank": idx})
            ranked.append(
                _MemberRecordInternal(
                    summary=s,
                    egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
                    egfr_count_365d=rec.egfr_count_365d,
                    uacr_count_365d=rec.uacr_count_365d,
                    aki_history=rec.aki_history,
                    horizon_90d_screening_flag=rec.horizon_90d_screening_flag,
                    horizon_180d_screening_flag=rec.horizon_180d_screening_flag,
                    missing_optional_labs=rec.missing_optional_labs,
                    horizon_90d_detail=rec.horizon_90d_detail,
                    horizon_180d_detail=rec.horizon_180d_detail,
                    feature_dict=rec.feature_dict,
                )
            )
        return ranked

    def _resolve_operational_member(
        self, member_identifier: str
    ) -> tuple[_AssessmentSnapshot, bool, _MemberRecordInternal]:
        clean = member_identifier.strip()
        if not clean or "@" in clean or " " in clean:
            raise CareManagementLookupError(
                status_code=422,
                code="VALIDATION_ERROR",
                message="member_ref must be a non-empty member identifier or pseudonymous reference.",
            )

        snap, cache_hit = self._get_or_build_snapshot()
        if clean in snap.test_pids or clean in {pseudonymize_patient_id(p) for p in snap.test_pids}:
            raise CareManagementLookupError(
                status_code=422,
                code="MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT",
                message="Requested member belongs to a sealed test partition and cannot be assessed.",
                patient_id=None,
            )

        rec = snap.by_member_ref.get(clean) or snap.by_patient_id.get(clean)
        if rec is None:
            if clean in snap.non_test_non_operational_pids or clean in {
                pseudonymize_patient_id(p) for p in snap.non_test_non_operational_pids
            }:
                raise CareManagementLookupError(
                    status_code=422,
                    code="MEMBER_OUTSIDE_OPERATIONAL_COHORT",
                    message=(
                        "Member is outside the current deterministic 100-member operational care-management cohort."
                    ),
                    patient_id=clean,
                )
            raise CareManagementLookupError(
                status_code=404,
                code="MEMBER_NOT_FOUND",
                message=f"Member '{clean}' was not found in the care-management cohort.",
                patient_id=clean,
            )
        return snap, cache_hit, rec

    # --- Operational Cohort & Summary Endpoints ---

    def get_operational_cohort(self) -> OperationalCohortResponse:
        snap, cache_hit = self._get_or_build_snapshot()
        freshness = self._freshness_meta(snap, cache_hit=cache_hit)
        return OperationalCohortResponse(
            selection_rule=COHORT_100_SELECTION_RULE,
            operational_cohort_limit=self._operational_cohort_limit,
            cohort_size=len(snap.ordered_records),
            cohort_sha256=snap.cohort_sha256,
            preserved_full_cache_present=snap.preserved_full_cache_present,
            member_refs=[r.summary.member_ref for r in snap.ordered_records],
            patient_ids=[r.summary.patient_id for r in snap.ordered_records],
            freshness=freshness,
        )

    def get_summary(
        self,
        *,
        risk_category: RiskCategoryLiteral | None = None,
        review_status: str | None = None,
    ) -> CareManagementSummaryResponse:
        snap, cache_hit = self._get_or_build_snapshot()
        freshness = self._freshness_meta(snap, cache_hit=cache_hit)
        with_reviews = self._overlay_live_review_statuses(snap.ordered_records)

        filtered = self._filter_records(
            with_reviews,
            risk_category=risk_category,
            review_status=review_status,
            search=None,
            include_unavailable=True,
        )
        high_c = sum(1 for r in filtered if r.summary.prediction_available and r.summary.risk_category == "HIGH")
        med_c = sum(1 for r in filtered if r.summary.prediction_available and r.summary.risk_category == "MEDIUM")
        low_c = sum(1 for r in filtered if r.summary.prediction_available and r.summary.risk_category == "LOW")
        elig_c = sum(1 for r in filtered if r.summary.prediction_available)
        inelig_c = sum(1 for r in filtered if not r.summary.prediction_available)

        pending_c = sum(1 for r in filtered if r.summary.review_status == "PENDING_REVIEW")
        in_rev_c = sum(1 for r in filtered if r.summary.review_status == "IN_REVIEW")
        comp_c = sum(1 for r in filtered if r.summary.review_status == "COMPLETED")

        return CareManagementSummaryResponse(
            total_non_test_cohort_members=len(filtered),
            total_eligible_members_assessed=elig_c,
            ineligible_or_unavailable_count=inelig_c,
            high_risk_count=high_c,
            medium_risk_count=med_c,
            low_risk_count=low_c,
            review_tracking_initialized=True,
            review_tracking_status="INITIALIZED",
            members_requiring_review_count=pending_c + in_rev_c,
            members_under_review_count=in_rev_c,
            completed_reviews_count=comp_c,
            review_status_note=(
                f"Persistent review counts verified across {len(filtered)}-member operational cohort "
                f"({pending_c} pending, {in_rev_c} in review, {comp_c} completed)."
            ),
            priority_rule_description=PRIORITY_RULE_DESCRIPTION,
            model_version=snap.model_version,
            calibration_method=snap.calibration_method,
            dataset_version=snap.dataset_version,
            operating_mode=snap.operating_mode,
            thresholds=snap.thresholds,
            freshness=freshness,
        )

    def _filter_records(
        self,
        records: list[_MemberRecordInternal],
        *,
        risk_category: RiskCategoryLiteral | None,
        ckd_stage: str | None = None,
        review_status: str | None,
        assigned_care_manager: str | None = None,
        search: str | None,
        include_unavailable: bool,
    ) -> list[_MemberRecordInternal]:
        out: list[_MemberRecordInternal] = []
        norm_search = search.strip().lower() if search and search.strip() else None
        norm_review = review_status.strip().upper() if review_status and review_status.strip() else None
        norm_stage = ckd_stage.strip().lower() if ckd_stage and ckd_stage.strip() else None
        norm_cm = (
            assigned_care_manager.strip().lower()
            if assigned_care_manager and assigned_care_manager.strip()
            else None
        )
        assignments_by_ref: dict[str, str | None] = {}
        if norm_cm is not None:
            for a_rec in self._store.list_assignments():
                assignments_by_ref[a_rec.member_ref] = (
                    a_rec.assigned_care_manager
                    if a_rec.assignment_status == "ASSIGNED"
                    else None
                )

        for rec in records:
            s = rec.summary
            if not include_unavailable and not s.prediction_available:
                continue
            if risk_category is not None and s.risk_category != risk_category:
                continue
            if norm_stage is not None and norm_stage != "all":
                member_stage = (s.confirmed_ckd_stage or "").strip().lower()
                if norm_stage == "unconfirmed":
                    if member_stage:
                        continue
                elif member_stage != norm_stage:
                    continue
            if norm_review is not None and norm_review != "ALL" and s.review_status != norm_review:
                continue
            if norm_cm is not None and norm_cm != "all":
                assigned_cm = assignments_by_ref.get(s.member_ref)
                if norm_cm == "unassigned":
                    if assigned_cm is not None and assigned_cm.strip():
                        continue
                elif not assigned_cm or norm_cm not in assigned_cm.lower():
                    continue
            if norm_search is not None:
                haystack = " ".join(
                    part.lower()
                    for part in (s.patient_id, s.member_ref, s.patient_name or "")
                    if part
                )
                if norm_search not in haystack:
                    continue
            out.append(rec)
        return out

    def list_members(
        self,
        *,
        risk_category: RiskCategoryLiteral | None = None,
        ckd_stage: str | None = None,
        review_status: str | None = None,
        assigned_care_manager: str | None = None,
        search: str | None = None,
        include_unavailable: bool = False,
        limit: int = 25,
        offset: int = 0,
    ) -> CareManagementMemberListResponse:
        snap, cache_hit = self._get_or_build_snapshot()
        freshness = self._freshness_meta(snap, cache_hit=cache_hit)
        with_reviews = self._overlay_live_review_statuses(snap.ordered_records)

        filtered = self._filter_records(
            with_reviews,
            risk_category=risk_category,
            ckd_stage=ckd_stage,
            review_status=review_status,
            assigned_care_manager=assigned_care_manager,
            search=search,
            include_unavailable=include_unavailable,
        )
        total = len(filtered)
        page = filtered[offset : offset + limit]

        return CareManagementMemberListResponse(
            total=total,
            limit=limit,
            offset=offset,
            returned=len(page),
            applied_filters={
                "risk_category": risk_category,
                "ckd_stage": (
                    ckd_stage.strip()
                    if ckd_stage and ckd_stage.strip()
                    else None
                ),
                "review_status": review_status,
                "assigned_care_manager": (
                    assigned_care_manager.strip()
                    if assigned_care_manager and assigned_care_manager.strip()
                    else None
                ),
                "search": search.strip() if search and search.strip() else None,
                "include_unavailable": str(include_unavailable).lower(),
            },
            priority_rule_description=PRIORITY_RULE_DESCRIPTION,
            members=[rec.summary for rec in page],
            freshness=freshness,
        )

    def get_member_detail(self, member_identifier: str) -> CareManagementMemberDetailResponse:
        snap, cache_hit, rec = self._resolve_operational_member(member_identifier)
        freshness = self._freshness_meta(snap, cache_hit=cache_hit)
        live_rev = self._store.get_review(rec.summary.member_ref)
        s = rec.summary.model_copy(
            update={
                "review_status": live_rev.review_status,
                "review_status_note": f"Persistent operational review state: {live_rev.review_status}",
            }
        )
        explanation = build_member_explanation(
            member=s,
            confirmed_ckd_stage=s.confirmed_ckd_stage,
            latest_egfr=s.latest_egfr,
            latest_egfr_category=s.latest_egfr_category,
            latest_uacr=s.latest_uacr,
            latest_uacr_category=s.latest_uacr_category,
            egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
            egfr_count_365d=rec.egfr_count_365d,
            uacr_count_365d=rec.uacr_count_365d,
            aki_history=rec.aki_history,
            index_datetime=s.index_datetime,
            horizon_90d_screening_flag=rec.horizon_90d_screening_flag,
            horizon_180d_screening_flag=rec.horizon_180d_screening_flag,
            missing_optional_labs=rec.missing_optional_labs,
            unavailable_fields=s.unavailable_fields,
            model_version=snap.model_version,
            dataset_version=snap.dataset_version,
            calibration_method=snap.calibration_method,
            cache_age_seconds=freshness.cache_age_seconds,
        )

        return CareManagementMemberDetailResponse(
            member=s,
            explanation=explanation,
            freshness=freshness,
        )

    # --- Persistent Assignments ---

    def assign_member(
        self, member_identifier: str, payload: MemberAssignmentRequest
    ) -> MemberAssignmentResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        record = self._store.assign_member(
            member_ref=rec.summary.member_ref,
            care_manager_id=payload.care_manager_id,
            assigned_by=payload.assigned_by,
            reason=payload.reason,
        )
        return MemberAssignmentResponse(
            assignment=record,
            assigned=record.assignment_status == "ASSIGNED",
            persistence_limitation=self._store.persistence_limitation,
        )

    def get_assignment(self, member_identifier: str) -> MemberAssignmentResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        record = self._store.get_assignment(rec.summary.member_ref)
        return MemberAssignmentResponse(
            assignment=record,
            assigned=record is not None and record.assignment_status == "ASSIGNED",
            persistence_limitation=self._store.persistence_limitation,
        )

    def list_assignments(
        self,
        *,
        care_manager: str | None = None,
        status: str | None = None,
    ) -> AssignmentListResponse:
        snap, _ = self._get_or_build_snapshot()
        valid_refs = set(snap.by_member_ref.keys())
        items = [
            item
            for item in self._store.list_assignments(care_manager=care_manager, status=status)
            if item.member_ref in valid_refs
        ]
        return AssignmentListResponse(
            total=len(items),
            assignments=items,
            persistence_limitation=self._store.persistence_limitation,
        )

    # --- Persistent Review Workflow ---

    def get_review(self, member_identifier: str) -> MemberReviewResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.get_review(rec.summary.member_ref)
        return MemberReviewResponse(
            review=review,
            persistence_limitation=self._store.persistence_limitation,
        )

    def get_review_history(self, member_identifier: str) -> MemberReviewHistoryResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.get_review(rec.summary.member_ref)
        return MemberReviewHistoryResponse(
            member_ref=rec.summary.member_ref,
            current_status=review.review_status,
            event_count=len(review.history),
            history=review.history,
            persistence_limitation=self._store.persistence_limitation,
        )

    def start_review(
        self, member_identifier: str, payload: ReviewActionRequest
    ) -> MemberReviewResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.start_review(
            member_ref=rec.summary.member_ref,
            actor=payload.actor,
            review_notes=payload.review_notes,
            follow_up_recommendation=payload.follow_up_recommendation,
            reason=payload.reason,
        )
        return MemberReviewResponse(
            review=review,
            persistence_limitation=self._store.persistence_limitation,
        )

    def save_review_notes(
        self, member_identifier: str, payload: ReviewNotesRequest
    ) -> MemberReviewResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.save_review_notes(
            member_ref=rec.summary.member_ref,
            actor=payload.actor,
            review_notes=payload.review_notes,
            follow_up_recommendation=payload.follow_up_recommendation,
        )
        return MemberReviewResponse(
            review=review,
            persistence_limitation=self._store.persistence_limitation,
        )

    def complete_review(
        self, member_identifier: str, payload: ReviewActionRequest
    ) -> MemberReviewResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.complete_review(
            member_ref=rec.summary.member_ref,
            actor=payload.actor,
            review_notes=payload.review_notes,
            follow_up_recommendation=payload.follow_up_recommendation,
            reason=payload.reason,
        )
        return MemberReviewResponse(
            review=review,
            persistence_limitation=self._store.persistence_limitation,
        )

    def reopen_review(
        self, member_identifier: str, payload: ReviewActionRequest
    ) -> MemberReviewResponse:
        _, _, rec = self._resolve_operational_member(member_identifier)
        review = self._store.reopen_review(
            member_ref=rec.summary.member_ref,
            actor=payload.actor,
            review_notes=payload.review_notes,
            follow_up_recommendation=payload.follow_up_recommendation,
            reason=payload.reason,
        )
        return MemberReviewResponse(
            review=review,
            persistence_limitation=self._store.persistence_limitation,
        )

    # --- Follow-Up Calendar ---

    def create_follow_up(self, payload: FollowUpCreateRequest) -> FollowUpResponse:
        _, _, rec = self._resolve_operational_member(payload.member_ref)
        fu = self._store.create_follow_up(
            member_ref=rec.summary.member_ref,
            payload=payload,
        )
        return FollowUpResponse(
            follow_up=fu,
            persistence_limitation=self._store.persistence_limitation,
        )

    def update_follow_up(
        self, follow_up_id: str, payload: FollowUpUpdateRequest
    ) -> FollowUpResponse:
        fu = self._store.update_follow_up(follow_up_id=follow_up_id, payload=payload)
        return FollowUpResponse(
            follow_up=fu,
            persistence_limitation=self._store.persistence_limitation,
        )

    def complete_follow_up(
        self, follow_up_id: str, payload: FollowUpStatusActionRequest
    ) -> FollowUpResponse:
        fu = self._store.complete_follow_up(
            follow_up_id=follow_up_id,
            actor=payload.actor,
            notes=payload.notes,
        )
        return FollowUpResponse(
            follow_up=fu,
            persistence_limitation=self._store.persistence_limitation,
        )

    def cancel_follow_up(
        self, follow_up_id: str, payload: FollowUpStatusActionRequest
    ) -> FollowUpResponse:
        fu = self._store.cancel_follow_up(
            follow_up_id=follow_up_id,
            actor=payload.actor,
            reason=payload.notes,
        )
        return FollowUpResponse(
            follow_up=fu,
            persistence_limitation=self._store.persistence_limitation,
        )

    def list_follow_ups(
        self,
        *,
        member_ref: str | None = None,
        care_manager: str | None = None,
        status: str | None = None,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        upcoming_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> FollowUpListResponse:
        resolved_ref: str | None = None
        if member_ref and member_ref.strip():
            _, _, rec = self._resolve_operational_member(member_ref)
            resolved_ref = rec.summary.member_ref

        items, total = self._store.list_follow_ups(
            member_ref=resolved_ref,
            care_manager=care_manager,
            status=status,
            start_at=start_at,
            end_at=end_at,
            upcoming_only=upcoming_only,
            limit=limit,
            offset=offset,
        )
        return FollowUpListResponse(
            total=total,
            limit=limit,
            offset=offset,
            returned=len(items),
            follow_ups=items,
            persistence_limitation=self._store.persistence_limitation,
        )

    # --- Explainable AI ---

    def get_member_explainability(self, member_identifier: str) -> MemberExplainabilityResponse:
        snap, cache_hit, rec = self._resolve_operational_member(member_identifier)
        freshness = self._freshness_meta(snap, cache_hit=cache_hit)
        s = rec.summary

        feat_dict = rec.feature_dict
        if feat_dict is None:
            feat_dict = load_member_raw_features(
                features_parquet_path=self._features_parquet,
                patient_id=s.patient_id,
                index_datetime=s.index_datetime,
            )

        bundles = get_loaded_bundles_safe(self._inference_service)
        d90 = rec.horizon_90d_detail
        d180 = rec.horizon_180d_detail

        if feat_dict is not None and s.prediction_available and (d90 is None or d180 is None):
            # Build PredictionDetail cleanly from cached probabilities if loaded from Module 18.4 full cache
            m90 = snap.thresholds
            if d90 is None and s.horizon_90d_probability is not None and s.horizon_90d_operational_tier is not None:
                d90 = HorizonPredictionDetail(
                    horizon_days=90,
                    deterioration_probability=s.horizon_90d_probability,
                    screening_flag=s.horizon_90d_probability >= m90["horizon_90d_screening"],
                    max_f1_flag=s.horizon_90d_probability >= m90["horizon_90d_max_f1"],
                    selected_threshold=m90["horizon_90d_screening"],
                    screening_threshold=m90["horizon_90d_screening"],
                    max_f1_threshold=m90["horizon_90d_max_f1"],
                    operational_risk_tier=s.horizon_90d_operational_tier,
                )
            if d180 is None and s.horizon_180d_probability is not None and s.horizon_180d_operational_tier is not None:
                d180 = HorizonPredictionDetail(
                    horizon_days=180,
                    deterioration_probability=s.horizon_180d_probability,
                    screening_flag=s.horizon_180d_probability >= m90["horizon_180d_screening"],
                    max_f1_flag=s.horizon_180d_probability >= m90["horizon_180d_max_f1"],
                    selected_threshold=m90["horizon_180d_screening"],
                    screening_threshold=m90["horizon_180d_screening"],
                    max_f1_threshold=m90["horizon_180d_max_f1"],
                    operational_risk_tier=s.horizon_180d_operational_tier,
                )

        if feat_dict is None:
            exp90 = HorizonExplainabilityEvidence(
                horizon_days=90,
                calibrated_probability=s.horizon_90d_probability,
                risk_category=s.horizon_90d_risk_category,
                operational_tier=s.horizon_90d_operational_tier,
                attribution_available=False,
                attribution_unavailable_reason="Member input feature record unavailable in active dataset partition.",
                calibration_mapping_note=FEATURE_ATTRIBUTION_NOTE,
            )
            exp180 = HorizonExplainabilityEvidence(
                horizon_days=180,
                calibrated_probability=s.horizon_180d_probability,
                risk_category=s.horizon_180d_risk_category,
                operational_tier=s.horizon_180d_operational_tier,
                attribution_available=False,
                attribution_unavailable_reason="Member input feature record unavailable in active dataset partition.",
                calibration_mapping_note=FEATURE_ATTRIBUTION_NOTE,
            )
        else:
            exp90 = explain_single_horizon(
                feature_dict=feat_dict,
                horizon_days=90,
                detail=d90,
                bundle=bundles.get(90),
            )
            exp180 = explain_single_horizon(
                feature_dict=feat_dict,
                horizon_days=180,
                detail=d180,
                bundle=bundles.get(180),
            )

        observed = ObservedMeasurementsEvidence(
            confirmed_ckd_stage=s.confirmed_ckd_stage,
            ckd_diagnosis_status="Confirmed" if s.confirmed_ckd_stage else "None",
            latest_egfr=s.latest_egfr,
            latest_egfr_category=s.latest_egfr_category,
            latest_uacr=s.latest_uacr,
            latest_uacr_category=s.latest_uacr_category,
            egfr_slope_per_year_365d=rec.egfr_slope_per_year_365d,
            egfr_count_365d=rec.egfr_count_365d,
            uacr_count_365d=rec.uacr_count_365d,
            aki_history=rec.aki_history,
            index_datetime=s.index_datetime,
        )
        guidance = build_follow_up_guidance(
            s.risk_category,
            prediction_available=s.prediction_available,
        )
        data_fresh = DataFreshnessAndAvailability(
            prediction_timestamp=s.prediction_timestamp,
            model_version=snap.model_version,
            dataset_version=snap.dataset_version,
            calibration_method=snap.calibration_method,
            cache_age_seconds=freshness.cache_age_seconds,
            unavailable_fields=s.unavailable_fields,
            missing_optional_labs=rec.missing_optional_labs,
        )

        top90_text = (
            ", ".join(
                f"{FEATURE_DISPLAY_LABELS.get(f.feature_name, f.feature_name)}"
                for f in exp90.top_risk_increasing_factors[:2]
            )
            if exp90.attribution_available and exp90.top_risk_increasing_factors
            else "no positive log-odds attribution drivers identified"
        )
        p90_str = f"{s.horizon_90d_probability * 100:.2f}%" if s.horizon_90d_probability is not None else "Unavailable"
        p180_str = f"{s.horizon_180d_probability * 100:.2f}%" if s.horizon_180d_probability is not None else "Unavailable"
        plain_summary = (
            f"Observed labs on {s.index_datetime.date().isoformat()}: confirmed CKD stage "
            f"{s.confirmed_ckd_stage or 'None recorded'}, latest eGFR "
            f"{f'{s.latest_egfr:.1f} mL/min/1.73 m²' if s.latest_egfr is not None else 'Unavailable'}. "
            f"Calibrated 90-day risk is {p90_str} ({s.horizon_90d_risk_category}) and 180-day risk is "
            f"{p180_str} ({s.horizon_180d_risk_category}). Top raw 90d TreeSHAP associations: {top90_text}. "
            f"Care-manager prompt: {guidance.recommended_actions[0]}"
        )

        return MemberExplainabilityResponse(
            member_ref=s.member_ref,
            patient_id=s.patient_id,
            patient_name=s.patient_name,
            plain_language_summary=plain_summary,
            observed_measurements=observed,
            horizon_90d_explanation=exp90,
            horizon_180d_explanation=exp180,
            care_manager_guidance=guidance,
            data_freshness=data_fresh,
            causal_and_clinical_caveat=f"{CAUSAL_EXPLAINABILITY_CAVEAT} {NON_AUTONOMOUS_NOTICE}",
        )

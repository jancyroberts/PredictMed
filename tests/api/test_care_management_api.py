"""Unit & API integration tests for Module 18.4 Risk-Based Care Management Backend."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.care_management.priority import priority_sort_key
from predictmed.care_management.schemas import (
    CareManagementMemberDetailResponse,
    CareManagementMemberListResponse,
    CareManagementMemberSummary,
    CareManagementSummaryResponse,
)
from predictmed.care_management.service import CareManagementService
from predictmed.forecasting.config import DEFAULT_FORECASTING_OUT_DIR, SUPPORTED_HORIZONS
from predictmed.forecasting.final_evaluation import EXPECTED_TEST_SHA256
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.ml.dataset_prep import (
    DEFAULT_INDEPENDENT_FEATURES_PARQUET,
    DEFAULT_ML_DATASETS_DIR,
    MODEL_FEATURES,
)
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import DEFAULT_MODEL_MANIFEST_PATH, ModelRegistry
from predictmed.ml.prediction_schema import FeatureInput, PredictionRequest
from tests.api.conftest import FakeLakehouseRepository


def _build_synthetic_fixture_parquet(tmp_path: Path) -> tuple[Path, Path]:
    base_val = Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d" / "validation.parquet"
    sample_row = pd.read_parquet(base_val).iloc[0]

    rows = []
    # 1. Eligible HIGH-candidate validation row
    r1 = sample_row.to_dict()
    r1["patient_id"] = "PAT_SYN_01"
    r1["split"] = "validation"
    r1["index_datetime"] = "2024-06-01 10:00:00"
    r1["eligible_90d"] = True
    r1["eligible_180d"] = True
    r1["confirmed_ckd_stage"] = "G4"
    r1["latest_egfr"] = 22.0
    r1["latest_egfr_category"] = "G4"
    r1["latest_uacr"] = 480.0
    rows.append(r1)

    # 2. Eligible validation row (distinct risk probabilities)
    r2 = sample_row.to_dict()
    r2["patient_id"] = "PAT_SYN_02"
    r2["split"] = "train"
    r2["index_datetime"] = "2024-06-02 10:00:00"
    r2["eligible_90d"] = True
    r2["eligible_180d"] = True
    r2["confirmed_ckd_stage"] = "G2"
    r2["latest_egfr"] = 78.0
    r2["latest_egfr_category"] = "G2"
    r2["latest_uacr"] = 12.0
    rows.append(r2)

    # 3. Ineligible patient (missing confirmed_ckd_stage)
    r3 = sample_row.to_dict()
    r3["patient_id"] = "PAT_SYN_03"
    r3["split"] = "validation"
    r3["index_datetime"] = "2024-06-03 10:00:00"
    r3["eligible_90d"] = False
    r3["eligible_180d"] = False
    r3["confirmed_ckd_stage"] = None
    r3["latest_egfr"] = 61.0
    r3["latest_egfr_category"] = "G2"
    rows.append(r3)

    # 4. Sealed test patient (must NEVER enter summary, queue, or detail)
    r4 = sample_row.to_dict()
    r4["patient_id"] = "PAT_TEST_SECRET"
    r4["split"] = "test"
    r4["index_datetime"] = "2024-06-04 10:00:00"
    r4["eligible_90d"] = True
    r4["eligible_180d"] = True
    rows.append(r4)

    parquet_path = tmp_path / "synthetic_features.parquet"
    pd.DataFrame(rows).to_parquet(parquet_path, index=False)

    v11_root = tmp_path / "v1_1_raw"
    hosp = v11_root / "Hospital"
    hosp.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {"patient_id": "PAT_SYN_01", "patient_name": "Alpha Synthetic"},
            {"patient_id": "PAT_SYN_02", "patient_name": "Beta Synthetic"},
            {"patient_id": "PAT_SYN_03", "patient_name": "Gamma Ineligible"},
            {"patient_id": "PAT_TEST_SECRET", "patient_name": "Should Never Leak"},
        ]
    ).to_csv(hosp / "patients.csv", index=False)

    return parquet_path, v11_root


def test_priority_sort_key_orders_category_90d_180d_and_review_state() -> None:
    now = datetime.now(UTC)

    def _mk(
        pid: str,
        cat: str | None,
        p90: float | None,
        p180: float | None,
        review: str = "NOT_INITIALIZED",
    ) -> CareManagementMemberSummary:
        return CareManagementMemberSummary(
            member_ref=f"PM-{pid}",
            patient_id=pid,
            split="validation",
            index_datetime=now,
            prediction_available=cat is not None,
            risk_category=cat,  # type: ignore[arg-type]
            horizon_90d_probability=p90,
            horizon_180d_probability=p180,
            review_status=review,  # type: ignore[arg-type]
            care_manager_prompt="Prompt",
        )

    members = [
        _mk("P_LOW", "LOW", 0.05, 0.10),
        _mk("P_UNAVAIL", None, None, None),
        _mk("P_MED_B", "MEDIUM", 0.15, 0.30),
        _mk("P_HIGH_LO", "HIGH", 0.25, 0.45),
        _mk("P_HIGH_HI", "HIGH", 0.31, 0.40),
        _mk("P_MED_A_DONE", "MEDIUM", 0.15, 0.35, review="COMPLETED"),
        _mk("P_MED_A_PEND", "MEDIUM", 0.15, 0.35, review="PENDING_REVIEW"),
    ]
    ordered = sorted(members, key=priority_sort_key)
    assert [m.patient_id for m in ordered] == [
        "P_HIGH_HI",
        "P_HIGH_LO",
        "P_MED_A_PEND",
        "P_MED_B",
        "P_MED_A_DONE",
        "P_LOW",
        "P_UNAVAIL",
    ]


def test_care_management_service_fixture_caching_test_blocking_and_explanations(
    tmp_path: Path,
) -> None:
    if not DEFAULT_MODEL_MANIFEST_PATH.exists():
        pytest.skip("Frozen Module 11 artifacts unavailable.")

    parquet_path, v11_root = _build_synthetic_fixture_parquet(tmp_path)
    cache_dir = tmp_path / "cm_cache"

    svc = CareManagementService(
        inference_service=CkdDeteriorationInferenceService(
            ModelRegistry(manifest_path=DEFAULT_MODEL_MANIFEST_PATH)
        ),
        features_parquet=parquet_path,
        v1_1_root=v11_root,
        cache_dir=cache_dir,
        cache_ttl_seconds=3600,
    )

    summary = svc.get_summary()
    assert summary.total_non_test_cohort_members == 2  # Operational cohort includes eligible non-test members only
    assert summary.total_eligible_members_assessed == 2
    assert summary.ineligible_or_unavailable_count == 0
    assert (
        summary.high_risk_count + summary.medium_risk_count + summary.low_risk_count
        == summary.total_eligible_members_assessed
    )
    assert summary.review_tracking_initialized is True
    assert summary.review_tracking_status == "INITIALIZED"
    assert summary.members_requiring_review_count == 2
    assert summary.members_under_review_count == 0
    assert summary.completed_reviews_count == 0
    assert summary.freshness.cache_hit is False
    assert (cache_dir / "operational_cohort_100.json").exists()

    # Second call uses in-memory cache; fresh instance uses persisted cohort snapshot
    summary_cached = svc.get_summary()
    assert summary_cached.freshness.cache_hit is True

    svc_restarted = CareManagementService(
        inference_service=CkdDeteriorationInferenceService(
            ModelRegistry(manifest_path=DEFAULT_MODEL_MANIFEST_PATH)
        ),
        features_parquet=parquet_path,
        v1_1_root=v11_root,
        cache_dir=cache_dir,
        cache_ttl_seconds=3600,
    )
    restarted_summary = svc_restarted.get_summary()
    assert restarted_summary.freshness.cache_hit is True
    assert restarted_summary.freshness.assessment_source == "persisted_cohort_100_snapshot"

    # Priority list includes only eligible non-test operational members, never PAT_TEST_SECRET or ineligible PAT_SYN_03
    all_members = svc.list_members(include_unavailable=True, limit=10)
    returned_pids = [m.patient_id for m in all_members.members]
    assert "PAT_TEST_SECRET" not in returned_pids
    assert "PAT_SYN_03" not in returned_pids
    assert set(returned_pids) == {"PAT_SYN_01", "PAT_SYN_02"}

    # Detail lookup returns honest separated evidence & rejects sealed test & ineligible non-operational members
    detail = svc.get_member_detail("PAT_SYN_01")
    assert detail.member.patient_name == "Alpha Synthetic"
    assert detail.explanation.observed_measurements.confirmed_ckd_stage == "G4"
    assert detail.explanation.observed_measurements.latest_uacr == 480.0
    assert detail.explanation.model_predicted_risk.horizon_90d_probability is not None
    assert detail.explanation.model_predicted_risk.horizon_180d_probability is not None
    assert "SHAP" in detail.explanation.model_predicted_risk.feature_attribution_note
    assert "Not an autonomous clinical diagnosis" in detail.explanation.care_manager_guidance.non_autonomous_notice

    # FastAPI endpoints via TestClient using isolated fixture service
    app = create_app(
        settings=ApiSettings(),
        repository=FakeLakehouseRepository(),
        care_management_service=svc,
    )
    api_client = TestClient(app)

    r_inelig_api = api_client.get("/api/v1/care-management/members/PAT_SYN_03")
    assert r_inelig_api.status_code == 422
    assert r_inelig_api.json()["error"]["code"] == "MEMBER_OUTSIDE_OPERATIONAL_COHORT"

    r_sum = api_client.get("/api/v1/care-management/summary")
    assert r_sum.status_code == 200
    CareManagementSummaryResponse.model_validate(r_sum.json())

    r_list = api_client.get(
        "/api/v1/care-management/members",
        params={"search": "Beta", "limit": 5, "offset": 0},
    )
    assert r_list.status_code == 200
    parsed_list = CareManagementMemberListResponse.model_validate(r_list.json())
    assert parsed_list.total == 1
    assert parsed_list.members[0].patient_id == "PAT_SYN_02"

    r_det = api_client.get(f"/api/v1/care-management/members/{detail.member.member_ref}")
    assert r_det.status_code == 200
    CareManagementMemberDetailResponse.model_validate(r_det.json())

    r_test_block = api_client.get("/api/v1/care-management/members/PAT_TEST_SECRET")
    assert r_test_block.status_code == 422
    assert r_test_block.json()["error"]["code"] == "MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT"

    r_404 = api_client.get("/api/v1/care-management/members/PAT_DOES_NOT_EXIST")
    assert r_404.status_code == 404


def test_vectorized_batch_matches_single_predict_and_live_endpoints_and_checksums(
    tmp_path: Path,
) -> None:
    if not DEFAULT_MODEL_MANIFEST_PATH.exists() or not DEFAULT_INDEPENDENT_FEATURES_PARQUET.exists():
        pytest.skip("Packaged Dataset v1.1 or Module 11 artifacts unavailable.")

    inf = CkdDeteriorationInferenceService(
        ModelRegistry(manifest_path=DEFAULT_MODEL_MANIFEST_PATH)
    )
    val_df = pd.read_parquet(Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d" / "validation.parquet").head(5)

    det90_batch, det180_batch, _, _, _ = inf.predict_batch_frame(val_df, operating_mode="screening")
    for idx, row in val_df.iterrows():
        feats = {col: (None if pd.isna(row[col]) else row[col].item() if hasattr(row[col], "item") else row[col]) for col in MODEL_FEATURES}
        single = inf.predict(
            PredictionRequest(
                patient_ref=f"PM-VERIFY-{idx}",
                operating_mode="screening",
                features=FeatureInput(**feats),
            )
        )
        assert det90_batch[idx].deterioration_probability == single.horizon_90d.deterioration_probability
        assert det180_batch[idx].deterioration_probability == single.horizon_180d.deterioration_probability
        assert det90_batch[idx].operational_risk_tier == single.horizon_90d.operational_risk_tier
        assert det180_batch[idx].operational_risk_tier == single.horizon_180d.operational_risk_tier

    # Live endpoint check on full non-test Dataset v1.1 cohort with isolated tmp cache
    app = create_app(
        settings=ApiSettings(care_management_cache_dir=str(tmp_path / "live_cm_cache")),
        repository=FakeLakehouseRepository(),
    )
    client = TestClient(app)

    r_sum = client.get("/api/v1/care-management/summary")
    assert r_sum.status_code == 200
    body = CareManagementSummaryResponse.model_validate(r_sum.json())
    assert body.total_non_test_cohort_members == 100
    assert body.total_eligible_members_assessed == 100
    assert (
        body.high_risk_count + body.medium_risk_count + body.low_risk_count
        == body.total_eligible_members_assessed
    )
    print(
        f"VERIFIED_CM_SUMMARY total_non_test={body.total_non_test_cohort_members} "
        f"eligible={body.total_eligible_members_assessed} "
        f"ineligible={body.ineligible_or_unavailable_count} "
        f"high={body.high_risk_count} medium={body.medium_risk_count} low={body.low_risk_count}"
    )

    r_queue = client.get("/api/v1/care-management/members", params={"risk_category": "HIGH", "limit": 5})
    assert r_queue.status_code == 200
    queue = CareManagementMemberListResponse.model_validate(r_queue.json())
    assert all(m.risk_category == "HIGH" for m in queue.members)
    if len(queue.members) >= 2:
        # Priority strictly non-increasing by 90d probability inside HIGH tier
        assert queue.members[0].horizon_90d_probability >= queue.members[1].horizon_90d_probability  # type: ignore[operator]

    # Existing Module 11 & Module 13 & Care Management OpenAPI routes remain intact
    paths = set(client.get("/openapi.json").json()["paths"].keys())
    for required_path in (
        "/api/v1/care-management/summary",
        "/api/v1/care-management/members",
        "/api/v1/care-management/members/{member_ref}",
        "/api/v1/ml/health",
        "/api/v1/forecast/health",
        "/api/v1/agents/workflow/health",
        "/api/v1/agents/experiments",
    ):
        assert required_path in paths

    # All four locked test SHA-256 checksums remain unmodified
    m11_locks = verify_module11_locked_checksums(Path("."))
    assert all(v["intact"] for v in m11_locks.values())
    for horizon in SUPPORTED_HORIZONS:
        test_path = Path(DEFAULT_FORECASTING_OUT_DIR) / f"horizon_{horizon}d" / "test.parquet"
        assert sha256_file(test_path) == EXPECTED_TEST_SHA256[horizon]

    # Verify server-side assigned_care_manager filtering & pagination totals
    sample_ref = queue.members[0].member_ref
    assign_r = client.post(
        f"/api/v1/care-management/members/{sample_ref}/assignment",
        json={"care_manager_id": "CM-FILTER-TEST", "assigned_by": "Tester"},
    )
    assert assign_r.status_code == 200

    cm_filtered = client.get(
        "/api/v1/care-management/members",
        params={"assigned_care_manager": "CM-FILTER-TEST", "limit": 20, "offset": 0},
    )
    assert cm_filtered.status_code == 200
    cm_body = CareManagementMemberListResponse.model_validate(cm_filtered.json())
    assert cm_body.total == 1
    assert cm_body.members[0].member_ref == sample_ref
    assert cm_body.applied_filters.get("assigned_care_manager") == "CM-FILTER-TEST"

    unassigned = client.get(
        "/api/v1/care-management/members",
        params={"assigned_care_manager": "UNASSIGNED", "limit": 200, "offset": 0},
    )
    assert unassigned.status_code == 200
    un_body = CareManagementMemberListResponse.model_validate(unassigned.json())
    assert un_body.total == 99
    assert all(m.member_ref != sample_ref for m in un_body.members)

    # Verify server-side ckd_stage + combined risk_category + search filtering & pagination
    g5_only = client.get(
        "/api/v1/care-management/members",
        params={"ckd_stage": "G5", "limit": 10, "offset": 0},
    )
    assert g5_only.status_code == 200
    g5_body = CareManagementMemberListResponse.model_validate(g5_only.json())
    assert g5_body.total >= 1
    assert all(m.confirmed_ckd_stage == "G5" for m in g5_body.members)
    assert g5_body.applied_filters.get("ckd_stage") == "G5"

    unconf = client.get(
        "/api/v1/care-management/members",
        params={"ckd_stage": "UNCONFIRMED", "limit": 10, "offset": 0},
    )
    assert unconf.status_code == 200
    unconf_body = CareManagementMemberListResponse.model_validate(unconf.json())
    assert all(m.confirmed_ckd_stage is None for m in unconf_body.members)

    combined = client.get(
        "/api/v1/care-management/members",
        params={"ckd_stage": "G5", "risk_category": "HIGH", "search": queue.members[0].patient_id},
    )
    assert combined.status_code == 200
    comb_body = CareManagementMemberListResponse.model_validate(combined.json())
    assert comb_body.total <= 1
    if comb_body.members:
        assert comb_body.members[0].patient_id == queue.members[0].patient_id

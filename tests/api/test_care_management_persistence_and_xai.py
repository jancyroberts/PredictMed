"""Tests for Module 18.5: 100-member scope, persistent assignments/reviews/calendar & XAI."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.care_management.explainability import explain_single_horizon
from predictmed.care_management.schemas import (
    AssignmentListResponse,
    CareManagementMemberDetailResponse,
    CareManagementSummaryResponse,
    FollowUpListResponse,
    FollowUpResponse,
    MemberAssignmentResponse,
    MemberExplainabilityResponse,
    MemberReviewHistoryResponse,
    MemberReviewResponse,
    OperationalCohortResponse,
)
from predictmed.care_management.service import CareManagementService
from predictmed.forecasting.config import DEFAULT_FORECASTING_OUT_DIR, SUPPORTED_HORIZONS
from predictmed.forecasting.final_evaluation import EXPECTED_TEST_SHA256
from predictmed.forecasting.quality import sha256_file, verify_module11_locked_checksums
from predictmed.ml.dataset_prep import DEFAULT_INDEPENDENT_FEATURES_PARQUET, DEFAULT_ML_DATASETS_DIR
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import DEFAULT_MODEL_MANIFEST_PATH, ModelRegistry
from predictmed.ml.prediction_schema import HorizonPredictionDetail
from tests.api.conftest import FakeLakehouseRepository


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_100_member_operational_cohort_reuses_full_cache_without_modification_and_blocks_outside_members(
    tmp_path: Path,
) -> None:
    if not DEFAULT_MODEL_MANIFEST_PATH.exists() or not DEFAULT_INDEPENDENT_FEATURES_PARQUET.exists():
        pytest.skip("Packaged Dataset v1.1 or Module 11 artifacts unavailable.")

    cache_dir = tmp_path / "cm_scope"
    app = create_app(
        settings=ApiSettings(care_management_cache_dir=str(cache_dir)),
        repository=FakeLakehouseRepository(),
    )
    client = TestClient(app)

    # 1. Inspect deterministic 100-member cohort
    r_cohort = client.get("/api/v1/care-management/cohort")
    assert r_cohort.status_code == 200
    cohort = OperationalCohortResponse.model_validate(r_cohort.json())
    assert cohort.cohort_size == 100
    assert cohort.operational_cohort_limit == 100
    assert len(cohort.member_refs) == 100
    assert len(set(cohort.patient_ids)) == 100
    assert not any(pid.startswith("HP") for pid in cohort.patient_ids)
    print(
        f"VERIFIED_100_COHORT sha256={cohort.cohort_sha256} "
        f"first_pid={cohort.patient_ids[0]} last_pid={cohort.patient_ids[-1]}"
    )

    # Check only 100-member cache was written (never a full 5,987 batch)
    assert (cache_dir / "operational_cohort_100.json").exists()
    assert not (cache_dir / "assessments_cache.json").exists()

    # Verify locked test patient is rejected (422) & eligible non-100 patient is rejected (422)
    df = pd.read_parquet(DEFAULT_INDEPENDENT_FEATURES_PARQUET, columns=["patient_id", "split", "eligible_90d", "eligible_180d"])
    test_pid = str(df.loc[df["split"] == "test", "patient_id"].iloc[0])
    r_test = client.get(f"/api/v1/care-management/members/{test_pid}")
    assert r_test.status_code == 422
    assert r_test.json()["error"]["code"] == "MEMBER_OUTSIDE_CARE_MANAGEMENT_COHORT"

    extra_non_test = df.loc[
        (df["split"] == "train") & (~df["patient_id"].isin(cohort.patient_ids)),
        "patient_id",
    ].iloc[0]
    r_outside = client.get(f"/api/v1/care-management/members/{extra_non_test}")
    assert r_outside.status_code == 422
    assert r_outside.json()["error"]["code"] == "MEMBER_OUTSIDE_OPERATIONAL_COHORT"

    # 2. Verify existing Module 18.4 assessments_cache.json is preserved read-only and never overwritten
    full_cache_dir = tmp_path / "full_cache_preserve"
    full_cache_dir.mkdir(parents=True, exist_ok=True)
    cohort_100_raw = json.loads((cache_dir / "operational_cohort_100.json").read_text(encoding="utf-8"))
    # Construct a mock existing full cache containing the 100 records + an extra 101st sentinel record
    sentinel_rec = dict(cohort_100_raw["records"][0])
    sentinel_sum = dict(sentinel_rec["summary"])
    sentinel_sum["patient_id"] = "PAT999999"
    sentinel_sum["member_ref"] = "PM-SENTINEL-KEEP"
    sentinel_sum["split"] = "train"
    sentinel_rec["summary"] = sentinel_sum

    existing_full_payload = {
        "schema_version": "1.0.0",
        "generated_at_utc": cohort_100_raw["generated_at_utc"],
        "model_version": cohort_100_raw["model_version"],
        "calibration_method": cohort_100_raw["calibration_method"],
        "dataset_version": cohort_100_raw["dataset_version"],
        "feature_manifest_sha256": cohort_100_raw["feature_manifest_sha256"],
        "operating_mode": cohort_100_raw["operating_mode"],
        "thresholds": cohort_100_raw["thresholds"],
        "all_cohort_pids": [*cohort_100_raw["all_cohort_pids"], "PAT999999"],
        "test_pids": cohort_100_raw["test_pids"],
        "records": [*cohort_100_raw["records"], sentinel_rec],
    }
    full_cache_file = full_cache_dir / "assessments_cache.json"
    full_cache_file.write_text(json.dumps(existing_full_payload), encoding="utf-8")
    before_sha = _sha_file(full_cache_file)

    svc_preserve = CareManagementService(cache_dir=full_cache_dir)
    cohort_preserved = svc_preserve.get_operational_cohort()
    assert cohort_preserved.cohort_size == 100
    assert cohort_preserved.preserved_full_cache_present is True
    assert "PAT999999" not in cohort_preserved.patient_ids
    assert _sha_file(full_cache_file) == before_sha  # Existing cache untouched!


def test_persistent_assignments_reviews_followup_calendar_across_restarts(tmp_path: Path) -> None:
    if not DEFAULT_MODEL_MANIFEST_PATH.exists():
        pytest.skip("Frozen Module 11 artifacts unavailable.")

    # Small synthetic fixture (2 eligible validation members)
    base_val = pd.read_parquet(Path(DEFAULT_ML_DATASETS_DIR) / "horizon_90d" / "validation.parquet").iloc[0]
    rows = []
    for idx, (pid, stage, egfr, uacr) in enumerate(
        [("PAT_MOD185_A", "G4", 21.0, 520.0), ("PAT_MOD185_B", "G2", 79.0, 10.0)]
    ):
        r = base_val.to_dict()
        r["patient_id"] = pid
        r["split"] = "validation"
        r["index_datetime"] = f"2024-07-0{idx + 1} 09:00:00"
        r["eligible_90d"] = True
        r["eligible_180d"] = True
        r["confirmed_ckd_stage"] = stage
        r["latest_egfr"] = egfr
        r["latest_egfr_category"] = stage
        r["latest_uacr"] = uacr
        rows.append(r)

    parquet_path = tmp_path / "m185_features.parquet"
    pd.DataFrame(rows).to_parquet(parquet_path, index=False)
    v11_root = tmp_path / "v1_1_empty"
    cache_dir = tmp_path / "m185_store"

    def _make_client() -> TestClient:
        svc = CareManagementService(
            inference_service=CkdDeteriorationInferenceService(
                ModelRegistry(manifest_path=DEFAULT_MODEL_MANIFEST_PATH)
            ),
            features_parquet=parquet_path,
            v1_1_root=v11_root,
            cache_dir=cache_dir,
        )
        return TestClient(
            create_app(
                settings=ApiSettings(care_management_cache_dir=str(cache_dir)),
                repository=FakeLakehouseRepository(),
                care_management_service=svc,
            )
        )

    client1 = _make_client()
    cohort = OperationalCohortResponse.model_validate(client1.get("/api/v1/care-management/cohort").json())
    assert cohort.cohort_size == 2
    ref_a, ref_b = cohort.member_refs[0], cohort.member_refs[1]

    # 1. Assignments + duplicate protection + reassignment history + outside-cohort block
    r_assign1 = client1.post(
        f"/api/v1/care-management/members/{ref_a}/assignment",
        json={"care_manager_id": "cm_ananya", "assigned_by": "lead_priya", "reason": "Initial triage"},
    )
    assert r_assign1.status_code == 200
    a1 = MemberAssignmentResponse.model_validate(r_assign1.json())
    assert a1.assigned is True
    assert a1.assignment is not None
    assert a1.assignment.assigned_care_manager == "cm_ananya"
    assert len(a1.assignment.reassignment_history) == 1

    # Duplicate identical assignment should not add duplicate history
    r_dup = client1.post(
        f"/api/v1/care-management/members/{ref_a}/assignment",
        json={"care_manager_id": "cm_ananya", "assigned_by": "lead_priya"},
    )
    assert len(MemberAssignmentResponse.model_validate(r_dup.json()).assignment.reassignment_history) == 1  # type: ignore[union-attr]

    # Reassignment preserves previous care manager in immutable history
    r_reassign = client1.post(
        f"/api/v1/care-management/members/{ref_a}/assignment",
        json={"care_manager_id": "cm_rohit", "assigned_by": "lead_priya", "reason": "Caseload balance"},
    )
    a2 = MemberAssignmentResponse.model_validate(r_reassign.json())
    assert a2.assignment is not None
    assert a2.assignment.assigned_care_manager == "cm_rohit"
    assert len(a2.assignment.reassignment_history) == 2
    assert a2.assignment.reassignment_history[1].previous_care_manager == "cm_ananya"

    # Reject unknown member
    assert (
        client1.post(
            "/api/v1/care-management/members/PAT_NONEXISTENT/assignment",
            json={"care_manager_id": "cm_rohit", "assigned_by": "lead_priya"},
        ).status_code
        == 404
    )

    # 2. Review workflow lifecycle (PENDING -> IN_REVIEW -> NOTES -> COMPLETE -> REOPEN) & append-only audit log
    r_bad_complete = client1.post(
        f"/api/v1/care-management/members/{ref_a}/review/complete",
        json={"actor": "cm_rohit"},
    )
    assert r_bad_complete.status_code == 409

    r_start = client1.post(
        f"/api/v1/care-management/members/{ref_a}/review/start",
        json={"actor": "cm_rohit", "review_notes": "Initial chart check"},
    )
    assert MemberReviewResponse.model_validate(r_start.json()).review.review_status == "IN_REVIEW"

    r_notes = client1.post(
        f"/api/v1/care-management/members/{ref_a}/review/notes",
        json={
            "actor": "cm_rohit",
            "review_notes": "Confirmed declining eGFR trend; scheduling nephrology outreach.",
            "follow_up_recommendation": "Coordinate follow-up lab panel in 4 weeks.",
        },
    )
    assert MemberReviewResponse.model_validate(r_notes.json()).review.review_notes == (
        "Confirmed declining eGFR trend; scheduling nephrology outreach."
    )

    r_comp = client1.post(
        f"/api/v1/care-management/members/{ref_a}/review/complete",
        json={"actor": "cm_rohit", "reason": "Care plan updated"},
    )
    assert MemberReviewResponse.model_validate(r_comp.json()).review.review_status == "COMPLETED"

    r_reopen = client1.post(
        f"/api/v1/care-management/members/{ref_a}/review/reopen",
        json={"actor": "lead_priya", "reason": "New lab report uploaded"},
    )
    reopened = MemberReviewResponse.model_validate(r_reopen.json()).review
    assert reopened.review_status == "IN_REVIEW"
    assert reopened.reopened_count == 1

    # Audit trail preserves ALL 4 transitions in order
    r_hist = client1.get(f"/api/v1/care-management/members/{ref_a}/review/history")
    hist = MemberReviewHistoryResponse.model_validate(r_hist.json())
    assert [e.action for e in hist.history] == [
        "START_REVIEW",
        "UPDATE_NOTES",
        "COMPLETE_REVIEW",
        "REOPEN_REVIEW",
    ]
    assert hist.history[3].previous_status == "COMPLETED"
    assert hist.history[3].new_status == "IN_REVIEW"

    # Check PII safety check: patient_name is not stored in assignments.json or reviews.json
    reviews_raw = (cache_dir / "reviews.json").read_text(encoding="utf-8")
    assert "patient_name" not in reviews_raw

    # 3. Follow-up scheduling + timezone validation + filters + lifecycle
    future_iso = (datetime.now(UTC) + timedelta(days=5)).replace(microsecond=0).isoformat()
    naive_iso = "2026-12-25T10:30:00"  # No timezone offset!

    r_naive = client1.post(
        "/api/v1/care-management/follow-ups",
        json={
            "member_ref": ref_a,
            "assigned_care_manager": "cm_rohit",
            "scheduled_at": naive_iso,
            "follow_up_type": "PHONE_OUTREACH",
            "description": "Naive timestamp check",
            "created_by": "cm_rohit",
        },
    )
    assert r_naive.status_code == 422
    assert r_naive.json()["error"]["code"] == "TIMEZONE_REQUIRED"

    r_fu1 = client1.post(
        "/api/v1/care-management/follow-ups",
        json={
            "member_ref": ref_a,
            "assigned_care_manager": "cm_rohit",
            "scheduled_at": "2027-01-15T10:00:00+05:30",
            "timezone_name": "Asia/Kolkata",
            "follow_up_type": "LAB_COORDINATION",
            "description": "Coordinate follow-up serum creatinine & UACR lab check",
            "created_by": "cm_rohit",
        },
    )
    assert r_fu1.status_code == 200
    fu1 = FollowUpResponse.model_validate(r_fu1.json()).follow_up
    assert fu1.status == "SCHEDULED"
    assert fu1.scheduled_timezone == "Asia/Kolkata"

    r_fu2 = client1.post(
        "/api/v1/care-management/follow-ups",
        json={
            "member_ref": ref_b,
            "assigned_care_manager": "cm_ananya",
            "scheduled_at": future_iso,
            "follow_up_type": "CARE_PLAN_REVIEW",
            "description": "Routine care plan check",
            "created_by": "cm_ananya",
        },
    )
    fu2 = FollowUpResponse.model_validate(r_fu2.json()).follow_up

    # Reschedule & complete fu2
    r_patch = client1.patch(
        f"/api/v1/care-management/follow-ups/{fu2.follow_up_id}",
        json={"description": "Updated routine care plan check", "updated_by": "cm_ananya"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["follow_up"]["description"] == "Updated routine care plan check"

    r_fu2_done = client1.post(
        f"/api/v1/care-management/follow-ups/{fu2.follow_up_id}/complete",
        json={"actor": "cm_ananya", "notes": "Completed call"},
    )
    assert FollowUpResponse.model_validate(r_fu2_done.json()).follow_up.status == "COMPLETED"

    # Cannot cancel COMPLETED follow-up
    assert (
        client1.post(
            f"/api/v1/care-management/follow-ups/{fu2.follow_up_id}/cancel",
            json={"actor": "cm_ananya"},
        ).status_code
        == 409
    )

    # 4. Simulate complete backend restart cleanly and verify ALL persisted state survives!
    client2 = _make_client()

    a_after = MemberAssignmentResponse.model_validate(
        client2.get(f"/api/v1/care-management/members/{ref_a}/assignment").json()
    )
    assert a_after.assignment is not None
    assert a_after.assignment.assigned_care_manager == "cm_rohit"

    all_asg = AssignmentListResponse.model_validate(
        client2.get("/api/v1/care-management/assignments", params={"care_manager": "cm_rohit"}).json()
    )
    assert all_asg.total == 1

    rev_after = MemberReviewResponse.model_validate(
        client2.get(f"/api/v1/care-management/members/{ref_a}/review").json()
    )
    assert rev_after.review.review_status == "IN_REVIEW"
    assert len(rev_after.review.history) == 4

    summary_after = CareManagementSummaryResponse.model_validate(
        client2.get("/api/v1/care-management/summary").json()
    )
    assert summary_after.members_under_review_count == 1
    assert summary_after.members_requiring_review_count == 2  # ref_a IN_REVIEW + ref_b PENDING_REVIEW
    assert summary_after.completed_reviews_count == 0

    fu_list = FollowUpListResponse.model_validate(
        client2.get(
            "/api/v1/care-management/follow-ups",
            params={"member_ref": ref_a, "status": "SCHEDULED", "upcoming_only": True},
        ).json()
    )
    assert fu_list.total == 1
    assert fu_list.follow_ups[0].follow_up_id == fu1.follow_up_id

    # 5. Live Explainable AI check with real frozen XGBoost TreeSHAP
    r_xai = client2.get(f"/api/v1/care-management/members/{ref_a}/explainability")
    assert r_xai.status_code == 200
    xai = MemberExplainabilityResponse.model_validate(r_xai.json())
    assert xai.horizon_90d_explanation.attribution_available is True
    assert xai.horizon_180d_explanation.attribution_available is True
    assert xai.horizon_90d_explanation.attribution_method == "xgboost_exact_treeshap_base_margin"
    assert len(xai.horizon_90d_explanation.top_risk_increasing_factors) > 0
    assert "do NOT establish clinical causation" in xai.causal_and_clinical_caveat


def test_explainability_never_fabricates_attributions_when_estimator_unsupported() -> None:
    detail = HorizonPredictionDetail(
        horizon_days=90,
        deterioration_probability=0.30,
        screening_flag=True,
        max_f1_flag=True,
        selected_threshold=0.1233,
        screening_threshold=0.1233,
        max_f1_threshold=0.2402,
        operational_risk_tier="ELEVATED_SCREENING_PRIORITY",
    )
    fake_bundle = SimpleNamespace(
        pipeline=SimpleNamespace(base_pipeline=SimpleNamespace()),  # lacks named_steps XGBClassifier
        metadata={"calibration_method": "platt"},
    )
    res = explain_single_horizon(
        feature_dict={"latest_egfr": 32.0},
        horizon_days=90,
        detail=detail,
        bundle=fake_bundle,  # type: ignore[arg-type]
    )
    assert res.attribution_available is False
    assert res.attribution_unavailable_reason is not None
    assert res.top_risk_increasing_factors == []
    assert res.top_risk_reducing_factors == []


def test_locked_checksums_remain_untouched_after_module_18_5() -> None:
    m11_locks = verify_module11_locked_checksums(Path("."))
    assert all(v["intact"] for v in m11_locks.values())
    for horizon in SUPPORTED_HORIZONS:
        test_path = Path(DEFAULT_FORECASTING_OUT_DIR) / f"horizon_{horizon}d" / "test.parquet"
        assert sha256_file(test_path) == EXPECTED_TEST_SHA256[horizon]

"""Automated tests for Module 13.2 longitudinal eGFR forecast target generation."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from predictmed.forecasting.config import (
    DEFAULT_FORECASTING_OUT_DIR,
    FORECASTING_MODEL_FEATURES,
    FORBIDDEN_TARGET_AND_PII_COLUMNS,
    MODULE_11_LOCKED_TEST_SHA256,
    MODULE_13_SPLIT_SEED,
    PRIMARY_HORIZON_DAYS,
    PRIMARY_TOLERANCE_DAYS,
    SUPPORTED_HORIZONS,
)
from predictmed.forecasting.quality import (
    sha256_file,
    verify_baseline_readiness,
    verify_leakage_and_integrity,
    verify_module11_locked_checksums,
)
from predictmed.forecasting.splitting import build_patient_forecasting_splits
from predictmed.forecasting.targets import (
    EgfrObservation,
    evaluate_horizon_target_for_index,
    select_window_target,
)


def _obs(
    rid: str,
    coll: datetime,
    val: float,
    *,
    rep_lag_hours: int = 4,
    is_outpatient: bool = True,
) -> EgfrObservation:
    return EgfrObservation(
        result_id=rid,
        encounter_id=f"ENC_{rid}",
        collection_datetime=coll,
        report_datetime=coll + timedelta(hours=rep_lag_hours),
        value=val,
        is_outpatient=is_outpatient,
    )


def test_forbidden_target_and_pii_columns_disjoint_from_features() -> None:
    overlap = set(FORECASTING_MODEL_FEATURES) & FORBIDDEN_TARGET_AND_PII_COLUMNS
    assert not overlap, f"Forbidden target/PII columns leaked into features: {sorted(overlap)}"
    assert len(set(FORECASTING_MODEL_FEATURES)) == len(FORECASTING_MODEL_FEATURES) == 67


def test_select_window_target_nearest_wins_and_deterministic_tiebreak() -> None:
    t_idx = datetime(2024, 1, 1, 9, 0, 0)
    anchor = t_idx + timedelta(days=180)
    # Two candidates: -6d and +2d -> +2d is strictly nearest
    c1 = _obs("R1", anchor - timedelta(days=6), 44.0)
    c2 = _obs("R2", anchor + timedelta(days=2), 40.5)
    c3 = _obs("R3", anchor + timedelta(days=20), 39.0)  # outside +-14d
    res = select_window_target([c1, c2, c3], anchor, tolerance_days=14, dialysis_dt=None)
    assert res.selected is not None
    assert res.selected.result_id == "R2"
    assert res.obs_count == 2
    assert res.window_mean == pytest.approx(42.25)
    assert not res.has_duplicate_timestamp_collision

    # Equidistant tie-break (-5d vs +5d): earlier collection_datetime wins
    e1 = _obs("R_B", anchor + timedelta(days=5), 41.0)
    e2 = _obs("R_A", anchor - timedelta(days=5), 43.0)
    tie = select_window_target([e1, e2], anchor, tolerance_days=14, dialysis_dt=None)
    assert tie.selected is not None
    assert tie.selected.collection_datetime == anchor - timedelta(days=5)


def test_dialysis_censoring_never_fabricates_egfr() -> None:
    t_idx = datetime(2024, 1, 1, 9, 0, 0)
    idx = _obs("IDX1", t_idx, 18.0)
    dial_dt = datetime(2024, 5, 1, 0, 0, 0)  # before 180d target (June 29)
    # Even if an errant post-dialysis lab appeared, pre-dialysis filter blocks it
    post_dial_lab = _obs("POST1", datetime(2024, 6, 28, 9, 0, 0), 10.0)

    rec = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[post_dial_lab],
        horizon_days=180,
        tolerance_days=14,
        dialysis_dt=dial_dt,
        study_max_collection_dt=datetime(2025, 12, 31),
        aki_windows=[],
        aki_diag_dates=[],
    )
    assert rec.target_status == "censored_dialysis"
    assert rec.censored_dialysis is True
    assert rec.target_egfr is None
    assert rec.eligible_for_forecasting is False
    assert rec.dialysis_date == "2024-05-01"


def test_administrative_censoring_vs_missing_followup() -> None:
    t_idx = datetime(2025, 1, 15, 9, 0, 0)
    idx = _obs("IDX2", t_idx, 52.0)

    # Window extends past study_max_collection_dt -> administrative censoring
    rec_admin = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[],
        horizon_days=180,
        tolerance_days=14,
        dialysis_dt=None,
        study_max_collection_dt=datetime(2025, 6, 30),
        aki_windows=[],
        aki_diag_dates=[],
    )
    assert rec_admin.target_status == "censored_administrative"
    assert rec_admin.censored_administrative is True
    assert rec_admin.lost_to_followup is False
    assert rec_admin.target_egfr is None

    # Study continues well past window close -> true missing follow-up
    rec_miss = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[],
        horizon_days=180,
        tolerance_days=14,
        dialysis_dt=None,
        study_max_collection_dt=datetime(2026, 6, 30),
        aki_windows=[],
        aki_diag_dates=[],
    )
    assert rec_miss.target_status == "missing_followup"
    assert rec_miss.lost_to_followup is True
    assert rec_miss.censored_administrative is False


def test_chronology_and_duplicate_timestamp_guards() -> None:
    t_idx = datetime(2024, 1, 1, 9, 0, 0)
    idx = _obs("IDX3", t_idx, 48.0)
    anchor = t_idx + timedelta(days=90)

    # Duplicate exact timestamp inside tolerance window -> blocked explicitly
    d1 = _obs("D1", anchor + timedelta(days=1), 46.0)
    d2 = _obs("D2", anchor + timedelta(days=1), 47.0)
    rec_dup = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[d1, d2],
        horizon_days=90,
        tolerance_days=14,
        dialysis_dt=None,
        study_max_collection_dt=datetime(2025, 12, 31),
        aki_windows=[],
        aki_diag_dates=[],
    )
    assert rec_dup.target_status == "duplicate_blocked"
    assert rec_dup.has_duplicate_target_collision is True
    assert rec_dup.eligible_for_forecasting is False

    # Chronology violation: report_datetime before collection_datetime
    bad_rep = EgfrObservation(
        result_id="BAD_REP",
        encounter_id="E_BAD",
        collection_datetime=anchor,
        report_datetime=anchor - timedelta(hours=2),
        value=46.0,
        is_outpatient=True,
    )
    rec_chron = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[bad_rep],
        horizon_days=90,
        tolerance_days=14,
        dialysis_dt=None,
        study_max_collection_dt=datetime(2025, 12, 31),
        aki_windows=[],
        aki_diag_dates=[],
    )
    assert rec_chron.target_status == "chronology_invalid"
    assert rec_chron.is_chronology_valid is False
    assert rec_chron.eligible_for_forecasting is False


def test_aki_and_extreme_changes_preserved_and_explicitly_flagged() -> None:
    t_idx = datetime(2024, 1, 1, 9, 0, 0)
    idx = _obs("IDX4", t_idx, 65.0)
    anchor = t_idx + timedelta(days=90)
    tgt = _obs("TGT_AKI", anchor, 30.0)  # drop of 35 (>30), during AKI episode

    rec = evaluate_horizon_target_for_index(
        index_obs=idx,
        future_outpatient_obs=[tgt],
        horizon_days=90,
        tolerance_days=14,
        dialysis_dt=None,
        study_max_collection_dt=datetime(2025, 12, 31),
        aki_windows=[(date(2024, 3, 20), date(2024, 4, 15))],
        aki_diag_dates=[date(2024, 3, 25)],
    )
    assert rec.target_status == "observed"
    assert rec.eligible_for_forecasting is True
    assert rec.target_egfr == pytest.approx(30.0)
    assert rec.target_delta_egfr == pytest.approx(-35.0)
    assert rec.is_extreme_change_gt30 is True
    assert rec.target_in_aki_window is True
    assert rec.index_in_aki_window is False


def test_patient_level_split_disjoint_and_deterministic() -> None:
    rows = []
    bands = ["G1-G2", "G3a-G3b", "G4-G5"]
    for i in range(120):
        rows.append(
            {
                "patient_id": f"PAT{i:05d}",
                "baseline_egfr_band": bands[i % 3],
                "has_dialysis_ever": (i % 10 == 0),
                "has_aki_ever": (i % 8 == 0),
                "has_180d_usable_target": (i % 4 != 0),
            }
        )
    df = pd.DataFrame(rows)
    sp1, man1 = build_patient_forecasting_splits(df, seed=MODULE_13_SPLIT_SEED)
    sp2, _ = build_patient_forecasting_splits(df, seed=MODULE_13_SPLIT_SEED)

    assert sp1["split"].tolist() == sp2["split"].tolist()
    assert man1["patient_counts_by_split"] == {"train": 84, "validation": 18, "test": 18}
    tr = set(sp1.loc[sp1["split"] == "train", "patient_id"])
    va = set(sp1.loc[sp1["split"] == "validation", "patient_id"])
    te = set(sp1.loc[sp1["split"] == "test", "patient_id"])
    assert not (tr & va)
    assert not (tr & te)
    assert not (va & te)
    assert len(tr | va | te) == 120


def test_generated_forecasting_datasets_leakage_baseline_and_module11_locks() -> None:
    proj_root = Path(".")
    out_dir = proj_root / DEFAULT_FORECASTING_OUT_DIR
    if not (out_dir / "patient_split_manifest.json").exists():
        pytest.skip("Module 13.2 forecasting parquet artifacts not yet generated on disk.")

    # 1. Verify Module 11 locked test SHA-256 checksums untouched
    m11_res = verify_module11_locked_checksums(proj_root)
    assert all(v["intact"] for v in m11_res.values())
    for _, (rel_p, expected_sha) in MODULE_11_LOCKED_TEST_SHA256.items():
        assert sha256_file(proj_root / rel_p) == expected_sha

    # 2. Verify independent patient split manifest & artifact integrity
    manifest = json.loads((out_dir / "patient_split_manifest.json").read_text(encoding="utf-8"))
    assert manifest["total_patients"] == 10000
    assert manifest["patient_counts_by_split"] == {"train": 7000, "validation": 1500, "test": 1500}
    assert manifest["zero_patient_overlap_verified"] is True

    # 3. Verify horizon 180d (primary) and 90d (secondary) parquet outputs & baseline readiness
    assert PRIMARY_HORIZON_DAYS == 180
    assert PRIMARY_TOLERANCE_DAYS == 14
    for h in SUPPORTED_HORIZONS:
        h_dir = out_dir / f"horizon_{h}d"
        train_df = pd.read_parquet(h_dir / "train.parquet")
        val_df = pd.read_parquet(h_dir / "validation.parquet")
        test_df = pd.read_parquet(h_dir / "test.parquet")

        assert len(train_df) > 0 and len(val_df) > 0 and len(test_df) > 0
        leak_res = verify_leakage_and_integrity(
            train_df=train_df,
            val_df=val_df,
            test_df=test_df,
            horizon_days=h,
            project_root=proj_root,
            check_module11_locks=True,
        )
        assert leak_res["all_checks_passed"] is True
        assert leak_res["post_dialysis_target_leaks"] == 0
        assert leak_res["future_source_report_leaks"] == 0

        base_res = verify_baseline_readiness(train_df=train_df, val_df=val_df, horizon_days=h)
        assert base_res["regularized_regression_covariate_readiness"]["ready"] is True
        assert np.isfinite(base_res["persistence_baseline"]["validation"]["mae_visit_weighted"])
        assert np.isfinite(
            base_res["linear_extrapolation_baseline"]["validation"]["mae_visit_weighted"]
        )

"""Unit & verification tests for Module 11 Step 11.1 ML dataset preparation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from predictmed.ml.dataset_prep import (
    BINARY_FEATURES,
    CATEGORICAL_FEATURES,
    DEFAULT_ML_DATASETS_DIR,
    FORBIDDEN_LEAKAGE_COLUMNS,
    MODEL_FEATURES,
    NUMERIC_FEATURES,
    _validate_feature_schema_contract,
    prepare_and_verify_ml_datasets,
)


def test_feature_manifest_has_no_leakage_or_pii_columns():
    assert len(NUMERIC_FEATURES) == 31
    assert len(BINARY_FEATURES) == 20
    assert len(CATEGORICAL_FEATURES) == 4
    assert len(MODEL_FEATURES) == 55
    assert len(set(MODEL_FEATURES)) == 55
    assert not (set(MODEL_FEATURES) & FORBIDDEN_LEAKAGE_COLUMNS)


def test_prepare_rejects_point_in_time_and_split_leakage(tmp_path: Path):
    base_parquet = Path("data/processed/v1.1/independent_features/independent_model_feature_candidates.parquet")
    v1_1_root = Path("data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1")
    if not (base_parquet.exists() and v1_1_root.exists()):
        pytest.skip("v1.1 independent feature parquet or dataset directory not present")

    sample = pd.read_parquet(base_parquet).head(20).copy()
    mini_pq = tmp_path / "mini.parquet"
    mini_root = tmp_path / "v1_1_mini"
    (mini_root / "ML_Dataset").mkdir(parents=True)

    # Create matching mini split assignments and outcome labels
    sample_pids = sorted(sample["patient_id"].unique())
    splits_df = pd.DataFrame(
        {
            "patient_id": sample_pids,
            "split": ["train" if i % 2 == 0 else "validation" for i in range(len(sample_pids))],
        }
    )
    sample["split"] = sample["patient_id"].map(splits_df.set_index("patient_id")["split"])
    splits_df.to_csv(mini_root / "ML_Dataset" / "patient_split_assignments.csv", index=False)

    lbl_rows = []
    for h in (90, 180):
        for r in sample.itertuples():
            elig = bool(getattr(r, f"eligible_{h}d"))
            lbl = getattr(r, f"label_{h}d")
            lbl_rows.append(
                {
                    "example_id": r.example_id,
                    "prediction_horizon_days": h,
                    "outcome_label": "" if pd.isna(lbl) else int(lbl),
                    "outcome_date": "2099-01-01" if lbl == 1 else "",
                    "outcome_type": "no_deterioration",
                    "eligible_for_training": elig,
                    "index_datetime": r.index_datetime,
                }
            )
    pd.DataFrame(lbl_rows).to_csv(mini_root / "ML_Dataset" / "synthetic_outcome_labels.csv", index=False)

    # 1. Inject point-in-time report leakage -> must raise
    bad_pit = sample.copy()
    bad_pit.loc[bad_pit.index[0], "latest_source_report_datetime"] = "2099-12-31 00:00:00"
    bad_pit.to_parquet(mini_pq, index=False)
    with pytest.raises(ValueError, match="Point-in-time violation"):
        prepare_and_verify_ml_datasets(
            features_parquet=mini_pq,
            v1_1_root=mini_root,
            out_dir=tmp_path / "out_pit",
            report_path=None,
        )

    # 2. Inject cross-split patient leakage -> must raise
    if len(sample) >= 2:
        bad_split = sample.copy()
        first_pid = bad_split.iloc[0]["patient_id"]
        same_pid_rows = bad_split.index[bad_split["patient_id"] == first_pid]
        if len(same_pid_rows) >= 2:
            bad_split.loc[same_pid_rows[0], "split"] = "train"
            bad_split.loc[same_pid_rows[1], "split"] = "test"
            bad_split.to_parquet(mini_pq, index=False)
            with pytest.raises(ValueError, match="Split mismatch|Patient leakage"):
                prepare_and_verify_ml_datasets(
                    features_parquet=mini_pq,
                    v1_1_root=mini_root,
                    out_dir=tmp_path / "out_split",
                    report_path=None,
                )


def test_verified_90d_and_180d_ml_datasets_ready_if_present():
    ml_dir = Path(DEFAULT_ML_DATASETS_DIR)
    if not (ml_dir / "horizon_90d" / "dataset_manifest.json").exists():
        pytest.skip("Step 11.1 ML datasets have not been generated yet")

    expected = {
        90: {"train": (27133, 6742, 885), "validation": (5510, 1433, 181), "test": (5624, 1436, 157)},
        180: {"train": (24785, 6756, 3273), "validation": (5062, 1439, 643), "test": (5126, 1441, 545)},
    }

    for h, sp_exp in expected.items():
        h_dir = ml_dir / f"horizon_{h}d"
        manifest = json.loads((h_dir / "dataset_manifest.json").read_text(encoding="utf-8"))
        assert manifest["horizon_days"] == h
        patient_sets = {}

        for sp, (exp_rows, exp_pats, exp_pos) in sp_exp.items():
            pq_path = h_dir / f"{sp}.parquet"
            assert pq_path.exists()
            sha = hashlib.sha256(pq_path.read_bytes()).hexdigest()
            assert manifest["splits"][sp]["sha256"] == sha

            df = pd.read_parquet(pq_path)
            assert len(df) == exp_rows
            assert df["patient_id"].nunique() == exp_pats
            assert int((df["label"] == 1).sum()) == exp_pos
            assert not df["label"].isna().any()
            assert list(df.columns) == ["example_id", "patient_id", "index_datetime", *MODEL_FEATURES, "label"]
            patient_sets[sp] = set(df["patient_id"].unique())

        assert not (patient_sets["train"] & patient_sets["validation"])
        assert not (patient_sets["train"] & patient_sets["test"])
        assert not (patient_sets["validation"] & patient_sets["test"])

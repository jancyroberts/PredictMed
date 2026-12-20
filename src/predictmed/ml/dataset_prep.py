"""Step 11.1: Final ML dataset preparation and independent verification (90d & 180d)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

DEFAULT_INDEPENDENT_FEATURES_PARQUET = Path(
    "data/processed/v1.1/independent_features/independent_model_feature_candidates.parquet"
)
DEFAULT_V1_1_ROOT = Path(
    "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
)
DEFAULT_ML_DATASETS_DIR = Path("data/processed/v1.1/ml_datasets")
DEFAULT_PREP_REPORT_PATH = Path("docs/MODULE_11_STEP_1_DATASET_VERIFICATION.json")

NUMERIC_FEATURES: tuple[str, ...] = (
    "age_years",
    "latest_egfr",
    "latest_creatinine",
    "baseline_egfr",
    "egfr_min_365d",
    "egfr_max_365d",
    "egfr_slope_per_year_365d",
    "egfr_ols_slope_per_year_90d_3obs",
    "egfr_pairwise_annualized_rate",
    "egfr_abs_change_last",
    "egfr_pct_change_last",
    "egfr_count_365d",
    "egfr_obs_per_year_365d",
    "latest_uacr",
    "uacr_slope_per_year_365d",
    "uacr_pct_change_last",
    "uacr_count_365d",
    "latest_potassium",
    "latest_sodium",
    "latest_bicarbonate",
    "latest_phosphorus",
    "latest_calcium",
    "latest_hemoglobin",
    "latest_hba1c",
    "latest_serum_albumin",
    "latest_systolic_bp",
    "latest_diastolic_bp",
    "latest_bmi",
    "aki_episodes_365d",
    "days_since_previous_egfr",
    "days_since_latest_egfr",
)

BINARY_FEATURES: tuple[str, ...] = (
    "has_diabetes",
    "has_hypertension",
    "has_heart_failure",
    "has_cvd",
    "aki_history",
    "on_rasi",
    "on_sglt2i",
    "on_insulin",
    "on_esa",
    "ever_rasi",
    "ever_sglt2i",
    "ever_insulin",
    "ever_esa",
    "missing_uacr_365d",
    "missing_potassium_365d",
    "missing_bicarbonate_365d",
    "missing_phosphorus_365d",
    "missing_hemoglobin_365d",
    "missing_hba1c_365d",
    "missing_albumin_365d",
)

CATEGORICAL_FEATURES: tuple[str, ...] = (
    "sex",
    "confirmed_ckd_stage",
    "latest_egfr_category",
    "latest_uacr_category",
)

MODEL_FEATURES: tuple[str, ...] = NUMERIC_FEATURES + BINARY_FEATURES + CATEGORICAL_FEATURES

NON_FEATURE_ID_AND_AUDIT_COLUMNS: tuple[str, ...] = (
    "example_id",
    "patient_id",
    "index_datetime",
    "latest_source_report_datetime",
)

PARTITION_AND_TARGET_COLUMNS: tuple[str, ...] = (
    "split",
    "eligible_90d",
    "label_90d",
    "eligible_180d",
    "label_180d",
)

# Pre-dialysis index eligibility guarantees these are constant/all-null across examples
EXCLUDED_ZERO_VARIANCE_FEATURES: tuple[str, ...] = (
    "dialysis_status",
    "dialysis_initiation_date",
)

FORBIDDEN_LEAKAGE_COLUMNS: frozenset[str] = frozenset(
    {
        "patient_name",
        "phone_number",
        "address",
        "insurance_member_id",
        "policy_id",
        "policy_number",
        "claim_id",
        "diagnosis_status",
        "medication_status",
        "patient_category",
        "scenario",
        "outcome_label",
        "outcome_date",
        "outcome_type",
        "supporting_evidence",
        "sufficient_followup",
        "eligible_for_training",
        "ineligibility_reason",
        "split",
        "eligible_90d",
        "label_90d",
        "eligible_180d",
        "label_180d",
    }
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _validate_feature_schema_contract(columns: list[str]) -> None:
    assert len(set(MODEL_FEATURES)) == len(MODEL_FEATURES), "Duplicate feature names in MODEL_FEATURES"
    forbidden_present = set(MODEL_FEATURES) & FORBIDDEN_LEAKAGE_COLUMNS
    if forbidden_present:
        raise ValueError(f"Forbidden leakage/target/PII columns in MODEL_FEATURES: {sorted(forbidden_present)}")

    accounted = (
        set(MODEL_FEATURES)
        | set(NON_FEATURE_ID_AND_AUDIT_COLUMNS)
        | set(PARTITION_AND_TARGET_COLUMNS)
        | set(EXCLUDED_ZERO_VARIANCE_FEATURES)
    )
    actual = set(columns)
    missing = accounted - actual
    unexpected = actual - accounted
    if missing or unexpected:
        raise ValueError(
            f"Feature schema mismatch: missing={sorted(missing)}, unexpected={sorted(unexpected)}"
        )


def prepare_and_verify_ml_datasets(
    *,
    features_parquet: Path | str = DEFAULT_INDEPENDENT_FEATURES_PARQUET,
    v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
    out_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    report_path: Path | str | None = DEFAULT_PREP_REPORT_PATH,
    horizons: tuple[int, ...] = (90, 180),
) -> dict[str, Any]:
    """Prepare split-verified, leakage-free 90d & 180d Parquet datasets.

    Test split statistics beyond row/patient/label balance & integrity checksums
    are intentionally omitted to prevent any feature inspection or tuning on test.
    """
    feat_path = Path(features_parquet)
    root = Path(v1_1_root)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(feat_path)
    _validate_feature_schema_contract(list(df.columns))

    if df["example_id"].duplicated().any():
        raise ValueError("Duplicate example_id found in independent feature parquet")

    # Point-in-time report timestamp check across all 49,843 rows
    pit_ok = bool((df["latest_source_report_datetime"] <= df["index_datetime"]).all())
    if not pit_ok:
        bad = int((df["latest_source_report_datetime"] > df["index_datetime"]).sum())
        raise ValueError(f"Point-in-time violation: {bad} rows have latest_source_report_datetime > index_datetime")

    # Verify zero-variance invariant on excluded pre-dialysis columns
    if not bool((df["dialysis_status"] == 0).all() and df["dialysis_initiation_date"].isna().all()):
        raise ValueError("Expected dialysis_status==0 and dialysis_initiation_date all-NaN across pre-dialysis examples")

    # Verify canonical split assignment alignment & disjoint patient sets
    splits_df = pd.read_csv(
        root / "ML_Dataset" / "patient_split_assignments.csv",
        usecols=["patient_id", "split"],
    )
    if splits_df["patient_id"].duplicated().any():
        raise ValueError("Duplicate patient_id in patient_split_assignments.csv")
    split_lookup = splits_df.set_index("patient_id")["split"]
    if not bool((df["split"] == df["patient_id"].map(split_lookup)).all()):
        raise ValueError("Split mismatch between independent features and patient_split_assignments.csv")

    split_patients = {
        sp: set(df.loc[df["split"] == sp, "patient_id"].unique())
        for sp in ("train", "validation", "test")
    }
    if (
        (split_patients["train"] & split_patients["validation"])
        or (split_patients["train"] & split_patients["test"])
        or (split_patients["validation"] & split_patients["test"])
    ):
        raise ValueError("Patient leakage detected across train/validation/test partitions")

    labels_df = pd.read_csv(
        root / "ML_Dataset" / "synthetic_outcome_labels.csv",
        usecols=[
            "example_id",
            "prediction_horizon_days",
            "outcome_label",
            "outcome_date",
            "outcome_type",
            "eligible_for_training",
            "index_datetime",
        ],
        keep_default_na=False,
        na_values=[""],
    )

    output_columns = [
        "example_id",
        "patient_id",
        "index_datetime",
        *MODEL_FEATURES,
        "label",
    ]

    horizon_summaries: dict[str, Any] = {}
    for h in horizons:
        elig_col = f"eligible_{h}d"
        lbl_col = f"label_{h}d"

        sub_lbl = labels_df[labels_df["prediction_horizon_days"] == h].set_index("example_id").loc[df["example_id"]]
        if not bool((df[elig_col].values == sub_lbl["eligible_for_training"].astype(bool).values).all()):
            raise ValueError(f"Eligibility mismatch for {h}d horizon")

        expected_y = pd.to_numeric(sub_lbl["outcome_label"], errors="coerce").to_numpy()
        actual_y = pd.to_numeric(df[lbl_col], errors="coerce").to_numpy()
        if not bool(((pd.isna(expected_y) & pd.isna(actual_y)) | (expected_y == actual_y)).all()):
            raise ValueError(f"Label mismatch for {h}d horizon")

        pos_sub = sub_lbl[expected_y == 1]
        t0_dates = pd.to_datetime(pos_sub["index_datetime"].str[:10])
        out_dates = pd.to_datetime(pos_sub["outcome_date"])
        if not bool(((out_dates > t0_dates) & (out_dates <= t0_dates + pd.Timedelta(days=h))).all()):
            raise ValueError(f"Outcome date outside strictly future (t0, t0+{h}d] window")

        elig_df = df[df[elig_col]].copy()
        elig_df["label"] = elig_df[lbl_col].astype("int64")

        # Keep missing categorical values explicit cleanly (preserve raw NaN for train-fold pipeline)
        h_dir = out / f"horizon_{h}d"
        h_dir.mkdir(parents=True, exist_ok=True)

        split_info: dict[str, Any] = {}
        for sp in ("train", "validation", "test"):
            sp_df = elig_df[elig_df["split"] == sp][output_columns].reset_index(drop=True)
            if sp_df["label"].isna().any():
                raise ValueError(f"Null label found in eligible {h}d {sp} split")
            if sp_df["example_id"].duplicated().any():
                raise ValueError(f"Duplicate example_id found in {h}d {sp} split")

            sp_path = h_dir / f"{sp}.parquet"
            sp_df.to_parquet(sp_path, index=False)

            n_rows = int(len(sp_df))
            n_pos = int((sp_df["label"] == 1).sum())
            n_neg = int((sp_df["label"] == 0).sum())
            split_info[sp] = {
                "path": str(sp_path),
                "sha256": _sha256_file(sp_path),
                "examples": n_rows,
                "unique_patients": int(sp_df["patient_id"].nunique()),
                "positives": n_pos,
                "negatives": n_neg,
                "positive_rate_pct": round(100.0 * n_pos / n_rows, 4) if n_rows else 0.0,
                "scale_pos_weight_ratio": round(n_neg / n_pos, 4) if n_pos else None,
            }

        # Inspect feature missingness & outcome types ONLY on train + validation (NEVER test!)
        train_df = elig_df[elig_df["split"] == "train"]
        val_df = elig_df[elig_df["split"] == "validation"]
        train_val_missing_pct = {
            col: round(100.0 * float(train_df[col].isna().mean()), 3)
            for col in MODEL_FEATURES
            if train_df[col].isna().any()
        }
        train_outcome_types = {
            str(k): int(v)
            for k, v in sub_lbl.loc[train_df["example_id"], "outcome_type"].value_counts().items()
        }
        val_outcome_types = {
            str(k): int(v)
            for k, v in sub_lbl.loc[val_df["example_id"], "outcome_type"].value_counts().items()
        }

        manifest = {
            "horizon_days": h,
            "total_source_examples": int(len(df)),
            "eligible_examples": int(len(elig_df)),
            "ineligible_excluded": int((~df[elig_col]).sum()),
            "model_features": list(MODEL_FEATURES),
            "numeric_features": list(NUMERIC_FEATURES),
            "binary_features": list(BINARY_FEATURES),
            "categorical_features": list(CATEGORICAL_FEATURES),
            "splits": split_info,
            "train_missingness_pct": train_val_missing_pct,
            "train_outcome_types": train_outcome_types,
            "validation_outcome_types": val_outcome_types,
            "test_set_lock_policy": "Test feature distributions not inspected; test.parquet locked by sha256 until final evaluation.",
        }
        (h_dir / "dataset_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        horizon_summaries[f"{h}d"] = manifest

    verification = {
        "source_features_parquet": str(feat_path),
        "total_source_rows": int(len(df)),
        "feature_count": len(MODEL_FEATURES),
        "numeric_feature_count": len(NUMERIC_FEATURES),
        "binary_feature_count": len(BINARY_FEATURES),
        "categorical_feature_count": len(CATEGORICAL_FEATURES),
        "excluded_zero_variance_columns": list(EXCLUDED_ZERO_VARIANCE_FEATURES),
        "checks": {
            "schema_contract_valid": True,
            "point_in_time_reports_valid": pit_ok,
            "patient_splits_disjoint": True,
            "label_and_eligibility_aligned": True,
            "positive_outcomes_strictly_future": True,
            "test_features_uninspected": True,
        },
        "horizons": horizon_summaries,
    }
    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(verification, indent=2), encoding="utf-8")

    return verification


if __name__ == "__main__":
    result = prepare_and_verify_ml_datasets()
    print(json.dumps(result, indent=2))

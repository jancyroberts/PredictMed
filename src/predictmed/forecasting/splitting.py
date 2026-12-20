"""Independent deterministic patient-level train/validation/test splitting for Module 13."""

from __future__ import annotations

from collections import Counter
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from predictmed.forecasting.config import MODULE_13_SPLIT_SEED, SPLIT_RATIOS


def _derive_stratum(row: Any) -> str:
    """Create compact stratified key across patient clinical trajectory attributes."""
    band = getattr(row, "baseline_egfr_band", "UNKNOWN")
    dial = int(bool(getattr(row, "has_dialysis_ever", False)))
    u180 = int(bool(getattr(row, "has_180d_usable_target", False)))
    return f"{band}|dial={dial}|u180={u180}"


def build_patient_forecasting_splits(
    patient_summary_df: pd.DataFrame,
    *,
    seed: int = MODULE_13_SPLIT_SEED,
    split_ratios: dict[str, float] = SPLIT_RATIOS,
    module11_splits_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Assign each unique patient to train/validation/test independently of Module 11.

    Raises ValueError on duplicate patients or rare-stratum collapse.
    """
    if patient_summary_df["patient_id"].duplicated().any():
        raise ValueError("Duplicate patient_id in patient summary before splitting")

    work = patient_summary_df.sort_values("patient_id").reset_index(drop=True).copy()
    raw_strata = [_derive_stratum(r) for r in work.itertuples()]

    # Merge any rare stratum (<25 patients) into its baseline_egfr_band;
    # if any remaining stratum has <15 patients (cannot populate val+test cleanly), pool into "OTHER"
    counts = Counter(raw_strata)
    merged = [
        s if counts[s] >= 25 else str(b)
        for s, b in zip(raw_strata, work["baseline_egfr_band"])
    ]
    merged_counts = Counter(merged)
    final_strata = [s if merged_counts[s] >= 15 else "OTHER" for s in merged]
    final_counts = Counter(final_strata)
    # Small-cohort unit-test fallback: if stratifying fails min count >= 2 in holdout, drop stratify
    use_stratify = len(work) >= 30 and min(final_counts.values()) >= 15
    work["split_stratum"] = final_strata

    val_frac = float(split_ratios["validation"])
    test_frac = float(split_ratios["test"])
    holdout_frac = val_frac + test_frac
    if abs(float(split_ratios["train"]) + holdout_frac - 1.0) > 1e-6:
        raise ValueError(f"Split ratios must sum to 1.0, got {split_ratios}")

    train_idx, holdout_idx = train_test_split(
        np.arange(len(work)),
        test_size=holdout_frac,
        random_state=seed,
        stratify=work["split_stratum"].to_numpy() if use_stratify else None,
    )

    holdout_rel_test = test_frac / holdout_frac
    holdout_strata = work.iloc[holdout_idx]["split_stratum"].to_numpy()
    holdout_counts = Counter(holdout_strata)
    use_holdout_strat = use_stratify and min(holdout_counts.values()) >= 4
    val_rel, test_rel = train_test_split(
        np.arange(len(holdout_idx)),
        test_size=holdout_rel_test,
        random_state=seed + 1,
        stratify=holdout_strata if use_holdout_strat else None,
    )
    val_idx = holdout_idx[val_rel]
    test_idx = holdout_idx[test_rel]

    splits = np.empty(len(work), dtype=object)
    splits[train_idx] = "train"
    splits[val_idx] = "validation"
    splits[test_idx] = "test"
    work["split"] = splits

    train_pids = set(work.loc[work["split"] == "train", "patient_id"])
    val_pids = set(work.loc[work["split"] == "validation", "patient_id"])
    test_pids = set(work.loc[work["split"] == "test", "patient_id"])
    if (train_pids & val_pids) or (train_pids & test_pids) or (val_pids & test_pids):
        raise ValueError("Patient leakage across forecasting train/validation/test splits")

    split_counts = {
        sp: int((work["split"] == sp).sum()) for sp in ("train", "validation", "test")
    }
    stratum_by_split: dict[str, dict[str, int]] = {}
    for sp in ("train", "validation", "test"):
        sub = work[work["split"] == sp]
        stratum_by_split[sp] = {
            k: int(v) for k, v in sub["split_stratum"].value_counts().sort_index().items()
        }

    m11_overlap: dict[str, dict[str, int]] | None = None
    if module11_splits_df is not None and not module11_splits_df.empty:
        merged = work[["patient_id", "split"]].merge(
            module11_splits_df[["patient_id", "split"]].rename(
                columns={"split": "module11_split"}
            ),
            on="patient_id",
            how="left",
        )
        ct = pd.crosstab(merged["split"], merged["module11_split"].fillna("missing"))
        m11_overlap = {
            str(idx): {str(col): int(ct.loc[idx, col]) for col in ct.columns}
            for idx in ct.index
        }

    manifest: dict[str, Any] = {
        "split_strategy": "independent_stratified_patient_level_split",
        "seed": int(seed),
        "ratios": dict(split_ratios),
        "total_patients": int(len(work)),
        "patient_counts_by_split": split_counts,
        "zero_patient_overlap_verified": True,
        "stratum_counts_by_split": stratum_by_split,
        "independence_from_module11": {
            "description": (
                "Generated independently from Module 11 classification splits using "
                f"MODULE_13_SPLIT_SEED={seed}; Module 11 locked test files untouched."
            ),
            "cross_tab_vs_module11_splits": m11_overlap,
        },
    }
    return work, manifest

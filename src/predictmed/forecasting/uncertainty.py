"""Module 13.5 training-only OOF conformal prediction intervals for eGFR forecasting."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from predictmed.forecasting.advanced_models import build_regressor_instance
from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    build_forecasting_preprocessor,
    prepare_forecast_feature_frame,
)
from predictmed.forecasting.config import MODULE_13_SPLIT_SEED


NOMINAL_COVERAGE_LEVELS: tuple[float, ...] = (0.80, 0.90, 0.95)
STAGE_BAND_NAMES: tuple[str, ...] = (
    "G1-G2 (>=60)",
    "G3a-G3b (30-59)",
    "G4-G5 (<30)",
)
CalibrationStrategy = Literal[
    "mondrian_patient_weighted_marginal",
    "mondrian_patient_max_simultaneous",
]


def assign_stage_band(egfr_values: np.ndarray | pd.Series) -> np.ndarray:
    """Map numeric eGFR values into the three canonical CKD stage bands."""
    vals = np.asarray(egfr_values, dtype=np.float64)
    out = np.full(len(vals), "G4-G5 (<30)", dtype=object)
    out[vals >= 30.0] = "G3a-G3b (30-59)"
    out[vals >= 60.0] = "G1-G2 (>=60)"
    return out


def finite_sample_conformal_quantile(scores: np.ndarray, alpha: float) -> float:
    """Exact unweighted split/OOF conformal quantile ceil((n+1)*(1-alpha))/n."""
    s = np.sort(np.asarray(scores, dtype=np.float64))
    n = len(s)
    if n == 0:
        raise ValueError("Cannot compute conformal quantile on empty scores")
    q_rank = int(math.ceil((n + 1) * (1.0 - alpha)))
    idx = min(max(q_rank - 1, 0), n - 1)
    return float(s[idx])


def weighted_finite_sample_conformal_quantile(
    scores: np.ndarray,
    weights: np.ndarray,
    alpha: float,
    *,
    test_weight: float = 1.0,
) -> float:
    """Exact patient-balanced finite-sample weighted conformal quantile.

    Each visit in band b carries weight w_i = 1 / n_{patient, band} so each
    patient contributes unit total weight (=1.0) regardless of visit frequency.
    The new test observation receives exchangeable patient mass test_weight=1.0.
    """
    s = np.asarray(scores, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    if len(s) == 0 or len(s) != len(w):
        raise ValueError("Scores and weights must be non-empty and aligned")
    order = np.argsort(s, kind="mergesort")
    s_sorted = s[order]
    w_sorted = w[order]
    denom = float(np.sum(w_sorted)) + float(test_weight)
    cum_prob = np.cumsum(w_sorted) / denom
    target = 1.0 - alpha
    hit = np.searchsorted(cum_prob, target, side="left")
    idx = min(int(hit), len(s_sorted) - 1)
    return float(s_sorted[idx])


def generate_training_oof_predictions(
    *,
    train_df: pd.DataFrame,
    hyperparameters: dict[str, Any],
    model_name: str = "hist_gradient_boosting",
    n_splits: int = 5,
    random_state: int = MODULE_13_SPLIT_SEED,
) -> pd.DataFrame:
    """Cross-fit frozen model strictly inside train.parquet using patient GroupKFold.

    Guarantees every training patient's OOF prediction comes from an estimator
    that never saw any row belonging to that patient.
    """
    if "patient_id" not in train_df.columns or "target_egfr" not in train_df.columns:
        raise ValueError("train_df must contain 'patient_id' and 'target_egfr'")

    X_train = prepare_forecast_feature_frame(train_df)
    y_train = train_df["target_egfr"].to_numpy(dtype=np.float64)
    anchor_train = pd.to_numeric(X_train["latest_egfr"], errors="coerce").to_numpy(
        dtype=np.float64
    )
    groups = train_df["patient_id"].to_numpy()
    w_pat = train_df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)

    t_mode = str(hyperparameters["target_mode"])
    w_mode = str(hyperparameters["sample_weight_mode"])

    cv = GroupKFold(n_splits=n_splits)
    folds = list(cv.split(X_train, y_train, groups))
    oof_preds = np.full(len(train_df), np.nan, dtype=np.float64)
    oof_fold_ids = np.full(len(train_df), -1, dtype=int)

    for fold_idx, (tr_idx, va_idx) in enumerate(folds):
        tr_pids = set(groups[tr_idx])
        va_pids = set(groups[va_idx])
        overlap = tr_pids & va_pids
        if overlap:
            raise AssertionError(
                f"Patient leakage in OOF calibration fold {fold_idx}: {len(overlap)} patients"
            )

        pre = build_forecasting_preprocessor(scale_numeric=False)
        X_tr_f = pre.fit_transform(X_train.iloc[tr_idx])
        X_va_f = pre.transform(X_train.iloc[va_idx])

        reg = build_regressor_instance(
            model_name, hyperparameters, random_state=random_state
        )
        y_fit = (y_train[tr_idx] - anchor_train[tr_idx]) if t_mode == "residual_delta" else y_train[tr_idx]
        sw = w_pat[tr_idx] if w_mode == "patient_balanced" else None
        reg.fit(X_tr_f, y_fit, sample_weight=sw)

        raw = np.asarray(reg.predict(X_va_f), dtype=np.float64)
        pred_f = (anchor_train[va_idx] + raw) if t_mode == "residual_delta" else raw
        oof_preds[va_idx] = np.clip(pred_f, EGFR_MIN_PLAUSIBLE, EGFR_MAX_PLAUSIBLE)
        oof_fold_ids[va_idx] = fold_idx

    if np.isnan(oof_preds).any() or (oof_fold_ids < 0).any():
        raise RuntimeError("OOF generation failed to cover every training observation")

    abs_resid = np.abs(y_train - oof_preds)
    signed_err = oof_preds - y_train

    out = pd.DataFrame(
        {
            "example_id": train_df["example_id"].to_numpy(),
            "patient_id": train_df["patient_id"].to_numpy(),
            "horizon_days": train_df["horizon_days"].to_numpy(),
            "oof_fold": oof_fold_ids,
            "latest_egfr": anchor_train,
            "stage_band": assign_stage_band(anchor_train),
            "target_egfr": y_train,
            "oof_pred_egfr": np.round(oof_preds, 4),
            "oof_residual_signed": np.round(signed_err, 4),
            "oof_abs_residual": np.round(abs_resid, 6),
        }
    )
    return out


@dataclass(frozen=True)
class ConformalIntervalCalibrator:
    """Calibrated conformal half-widths by CKD stage band and nominal coverage."""

    horizon_days: int
    strategy: CalibrationStrategy
    half_widths_by_band: dict[str, dict[str, float]]
    global_half_widths: dict[str, float]
    calibration_counts_by_band: dict[str, dict[str, int]]
    clip_min: float = EGFR_MIN_PLAUSIBLE
    clip_max: float = EGFR_MAX_PLAUSIBLE

    def predict_intervals_df(
        self,
        *,
        latest_egfr: np.ndarray,
        y_pred: np.ndarray,
    ) -> pd.DataFrame:
        """Compute finite, ordered, clipped prediction intervals at 80/90/95% levels."""
        preds = np.clip(np.asarray(y_pred, dtype=np.float64), self.clip_min, self.clip_max)
        bands = assign_stage_band(latest_egfr)
        cols: dict[str, np.ndarray] = {}
        for cov in NOMINAL_COVERAGE_LEVELS:
            pct = int(round(cov * 100))
            cov_key = f"{pct}%"
            q_arr = np.empty(len(preds), dtype=np.float64)
            for b in np.unique(bands):
                mask = bands == b
                q = self.half_widths_by_band.get(str(b), self.global_half_widths)[cov_key]
                q_arr[mask] = q
            lo = np.clip(preds - q_arr, self.clip_min, self.clip_max)
            hi = np.clip(preds + q_arr, self.clip_min, self.clip_max)
            # Enforce strict non-crossing ordering lower <= pred <= upper
            lo = np.minimum(lo, preds)
            hi = np.maximum(hi, preds)
            cols[f"half_width_unclipped_{pct}"] = np.round(q_arr, 4)
            cols[f"pi_{pct}_lower"] = np.round(lo, 4)
            cols[f"pi_{pct}_upper"] = np.round(hi, 4)
            cols[f"pi_{pct}_width"] = np.round(hi - lo, 4)
        return pd.DataFrame(cols)

    def to_dict(self) -> dict[str, Any]:
        return {
            "horizon_days": self.horizon_days,
            "strategy": self.strategy,
            "nominal_levels": [int(round(c * 100)) for c in NOMINAL_COVERAGE_LEVELS],
            "clip_bounds": [self.clip_min, self.clip_max],
            "half_widths_by_band": self.half_widths_by_band,
            "global_half_widths": self.global_half_widths,
            "calibration_counts_by_band": self.calibration_counts_by_band,
        }


def fit_conformal_calibrator(
    *,
    oof_df: pd.DataFrame,
    horizon_days: int,
    strategy: CalibrationStrategy = "mondrian_patient_weighted_marginal",
) -> ConformalIntervalCalibrator:
    """Fit conformal interval half-widths strictly from training OOF residuals."""
    half_widths_by_band: dict[str, dict[str, float]] = {}
    counts_by_band: dict[str, dict[str, int]] = {}

    for band in STAGE_BAND_NAMES:
        sub = oof_df[oof_df["stage_band"] == band]
        if sub.empty:
            continue
        counts_by_band[band] = {
            "examples": int(len(sub)),
            "patients": int(sub["patient_id"].nunique()),
        }
        q_map: dict[str, float] = {}
        if strategy == "mondrian_patient_max_simultaneous":
            pat_max = sub.groupby("patient_id")["oof_abs_residual"].max().to_numpy(
                dtype=np.float64
            )
            for cov in NOMINAL_COVERAGE_LEVELS:
                pct = int(round(cov * 100))
                q_map[f"{pct}%"] = round(
                    finite_sample_conformal_quantile(pat_max, 1.0 - cov), 4
                )
        elif strategy == "mondrian_patient_weighted_marginal":
            pat_n = sub.groupby("patient_id")["patient_id"].transform("count").to_numpy(
                dtype=np.float64
            )
            w = 1.0 / pat_n
            scores = sub["oof_abs_residual"].to_numpy(dtype=np.float64)
            for cov in NOMINAL_COVERAGE_LEVELS:
                pct = int(round(cov * 100))
                q_map[f"{pct}%"] = round(
                    weighted_finite_sample_conformal_quantile(scores, w, 1.0 - cov), 4
                )
        else:
            raise ValueError(f"Unsupported calibration strategy={strategy!r}")
        half_widths_by_band[band] = q_map

    # Global fallback half-widths across all OOF training patients
    global_q: dict[str, float] = {}
    if strategy == "mondrian_patient_max_simultaneous":
        pat_max_all = oof_df.groupby("patient_id")["oof_abs_residual"].max().to_numpy(
            dtype=np.float64
        )
        for cov in NOMINAL_COVERAGE_LEVELS:
            pct = int(round(cov * 100))
            global_q[f"{pct}%"] = round(
                finite_sample_conformal_quantile(pat_max_all, 1.0 - cov), 4
            )
    else:
        pat_n_all = oof_df.groupby("patient_id")["patient_id"].transform("count").to_numpy(
            dtype=np.float64
        )
        w_all = 1.0 / pat_n_all
        s_all = oof_df["oof_abs_residual"].to_numpy(dtype=np.float64)
        for cov in NOMINAL_COVERAGE_LEVELS:
            pct = int(round(cov * 100))
            global_q[f"{pct}%"] = round(
                weighted_finite_sample_conformal_quantile(s_all, w_all, 1.0 - cov), 4
            )

    return ConformalIntervalCalibrator(
        horizon_days=horizon_days,
        strategy=strategy,
        half_widths_by_band=half_widths_by_band,
        global_half_widths=global_q,
        calibration_counts_by_band=counts_by_band,
    )


def evaluate_prediction_intervals(
    *,
    df: pd.DataFrame,
    y_pred: np.ndarray,
    intervals_df: pd.DataFrame,
) -> dict[str, Any]:
    """Compute visit-weighted, patient-balanced, patient-simultaneous & stage coverage."""
    y_true = df["target_egfr"].to_numpy(dtype=np.float64)
    w_pat = df["sample_weight_patient_balanced"].to_numpy(dtype=np.float64)
    bands = assign_stage_band(df["latest_egfr"].to_numpy(dtype=np.float64))
    pats = df["patient_id"].to_numpy()
    cats = df["latest_egfr_category"].fillna("MISSING").to_numpy()

    levels_out: dict[str, Any] = {}
    for cov in NOMINAL_COVERAGE_LEVELS:
        pct = int(round(cov * 100))
        lo = intervals_df[f"pi_{pct}_lower"].to_numpy(dtype=np.float64)
        hi = intervals_df[f"pi_{pct}_upper"].to_numpy(dtype=np.float64)
        width = intervals_df[f"pi_{pct}_width"].to_numpy(dtype=np.float64)

        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)) and np.all(lo <= y_pred + 1e-9) and np.all(y_pred <= hi + 1e-9)):
            raise AssertionError(f"Prediction interval ordering/finiteness violation at {pct}%")

        inside = (y_true >= lo) & (y_true <= hi)
        tmp = pd.DataFrame({"patient_id": pats, "inside": inside.astype(int)})
        pat_all_in = tmp.groupby("patient_id")["inside"].min().to_numpy(dtype=np.float64)

        by_band: dict[str, Any] = {}
        for b in STAGE_BAND_NAMES:
            mask = bands == b
            if not np.any(mask):
                continue
            sub_df = df.loc[mask]
            sub_w = (
                1.0
                / sub_df.groupby("patient_id")["patient_id"]
                .transform("count")
                .to_numpy(dtype=np.float64)
            )
            sub_tmp = pd.DataFrame(
                {"patient_id": pats[mask], "inside": inside[mask].astype(int)}
            )
            sub_pat_all = sub_tmp.groupby("patient_id")["inside"].min().to_numpy(dtype=np.float64)
            by_band[b] = {
                "examples": int(mask.sum()),
                "patients": int(sub_df["patient_id"].nunique()),
                "coverage_visit_weighted": round(float(np.mean(inside[mask])), 4),
                "coverage_patient_balanced": round(
                    float(np.sum(sub_w * inside[mask]) / np.sum(sub_w)), 4
                ),
                "coverage_patient_simultaneous": round(float(np.mean(sub_pat_all)), 4),
                "outside_count": int((~inside[mask]).sum()),
                "mean_width": round(float(np.mean(width[mask])), 4),
                "median_width": round(float(np.median(width[mask])), 4),
            }

        by_cat: dict[str, Any] = {}
        for c in ("G1", "G2", "G3a", "G3b", "G4", "G5"):
            mask = cats == c
            if not np.any(mask):
                continue
            sub_df = df.loc[mask]
            sub_w = (
                1.0
                / sub_df.groupby("patient_id")["patient_id"]
                .transform("count")
                .to_numpy(dtype=np.float64)
            )
            by_cat[c] = {
                "examples": int(mask.sum()),
                "patients": int(sub_df["patient_id"].nunique()),
                "coverage_patient_balanced": round(
                    float(np.sum(sub_w * inside[mask]) / np.sum(sub_w)), 4
                ),
                "outside_count": int((~inside[mask]).sum()),
                "mean_width": round(float(np.mean(width[mask])), 4),
            }

        levels_out[f"{pct}%"] = {
            "nominal_coverage": cov,
            "examples": int(len(y_true)),
            "patients": int(df["patient_id"].nunique()),
            "empirical_coverage_visit_weighted": round(float(np.mean(inside)), 4),
            "empirical_coverage_patient_balanced": round(
                float(np.sum(w_pat * inside) / np.sum(w_pat)), 4
            ),
            "empirical_coverage_patient_simultaneous": round(float(np.mean(pat_all_in)), 4),
            "outside_interval_count": int((~inside).sum()),
            "mean_interval_width": round(float(np.mean(width)), 4),
            "median_interval_width": round(float(np.median(width)), 4),
            "patient_balanced_mean_interval_width": round(
                float(np.sum(w_pat * width) / np.sum(w_pat)), 4
            ),
            "by_stage_band": by_band,
            "by_latest_egfr_category": by_cat,
        }

    return levels_out

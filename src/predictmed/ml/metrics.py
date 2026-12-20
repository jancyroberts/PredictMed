"""Evaluation metrics for imbalanced CKD deterioration classification and calibration."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> tuple[float, list[dict[str, Any]]]:
    """Compute Expected Calibration Error (ECE) and uniform-width reliability bins."""
    y_t = np.asarray(y_true, dtype=np.int64)
    y_p = np.clip(np.asarray(y_prob, dtype=np.float64), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins: list[dict[str, Any]] = []
    n = len(y_t)
    for idx in range(n_bins):
        lo, hi = float(edges[idx]), float(edges[idx + 1])
        if idx == n_bins - 1:
            mask = (y_p >= lo) & (y_p <= hi)
        else:
            mask = (y_p >= lo) & (y_p < hi)
        cnt = int(mask.sum())
        if cnt == 0:
            bins.append({"bin_low": lo, "bin_high": hi, "count": 0, "mean_prob": None, "empirical_rate": None})
            continue
        mean_p = float(y_p[mask].mean())
        emp_r = float(y_t[mask].mean())
        ece += (cnt / n) * abs(emp_r - mean_p)
        bins.append(
            {
                "bin_low": round(lo, 2),
                "bin_high": round(hi, 2),
                "count": cnt,
                "mean_prob": round(mean_p, 6),
                "empirical_rate": round(emp_r, 6),
            }
        )
    return round(float(ece), 6), bins


def evaluate_at_threshold(y_true: np.ndarray, y_prob: np.ndarray, threshold: float) -> dict[str, Any]:
    """Compute thresholded confusion-matrix and clinical discrimination metrics."""
    y_t = np.asarray(y_true, dtype=np.int64)
    y_p = np.asarray(y_prob, dtype=np.float64)
    y_pred = (y_p >= threshold).astype(np.int64)
    tn, fp, fn, tp = confusion_matrix(y_t, y_pred, labels=[0, 1]).ravel()
    sensitivity = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    specificity = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
    return {
        "threshold": round(float(threshold), 6),
        "precision": round(float(precision_score(y_t, y_pred, zero_division=0)), 6),
        "recall": round(float(recall_score(y_t, y_pred, zero_division=0)), 6),
        "f1": round(float(f1_score(y_t, y_pred, zero_division=0)), 6),
        "sensitivity": round(sensitivity, 6),
        "specificity": round(specificity, 6),
        "positive_predicted_rate": round(float(y_pred.mean()), 6),
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
    }


def evaluate_probabilities(y_true: np.ndarray, y_prob: np.ndarray) -> dict[str, Any]:
    """Compute full threshold-free, default-0.5, and F1-max validation metrics."""
    y_t = np.asarray(y_true, dtype=np.int64)
    y_p = np.asarray(y_prob, dtype=np.float64)

    pr_auc = float(average_precision_score(y_t, y_p))
    roc_auc = float(roc_auc_score(y_t, y_p))
    brier = float(brier_score_loss(y_t, y_p))
    ece, rel_bins = compute_ece(y_t, y_p, n_bins=10)

    default_metrics = evaluate_at_threshold(y_t, y_p, threshold=0.5)

    # Scan candidate thresholds solely for descriptive reference on this split
    cand_thresholds = np.unique(np.round(np.quantile(y_p, np.linspace(0.50, 0.995, 100)), 6))
    best_f1_res = default_metrics
    for th in cand_thresholds:
        res = evaluate_at_threshold(y_t, y_p, float(th))
        if res["f1"] > best_f1_res["f1"]:
            best_f1_res = res

    return {
        "pr_auc": round(pr_auc, 6),
        "roc_auc": round(roc_auc, 6),
        "brier_score": round(brier, 6),
        "ece": ece,
        "at_threshold_0_5": default_metrics,
        "best_f1_reference": best_f1_res,
        "calibration_bins": rel_bins,
    }

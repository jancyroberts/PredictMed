"""Step 11.3 decision-threshold selection helpers (validation-only, deterministic)."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import precision_recall_curve

from predictmed.ml.metrics import evaluate_at_threshold


def select_operating_thresholds(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    min_screening_recall: float = 0.80,
) -> dict[str, Any]:
    """Select default, max-F1, and high-sensitivity (>=80% recall) operating points.

    Uses precision_recall_curve across exact unique probability cutoffs on validation
    data only (never test data).
    """
    y_t = np.asarray(y_true, dtype=np.int64)
    y_p = np.asarray(y_prob, dtype=np.float64)

    default_res = evaluate_at_threshold(y_t, y_p, threshold=0.50)

    precisions, recalls, pr_thresholds = precision_recall_curve(y_t, y_p)
    # pr_thresholds has length len(precisions) - 1; align arrays to candidate thresholds
    p_cand = precisions[:-1]
    r_cand = recalls[:-1]
    if len(pr_thresholds) == 0:
        raise ValueError("Cannot select thresholds from empty precision-recall curve")

    denom = p_cand + r_cand
    f1_cand = np.divide(
        2.0 * p_cand * r_cand,
        denom,
        out=np.zeros_like(denom, dtype=np.float64),
        where=denom > 0.0,
    )
    # Break max-F1 ties deterministically: highest F1, then highest recall, then highest threshold
    best_f1_idx = int(
        max(
            range(len(pr_thresholds)),
            key=lambda i: (round(float(f1_cand[i]), 12), round(float(r_cand[i]), 12), float(pr_thresholds[i])),
        )
    )
    max_f1_res = evaluate_at_threshold(y_t, y_p, threshold=float(pr_thresholds[best_f1_idx]))

    # High-sensitivity screening threshold: highest precision/specificity among thresholds with recall >= target
    eligible_idx = [i for i in range(len(pr_thresholds)) if float(r_cand[i]) >= min_screening_recall]
    if eligible_idx:
        scr_idx = int(
            max(
                eligible_idx,
                key=lambda i: (round(float(p_cand[i]), 12), float(pr_thresholds[i])),
            )
        )
        scr_res = evaluate_at_threshold(y_t, y_p, threshold=float(pr_thresholds[scr_idx]))
        scr_res["target_recall"] = min_screening_recall
        scr_res["target_achieved"] = bool(scr_res["recall"] >= min_screening_recall)
    else:
        max_r_idx = int(np.argmax(r_cand))
        scr_res = evaluate_at_threshold(y_t, y_p, threshold=float(pr_thresholds[max_r_idx]))
        scr_res["target_recall"] = min_screening_recall
        scr_res["target_achieved"] = False

    return {
        "default_0_50": default_res,
        "max_f1": max_f1_res,
        "high_sensitivity_screening": scr_res,
    }

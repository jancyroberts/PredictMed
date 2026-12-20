"""Pickle-safe calibration estimators and calibrated pipeline wrapper."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

EPS = 1e-6
CALIBRATION_RANDOM_SEED = 42


class IdentityCalibrator:
    """Pass-through raw probability calibrator bounded to [0, 1]."""

    method: str = "raw"

    def fit(self, probs: np.ndarray, y_true: np.ndarray) -> IdentityCalibrator:
        return self

    def predict(self, probs: np.ndarray) -> np.ndarray:
        return np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)


class PlattSigmoidCalibrator:
    """Platt sigmoid scaling fit on out-of-fold log-odds logits."""

    method: str = "platt"

    def __init__(self, alpha: float = 1e-4) -> None:
        self.alpha = alpha
        self._lr = LogisticRegression(
            alpha=alpha,
            solver="lbfgs",
            max_iter=1000,
            random_state=CALIBRATION_RANDOM_SEED,
        )

    @staticmethod
    def _to_logits(probs: np.ndarray) -> np.ndarray:
        p = np.clip(np.asarray(probs, dtype=np.float64), EPS, 1.0 - EPS)
        return np.log(p / (1.0 - p)).reshape(-1, 1)

    def fit(self, probs: np.ndarray, y_true: np.ndarray) -> PlattSigmoidCalibrator:
        y = np.asarray(y_true, dtype=np.int64)
        self._lr.fit(self._to_logits(probs), y)
        return self

    def predict(self, probs: np.ndarray) -> np.ndarray:
        return self._lr.predict_proba(self._to_logits(probs))[:, 1]


class IsotonicCalibrator:
    """Non-parametric monotonic calibration fit on out-of-fold probabilities."""

    method: str = "isotonic"

    def __init__(self) -> None:
        self._iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")

    def fit(self, probs: np.ndarray, y_true: np.ndarray) -> IsotonicCalibrator:
        self._iso.fit(np.asarray(probs, dtype=np.float64), np.asarray(y_true, dtype=np.float64))
        return self

    def predict(self, probs: np.ndarray) -> np.ndarray:
        return np.clip(self._iso.predict(np.asarray(probs, dtype=np.float64)), 0.0, 1.0)


class CalibratedModelPipeline:
    """Frozen Step 11.2 model pipeline paired with a train-OOF fitted calibrator."""

    def __init__(
        self,
        *,
        base_pipeline: Any,
        calibrator: IdentityCalibrator | PlattSigmoidCalibrator | IsotonicCalibrator,
        horizon_days: int,
        model_name: str,
        calibration_method: str,
    ) -> None:
        self.base_pipeline = base_pipeline
        self.calibrator = calibrator
        self.horizon_days = horizon_days
        self.model_name = model_name
        self.calibration_method = calibration_method

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        raw_p = self.base_pipeline.predict_proba(X)[:, 1]
        cal_p = np.clip(self.calibrator.predict(raw_p), 0.0, 1.0)
        return np.column_stack([1.0 - cal_p, cal_p])

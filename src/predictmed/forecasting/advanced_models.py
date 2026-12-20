"""Module 13.4 nonlinear eGFR forecasting estimators and tree preprocessing."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.pipeline import Pipeline
from xgboost import XGBRegressor

from predictmed.forecasting.baselines import (
    EGFR_MAX_PLAUSIBLE,
    EGFR_MIN_PLAUSIBLE,
    build_forecasting_preprocessor,
)


TargetMode = Literal["direct", "residual_delta"]


class AdvancedForecastPipeline(BaseEstimator, RegressorMixin):
    """Wrap preprocessing + nonlinear regressor with physiological eGFR bounds.

    Supports either direct eGFR target fitting or persistence-anchored residual ΔeGFR
    learning (target_mode='residual_delta'), always predicting continuous future eGFR.
    """

    def __init__(
        self,
        pipeline: Pipeline,
        target_mode: TargetMode = "residual_delta",
        clip_min: float = EGFR_MIN_PLAUSIBLE,
        clip_max: float = EGFR_MAX_PLAUSIBLE,
    ) -> None:
        self.pipeline = pipeline
        self.target_mode = target_mode
        self.clip_min = clip_min
        self.clip_max = clip_max

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "AdvancedForecastPipeline":
        if "latest_egfr" not in X.columns:
            raise ValueError("AdvancedForecastPipeline requires 'latest_egfr' column")
        y_arr = np.asarray(y, dtype=np.float64)
        if self.target_mode == "residual_delta":
            anchor = pd.to_numeric(X["latest_egfr"], errors="coerce").to_numpy(dtype=np.float64)
            y_fit = y_arr - anchor
        elif self.target_mode == "direct":
            y_fit = y_arr
        else:
            raise ValueError(f"Unsupported target_mode={self.target_mode!r}")

        fit_kwargs: dict[str, Any] = {}
        if sample_weight is not None:
            fit_kwargs["regressor__sample_weight"] = sample_weight
        self.pipeline.fit(X, y_fit, **fit_kwargs)
        self.is_fitted_ = True
        return self

    def predict_unclipped(self, X: pd.DataFrame) -> np.ndarray:
        raw = np.asarray(self.pipeline.predict(X), dtype=np.float64)
        if self.target_mode == "residual_delta":
            anchor = pd.to_numeric(X["latest_egfr"], errors="coerce").to_numpy(dtype=np.float64)
            return anchor + raw
        return raw

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(self.predict_unclipped(X), self.clip_min, self.clip_max)


def build_regressor_instance(
    model_name: str,
    params: dict[str, Any],
    *,
    random_state: int = 20261217,
) -> Any:
    """Instantiate RandomForestRegressor, HistGradientBoostingRegressor, or XGBRegressor."""
    if model_name == "random_forest":
        return RandomForestRegressor(
            n_estimators=int(params["n_estimators"]),
            max_depth=int(params["max_depth"]),
            min_samples_leaf=int(params["min_samples_leaf"]),
            max_features=params["max_features"],
            random_state=random_state,
            n_jobs=-1,
        )
    if model_name == "hist_gradient_boosting":
        return HistGradientBoostingRegressor(
            loss=str(params["loss"]),
            learning_rate=float(params["learning_rate"]),
            max_iter=int(params["max_iter"]),
            max_leaf_nodes=int(params["max_leaf_nodes"]),
            min_samples_leaf=int(params["min_samples_leaf"]),
            l2_regularization=float(params["l2_regularization"]),
            early_stopping=False,
            random_state=random_state,
        )
    if model_name == "xgboost":
        return XGBRegressor(
            objective=str(params["objective"]),
            n_estimators=int(params["n_estimators"]),
            max_depth=int(params["max_depth"]),
            learning_rate=float(params["learning_rate"]),
            subsample=float(params["subsample"]),
            colsample_bytree=float(params["colsample_bytree"]),
            min_child_weight=int(params["min_child_weight"]),
            reg_lambda=float(params["reg_lambda"]),
            tree_method="hist",
            random_state=random_state,
            n_jobs=4,
        )
    raise ValueError(f"Unsupported advanced model_name={model_name!r}")


def make_advanced_pipeline(
    model_name: str,
    params: dict[str, Any],
    *,
    random_state: int = 20261217,
) -> AdvancedForecastPipeline:
    """Build train-only tree preprocessor + bounded nonlinear forecasting regressor."""
    pre = build_forecasting_preprocessor(scale_numeric=False)
    reg = build_regressor_instance(model_name, params, random_state=random_state)
    return AdvancedForecastPipeline(
        pipeline=Pipeline(steps=[("preprocessor", pre), ("regressor", reg)]),
        target_mode=params["target_mode"],
    )

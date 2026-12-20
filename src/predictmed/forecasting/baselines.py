"""Module 13.3 baseline eGFR forecasting estimators and train-only preprocessing."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from predictmed.forecasting.config import (
    ADDITIONAL_FORECASTING_FEATURES,
    FORECASTING_MODEL_FEATURES,
)
from predictmed.ml.dataset_prep import (
    BINARY_FEATURES as M11_BINARY_FEATURES,
    CATEGORICAL_FEATURES as M11_CATEGORICAL_FEATURES,
    NUMERIC_FEATURES as M11_NUMERIC_FEATURES,
)


FORECASTING_NUMERIC_FEATURES: tuple[str, ...] = tuple(M11_NUMERIC_FEATURES) + tuple(
    c for c in ADDITIONAL_FORECASTING_FEATURES if c != "egfr_prior_drop_with_recovery_flag"
)
FORECASTING_BINARY_FEATURES: tuple[str, ...] = tuple(M11_BINARY_FEATURES) + (
    "egfr_prior_drop_with_recovery_flag",
)
FORECASTING_CATEGORICAL_FEATURES: tuple[str, ...] = tuple(M11_CATEGORICAL_FEATURES)

EGFR_MIN_PLAUSIBLE = 1.0
EGFR_MAX_PLAUSIBLE = 150.0


def validate_forecasting_feature_partitioning() -> None:
    """Ensure numeric + binary + categorical partition equals FORECASTING_MODEL_FEATURES."""
    combined = (
        list(FORECASTING_NUMERIC_FEATURES)
        + list(FORECASTING_BINARY_FEATURES)
        + list(FORECASTING_CATEGORICAL_FEATURES)
    )
    if set(combined) != set(FORECASTING_MODEL_FEATURES) or len(combined) != len(
        FORECASTING_MODEL_FEATURES
    ):
        raise ValueError("Forecasting feature partition does not match FORECASTING_MODEL_FEATURES")


validate_forecasting_feature_partitioning()


def prepare_forecast_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Stateless row-level normalization converting nullable pandas NAs cleanly."""
    missing = [c for c in FORECASTING_MODEL_FEATURES if c not in df.columns]
    if missing:
        raise ValueError(f"Input DataFrame missing required forecasting features: {missing}")

    X = df[list(FORECASTING_MODEL_FEATURES)].copy()
    for col in FORECASTING_NUMERIC_FEATURES + FORECASTING_BINARY_FEATURES:
        X[col] = pd.to_numeric(X[col], errors="coerce").astype(np.float64)
    for col in FORECASTING_CATEGORICAL_FEATURES:
        s = X[col].astype(object)
        s = s.where(pd.notna(s), other=np.nan)
        X[col] = s
    return X


def build_forecasting_preprocessor(*, scale_numeric: bool = True) -> ColumnTransformer:
    """Build train-only ColumnTransformer with median+missingness imputation and scaling."""
    num_steps: list[tuple[str, Any]] = [
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
    ]
    if scale_numeric:
        num_steps.append(("scaler", StandardScaler()))

    bin_transformer = Pipeline(
        steps=[("imputer", SimpleImputer(strategy="most_frequent"))]
    )
    cat_transformer = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="MISSING")),
            (
                "encoder",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float64),
            ),
        ]
    )

    return ColumnTransformer(
        transformers=[
            ("num", Pipeline(steps=num_steps), list(FORECASTING_NUMERIC_FEATURES)),
            ("bin", bin_transformer, list(FORECASTING_BINARY_FEATURES)),
            ("cat", cat_transformer, list(FORECASTING_CATEGORICAL_FEATURES)),
        ],
        remainder="drop",
        verbose_feature_names_out=True,
    )


class PersistenceBaselineRegressor(BaseEstimator, RegressorMixin):
    """Last-observation persistence baseline: predicts future eGFR = latest_egfr."""

    def __init__(
        self,
        clip_min: float = EGFR_MIN_PLAUSIBLE,
        clip_max: float = EGFR_MAX_PLAUSIBLE,
    ) -> None:
        self.clip_min = clip_min
        self.clip_max = clip_max

    def fit(self, X: pd.DataFrame, y: Any = None) -> "PersistenceBaselineRegressor":
        if "latest_egfr" not in X.columns:
            raise ValueError("PersistenceBaselineRegressor requires 'latest_egfr'")
        self.feature_names_in_ = np.array(list(X.columns), dtype=object)
        self.is_fitted_ = True
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        vals = pd.to_numeric(X["latest_egfr"], errors="coerce").to_numpy(dtype=np.float64)
        if np.isnan(vals).any():
            raise ValueError("NaN detected in latest_egfr for PersistenceBaselineRegressor")
        return np.clip(vals, self.clip_min, self.clip_max)


class LinearTrendBaselineRegressor(BaseEstimator, RegressorMixin):
    """Historical pre-index OLS extrapolation: intercept_t0 + slope_365d * (H / 365.25)."""

    def __init__(
        self,
        horizon_days: int = 180,
        clip_min: float = EGFR_MIN_PLAUSIBLE,
        clip_max: float = EGFR_MAX_PLAUSIBLE,
    ) -> None:
        self.horizon_days = horizon_days
        self.clip_min = clip_min
        self.clip_max = clip_max

    def fit(self, X: pd.DataFrame, y: Any = None) -> "LinearTrendBaselineRegressor":
        for col in ("egfr_ols_intercept_at_t0", "egfr_slope_per_year_365d"):
            if col not in X.columns:
                raise ValueError(f"LinearTrendBaselineRegressor requires {col!r}")
        self.feature_names_in_ = np.array(list(X.columns), dtype=object)
        self.is_fitted_ = True
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        intercept = pd.to_numeric(X["egfr_ols_intercept_at_t0"], errors="coerce").to_numpy(
            dtype=np.float64
        )
        slope = pd.to_numeric(X["egfr_slope_per_year_365d"], errors="coerce").to_numpy(
            dtype=np.float64
        )
        if np.isnan(intercept).any() or np.isnan(slope).any():
            raise ValueError("NaN detected in OLS slope/intercept for LinearTrendBaselineRegressor")
        raw = intercept + slope * (float(self.horizon_days) / 365.25)
        return np.clip(raw, self.clip_min, self.clip_max)


class BoundedForecastPipeline(BaseEstimator, RegressorMixin):
    """Wrap an sklearn preprocessing+regression Pipeline with physiological bounds."""

    def __init__(
        self,
        pipeline: Pipeline,
        clip_min: float = EGFR_MIN_PLAUSIBLE,
        clip_max: float = EGFR_MAX_PLAUSIBLE,
    ) -> None:
        self.pipeline = pipeline
        self.clip_min = clip_min
        self.clip_max = clip_max

    def fit(
        self,
        X: pd.DataFrame,
        y: np.ndarray,
        sample_weight: np.ndarray | None = None,
    ) -> "BoundedForecastPipeline":
        fit_kwargs: dict[str, Any] = {}
        if sample_weight is not None:
            fit_kwargs["regressor__sample_weight"] = sample_weight
        self.pipeline.fit(X, y, **fit_kwargs)
        self.is_fitted_ = True
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        raw = self.pipeline.predict(X)
        return np.clip(np.asarray(raw, dtype=np.float64), self.clip_min, self.clip_max)

    def predict_unclipped(self, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.pipeline.predict(X), dtype=np.float64)


def make_regularized_pipeline(
    model_name: str,
    params: dict[str, Any],
    *,
    random_state: int = 20261217,
) -> BoundedForecastPipeline:
    """Create train-only preprocessing + Ridge or ElasticNet regression pipeline."""
    pre = build_forecasting_preprocessor(scale_numeric=True)
    if model_name == "ridge":
        reg = Ridge(
            alpha=float(params["alpha"]),
            solver="auto",
            random_state=random_state,
        )
    elif model_name == "elastic_net":
        reg = ElasticNet(
            alpha=float(params["alpha"]),
            l1_ratio=float(params["l1_ratio"]),
            max_iter=15000,
            tol=5e-4,
            random_state=random_state,
        )
    else:
        raise ValueError(f"Unsupported model_name={model_name!r}")
    return BoundedForecastPipeline(
        pipeline=Pipeline(steps=[("preprocessor", pre), ("regressor", reg)])
    )

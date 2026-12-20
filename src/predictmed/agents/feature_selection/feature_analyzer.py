"""Empirical train-only feature analysis for Module 15.1 (zero data fabrication)."""

from __future__ import annotations

import logging
from typing import Any, Sequence

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from predictmed.agents.feature_selection.schemas import DataAnalysisReport
from predictmed.mlops.feature_selection_contract import (
    CorrelationRedundancySummary,
    FeatureStabilitySummary,
    MissingnessAssessment,
    TargetModule,
)

logger = logging.getLogger(__name__)

_NUMERIC_DTYPES = ("int", "float", "uint")


def assert_no_locked_test_rows(df: pd.DataFrame, *, context: str) -> None:
    """Fail closed if a DataFrame appears to originate from locked test partitions."""
    if "split" in df.columns:
        splits = {str(v).strip().lower() for v in df["split"].dropna().unique()}
        bad = sorted(s for s in splits if "test" in s)
        if bad:
            raise ValueError(
                f"Forbidden test split rows {bad} detected in {context}: "
                "locked test data must never enter feature selection."
            )


def _split_feature_types(
    df: pd.DataFrame,
    features: Sequence[str],
    *,
    binary_candidates: frozenset[str],
    categorical_candidates: frozenset[str],
) -> tuple[list[str], list[str], list[str]]:
    num_cols: list[str] = []
    bin_cols: list[str] = []
    cat_cols: list[str] = []
    for col in features:
        if col in categorical_candidates or (
            col not in df.columns or df[col].dtype == object or str(df[col].dtype) == "string"
        ):
            if col in categorical_candidates:
                cat_cols.append(col)
            else:
                # Non-categorical string columns fallback to categorical safely
                cat_cols.append(col)
        elif col in binary_candidates:
            bin_cols.append(col)
        else:
            num_cols.append(col)
    return num_cols, bin_cols, cat_cols


def build_subset_preprocessor(
    *,
    numeric_cols: Sequence[str],
    binary_cols: Sequence[str],
    categorical_cols: Sequence[str],
    scale_numeric: bool,
) -> ColumnTransformer:
    """Build a train-only ColumnTransformer restricted to an arbitrary feature subset."""
    transformers: list[tuple[str, Any, list[str]]] = []
    if numeric_cols:
        num_steps: list[tuple[str, Any]] = [
            ("imputer", SimpleImputer(strategy="median", add_indicator=True))
        ]
        if scale_numeric:
            num_steps.append(("scaler", StandardScaler()))
        transformers.append(("num", Pipeline(steps=num_steps), list(numeric_cols)))
    if binary_cols:
        transformers.append(
            (
                "bin",
                Pipeline(steps=[("imputer", SimpleImputer(strategy="most_frequent"))]),
                list(binary_cols),
            )
        )
    if categorical_cols:
        transformers.append(
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="constant", fill_value="MISSING")),
                        (
                            "encoder",
                            OneHotEncoder(
                                handle_unknown="ignore",
                                sparse_output=False,
                                dtype=np.float64,
                            ),
                        ),
                    ]
                ),
                list(categorical_cols),
            )
        )
    if not transformers:
        raise ValueError("Cannot build preprocessor for empty feature subset")

    return ColumnTransformer(
        transformers=transformers,
        remainder="drop",
        verbose_feature_names_out=True,
    )


def _map_transformed_to_base_feature(transformed_name: str, base_features: Sequence[str]) -> str | None:
    raw = transformed_name
    for prefix in ("num__", "bin__", "cat__"):
        if raw.startswith(prefix):
            raw = raw[len(prefix) :]
            break
    if raw.startswith("missingindicator_"):
        raw = raw[len("missingindicator_") :]
    if raw in base_features:
        return raw
    # One-hot encoded categorical column: <col>_<category>
    for feat in sorted(base_features, key=len, reverse=True):
        if raw == feat or raw.startswith(f"{feat}_"):
            return feat
    return None


def _compute_importance_scores(
    *,
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    features: Sequence[str],
    numeric_cols: list[str],
    binary_cols: list[str],
    categorical_cols: list[str],
    target_module: TargetModule,
    model_family: str,
    random_seed: int,
) -> tuple[dict[str, float] | None, str | None]:
    """Fit a lightweight training-only estimator to derive normalized empirical importances."""
    if len(X_train) < 6:
        return None, f"Too few training samples ({len(X_train)}) for reliable model importance analysis."
    if target_module == "module11" and len(np.unique(y_train)) < 2:
        return None, "Training target has fewer than 2 classes; classification importance unavailable."
    if target_module == "module13" and float(np.std(y_train)) <= 1e-12:
        return None, "Training target has zero variance; regression importance unavailable."

    scale_numeric = model_family in {"logistic_regression", "ridge"}
    pre = build_subset_preprocessor(
        numeric_cols=numeric_cols,
        binary_cols=binary_cols,
        categorical_cols=categorical_cols,
        scale_numeric=scale_numeric,
    )

    if model_family == "logistic_regression":
        est: Any = LogisticRegression(
            class_weight="balanced", solver="lbfgs", max_iter=1000, random_state=random_seed
        )
    elif model_family == "random_forest":
        if target_module == "module11":
            est = RandomForestClassifier(
                n_estimators=80, max_depth=8, class_weight="balanced_subsample", random_state=random_seed, n_jobs=2
            )
        else:
            est = RandomForestRegressor(
                n_estimators=80, max_depth=8, random_state=random_seed, n_jobs=2
            )
    elif model_family == "xgboost":
        n_pos = int((y_train == 1).sum())
        n_neg = int((y_train == 0).sum())
        spw = float(n_neg / max(n_pos, 1))
        est = XGBClassifier(
            n_estimators=80,
            max_depth=4,
            learning_rate=0.05,
            objective="binary:logistic",
            eval_metric="aucpr",
            tree_method="hist",
            scale_pos_weight=spw,
            random_state=random_seed,
            n_jobs=2,
        )
    elif model_family == "ridge":
        est = Ridge(alpha=1.0, random_state=random_seed)
    elif model_family == "hist_gradient_boosting":
        # HGBR doesn't expose built-in .feature_importances_, so use a lightweight RF surrogate
        # strictly to obtain impurity-based feature rankings without fabricating values.
        est = RandomForestRegressor(
            n_estimators=80, max_depth=8, random_state=random_seed, n_jobs=2
        )
    else:
        return None, f"Unsupported model_family={model_family!r} for importance extraction."

    pipe = Pipeline(steps=[("preprocessor", pre), ("estimator", est)])
    try:
        pipe.fit(X_train[list(features)], y_train)
        fitted_est = pipe.named_steps["estimator"]
        fitted_pre = pipe.named_steps["preprocessor"]
        out_names = list(fitted_pre.get_feature_names_out())

        if hasattr(fitted_est, "feature_importances_"):
            raw_weights = np.asarray(fitted_est.feature_importances_, dtype=np.float64)
        elif hasattr(fitted_est, "coef_"):
            coef = np.asarray(fitted_est.coef_, dtype=np.float64)
            raw_weights = np.abs(coef.ravel()[: len(out_names)])
        else:
            return None, f"Estimator {type(fitted_est).__name__} exposes no importance attribute."

        agg: dict[str, float] = {f: 0.0 for f in features}
        for tname, weight in zip(out_names, raw_weights):
            base = _map_transformed_to_base_feature(str(tname), features)
            if base is not None and np.isfinite(weight):
                agg[base] += float(max(weight, 0.0))

        total = float(sum(agg.values()))
        if total <= 0.0:
            return None, "Estimator produced all-zero feature weights; importance unavailable."
        normalized = {k: round(v / total, 6) for k, v in agg.items()}
        return normalized, None
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        return None, f"Model importance computation failed: {exc}"


def analyze_training_features(
    train_df: pd.DataFrame,
    *,
    features: Sequence[str],
    target_col: str,
    target_module: TargetModule,
    model_family: str,
    binary_candidates: frozenset[str],
    categorical_candidates: frozenset[str],
    group_col: str = "patient_id",
    max_missing_rate_pct: float = 40.0,
    redundancy_corr_threshold: float = 0.90,
    random_seed: int = 42,
) -> DataAnalysisReport:
    """Compute empirical missingness, correlation, redundancy, and importance strictly on train_df."""
    assert_no_locked_test_rows(train_df, context="analyze_training_features(train_df)")
    if target_col not in train_df.columns:
        raise ValueError(f"Training DataFrame missing target column {target_col!r}")
    if group_col not in train_df.columns:
        raise ValueError(f"Training DataFrame missing group column {group_col!r}")
    missing_cols = [c for c in features if c not in train_df.columns]
    if missing_cols:
        raise ValueError(f"Training DataFrame missing contract features: {missing_cols}")

    unavailable: list[str] = []
    warnings: list[str] = []
    if model_family == "hist_gradient_boosting":
        warnings.append(
            "HistGradientBoostingRegressor does not expose native impurity feature_importances_; "
            "training-only RandomForestRegressor surrogate was used strictly for importance ranking."
        )

    # 1. Observed missingness rates
    n_rows = int(len(train_df))
    missingness_rates: dict[str, float] = {}
    for col in features:
        rate = 100.0 * float(train_df[col].isna().mean())
        missingness_rates[col] = round(rate, 4)

    exceeding = [c for c, r in missingness_rates.items() if r > max_missing_rate_pct]
    rates_vals = list(missingness_rates.values())
    missing_assessment = MissingnessAssessment(
        max_missing_rate_pct=round(max(rates_vals), 4) if rates_vals else None,
        mean_missing_rate_pct=round(float(np.mean(rates_vals)), 4) if rates_vals else None,
        features_exceeding_threshold=exceeding,
        missingness_threshold_pct=max_missing_rate_pct,
    )

    num_cols, bin_cols, cat_cols = _split_feature_types(
        train_df,
        features,
        binary_candidates=binary_candidates,
        categorical_candidates=categorical_candidates,
    )

    # 2. Target correlation & pairwise feature redundancy on observed numeric/binary training columns
    y_series = pd.to_numeric(train_df[target_col], errors="coerce")
    numeric_df = pd.DataFrame(index=train_df.index)
    for col in num_cols + bin_cols:
        numeric_df[col] = pd.to_numeric(train_df[col], errors="coerce")

    target_corrs: dict[str, float] | None = {}
    if y_series.notna().sum() < 3 or float(y_series.dropna().std()) <= 1e-12:
        target_corrs = None
        unavailable.append("target_correlation_unavailable_zero_variance_or_too_few_rows")
        warnings.append("Target has insufficient variance/rows; target correlation skipped.")
    else:
        computed_any = False
        for col in num_cols + bin_cols:
            pair = pd.concat([numeric_df[col], y_series], axis=1).dropna()
            if len(pair) < 3 or float(pair.iloc[:, 0].std()) <= 1e-12:
                continue
            corr_val = abs(float(pair.iloc[:, 0].corr(pair.iloc[:, 1])))
            if np.isfinite(corr_val):
                target_corrs[col] = round(corr_val, 6)
                computed_any = True
        if not computed_any:
            target_corrs = None
            unavailable.append("target_correlation_no_valid_numeric_pairs")

    # Pairwise correlation matrix across non-constant numeric/binary columns
    high_pairs: list[dict[str, Any]] = []
    redundancy_summary: CorrelationRedundancySummary | None = None
    usable_num_cols = [
        c for c in (num_cols + bin_cols) if numeric_df[c].notna().sum() >= 3 and float(numeric_df[c].dropna().std()) > 1e-12
    ]
    if len(usable_num_cols) >= 2:
        corr_mat = numeric_df[usable_num_cols].corr().abs()
        upper_vals: list[float] = []
        cols_list = list(corr_mat.columns)
        for i in range(len(cols_list)):
            for j in range(i + 1, len(cols_list)):
                val = float(corr_mat.iat[i, j])
                if not np.isfinite(val):
                    continue
                upper_vals.append(val)
                if val >= redundancy_corr_threshold:
                    high_pairs.append(
                        {
                            "feature_a": cols_list[i],
                            "feature_b": cols_list[j],
                            "abs_correlation": round(val, 6),
                        }
                    )
        if upper_vals:
            redundancy_summary = CorrelationRedundancySummary(
                max_abs_correlation=round(float(max(upper_vals)), 6),
                mean_abs_correlation=round(float(np.mean(upper_vals)), 6),
                redundant_pairs_removed=0,
                correlation_threshold=redundancy_corr_threshold,
            )
        else:
            unavailable.append("pairwise_correlation_no_valid_overlapping_pairs")
    else:
        unavailable.append("pairwise_correlation_fewer_than_2_usable_numeric_features")

    # 3. Empirical model importance
    valid_mask = y_series.notna()
    importance_scores, imp_err = _compute_importance_scores(
        X_train=train_df.loc[valid_mask, list(features)],
        y_train=y_series.loc[valid_mask].to_numpy(dtype=np.float64),
        features=features,
        numeric_cols=num_cols,
        binary_cols=bin_cols,
        categorical_cols=cat_cols,
        target_module=target_module,
        model_family=model_family,
        random_seed=random_seed,
    )
    if imp_err is not None:
        unavailable.append(f"model_importance:{imp_err}")
        warnings.append(imp_err)

    return DataAnalysisReport(
        sample_count=n_rows,
        patient_count=int(train_df[group_col].nunique()),
        missingness_rates_pct=missingness_rates,
        missingness_assessment=missing_assessment,
        target_abs_correlations=target_corrs,
        high_correlation_pairs=high_pairs,
        correlation_redundancy=redundancy_summary,
        model_importance_scores=importance_scores,
        fold_stability=None,
        unavailable_analyses=unavailable,
        warnings=warnings,
    )

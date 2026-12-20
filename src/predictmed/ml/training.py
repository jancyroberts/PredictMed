"""Step 11.2: Train and compare LR, RF, and XGBoost models for 90d and 180d horizons."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from predictmed.ml.dataset_prep import (
    BINARY_FEATURES,
    CATEGORICAL_FEATURES,
    DEFAULT_ML_DATASETS_DIR,
    MODEL_FEATURES,
    NUMERIC_FEATURES,
)
from predictmed.ml.metrics import evaluate_probabilities

DEFAULT_MODELS_DIR = Path("models/module11")
DEFAULT_STEP2_METRICS_PATH = Path("docs/MODULE_11_STEP_2_TRAINING_METRICS.json")
RANDOM_SEED = 42
CV_SPLITS = 5


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def prepare_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Stateless row-level normalization converting nullable pandas NAs to np.nan/str."""
    X = df[list(MODEL_FEATURES)].copy()
    for col in NUMERIC_FEATURES + BINARY_FEATURES:
        X[col] = pd.to_numeric(X[col], errors="coerce").astype(np.float64)
    for col in CATEGORICAL_FEATURES:
        s = X[col].astype(object)
        s = s.where(pd.notna(s), other=np.nan)
        X[col] = s
    return X


def build_preprocessor(*, scale_numeric: bool) -> ColumnTransformer:
    """Build train-only ColumnTransformer preserving missingness indicators."""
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
            ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float64)),
        ]
    )

    return ColumnTransformer(
        transformers=[
            ("num", Pipeline(steps=num_steps), list(NUMERIC_FEATURES)),
            ("bin", bin_transformer, list(BINARY_FEATURES)),
            ("cat", cat_transformer, list(CATEGORICAL_FEATURES)),
        ],
        remainder="drop",
        verbose_feature_names_out=True,
    )


def _make_estimator(model_name: str, params: dict[str, Any], *, scale_pos_weight: float) -> Pipeline:
    if model_name == "logistic_regression":
        return Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(scale_numeric=True)),
                (
                    "classifier",
                    LogisticRegression(
                        class_weight="balanced",
                        solver="lbfgs",
                        max_iter=2000,
                        random_state=RANDOM_SEED,
                        **params,
                    ),
                ),
            ]
        )
    if model_name == "random_forest":
        return Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(scale_numeric=False)),
                (
                    "classifier",
                    RandomForestClassifier(
                        class_weight="balanced_subsample",
                        random_state=RANDOM_SEED,
                        n_jobs=-1,
                        **params,
                    ),
                ),
            ]
        )
    if model_name == "xgboost":
        return Pipeline(
            steps=[
                ("preprocessor", build_preprocessor(scale_numeric=False)),
                (
                    "classifier",
                    XGBClassifier(
                        objective="binary:logistic",
                        eval_metric="aucpr",
                        tree_method="hist",
                        scale_pos_weight=scale_pos_weight,
                        random_state=RANDOM_SEED,
                        n_jobs=4,
                        **params,
                    ),
                ),
            ]
        )
    raise ValueError(f"Unsupported model_name={model_name!r}")


def _param_grids() -> dict[str, list[dict[str, Any]]]:
    return {
        "logistic_regression": [
            {"alpha": 100.0},
            {"alpha": 10.0},
            {"alpha": 2.0},
            {"alpha": 1.0},
            {"alpha": 0.2},
        ],
        "random_forest": [
            {"n_estimators": 300, "max_depth": 8, "min_samples_leaf": 10, "max_features": "sqrt"},
            {"n_estimators": 300, "max_depth": 12, "min_samples_leaf": 10, "max_features": "sqrt"},
            {"n_estimators": 300, "max_depth": 12, "min_samples_leaf": 25, "max_features": "sqrt"},
            {"n_estimators": 300, "max_depth": 16, "min_samples_leaf": 10, "max_features": "sqrt"},
            {"n_estimators": 400, "max_depth": 12, "min_samples_leaf": 5, "max_features": 0.3},
        ],
        "xgboost": [
            {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.05, "subsample": 0.8, "colsample_bytree": 0.8, "min_child_weight": 5, "reg_lambda": 2.0},
            {"n_estimators": 300, "max_depth": 4, "learning_rate": 0.05, "subsample": 0.8, "colsample_bytree": 0.8, "min_child_weight": 5, "reg_lambda": 5.0},
            {"n_estimators": 300, "max_depth": 5, "learning_rate": 0.03, "subsample": 0.8, "colsample_bytree": 0.8, "min_child_weight": 10, "reg_lambda": 5.0},
            {"n_estimators": 400, "max_depth": 4, "learning_rate": 0.03, "subsample": 0.85, "colsample_bytree": 0.75, "min_child_weight": 10, "reg_lambda": 10.0},
            {"n_estimators": 250, "max_depth": 6, "learning_rate": 0.03, "subsample": 0.8, "colsample_bytree": 0.7, "min_child_weight": 15, "reg_lambda": 10.0},
        ],
    }


def _extract_top_features(pipe: Pipeline, model_name: str, top_k: int = 15) -> list[dict[str, Any]]:
    pre: ColumnTransformer = pipe.named_steps["preprocessor"]
    clf = pipe.named_steps["classifier"]
    names = list(pre.get_feature_names_out())
    if model_name == "logistic_regression":
        coefs = clf.coef_[0]
        order = np.argsort(np.abs(coefs))[::-1][:top_k]
        return [
            {"feature": names[i], "coefficient": round(float(coefs[i]), 6), "abs_coefficient": round(float(abs(coefs[i])), 6)}
            for i in order
        ]
    importances = clf.feature_importances_
    order = np.argsort(importances)[::-1][:top_k]
    return [
        {"feature": names[i], "importance": round(float(importances[i]), 6)}
        for i in order
    ]


def train_and_validate_horizon(
    horizon_days: int,
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    n_splits: int = CV_SPLITS,
    param_grids: dict[str, list[dict[str, Any]]] | None = None,
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
    mlflow_experiment_name: str | None = None,
) -> dict[str, Any]:
    """Train and tune LR, RF, and XGBoost strictly on train, selecting on validation.

    Never reads test.parquet; verifies test.parquet SHA-256 remains unchanged.
    """
    h_data_dir = Path(ml_datasets_dir) / f"horizon_{horizon_days}d"
    manifest_path = h_data_dir / "dataset_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    test_path = h_data_dir / "test.parquet"
    test_sha_before = _sha256_file(test_path)
    if test_sha_before != manifest["splits"]["test"]["sha256"]:
        raise RuntimeError(f"Locked test.parquet checksum mismatch before training for {horizon_days}d")

    train_df = pd.read_parquet(h_data_dir / "train.parquet")
    val_df = pd.read_parquet(h_data_dir / "validation.parquet")

    X_train = prepare_feature_frame(train_df)
    y_train = train_df["label"].to_numpy(dtype=np.int64)
    groups_train = train_df["patient_id"].to_numpy()

    X_val = prepare_feature_frame(val_df)
    y_val = val_df["label"].to_numpy(dtype=np.int64)

    n_pos = int((y_train == 1).sum())
    n_neg = int((y_train == 0).sum())
    scale_pos_weight = float(n_neg / n_pos)

    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_SEED)
    folds = list(cv.split(X_train, y_train, groups_train))
    # Verify patient-level grouping has zero overlap across every CV fold
    for fold_idx, (tr_idx, va_idx) in enumerate(folds):
        overlap = set(groups_train[tr_idx]) & set(groups_train[va_idx])
        if overlap:
            raise AssertionError(f"Patient overlap in CV fold {fold_idx}: {len(overlap)}")

    h_models_dir = Path(models_dir) / f"horizon_{horizon_days}d"
    h_models_dir.mkdir(parents=True, exist_ok=True)

    grids = param_grids if param_grids is not None else _param_grids()
    model_results: dict[str, Any] = {}

    for model_name, candidates in grids.items():
        cv_trials: list[dict[str, Any]] = []
        best_score = -1.0
        best_params: dict[str, Any] = {}

        for params in candidates:
            fold_pr_aucs: list[float] = []
            for tr_idx, va_idx in folds:
                pipe = _make_estimator(model_name, params, scale_pos_weight=scale_pos_weight)
                pipe.fit(X_train.iloc[tr_idx], y_train[tr_idx])
                va_prob = pipe.predict_proba(X_train.iloc[va_idx])[:, 1]
                fold_pr_aucs.append(float(average_precision_score(y_train[va_idx], va_prob)))

            mean_pr_auc = float(np.mean(fold_pr_aucs))
            std_pr_auc = float(np.std(fold_pr_aucs))
            cv_trials.append(
                {
                    "params": params,
                    "cv_pr_auc_mean": round(mean_pr_auc, 6),
                    "cv_pr_auc_std": round(std_pr_auc, 6),
                    "fold_pr_aucs": [round(s, 6) for s in fold_pr_aucs],
                }
            )
            if mean_pr_auc > best_score:
                best_score = mean_pr_auc
                best_params = params

        # Refit winning hyperparameters exclusively on full train_df
        final_pipe = _make_estimator(model_name, best_params, scale_pos_weight=scale_pos_weight)
        final_pipe.fit(X_train, y_train)

        val_probs = final_pipe.predict_proba(X_val)[:, 1]
        val_metrics = evaluate_probabilities(y_val, val_probs)
        top_features = _extract_top_features(final_pipe, model_name, top_k=15)

        artifact_path = h_models_dir / f"{model_name}.joblib"
        joblib.dump(final_pipe, artifact_path)

        # Verify saved artifact reloads identically
        reloaded = joblib.load(artifact_path)
        reloaded_probs = reloaded.predict_proba(X_val.iloc[:32])[:, 1]
        if not np.allclose(val_probs[:32], reloaded_probs, atol=1e-12):
            raise RuntimeError(f"Reloaded artifact {artifact_path} prediction mismatch")

        model_results[model_name] = {
            "artifact_path": str(artifact_path),
            "best_params": best_params,
            "scale_pos_weight_used": round(scale_pos_weight, 4) if model_name == "xgboost" else None,
            "class_weight_used": "balanced" if model_name == "logistic_regression" else ("balanced_subsample" if model_name == "random_forest" else None),
            "cv_pr_auc_mean": round(best_score, 6),
            "cv_trials": cv_trials,
            "validation_metrics": val_metrics,
            "top_features": top_features,
        }

    # Select best model strictly on Validation PR-AUC
    best_model_name = max(
        model_results,
        key=lambda m: model_results[m]["validation_metrics"]["pr_auc"],
    )

    test_sha_after = _sha256_file(test_path)
    if test_sha_after != test_sha_before:
        raise RuntimeError(f"Locked test.parquet modified during {horizon_days}d training")

    config_payload = {
        "horizon_days": horizon_days,
        "random_seed": RANDOM_SEED,
        "cv_strategy": f"StratifiedGroupKFold(n_splits={n_splits}, group=patient_id)",
        "primary_selection_metric": "validation.pr_auc",
        "train_examples": int(len(train_df)),
        "train_patients": int(train_df["patient_id"].nunique()),
        "train_positives": n_pos,
        "train_negatives": n_neg,
        "validation_examples": int(len(val_df)),
        "validation_patients": int(val_df["patient_id"].nunique()),
        "validation_positives": int((y_val == 1).sum()),
        "feature_count": len(MODEL_FEATURES),
        "selected_model": best_model_name,
        "test_parquet_sha256_locked": test_sha_after,
    }
    (h_models_dir / "training_config.json").write_text(
        json.dumps(config_payload, indent=2), encoding="utf-8"
    )

    from predictmed.mlops.pipeline_tracking import track_module11_training

    mlflow_summary = track_module11_training(
        horizon_days=horizon_days,
        config_payload=config_payload,
        model_results=model_results,
        selected_model=best_model_name,
        models_dir=h_models_dir,
        track_mlflow=track_mlflow,
        mlflow_tracking_uri=mlflow_tracking_uri,
        mlflow_experiment_name=mlflow_experiment_name,
    )

    return {
        "config": config_payload,
        "models": model_results,
        "selected_model_by_validation_pr_auc": best_model_name,
        "mlflow_tracking": mlflow_summary,
    }


def run_step11_2_training(
    *,
    ml_datasets_dir: Path | str = DEFAULT_ML_DATASETS_DIR,
    models_dir: Path | str = DEFAULT_MODELS_DIR,
    metrics_out_path: Path | str = DEFAULT_STEP2_METRICS_PATH,
    horizons: tuple[int, ...] = (90, 180),
    track_mlflow: bool | None = None,
    mlflow_tracking_uri: str | None = None,
) -> dict[str, Any]:
    """Run Step 11.2 training & validation selection across 90d and 180d horizons."""
    results: dict[str, Any] = {}
    for h in horizons:
        results[f"{h}d"] = train_and_validate_horizon(
            h,
            ml_datasets_dir=ml_datasets_dir,
            models_dir=models_dir,
            track_mlflow=track_mlflow,
            mlflow_tracking_uri=mlflow_tracking_uri,
        )

    out_path = Path(metrics_out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    summary = run_step11_2_training()
    for h_key, h_res in summary.items():
        print(f"=== Horizon {h_key} (Selected: {h_res['selected_model_by_validation_pr_auc']}) ===")
        for m_name, m_res in h_res["models"].items():
            vm = m_res["validation_metrics"]
            print(
                f"  {m_name:20s} | CV PR-AUC={m_res['cv_pr_auc_mean']:.4f} "
                f"| Val PR-AUC={vm['pr_auc']:.4f} ROC-AUC={vm['roc_auc']:.4f} "
                f"F1@0.5={vm['at_threshold_0_5']['f1']:.4f} Brier={vm['brier_score']:.4f} ECE={vm['ece']:.4f}"
            )

"""Exact TreeSHAP explainability adapter over frozen Module 11 pipelines (no fabricated attributions)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import xgboost as xgb

from predictmed.care_management.priority import tier_to_risk_category
from predictmed.care_management.schemas import (
    FeatureAttributionItem,
    HorizonExplainabilityEvidence,
)
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.model_registry import LoadedHorizonBundle
from predictmed.ml.prediction_schema import HorizonPredictionDetail
from predictmed.ml.training import prepare_feature_frame

FEATURE_DISPLAY_LABELS: dict[str, str] = {
    "age_years": "Age (years)",
    "latest_egfr": "Latest Observed eGFR (mL/min/1.73 m²)",
    "latest_creatinine": "Latest Serum Creatinine (mg/dL)",
    "baseline_egfr": "365d Baseline eGFR",
    "egfr_min_365d": "Minimum eGFR (365d)",
    "egfr_max_365d": "Maximum eGFR (365d)",
    "egfr_slope_per_year_365d": "Annualized eGFR Slope (365d)",
    "egfr_ols_slope_per_year_90d_3obs": "90d OLS eGFR Slope",
    "egfr_pairwise_annualized_rate": "Recent Pairwise eGFR Rate",
    "egfr_abs_change_last": "Last eGFR Absolute Change",
    "egfr_pct_change_last": "Last eGFR Percent Change",
    "egfr_count_365d": "eGFR Lab Count (365d)",
    "egfr_obs_per_year_365d": "eGFR Observation Rate / Year",
    "latest_uacr": "Latest Observed UACR (mg/g)",
    "uacr_slope_per_year_365d": "Annualized UACR Slope (365d)",
    "uacr_pct_change_last": "Last UACR Percent Change",
    "uacr_count_365d": "UACR Lab Count (365d)",
    "latest_potassium": "Latest Potassium (mmol/L)",
    "latest_sodium": "Latest Sodium (mmol/L)",
    "latest_bicarbonate": "Latest Bicarbonate (mmol/L)",
    "latest_phosphorus": "Latest Phosphorus (mg/dL)",
    "latest_calcium": "Latest Calcium (mg/dL)",
    "latest_hemoglobin": "Latest Hemoglobin (g/dL)",
    "latest_hba1c": "Latest HbA1c (%)",
    "latest_serum_albumin": "Latest Serum Albumin (g/dL)",
    "latest_systolic_bp": "Latest Systolic BP (mmHg)",
    "latest_diastolic_bp": "Latest Diastolic BP (mmHg)",
    "latest_bmi": "Latest BMI (kg/m²)",
    "aki_episodes_365d": "AKI Episodes (365d)",
    "days_since_previous_egfr": "Days Between Last Two eGFR Labs",
    "days_since_latest_egfr": "Days Since Latest eGFR",
    "has_diabetes": "Diabetes History Flag",
    "has_hypertension": "Hypertension History Flag",
    "has_heart_failure": "Heart Failure History Flag",
    "has_cvd": "Cardiovascular Disease Flag",
    "aki_history": "Prior AKI History Flag",
    "on_rasi": "Active RASi Medication Flag",
    "on_sglt2i": "Active SGLT2i Medication Flag",
    "on_insulin": "Active Insulin Flag",
    "on_esa": "Active ESA Flag",
    "ever_rasi": "Prior RASi Exposure Flag",
    "ever_sglt2i": "Prior SGLT2i Exposure Flag",
    "ever_insulin": "Prior Insulin Exposure Flag",
    "ever_esa": "Prior ESA Exposure Flag",
    "missing_uacr_365d": "UACR Missing (365d)",
    "missing_potassium_365d": "Potassium Missing (365d)",
    "missing_bicarbonate_365d": "Bicarbonate Missing (365d)",
    "missing_phosphorus_365d": "Phosphorus Missing (365d)",
    "missing_hemoglobin_365d": "Hemoglobin Missing (365d)",
    "missing_hba1c_365d": "HbA1c Missing (365d)",
    "missing_albumin_365d": "Albumin Missing (365d)",
    "sex": "Sex",
    "confirmed_ckd_stage": "Confirmed CKD Stage",
    "latest_egfr_category": "Latest eGFR Category",
    "latest_uacr_category": "Latest UACR Category",
}


def _map_transformed_to_input_feature(transformed_name: str) -> tuple[str, bool]:
    """Map sklearn ColumnTransformer output feature names back to 55 canonical inputs."""
    if transformed_name.startswith("num__missingindicator_"):
        col = transformed_name[len("num__missingindicator_") :]
        return col, True
    if transformed_name.startswith("num__"):
        return transformed_name[len("num__") :], False
    if transformed_name.startswith("bin__"):
        return transformed_name[len("bin__") :], False
    if transformed_name.startswith("cat__"):
        rest = transformed_name[len("cat__") :]
        for cat_name in (
            "confirmed_ckd_stage",
            "latest_egfr_category",
            "latest_uacr_category",
            "sex",
        ):
            if rest.startswith(f"{cat_name}_"):
                return cat_name, False
        return rest, False
    return transformed_name, False


def explain_single_horizon(
    *,
    feature_dict: dict[str, Any],
    horizon_days: int,
    detail: HorizonPredictionDetail | None,
    bundle: LoadedHorizonBundle | None,
    top_k: int = 5,
) -> HorizonExplainabilityEvidence:
    """Compute exact TreeSHAP decomposition on a frozen Module 11 pipeline without fabricating values."""
    if detail is None or bundle is None:
        return HorizonExplainabilityEvidence(
            horizon_days=horizon_days,  # type: ignore[arg-type]
            attribution_available=False,
            attribution_unavailable_reason=(
                "Prediction unavailable because baseline cohort eligibility criteria were not satisfied."
            ),
            calibration_mapping_note="No prediction or attribution generated.",
        )

    risk_cat = tier_to_risk_category(detail.operational_risk_tier)
    calib_note = (
        f"Calibrated probability ({detail.deterioration_probability * 100:.2f}%) applies frozen "
        f"{bundle.metadata.get('calibration_method', 'platt')} sigmoid scaling monotonically to the "
        "raw XGBoost log-odds margin. Feature contributions describe exact TreeSHAP decomposition of "
        "the frozen base XGBoost margin."
    )

    try:
        base_pipe = getattr(bundle.pipeline, "base_pipeline", None)
        if base_pipe is None or not hasattr(base_pipe, "named_steps"):
            raise RuntimeError("Calibrated pipeline does not expose base_pipeline steps.")

        preprocessor = base_pipe.named_steps.get("preprocessor")
        classifier = base_pipe.named_steps.get("classifier")
        if preprocessor is None or classifier is None or not hasattr(classifier, "get_booster"):
            raise RuntimeError("Estimator does not expose XGBoost TreeSHAP booster.")

        raw_df = pd.DataFrame(
            [{col: feature_dict.get(col) for col in MODEL_FEATURES}],
            columns=list(MODEL_FEATURES),
        )
        X_frame = prepare_feature_frame(raw_df)
        X_trans = preprocessor.transform(X_frame)
        out_names = list(preprocessor.get_feature_names_out())
        contribs = classifier.get_booster().predict(xgb.DMatrix(X_trans), pred_contribs=True)[0]
        if len(contribs) != len(out_names) + 1:
            raise RuntimeError("TreeSHAP vector length mismatch.")

        base_margin = round(float(contribs[-1]), 6)
        agg_value_shap: dict[str, float] = {}
        agg_missing_flag: dict[str, bool] = {}

        for t_name, c_val in zip(out_names, contribs[:-1]):
            orig_feat, is_miss_ind = _map_transformed_to_input_feature(str(t_name))
            agg_value_shap[orig_feat] = agg_value_shap.get(orig_feat, 0.0) + float(c_val)
            if is_miss_ind and feature_dict.get(orig_feat) is None:
                agg_missing_flag[orig_feat] = True

        items: list[FeatureAttributionItem] = []
        for feat_name, shap_val in agg_value_shap.items():
            rounded = round(float(shap_val), 6)
            direction = (
                "increases_raw_risk"
                if rounded > 1e-6
                else "reduces_raw_risk"
                if rounded < -1e-6
                else "neutral"
            )
            obs_val = feature_dict.get(feat_name)
            items.append(
                FeatureAttributionItem(
                    feature_name=feat_name,
                    display_label=FEATURE_DISPLAY_LABELS.get(feat_name, feat_name),
                    observed_value=obs_val,
                    missingness_flag=bool(agg_missing_flag.get(feat_name, False)),
                    log_odds_contribution=rounded,
                    direction=direction,
                )
            )

        pos_factors = sorted(
            [it for it in items if it.log_odds_contribution > 1e-6],
            key=lambda x: (-x.log_odds_contribution, x.feature_name),
        )[:top_k]
        neg_factors = sorted(
            [it for it in items if it.log_odds_contribution < -1e-6],
            key=lambda x: (x.log_odds_contribution, x.feature_name),
        )[:top_k]

        return HorizonExplainabilityEvidence(
            horizon_days=horizon_days,  # type: ignore[arg-type]
            calibrated_probability=detail.deterioration_probability,
            risk_category=risk_cat,
            operational_tier=detail.operational_risk_tier,
            screening_threshold=detail.screening_threshold,
            max_f1_threshold=detail.max_f1_threshold,
            attribution_available=True,
            attribution_method="xgboost_exact_treeshap_base_margin",
            base_margin_log_odds=base_margin,
            calibration_mapping_note=calib_note,
            top_risk_increasing_factors=pos_factors,
            top_risk_reducing_factors=neg_factors,
        )
    except Exception as exc:
        return HorizonExplainabilityEvidence(
            horizon_days=horizon_days,  # type: ignore[arg-type]
            calibrated_probability=detail.deterioration_probability,
            risk_category=risk_cat,
            operational_tier=detail.operational_risk_tier,
            screening_threshold=detail.screening_threshold,
            max_f1_threshold=detail.max_f1_threshold,
            attribution_available=False,
            attribution_unavailable_reason=(
                f"Per-feature attribution unavailable for the active estimator ({type(exc).__name__})."
            ),
            calibration_mapping_note=calib_note,
        )


def load_member_raw_features(
    *,
    features_parquet_path: Any,
    patient_id: str,
    index_datetime: Any,
) -> dict[str, Any] | None:
    """Read one non-test member's canonical baseline feature dictionary on demand."""
    df = pd.read_parquet(features_parquet_path)
    sub = df[df["split"].isin(["train", "validation"]) & (df["patient_id"] == patient_id)]
    if sub.empty:
        return None
    sub = sub.copy()
    sub["idx_dt"] = pd.to_datetime(sub["index_datetime"])
    if index_datetime is not None:
        target = pd.Timestamp(index_datetime).tz_localize(None)
        exact = sub[sub["idx_dt"] == target]
        row = exact.iloc[0] if not exact.empty else sub.sort_values("idx_dt", ascending=False).iloc[0]
    else:
        row = sub.sort_values("idx_dt", ascending=False).iloc[0]
    out: dict[str, Any] = {}
    for col in MODEL_FEATURES:
        val = row[col]
        if pd.isna(val):
            out[col] = None
        elif hasattr(val, "item"):
            out[col] = val.item()
        else:
            out[col] = val
    return out


def get_loaded_bundles_safe(
    inference_service: CkdDeteriorationInferenceService,
) -> dict[int, LoadedHorizonBundle]:
    try:
        return inference_service.registry.ensure_loaded()
    except Exception:
        return {}

"""Tests for non-test Dataset v1.1 cohort isolation and feature retrieval."""

from __future__ import annotations

import pandas as pd
import pytest

from predictmed.api.errors import PatientNotFoundError
from predictmed.ml.dataset_prep import MODEL_FEATURES
from predictmed.ml.inference import CkdDeteriorationInferenceService
from predictmed.ml.prediction_schema import PredictionRequest
from predictmed.ml.v1_1_cohort import V11FeatureStore


@pytest.fixture(scope="module")
def v11_store() -> V11FeatureStore:
    return V11FeatureStore()


def test_v11_store_excludes_test_split_and_phase3_patients(v11_store: V11FeatureStore) -> None:
    non_test_df, _, _ = v11_store._ensure_loaded()
    assert set(non_test_df["split"].unique()) <= {"train", "validation"}

    test_df = pd.read_parquet("data/processed/v1.1/ml_datasets/horizon_90d/test.parquet")
    test_only_pids = set(test_df["patient_id"].unique()) - set(non_test_df["patient_id"].unique())
    assert len(test_only_pids) > 0
    sample_test_pid = next(iter(sorted(test_only_pids)))

    with pytest.raises(PatientNotFoundError):
        v11_store.get_patient_features(sample_test_pid)

    # 20-patient Phase 3 cohort must never mix into Dataset v1.1 ML inputs
    for dev_pid in ("HP00007", "HP00029", "HP00048"):
        with pytest.raises(PatientNotFoundError):
            v11_store.get_patient_features(dev_pid)


def test_v11_eligible_and_ineligible_validation_patients_end_to_end(
    v11_store: V11FeatureStore,
) -> None:
    listing = v11_store.list_patients(limit=500)
    assert listing.total > 1000
    assert all(p.split in ("train", "validation") for p in listing.patients)

    # PAT000010 demonstrates >=90-day Confirmed CKD Stage (G3a) vs Latest eGFR Category (G3b at 34.4)
    f10 = v11_store.get_patient_features("PAT000010")
    assert f10.eligible is True
    assert f10.split == "validation"
    assert f10.confirmed_ckd_stage == "G3a"
    assert f10.latest_egfr == pytest.approx(34.4, abs=1e-6)
    assert f10.latest_egfr_category == "G3b"
    assert f10.features is not None
    assert f10.features.confirmed_ckd_stage == "G3a"
    assert f10.features.latest_egfr_category == "G3b"

    # PAT000014 validation eligible G5 example
    f14 = v11_store.get_patient_features("PAT000014")
    assert f14.eligible is True
    assert f14.split == "validation"
    assert f14.confirmed_ckd_stage is not None
    assert f14.latest_egfr is not None
    assert f14.latest_egfr_category is not None
    assert f14.features is not None
    assert list(f14.features.to_ordered_dict().keys()) == list(MODEL_FEATURES)

    pred14 = CkdDeteriorationInferenceService().predict(
        PredictionRequest(patient_ref=f14.patient_ref, features=f14.features)
    )
    assert 0.0 <= pred14.horizon_90d_probability <= 1.0
    assert 0.0 <= pred14.horizon_180d_probability <= 1.0

    # PAT000017 validation ineligible example (unconfirmed stage & ineligible horizons)
    f17 = v11_store.get_patient_features("PAT000017")
    assert f17.eligible is False
    assert f17.features is None
    assert len(f17.ineligibility_reasons) >= 1

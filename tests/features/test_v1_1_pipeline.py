"""Automated tests for Dataset v1.1 validation, units, leakage prevention, splits, and features."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

import pandas as pd
import pytest

from predictmed.data.loader import TABLE_SPECS
from predictmed.data.v1_1_validator import (
    DEFAULT_V1_1_ROOT,
    HOSPITAL_TABLES,
    INSURANCE_TABLES,
)
from predictmed.features.point_in_time import (
    PointInTimeObservation,
    filter_observations_point_in_time,
)
from predictmed.features.units import QUALITATIVE_TEST_CODES, standardize_measurement
from predictmed.features.v1_1_pipeline import (
    DEFAULT_V1_1_FEATURE_OUT_DIR,
    run_independent_v1_1_feature_pipeline,
)
from predictmed.features.validation import validate_plausible_value

V1_1_ROOT = Path(DEFAULT_V1_1_ROOT)
V1_1_FEAT_PARQUET = Path(DEFAULT_V1_1_FEATURE_OUT_DIR) / "independent_model_feature_candidates.parquet"
V1_1_VALIDATION_JSON = Path("docs/v1_1_validation_results.json")


def test_v1_1_unit_standardization_supports_all_43_codes():
    expected_numeric = {
        "CREAT": ("mg/dL", 1.5),
        "EGFR": ("mL/min/1.73 m2", 52.0),
        "BUN": ("mg/dL", 18.0),
        "UREA": ("mg/dL", 38.5),
        "UACR": ("mg/g", 45.0),
        "UALB": ("mg/L", 18.0),
        "UCREAT": ("mg/dL", 90.0),
        "UPROT": ("mg/dL", 12.0),
        "UPCR": ("mg/g", 120.0),
        "URINE_RBC": ("/HPF", 2.0),
        "URINE_WBC": ("/HPF", 3.0),
        "NA": ("mmol/L", 139.0),
        "K": ("mmol/L", 4.6),
        "CL": ("mmol/L", 102.0),
        "HCO3": ("mmol/L", 24.0),
        "CA": ("mg/dL", 9.2),
        "PHOS": ("mg/dL", 4.1),
        "MG": ("mg/dL", 2.0),
        "ALB": ("g/dL", 4.1),
        "URIC": ("mg/dL", 6.2),
        "FBG": ("mg/dL", 105.0),
        "RBG": ("mg/dL", 130.0),
        "PPBG": ("mg/dL", 145.0),
        "HBA1C": ("%", 6.8),
        "EAG": ("mg/dL", 148.0),
        "HB": ("g/dL", 12.4),
        "HCT": ("%", 38.0),
        "RBC": ("million/uL", 4.3),
        "WBC": ("10^3/uL", 6.5),
        "PLT": ("10^3/uL", 220.0),
        "MCV": ("fL", 88.0),
        "MCH": ("pg", 29.0),
        "MCHC": ("g/dL", 33.2),
        "FERRITIN": ("ng/mL", 120.0),
        "IRON": ("ug/dL", 85.0),
        "TIBC": ("ug/dL", 310.0),
        "TSAT": ("%", 27.4),
        "PTH": ("pg/mL", 58.0),
        "VITD": ("ng/mL", 31.0),
    }
    for code, (canon_unit, val) in expected_numeric.items():
        res = standardize_measurement(code, val, canon_unit)
        assert res.standardized_unit == canon_unit
        assert res.standardized_value == pytest.approx(val)
        assert validate_plausible_value(code, res.standardized_value).is_valid

    # Cross-unit conversion spot checks
    hb_gl = standardize_measurement("HB", 124.0, "g/L")
    assert hb_gl.standardized_unit == "g/dL"
    assert hb_gl.standardized_value == pytest.approx(12.4)

    vitd_nmol = standardize_measurement("VITD", 100.0, "nmol/L")
    assert vitd_nmol.standardized_unit == "ng/mL"
    assert vitd_nmol.standardized_value == pytest.approx(40.06)

    for qual_code in ("URINE_PRO", "URINE_GLU", "URINE_BLOOD", "URINE_CAST"):
        assert qual_code in QUALITATIVE_TEST_CODES
        q_res = standardize_measurement(qual_code, None, None)
        assert q_res.conversion_status == "qualitative_unconverted"
        assert q_res.standardized_value is None


def test_v1_1_canonical_schemas_and_patient_splits_verified():
    if not V1_1_ROOT.exists():
        pytest.skip("Extracted v1.1 dataset directory not present")

    for t in HOSPITAL_TABLES:
        path = V1_1_ROOT / "Hospital" / f"{t}.csv"
        assert path.exists(), f"Missing {path}"
        cols = list(pd.read_csv(path, nrows=0).columns)
        assert cols == list(TABLE_SPECS[t].required_columns)

    for t in INSURANCE_TABLES:
        path = V1_1_ROOT / "Insurance" / f"{t}.csv"
        assert path.exists(), f"Missing {path}"
        cols = list(pd.read_csv(path, nrows=0).columns)
        assert cols == list(TABLE_SPECS[t].required_columns)

    splits = pd.read_csv(V1_1_ROOT / "ML_Dataset" / "patient_split_assignments.csv")
    assert len(splits) == 10_000
    assert splits["patient_id"].nunique() == 10_000
    counts = splits["split"].value_counts().to_dict()
    assert counts == {"train": 7000, "validation": 1500, "test": 1500}

    # Verify zero overlap across patient partitions
    train_p = set(splits[splits["split"] == "train"]["patient_id"])
    val_p = set(splits[splits["split"] == "validation"]["patient_id"])
    test_p = set(splits[splits["split"] == "test"]["patient_id"])
    assert len(train_p & val_p) == 0
    assert len(train_p & test_p) == 0
    assert len(val_p & test_p) == 0


def test_v1_1_point_in_time_delayed_report_and_status_leakage_isolation(tmp_path: Path):
    """Prove delayed reports, future diagnoses, and future prescriptions do not leak to t0."""
    t0 = datetime(2023, 6, 15, 12, 0, 0)
    obs_list = [
        PointInTimeObservation(
            record_id="RES1",
            patient_id="PAT_TEST",
            test_code="EGFR",
            collection_datetime=datetime(2023, 3, 1, 9, 0, 0),
            report_datetime=datetime(2023, 3, 1, 14, 0, 0),
            standardized_value=62.0,
            standardized_unit="mL/min/1.73 m2",
        ),
        # Delayed report: collected BEFORE t0, reported AFTER t0 -> MUST BE EXCLUDED
        PointInTimeObservation(
            record_id="RES_DELAYED",
            patient_id="PAT_TEST",
            test_code="EGFR",
            collection_datetime=datetime(2023, 6, 15, 10, 0, 0),
            report_datetime=datetime(2023, 6, 15, 16, 0, 0),
            standardized_value=28.0,
            standardized_unit="mL/min/1.73 m2",
        ),
        # Future collection: collected AFTER t0 -> MUST BE EXCLUDED
        PointInTimeObservation(
            record_id="RES_FUTURE",
            patient_id="PAT_TEST",
            test_code="EGFR",
            collection_datetime=datetime(2023, 7, 1, 9, 0, 0),
            report_datetime=datetime(2023, 7, 1, 14, 0, 0),
            standardized_value=19.0,
            standardized_unit="mL/min/1.73 m2",
        ),
    ]
    filtered = filter_observations_point_in_time(obs_list, index_date=t0, lookback_days=365)
    assert [o.record_id for o in filtered.eligible_observations] == ["RES1"]
    assert filtered.excluded_delayed_report_count == 1
    assert filtered.excluded_future_collection_count == 1

    # Mini synthetic canonical dataset proving diagnosis_status/medication_status do not leak
    root = tmp_path / "v1_1_mini"
    (root / "Hospital").mkdir(parents=True)
    (root / "ML_Dataset").mkdir(parents=True)

    pd.DataFrame(
        [
            {
                "patient_id": "PAT900001",
                "insurance_member_id": "INM90000001",
                "patient_name": "Synth Test",
                "date_of_birth": "1965-01-10",
                "gender": "Male",
                "phone_number": "000",
                "address": "None",
                "blood_group": "O+",
                "registration_date": "2021-01-01",
                "insurance_provider": "Mock",
                "policy_number": "P1",
            }
        ]
    ).to_csv(root / "Hospital" / "patients.csv", index=False)
    pd.DataFrame(
        [
            {"encounter_id": "E1", "patient_id": "PAT900001", "encounter_date": "2022-01-10", "encounter_type": "Outpatient"},
            {"encounter_id": "E2", "patient_id": "PAT900001", "encounter_date": "2022-06-10", "encounter_type": "Outpatient"},
            {"encounter_id": "E3", "patient_id": "PAT900001", "encounter_date": "2023-06-10", "encounter_type": "Outpatient"},
        ]
    ).to_csv(root / "Hospital" / "encounters.csv", index=False)
    pd.DataFrame(
        [
            # Stage G3a diagnosed before t0, marked superseded LATER in 2023 -> MUST still be G3a at t0!
            {"diagnosis_id": "D1", "patient_id": "PAT900001", "encounter_id": "E1", "diagnosis_code": "N18.31", "diagnosis_status": "superseded", "diagnosis_date": "2022-01-10", "ckd_stage": "G3a", "notes": ""},
            # Future dialysis diagnosis AFTER t0 -> MUST NOT affect t0 features
            {"diagnosis_id": "D2", "patient_id": "PAT900001", "encounter_id": "E3", "diagnosis_code": "N18.6", "diagnosis_status": "active", "diagnosis_date": "2023-06-10", "ckd_stage": "G5", "notes": ""},
        ]
    ).to_csv(root / "Hospital" / "diagnoses.csv", index=False)
    pd.DataFrame(
        [
            # Prescription started before t0 covering 90d, marked "Completed" later in 2023 -> still active at t0=2022-07-01!
            {"prescription_id": "RX1", "patient_id": "PAT900001", "encounter_id": "E2", "prescription_date": "2022-06-10", "medication_name": "Losartan", "duration": "90 days"},
            # Future prescription -> MUST NOT appear at t0=2022-07-01
            {"prescription_id": "RX2", "patient_id": "PAT900001", "encounter_id": "E3", "medication_name": "Dapagliflozin", "prescription_date": "2023-06-10", "duration": "90 days"},
        ]
    ).to_csv(root / "Hospital" / "prescriptions.csv", index=False)
    pd.DataFrame(
        [
            {"vital_id": "V1", "patient_id": "PAT900001", "encounter_id": "E2", "measured_at": "2022-06-10 09:00:00", "systolic_bp": 128, "diastolic_bp": 78, "heart_rate": 72, "respiratory_rate": 16, "temperature": 36.8, "spo2": 98, "height_cm": 172, "weight_kg": 74, "bmi": 25.0},
        ]
    ).to_csv(root / "Hospital" / "vitals.csv", index=False)
    pd.DataFrame(
        [
            {"lab_report_id": "LR1", "patient_id": "PAT900001", "encounter_id": "E1", "collection_datetime": "2022-01-10 08:00:00", "report_datetime": "2022-01-10 12:00:00"},
            {"lab_report_id": "LR2", "patient_id": "PAT900001", "encounter_id": "E2", "collection_datetime": "2022-06-10 08:00:00", "report_datetime": "2022-07-05 12:00:00"},
        ]
    ).to_csv(root / "Hospital" / "lab_reports.csv", index=False)
    pd.DataFrame(
        [
            {"result_id": "R1", "lab_report_id": "LR1", "test_code": "EGFR", "result_value": 52.0, "unit": "mL/min/1.73m2"},
            # Report datetime 2022-07-05 > t0 (2022-07-01) -> MUST BE EXCLUDED
            {"result_id": "R2", "lab_report_id": "LR2", "test_code": "EGFR", "result_value": 31.0, "unit": "mL/min/1.73m2"},
        ]
    ).to_csv(root / "Hospital" / "lab_results.csv", index=False)
    pd.DataFrame(
        [
            {"example_id": "PAT900001-E01", "patient_id": "PAT900001", "index_datetime": "2022-07-01 12:00:00", "lookback_start_date": "2021-07-01", "split": "train", "baseline_egfr": 52.0, "eligible_90d": True, "label_90d": 0, "eligible_180d": True, "label_180d": 0},
        ]
    ).to_csv(root / "ML_Dataset" / "prediction_examples.csv", index=False)
    pd.DataFrame(
        [
            {"example_id": "PAT900001-E01", "patient_id": "PAT900001", "index_datetime": "2022-07-01 12:00:00", "latest_source_report_datetime": "2022-01-10 12:00:00"},
        ]
    ).to_csv(root / "ML_Dataset" / "model_feature_candidates.csv", index=False)

    out_dir = tmp_path / "out_mini"
    run_independent_v1_1_feature_pipeline(
        dataset_root=root,
        out_dir=out_dir,
        write_iceberg_jsonl=True,
    )
    mini_df = pd.read_parquet(out_dir / "independent_model_feature_candidates.parquet")
    row = mini_df.iloc[0]
    assert row["latest_egfr"] == pytest.approx(52.0)
    assert row["confirmed_ckd_stage"] == "G3a"
    assert row["dialysis_status"] == 0
    assert row["on_rasi"] == 1
    assert row["on_sglt2i"] == 0


def test_v1_1_validation_json_and_independent_feature_outputs_if_present():
    if V1_1_VALIDATION_JSON.exists():
        report = json.loads(V1_1_VALIDATION_JSON.read_text(encoding="utf-8"))
        assert report["summary"]["failed"] == 0
        assert report["summary"]["flagged"] == 0
        assert report["ml_summary"]["horizon_90d"]["positive"] >= 1000
        assert report["ml_summary"]["split_patient_counts"] == {
            "train": 7000,
            "validation": 1500,
            "test": 1500,
        }

    if V1_1_FEAT_PARQUET.exists():
        df = pd.read_parquet(V1_1_FEAT_PARQUET)
        assert len(df) == 49_843
        assert (df["latest_source_report_datetime"] <= df["index_datetime"]).all()
        for forbidden in ("patient_name", "phone_number", "address", "insurance_member_id", "outcome_type", "supporting_evidence"):
            assert forbidden not in df.columns

"""Tests for the read-only PredictMed CSV data loader (Phase 3)."""

from __future__ import annotations

import csv
import shutil

import pandas as pd
import pytest

from predictmed.data.loader import (
    DEFAULT_DATASET_DIR,
    TABLE_SPECS,
    DatasetLoadError,
    load_csv_table,
    load_predictmed_dataset,
)


def test_all_10_csv_files_load_with_exact_counts():
    dataset = load_predictmed_dataset(DEFAULT_DATASET_DIR)

    expected_counts = {
        "patients": 20,
        "encounters": 156,
        "diagnoses": 64,
        "vitals": 156,
        "lab_reports": 284,
        "lab_results": 2294,
        "prescriptions": 412,
        "insurance_members": 15,
        "insurance_policies": 49,
        "insurance_claims": 16,
    }
    assert set(dataset.tables.keys()) == set(expected_counts.keys())
    for table_name, expected_rows in expected_counts.items():
        assert len(dataset.tables[table_name]) == expected_rows
    assert dataset.date_issues == []


def test_literal_na_sodium_test_code_is_preserved():
    dataset = load_predictmed_dataset(DEFAULT_DATASET_DIR)
    lab_results = dataset.lab_results

    sodium_rows = lab_results[lab_results["test_code"] == "NA"]
    assert len(sodium_rows) == 127
    assert (sodium_rows["test_name"] == "Sodium").all()
    assert int(lab_results["test_code"].isna().sum()) == 0


def test_leading_zero_phone_numbers_remain_strings():
    dataset = load_predictmed_dataset(DEFAULT_DATASET_DIR)

    patient_phones = dataset.patients["phone_number"]
    member_phones = dataset.insurance_members["phone_number"]
    assert len(patient_phones) == 20
    assert all(isinstance(v, str) and v.startswith("0") and len(v) == 10 for v in patient_phones)
    assert len(member_phones) == 15
    assert all(isinstance(v, str) and v.startswith("0") and len(v) == 10 for v in member_phones)


def test_missing_file_and_missing_column_errors(tmp_path):
    with pytest.raises(DatasetLoadError, match="Missing required dataset file"):
        load_csv_table(tmp_path / "patients.csv", TABLE_SPECS["patients"])

    bad_csv = tmp_path / "patients.csv"
    bad_csv.write_text("patient_id,patient_name\nHP00007,Test\n", encoding="utf-8")
    with pytest.raises(DatasetLoadError, match="missing required columns"):
        load_csv_table(bad_csv, TABLE_SPECS["patients"])


def test_invalid_date_is_reported_without_discarding_row(tmp_path):
    shutil.copytree(DEFAULT_DATASET_DIR, tmp_path / "data")
    patients_csv = tmp_path / "data" / "patients.csv"
    with patients_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)
    rows[0]["registration_date"] = "not-a-valid-date"
    with patients_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    dataset = load_predictmed_dataset(tmp_path / "data")
    assert len(dataset.patients) == 20
    assert len(dataset.date_issues) == 1
    issue = dataset.date_issues[0]
    assert issue.table_name == "patients"
    assert issue.column_name == "registration_date"
    assert issue.raw_value == "not-a-valid-date"
    assert pd.isna(dataset.parsed_dates["patients"]["registration_date"][0])

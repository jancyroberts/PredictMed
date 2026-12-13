"""Shared mocked lakehouse fixtures for FastAPI Stage 2 unit tests."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from predictmed.api.app import create_app
from predictmed.api.config import ApiSettings
from predictmed.api.errors import LakehouseUnavailableError


class FakeLakehouseRepository:
    """In-memory read-only test double matching PyIceberg row dictionaries."""

    namespace = "predictmed"

    def __init__(self) -> None:
        now = datetime(2026, 12, 8, 12, 0, 0)
        self._patients: dict[str, dict[str, Any]] = {
            "HP00037": {
                "patient_id": "HP00037",
                "insurance_member_id": "INS00037",
                "patient_name": "Kumar Balaji",
                "date_of_birth": date(1972, 4, 15),
                "gender": "M",
                "phone_number": "0000698120",
                "address": "12 Gandhi Road, Chennai",
                "blood_group": "O+",
                "registration_date": date(2023, 1, 10),
                "insurance_provider": "CareHealth India",
                "policy_number": "POL-3701",
                "clinical_event_count": 3,
                "insurance_event_count": 2,
                "undated_event_count": 0,
                "first_event_date": datetime(2024, 1, 10, 9, 0, 0),
                "last_event_date": datetime(2024, 3, 5, 11, 30, 0),
                "data_quality_warnings": [
                    "Preserved 1 qualitative laboratory result(s) without numeric values."
                ],
                "source_traceability_json": '{"encounters": ["ENC001"], "lab_reports": ["LABR001"]}',
                "source_file": "patients.csv",
                "source_row_number": 11,
                "updated_at": now,
            },
            "HP00048": {
                "patient_id": "HP00048",
                "insurance_member_id": None,
                "patient_name": "Meera Nair",
                "date_of_birth": date(1980, 9, 2),
                "gender": "F",
                "phone_number": "0000650947",
                "address": "44 Lake View, Kochi",
                "blood_group": None,
                "registration_date": date(2023, 6, 1),
                "insurance_provider": None,
                "policy_number": None,
                "clinical_event_count": 2,
                "insurance_event_count": 0,
                "undated_event_count": 1,
                "first_event_date": datetime(2024, 2, 1, 8, 15, 0),
                "last_event_date": datetime(2024, 2, 1, 8, 15, 0),
                "data_quality_warnings": [
                    "Patient has no linked insurance_member_id.",
                    "No diagnosis records present for this patient.",
                    "No prescription records present for this patient.",
                ],
                "source_traceability_json": '{"encounters": ["ENC048"]}',
                "source_file": "patients.csv",
                "source_row_number": 19,
                "updated_at": now,
            },
        }

        self._clinical: dict[str, list[dict[str, Any]]] = {
            "HP00037": [
                {
                    "event_id": "enc:ENC001",
                    "patient_id": "HP00037",
                    "event_type": "clinical",
                    "event_category": "Encounter",
                    "event_date": datetime(2024, 1, 10, 9, 0, 0),
                    "event_date_raw": "2024-01-10 09:00:00",
                    "date_precision": "datetime",
                    "source_table": "encounters",
                    "source_record_id": "ENC001",
                    "source_file": "encounters.csv",
                    "source_row_number": 10,
                    "encounter_id": "ENC001",
                    "title": "Outpatient Nephrology Visit",
                    "description": "Routine CKD follow-up",
                    "structured_data_json": '{"encounter_type": "Outpatient"}',
                    "original_values_json": '{"encounter_date": "2024-01-10 09:00:00"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "event_id": "diag:D001",
                    "patient_id": "HP00037",
                    "event_type": "clinical",
                    "event_category": "Diagnosis",
                    "event_date": datetime(2024, 2, 15, 10, 0, 0),
                    "event_date_raw": "2024-02-15 10:00:00",
                    "date_precision": "datetime",
                    "source_table": "diagnoses",
                    "source_record_id": "D001",
                    "source_file": "diagnoses.csv",
                    "source_row_number": 4,
                    "encounter_id": "ENC001",
                    "title": "CKD Stage 3",
                    "description": "Confirmed diagnosis",
                    "structured_data_json": '{"diagnosis_status": "Confirmed"}',
                    "original_values_json": '{"diagnosis_date": "2024-02-15 10:00:00"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "event_id": "labr:LABR001",
                    "patient_id": "HP00037",
                    "event_type": "clinical",
                    "event_category": "Laboratory Report",
                    "event_date": datetime(2024, 3, 5, 11, 30, 0),
                    "event_date_raw": "2024-03-05 11:30:00",
                    "date_precision": "datetime",
                    "source_table": "lab_reports",
                    "source_record_id": "LABR001",
                    "source_file": "lab_reports.csv",
                    "source_row_number": 22,
                    "encounter_id": None,
                    "title": "Standalone Renal Panel",
                    "description": "Direct outpatient lab order",
                    "structured_data_json": '{"panel_name": "Renal Function"}',
                    "original_values_json": '{"collection_datetime": "2024-03-05 11:30:00"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
            ],
            "HP00048": [
                {
                    "event_id": "enc:ENC048",
                    "patient_id": "HP00048",
                    "event_type": "clinical",
                    "event_category": "Encounter",
                    "event_date": datetime(2024, 2, 1, 8, 15, 0),
                    "event_date_raw": "2024-02-01 08:15:00",
                    "date_precision": "datetime",
                    "source_table": "encounters",
                    "source_record_id": "ENC048",
                    "source_file": "encounters.csv",
                    "source_row_number": 30,
                    "encounter_id": "ENC048",
                    "title": "General Consultation",
                    "description": "No diagnosis or medication issued",
                    "structured_data_json": '{"encounter_type": "Outpatient"}',
                    "original_values_json": '{"encounter_date": "2024-02-01 08:15:00"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "event_id": "labr:LABR048_UNDATED",
                    "patient_id": "HP00048",
                    "event_type": "clinical",
                    "event_category": "Laboratory Report",
                    "event_date": None,
                    "event_date_raw": None,
                    "date_precision": "missing",
                    "source_table": "lab_reports",
                    "source_record_id": "LABR048_UNDATED",
                    "source_file": "lab_reports.csv",
                    "source_row_number": 51,
                    "encounter_id": None,
                    "title": "Standalone Lab Report (Undated)",
                    "description": "Date missing in source",
                    "structured_data_json": "{}",
                    "original_values_json": '{"collection_datetime": null}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
            ],
        }

        self._kidney: dict[str, list[dict[str, Any]]] = {
            "HP00037": [
                {
                    "result_id": "LR001",
                    "event_id": "labres:LR001",
                    "patient_id": "HP00037",
                    "lab_report_id": "LABR001",
                    "encounter_id": None,
                    "observed_at": datetime(2024, 1, 10, 9, 30, 0),
                    "observed_at_raw": "2024-01-10 09:30:00",
                    "test_code": "NA",
                    "test_name": "Serum Sodium",
                    "result_value": 138.0,
                    "result_text": None,
                    "unit": "mmol/L",
                    "unit_normalized": "mmol/l",
                    "reference_range": "135-145",
                    "result_flag": "Normal",
                    "test_method": "ISE",
                    "source_table": "lab_results",
                    "source_file": "lab_results.csv",
                    "source_row_number": 100,
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "result_id": "LR002",
                    "event_id": "labres:LR002",
                    "patient_id": "HP00037",
                    "lab_report_id": "LABR001",
                    "encounter_id": None,
                    "observed_at": datetime(2024, 2, 15, 10, 30, 0),
                    "observed_at_raw": "2024-02-15 10:30:00",
                    "test_code": "UPROT_DS",
                    "test_name": "Urine Protein Dipstick",
                    "result_value": None,
                    "result_text": "1+",
                    "unit": None,
                    "unit_normalized": None,
                    "reference_range": None,
                    "result_flag": None,
                    "test_method": "Dipstick",
                    "source_table": "lab_results",
                    "source_file": "lab_results.csv",
                    "source_row_number": 101,
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "result_id": "LR003",
                    "event_id": "labres:LR003",
                    "patient_id": "HP00037",
                    "lab_report_id": "LABR001",
                    "encounter_id": None,
                    "observed_at": datetime(2024, 3, 5, 11, 30, 0),
                    "observed_at_raw": "2024-03-05 11:30:00",
                    "test_code": "EGFR",
                    "test_name": "Estimated GFR",
                    "result_value": 52.4,
                    "result_text": None,
                    "unit": "mL/min/1.73 m2",
                    "unit_normalized": "ml/min/1.73 m2",
                    "reference_range": ">=60",
                    "result_flag": "Low",
                    "test_method": "CKD-EPI",
                    "source_table": "lab_results",
                    "source_file": "lab_results.csv",
                    "source_row_number": 102,
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
            ],
            "HP00048": [],
        }

        self._insurance: dict[str, list[dict[str, Any]]] = {
            "HP00037": [
                {
                    "event_id": "insm:INS00037",
                    "patient_id": "HP00037",
                    "event_type": "insurance",
                    "event_category": "Insurance Membership",
                    "event_date": datetime(2023, 1, 10, 0, 0, 0),
                    "event_date_raw": "2023-01-10",
                    "date_precision": "date",
                    "source_table": "insurance_members",
                    "source_record_id": "INS00037",
                    "source_file": "insurance_members.csv",
                    "source_row_number": 5,
                    "encounter_id": None,
                    "insurance_member_id": "INS00037",
                    "policy_id": None,
                    "claim_id": None,
                    "claim_status": None,
                    "currency": None,
                    "bill_amount": None,
                    "approved_amount": None,
                    "rejected_amount": None,
                    "title": "Insurance Enrollment",
                    "description": "Enrolled with CareHealth India",
                    "structured_data_json": '{"provider": "CareHealth India"}',
                    "original_values_json": '{"enrollment_date": "2023-01-10"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
                {
                    "event_id": "insc:CLM3701",
                    "patient_id": "HP00037",
                    "event_type": "insurance",
                    "event_category": "Claim",
                    "event_date": datetime(2024, 3, 10, 0, 0, 0),
                    "event_date_raw": "2024-03-10",
                    "date_precision": "date",
                    "source_table": "insurance_claims",
                    "source_record_id": "CLM3701",
                    "source_file": "insurance_claims.csv",
                    "source_row_number": 12,
                    "encounter_id": None,
                    "insurance_member_id": "INS00037",
                    "policy_id": "POL-3701",
                    "claim_id": "CLM3701",
                    "claim_status": "Approved",
                    "currency": "INR",
                    "bill_amount": Decimal("8300.00"),
                    "approved_amount": Decimal("7500.50"),
                    "rejected_amount": Decimal("799.50"),
                    "title": "Claim CLM3701",
                    "description": "Outpatient reimbursement",
                    "structured_data_json": '{"claim_status": "Approved"}',
                    "original_values_json": '{"bill_amount": "8300.00"}',
                    "ingestion_source": "phase3_batch",
                    "ingested_at": now,
                },
            ],
            "HP00048": [],
        }

    def check_health(self) -> tuple[bool, list[str]]:
        return True, [
            "clinical_events",
            "insurance_events",
            "kidney_observations",
            "patient_timeline",
        ]

    def list_patients(self) -> list[dict[str, Any]]:
        return [self._patients[k] for k in sorted(self._patients)]

    def get_patient(self, patient_id: str) -> dict[str, Any] | None:
        return self._patients.get(patient_id)

    def get_clinical_events(self, patient_id: str) -> list[dict[str, Any]]:
        return list(self._clinical.get(patient_id, []))

    def get_kidney_observations(self, patient_id: str) -> list[dict[str, Any]]:
        return list(self._kidney.get(patient_id, []))

    def get_insurance_events(self, patient_id: str) -> list[dict[str, Any]]:
        return list(self._insurance.get(patient_id, []))


class FailingLakehouseRepository:
    """Test double simulating unreachable Iceberg REST catalog or MinIO."""

    namespace = "predictmed"

    def check_health(self) -> tuple[bool, list[str]]:
        return False, []

    def list_patients(self) -> list[dict[str, Any]]:
        raise LakehouseUnavailableError()

    def get_patient(self, patient_id: str) -> dict[str, Any] | None:
        raise LakehouseUnavailableError()

    def get_clinical_events(self, patient_id: str) -> list[dict[str, Any]]:
        raise LakehouseUnavailableError()

    def get_kidney_observations(self, patient_id: str) -> list[dict[str, Any]]:
        raise LakehouseUnavailableError()

    def get_insurance_events(self, patient_id: str) -> list[dict[str, Any]]:
        raise LakehouseUnavailableError()


@pytest.fixture
def fake_repo() -> FakeLakehouseRepository:
    return FakeLakehouseRepository()


@pytest.fixture
def client(fake_repo: FakeLakehouseRepository) -> TestClient:
    settings = ApiSettings(
        s3_access_key="dummy-test-key",  # type: ignore[arg-type]
        s3_secret_key="dummy-test-secret",  # type: ignore[arg-type]
    )
    app = create_app(settings=settings, repository=fake_repo)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def failing_client() -> TestClient:
    settings = ApiSettings(
        s3_access_key="SUPER_SECRET_USER",  # type: ignore[arg-type]
        s3_secret_key="SUPER_SECRET_PASS",  # type: ignore[arg-type]
    )
    app = create_app(settings=settings, repository=FailingLakehouseRepository())
    with TestClient(app) as test_client:
        yield test_client

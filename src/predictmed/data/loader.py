"""Safe, read-only CSV loading for the PredictMed 10-table dataset."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import pandas as pd


DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "raw"
    / "PredictMed_Initial_Development_Dataset"
    / "data"
)


class DatasetLoadError(RuntimeError):
    """Raised when required dataset files or columns are missing or unreadable."""


@dataclass(frozen=True)
class TableSpec:
    """Expected file, key, columns, and date fields for one dataset table."""

    name: str
    filename: str
    primary_key: str
    required_columns: tuple[str, ...]
    date_columns: dict[str, Literal["date", "datetime"]]


@dataclass(frozen=True)
class DateValidationIssue:
    """Non-destructive record of an invalid or unparseable source date value."""

    table_name: str
    row_index: int
    record_id: str | None
    column_name: str
    raw_value: str
    reason: str


TABLE_SPECS: dict[str, TableSpec] = {
    "patients": TableSpec(
        name="patients",
        filename="patients.csv",
        primary_key="patient_id",
        required_columns=(
            "patient_id",
            "insurance_member_id",
            "patient_name",
            "date_of_birth",
            "gender",
            "phone_number",
            "address",
            "blood_group",
            "registration_date",
            "insurance_provider",
            "policy_number",
        ),
        date_columns={
            "date_of_birth": "date",
            "registration_date": "date",
        },
    ),
    "encounters": TableSpec(
        name="encounters",
        filename="encounters.csv",
        primary_key="encounter_id",
        required_columns=(
            "encounter_id",
            "patient_id",
            "encounter_date",
            "encounter_type",
            "department",
            "doctor_id",
            "visit_reason",
            "clinical_notes",
            "discharge_date",
        ),
        date_columns={
            "encounter_date": "datetime",
            "discharge_date": "datetime",
        },
    ),
    "diagnoses": TableSpec(
        name="diagnoses",
        filename="diagnoses.csv",
        primary_key="diagnosis_id",
        required_columns=(
            "diagnosis_id",
            "patient_id",
            "encounter_id",
            "diagnosis_code",
            "diagnosis_name",
            "diagnosis_status",
            "diagnosis_date",
            "ckd_stage",
            "diabetes_type",
            "source_type",
            "notes",
        ),
        date_columns={"diagnosis_date": "date"},
    ),
    "vitals": TableSpec(
        name="vitals",
        filename="vitals.csv",
        primary_key="vital_id",
        required_columns=(
            "vital_id",
            "patient_id",
            "encounter_id",
            "measured_at",
            "systolic_bp",
            "diastolic_bp",
            "heart_rate",
            "respiratory_rate",
            "temperature",
            "spo2",
            "height_cm",
            "weight_kg",
            "bmi",
        ),
        date_columns={"measured_at": "datetime"},
    ),
    "lab_reports": TableSpec(
        name="lab_reports",
        filename="lab_reports.csv",
        primary_key="lab_report_id",
        required_columns=(
            "lab_report_id",
            "patient_id",
            "encounter_id",
            "lab_order_id",
            "sample_id",
            "laboratory_name",
            "referring_doctor",
            "specimen_type",
            "collection_datetime",
            "received_datetime",
            "report_datetime",
            "report_status",
        ),
        date_columns={
            "collection_datetime": "datetime",
            "received_datetime": "datetime",
            "report_datetime": "datetime",
        },
    ),
    "lab_results": TableSpec(
        name="lab_results",
        filename="lab_results.csv",
        primary_key="result_id",
        required_columns=(
            "result_id",
            "lab_report_id",
            "test_code",
            "test_name",
            "result_value",
            "result_text",
            "unit",
            "reference_range",
            "result_flag",
            "test_method",
        ),
        date_columns={},
    ),
    "prescriptions": TableSpec(
        name="prescriptions",
        filename="prescriptions.csv",
        primary_key="prescription_id",
        required_columns=(
            "prescription_id",
            "patient_id",
            "encounter_id",
            "prescription_date",
            "doctor_id",
            "medication_name",
            "dosage",
            "frequency",
            "route",
            "duration",
            "medication_status",
        ),
        date_columns={"prescription_date": "date"},
    ),
    "insurance_members": TableSpec(
        name="insurance_members",
        filename="insurance_members.csv",
        primary_key="insurance_member_id",
        required_columns=(
            "insurance_member_id",
            "customer_name",
            "date_of_birth",
            "gender",
            "phone_number",
            "enrollment_date",
            "pre_existing_disease_disclosure",
        ),
        date_columns={
            "date_of_birth": "date",
            "enrollment_date": "date",
        },
    ),
    "insurance_policies": TableSpec(
        name="insurance_policies",
        filename="insurance_policies.csv",
        primary_key="policy_id",
        required_columns=(
            "policy_id",
            "insurance_member_id",
            "policy_type",
            "policy_start_date",
            "policy_end_date",
            "sum_insured",
            "premium_amount",
            "policy_status",
        ),
        date_columns={
            "policy_start_date": "date",
            "policy_end_date": "date",
        },
    ),
    "insurance_claims": TableSpec(
        name="insurance_claims",
        filename="insurance_claims.csv",
        primary_key="claim_id",
        required_columns=(
            "claim_id",
            "insurance_member_id",
            "policy_id",
            "claim_submission_date",
            "hospital_name",
            "hospital_id",
            "admission_date",
            "discharge_date",
            "claim_type",
            "diagnosis_code",
            "diagnosis_description",
            "procedure_code",
            "treatment_description",
            "bill_amount",
            "approved_amount",
            "rejected_amount",
            "claim_status",
            "settlement_date",
            "supporting_document_reference",
        ),
        date_columns={
            "claim_submission_date": "date",
            "admission_date": "date",
            "discharge_date": "date",
            "settlement_date": "date",
        },
    ),
}


@dataclass
class DatasetBundle:
    """In-memory, read-only representation of all 10 PredictMed tables."""

    source_dir: Path
    tables: dict[str, pd.DataFrame]
    parsed_dates: dict[str, dict[str, list[date | datetime | None]]]
    date_issues: list[DateValidationIssue] = field(default_factory=list)

    @property
    def patients(self) -> pd.DataFrame:
        return self.tables["patients"]

    @property
    def encounters(self) -> pd.DataFrame:
        return self.tables["encounters"]

    @property
    def diagnoses(self) -> pd.DataFrame:
        return self.tables["diagnoses"]

    @property
    def vitals(self) -> pd.DataFrame:
        return self.tables["vitals"]

    @property
    def lab_reports(self) -> pd.DataFrame:
        return self.tables["lab_reports"]

    @property
    def lab_results(self) -> pd.DataFrame:
        return self.tables["lab_results"]

    @property
    def prescriptions(self) -> pd.DataFrame:
        return self.tables["prescriptions"]

    @property
    def insurance_members(self) -> pd.DataFrame:
        return self.tables["insurance_members"]

    @property
    def insurance_policies(self) -> pd.DataFrame:
        return self.tables["insurance_policies"]

    @property
    def insurance_claims(self) -> pd.DataFrame:
        return self.tables["insurance_claims"]


def _parse_single_temporal(
    raw_value: str | float | None,
    precision: Literal["date", "datetime"],
) -> tuple[date | datetime | None, str | None]:
    """Parse an ISO date or datetime string without inventing missing timezones."""
    if raw_value is None or pd.isna(raw_value):
        return None, None

    text = str(raw_value).strip()
    if not text:
        return None, None

    if precision == "date":
        try:
            return date.fromisoformat(text), None
        except ValueError:
            try:
                ts = pd.to_datetime(text, errors="raise")
                return ts.date(), None
            except Exception as exc:
                return None, f"Invalid date value {text!r}: {exc}"

    try:
        dt = datetime.fromisoformat(text)
        return dt, None
    except ValueError:
        try:
            ts = pd.to_datetime(text, errors="raise")
            return ts.to_pydatetime(), None
        except Exception as exc:
            return None, f"Invalid datetime value {text!r}: {exc}"


def load_csv_table(
    csv_path: str | Path,
    spec: TableSpec,
) -> tuple[pd.DataFrame, dict[str, list[date | datetime | None]], list[DateValidationIssue]]:
    """Load one CSV table preserving strings, literal 'NA', and missing values."""
    path = Path(csv_path)
    if not path.is_file():
        raise DatasetLoadError(
            f"Missing required dataset file for table '{spec.name}': {path}"
        )

    try:
        df = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            na_values=[""],
        )
    except Exception as exc:
        raise DatasetLoadError(
            f"Failed to read CSV file for table '{spec.name}' at {path}: {exc}"
        ) from exc

    missing_columns = [col for col in spec.required_columns if col not in df.columns]
    if missing_columns:
        raise DatasetLoadError(
            f"Table '{spec.name}' at {path} is missing required columns: {missing_columns}"
        )

    parsed_dates: dict[str, list[date | datetime | None]] = {}
    date_issues: list[DateValidationIssue] = []

    for col_name, precision in spec.date_columns.items():
        parsed_col: list[date | datetime | None] = []
        for row_idx, raw_val in enumerate(df[col_name].tolist()):
            parsed_val, err = _parse_single_temporal(raw_val, precision)
            parsed_col.append(parsed_val)
            if err is not None:
                rec_id_raw = df[spec.primary_key].iloc[row_idx]
                rec_id = None if pd.isna(rec_id_raw) else str(rec_id_raw)
                date_issues.append(
                    DateValidationIssue(
                        table_name=spec.name,
                        row_index=row_idx,
                        record_id=rec_id,
                        column_name=col_name,
                        raw_value=str(raw_val),
                        reason=err,
                    )
                )
        parsed_dates[col_name] = parsed_col

    return df, parsed_dates, date_issues


def load_predictmed_dataset(
    dataset_dir: str | Path = DEFAULT_DATASET_DIR,
) -> DatasetBundle:
    """Load all 10 PredictMed CSV tables read-only with validation metadata."""
    base_dir = Path(dataset_dir)
    if not base_dir.is_dir():
        raise DatasetLoadError(f"Dataset directory does not exist: {base_dir}")

    tables: dict[str, pd.DataFrame] = {}
    parsed_dates: dict[str, dict[str, list[date | datetime | None]]] = {}
    all_issues: list[DateValidationIssue] = []

    for table_name, spec in TABLE_SPECS.items():
        df, table_dates, issues = load_csv_table(base_dir / spec.filename, spec)
        tables[table_name] = df
        parsed_dates[table_name] = table_dates
        all_issues.extend(issues)

    return DatasetBundle(
        source_dir=base_dir,
        tables=tables,
        parsed_dates=parsed_dates,
        date_issues=all_issues,
    )

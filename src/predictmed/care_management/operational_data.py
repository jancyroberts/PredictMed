"""Read-only 100-member Dataset v1.1 clinical, kidney, and insurance store.

Provides canonical 1-to-1 mapping from the Module 18.5 100-member operational
cohort (`PAT...`) to Dataset v1.1 Hospital & Insurance source tables, preserving
the 67 authentic Dataset v1.1 insurance members verbatim and generating a
deterministic, transparently labeled synthetic insurance administrative
supplement for the 33 operational members lacking source insurance records.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import csv
import gzip
import hashlib
import json
from pathlib import Path
import threading
from typing import Any

from predictmed.ml.dataset_prep import DEFAULT_V1_1_ROOT
from predictmed.schemas.renal import RENAL_PANEL_TEST_CODES, normalize_unit_text

DEFAULT_COHORT_100_PATH = Path("data/care_management/operational_cohort_100.json")
DEFAULT_INSURANCE_SUPPLEMENT_PATH = Path("data/care_management/synthetic_insurance_supplement.json")
DEFAULT_OPERATIONAL_STORE_CACHE_PATH = Path(
    "data/care_management/operational_100_patient_store.json.gz"
)

OPERATIONAL_KIDNEY_TEST_CODES: frozenset[str] = RENAL_PANEL_TEST_CODES | frozenset(
    {
        "UPCR",
        "URINE_PRO",
        "URINE_BLOOD",
        "URINE_GLU",
        "URINE_CAST",
        "URINE_RBC",
        "URINE_WBC",
    }
)

_V1_1_PROVIDERS: tuple[str, ...] = (
    "DemoCare General Insurance",
    "Mockshield Health Insurance",
    "Sampleline Assurance",
    "Synthetica Mutual Health",
)

_POLICY_TYPES: tuple[str, ...] = (
    "Individual Health",
    "Group Health",
    "Family Floater",
    "Senior Citizen",
)


def _clean_str(val: Any) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def _clean_float(val: Any) -> float | None:
    s = _clean_str(val)
    if s is None:
        return None
    return float(s)


def _format_decimal_two(val: Any) -> str | None:
    s = _clean_str(val)
    if s is None:
        return None
    d = Decimal(s).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{d:.2f}"


def _parse_dt(raw: str | None) -> datetime | None:
    s = _clean_str(raw)
    if s is None:
        return None
    normalized = s.replace(" ", "T").replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is not None:
            dt = dt.astimezone(UTC).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def _to_iso_dt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.isoformat()


def _chronological_event_key(row: dict[str, Any], dt_field: str, tie_field: str) -> tuple[bool, datetime, str]:
    dt = _parse_dt(row.get(dt_field))
    return (dt is None, dt if dt is not None else datetime.max, str(row.get(tie_field, "")))


def _stable_hash_int(seed_text: str) -> int:
    return int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:12], 16)


def _generate_synthetic_insurance_for_member(
    patient_row: dict[str, Any],
    *,
    confirmed_ckd_stage: str | None,
) -> dict[str, Any]:
    """Deterministically generate transparent synthetic administrative insurance for one uninsured member."""
    pid = str(patient_row["patient_id"])
    digest = _stable_hash_int(f"predictmed:ins_supp:{pid}")

    mem_id = f"SYN-INM-{pid}"
    provider = _V1_1_PROVIDERS[digest % len(_V1_1_PROVIDERS)]
    dob = _clean_str(patient_row.get("date_of_birth"))
    birth_year = int(dob[:4]) if dob and len(dob) >= 4 and dob[:4].isdigit() else 1970
    age_approx = max(18, 2025 - birth_year)
    if age_approx >= 60:
        policy_type = "Senior Citizen"
    else:
        policy_type = _POLICY_TYPES[(digest >> 4) % 3]

    reg_str = _clean_str(patient_row.get("registration_date")) or "2022-01-15"
    reg_date = date.fromisoformat(reg_str[:10])
    enroll_offset_days = 90 + (digest % 240)
    enroll_date = max(date(2018, 1, 15), reg_date - timedelta(days=enroll_offset_days))

    pol1_id = f"SYN-POL-{pid}-01"
    pol2_id = f"SYN-POL-{pid}-02"
    pol1_start = enroll_date
    pol1_end = enroll_date + timedelta(days=364)
    pol2_start = pol1_end + timedelta(days=1)
    pol2_end = date(2027, pol2_start.month, min(pol2_start.day, 28))

    sum_insured = "1000000.00" if (digest % 3 == 0) else "500000.00"
    premium_base = Decimal("9200.00") + Decimal(str((digest % 140) * 100)) + (
        Decimal("3500.00") if policy_type == "Senior Citizen" else Decimal("0.00")
    )
    premium_str = f"{premium_base:.2f}"

    disclosure = (
        f"Synthetic administrative ref ({confirmed_ckd_stage})"
        if confirmed_ckd_stage
        else "None declared"
    )

    member_record = {
        "insurance_member_id": mem_id,
        "patient_id": pid,
        "customer_name": patient_row.get("patient_name"),
        "date_of_birth": patient_row.get("date_of_birth"),
        "gender": patient_row.get("gender"),
        "phone_number": patient_row.get("phone_number"),
        "enrollment_date": enroll_date.isoformat(),
        "pre_existing_disease_disclosure": disclosure,
        "insurance_provider": provider,
        "latest_policy_number": pol2_id,
        "synthetic_origin": "SYNTHETIC_ADMIN_SUPPLEMENT_MODULE_18_7_5",
    }

    policies = [
        {
            "policy_id": pol1_id,
            "insurance_member_id": mem_id,
            "policy_type": policy_type,
            "policy_start_date": pol1_start.isoformat(),
            "policy_end_date": pol1_end.isoformat(),
            "sum_insured": sum_insured,
            "premium_amount": premium_str,
            "policy_status": "Expired",
        },
        {
            "policy_id": pol2_id,
            "insurance_member_id": mem_id,
            "policy_type": policy_type,
            "policy_start_date": pol2_start.isoformat(),
            "policy_end_date": pol2_end.isoformat(),
            "sum_insured": sum_insured,
            "premium_amount": f"{(premium_base + Decimal('850.00')):.2f}",
            "policy_status": "Active",
        },
    ]

    # Deterministically attach 1 administrative outpatient monitoring claim for ~70% of supplemented members
    # (never fabricating medical diagnoses/lab results; mathematical invariant approved + rejected <= billed).
    claims: list[dict[str, Any]] = []
    if (digest % 10) < 7:
        clm_id = f"SYN-CLM-{pid}-01"
        clm_sub_date = max(pol2_start + timedelta(days=20), min(date(2025, 11, 15), reg_date + timedelta(days=180)))
        billed = (Decimal("18500.00") + Decimal(str((digest % 95) * 250))).quantize(Decimal("0.01"))
        status_pick = (digest >> 3) % 4
        if status_pick == 0:
            claim_status = "Approved"
            approved = (billed * Decimal("0.90")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            rejected = (billed - approved).quantize(Decimal("0.01"))
            settlement_date = (clm_sub_date + timedelta(days=18)).isoformat()
        elif status_pick == 1:
            claim_status = "Partially Approved"
            approved = (billed * Decimal("0.72")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            rejected = (billed - approved).quantize(Decimal("0.01"))
            settlement_date = (clm_sub_date + timedelta(days=24)).isoformat()
        elif status_pick == 2:
            claim_status = "Pending"
            approved = Decimal("0.00")
            rejected = Decimal("0.00")
            settlement_date = None
        else:
            claim_status = "Rejected"
            approved = Decimal("0.00")
            rejected = billed
            settlement_date = (clm_sub_date + timedelta(days=21)).isoformat()

        claims.append(
            {
                "claim_id": clm_id,
                "insurance_member_id": mem_id,
                "policy_id": pol2_id,
                "claim_submission_date": clm_sub_date.isoformat(),
                "hospital_name": "Synthetic Care Administrative Network (Fictional)",
                "hospital_id": "HOSP-SYN-ADMIN",
                "admission_date": clm_sub_date.isoformat(),
                "discharge_date": clm_sub_date.isoformat(),
                "claim_type": "Outpatient Administrative Coverage",
                "diagnosis_code": "ADMIN-RENAL-COV",
                "diagnosis_description": "Administrative renal coverage claim (synthetic placeholder)",
                "procedure_code": "PROC-ADMIN-RENAL",
                "treatment_description": "Administrative chronic care benefit coverage review",
                "bill_amount": f"{billed:.2f}",
                "approved_amount": f"{approved:.2f}",
                "rejected_amount": f"{rejected:.2f}",
                "claim_status": claim_status,
                "settlement_date": settlement_date,
                "supporting_document_reference": f"SYN-DOC-{pid}-01",
            }
        )

    return {
        "patient_id": pid,
        "insurance_member_id": mem_id,
        "insurance_provider": provider,
        "policy_number": pol2_id,
        "member": member_record,
        "policies": policies,
        "claims": claims,
    }


def _build_insurance_events_for_patient(
    *,
    patient_id: str,
    member_row: dict[str, Any] | None,
    policies: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    ingestion_source: str,
    source_file_prefix: str,
    now_iso: str,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    if member_row is not None:
        mem_id = str(member_row["insurance_member_id"])
        raw_enroll = _clean_str(member_row.get("enrollment_date"))
        enroll_dt = _parse_dt(raw_enroll)
        disclosure = _clean_str(member_row.get("pre_existing_disease_disclosure")) or "None declared"
        events.append(
            {
                "event_id": f"insmem:{mem_id}",
                "patient_id": patient_id,
                "event_type": "insurance",
                "event_category": "Insurance Membership",
                "event_date": _to_iso_dt(enroll_dt),
                "event_date_raw": raw_enroll,
                "date_precision": "date" if enroll_dt else "missing",
                "source_table": "insurance_members",
                "source_record_id": mem_id,
                "source_file": f"{source_file_prefix}insurance_members.csv"
                if source_file_prefix == ""
                else "synthetic_insurance_supplement.json",
                "source_row_number": None,
                "encounter_id": None,
                "insurance_member_id": mem_id,
                "policy_id": None,
                "claim_id": None,
                "claim_status": None,
                "currency": None,
                "bill_amount": None,
                "approved_amount": None,
                "rejected_amount": None,
                "title": f"Insurance Membership Enrolled ({mem_id})",
                "description": f"Pre-existing disclosure: {disclosure}",
                "structured_data": {
                    "insurance_member_id": mem_id,
                    "enrollment_date": raw_enroll,
                    "pre_existing_disease_disclosure": disclosure,
                    "date_precision": "date" if enroll_dt else "missing",
                },
                "original_values": dict(member_row),
                "ingestion_source": ingestion_source,
                "ingested_at": now_iso,
            }
        )

    for pol in policies:
        pol_id = str(pol["policy_id"])
        raw_start = _clean_str(pol.get("policy_start_date"))
        start_dt = _parse_dt(raw_start)
        pol_type = _clean_str(pol.get("policy_type")) or "Health"
        pol_status = _clean_str(pol.get("policy_status")) or "Unknown"
        events.append(
            {
                "event_id": f"pol:{pol_id}",
                "patient_id": patient_id,
                "event_type": "insurance",
                "event_category": "Policy",
                "event_date": _to_iso_dt(start_dt),
                "event_date_raw": raw_start,
                "date_precision": "date" if start_dt else "missing",
                "source_table": "insurance_policies",
                "source_record_id": pol_id,
                "source_file": "insurance_policies.csv"
                if source_file_prefix == ""
                else "synthetic_insurance_supplement.json",
                "source_row_number": None,
                "encounter_id": None,
                "insurance_member_id": pol.get("insurance_member_id"),
                "policy_id": pol_id,
                "claim_id": None,
                "claim_status": None,
                "currency": "INR",
                "bill_amount": None,
                "approved_amount": None,
                "rejected_amount": None,
                "title": f"{pol_type} Policy ({pol_id}, {pol_status})",
                "description": f"Coverage {pol.get('policy_start_date') or '—'} to {pol.get('policy_end_date') or '—'}",
                "structured_data": {
                    "policy_id": pol_id,
                    "insurance_member_id": pol.get("insurance_member_id"),
                    "policy_type": pol_type,
                    "policy_start_date": raw_start,
                    "policy_end_date": _clean_str(pol.get("policy_end_date")),
                    "sum_insured": _clean_float(pol.get("sum_insured")),
                    "premium_amount": _clean_float(pol.get("premium_amount")),
                    "policy_status": pol_status,
                    "currency": "INR",
                    "date_precision": "date" if start_dt else "missing",
                },
                "original_values": dict(pol),
                "ingestion_source": ingestion_source,
                "ingested_at": now_iso,
            }
        )

    for clm in claims:
        clm_id = str(clm["claim_id"])
        raw_sub = _clean_str(clm.get("claim_submission_date"))
        sub_dt = _parse_dt(raw_sub)
        clm_type = _clean_str(clm.get("claim_type")) or "Claim"
        clm_status = _clean_str(clm.get("claim_status")) or "Unknown"
        dx_code = _clean_str(clm.get("diagnosis_code")) or ""
        tx_desc = _clean_str(clm.get("treatment_description")) or ""
        events.append(
            {
                "event_id": f"clm:{clm_id}",
                "patient_id": patient_id,
                "event_type": "insurance",
                "event_category": "Claim",
                "event_date": _to_iso_dt(sub_dt),
                "event_date_raw": raw_sub,
                "date_precision": "date" if sub_dt else "missing",
                "source_table": "insurance_claims",
                "source_record_id": clm_id,
                "source_file": "insurance_claims.csv"
                if source_file_prefix == ""
                else "synthetic_insurance_supplement.json",
                "source_row_number": None,
                "encounter_id": None,
                "insurance_member_id": clm.get("insurance_member_id"),
                "policy_id": clm.get("policy_id"),
                "claim_id": clm_id,
                "claim_status": clm_status,
                "currency": "INR",
                "bill_amount": _format_decimal_two(clm.get("bill_amount")),
                "approved_amount": _format_decimal_two(clm.get("approved_amount")),
                "rejected_amount": _format_decimal_two(clm.get("rejected_amount")),
                "title": f"{clm_type} Claim {clm_id} ({clm_status})",
                "description": f"{dx_code} - {tx_desc}".strip(" -"),
                "structured_data": {
                    "claim_id": clm_id,
                    "insurance_member_id": clm.get("insurance_member_id"),
                    "policy_id": clm.get("policy_id"),
                    "claim_submission_date": raw_sub,
                    "hospital_name": _clean_str(clm.get("hospital_name")),
                    "hospital_id": _clean_str(clm.get("hospital_id")),
                    "admission_date": _clean_str(clm.get("admission_date")),
                    "discharge_date": _clean_str(clm.get("discharge_date")),
                    "claim_type": clm_type,
                    "diagnosis_code": dx_code,
                    "diagnosis_description": _clean_str(clm.get("diagnosis_description")),
                    "procedure_code": _clean_str(clm.get("procedure_code")),
                    "treatment_description": tx_desc,
                    "bill_amount": _clean_float(clm.get("bill_amount")),
                    "approved_amount": _clean_float(clm.get("approved_amount")),
                    "rejected_amount": _clean_float(clm.get("rejected_amount")),
                    "claim_status": clm_status,
                    "settlement_date": _clean_str(clm.get("settlement_date")),
                    "supporting_document_reference": _clean_str(
                        clm.get("supporting_document_reference")
                    ),
                    "currency": "INR",
                    "date_precision": "date" if sub_dt else "missing",
                },
                "original_values": dict(clm),
                "ingestion_source": ingestion_source,
                "ingested_at": now_iso,
            }
        )

    events.sort(key=lambda row: _chronological_event_key(row, "event_date", "event_id"))
    return events


class OperationalV11PatientDataStore:
    """Thread-safe indexed store for all 100 Module 18.5 operational members across Dataset v1.1."""

    def __init__(
        self,
        *,
        cohort_path: Path | str = DEFAULT_COHORT_100_PATH,
        v1_1_root: Path | str = DEFAULT_V1_1_ROOT,
        supplement_path: Path | str = DEFAULT_INSURANCE_SUPPLEMENT_PATH,
        cache_path: Path | str = DEFAULT_OPERATIONAL_STORE_CACHE_PATH,
    ) -> None:
        self._cohort_path = Path(cohort_path)
        self._v1_1_root = Path(v1_1_root)
        self._supplement_path = Path(supplement_path)
        self._cache_path = Path(cache_path)
        self._lock = threading.Lock()
        self._loaded_bundle: dict[str, Any] | None = None

    def _load_or_build(self) -> dict[str, Any]:
        if self._loaded_bundle is not None:
            return self._loaded_bundle

        with self._lock:
            if self._loaded_bundle is not None:
                return self._loaded_bundle

            cohort_raw = json.loads(self._cohort_path.read_text(encoding="utf-8"))
            cohort_sha256 = str(cohort_raw["cohort_sha256"])
            records = cohort_raw["records"]
            ordered_pids = [str(r["summary"]["patient_id"]) for r in records]
            if len(ordered_pids) != 100 or len(set(ordered_pids)) != 100:
                raise RuntimeError(
                    f"Operational cohort must contain 100 unique patient_id values; got {len(ordered_pids)}."
                )

            if self._cache_path.exists():
                try:
                    with gzip.open(self._cache_path, "rt", encoding="utf-8") as gz_f:
                        cached = json.load(gz_f)
                    if (
                        cached.get("cohort_sha256") == cohort_sha256
                        and len(cached.get("ordered_pids", [])) == 100
                        and set(cached.get("ordered_pids", [])) == set(ordered_pids)
                    ):
                        self._loaded_bundle = cached
                        return cached
                except Exception:
                    pass

            bundle = self._build_from_sources(
                cohort_raw=cohort_raw,
                ordered_pids=ordered_pids,
            )
            self._loaded_bundle = bundle
            return bundle

    def _build_from_sources(
        self,
        *,
        cohort_raw: dict[str, Any],
        ordered_pids: list[str],
    ) -> dict[str, Any]:
        op_set = set(ordered_pids)
        stage_by_pid = {
            str(r["summary"]["patient_id"]): r["summary"].get("confirmed_ckd_stage")
            for r in cohort_raw["records"]
        }
        now_iso = datetime.now(UTC).isoformat()

        # 1. Patients master (explicit 1-to-1 patient_id mapping)
        patients_by_pid: dict[str, dict[str, Any]] = {}
        with (self._v1_1_root / "Hospital/patients.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                pid = str(row["patient_id"]).strip()
                if pid in op_set:
                    patients_by_pid[pid] = {"row": row, "row_number": row_num}

        missing_pids = sorted(op_set - set(patients_by_pid))
        if missing_pids:
            raise RuntimeError(
                f"Dataset v1.1 Hospital/patients.csv missing operational members: {missing_pids[:10]}"
            )

        # 2. Encounters, diagnoses, vitals, lab_reports, prescriptions
        encounters_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        with (self._v1_1_root / "Hospital/encounters.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                if row["patient_id"] in op_set:
                    encounters_by_pid[row["patient_id"]].append((row_num, row))

        diagnoses_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        with (self._v1_1_root / "Hospital/diagnoses.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                if row["patient_id"] in op_set:
                    diagnoses_by_pid[row["patient_id"]].append((row_num, row))

        vitals_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        with (self._v1_1_root / "Hospital/vitals.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                if row["patient_id"] in op_set:
                    vitals_by_pid[row["patient_id"]].append((row_num, row))

        lab_reports_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        report_to_meta: dict[str, tuple[str, dict[str, str]]] = {}
        with (self._v1_1_root / "Hospital/lab_reports.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                pid = row["patient_id"]
                if pid in op_set:
                    lab_reports_by_pid[pid].append((row_num, row))
                    report_to_meta[row["lab_report_id"]] = (pid, row)

        lab_results_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        with (self._v1_1_root / "Hospital/lab_results.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                meta = report_to_meta.get(row["lab_report_id"])
                if meta is not None:
                    lab_results_by_pid[meta[0]].append((row_num, row))

        rx_by_pid: dict[str, list[tuple[int, dict[str, str]]]] = defaultdict(list)
        with (self._v1_1_root / "Hospital/prescriptions.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row_num, row in enumerate(csv.DictReader(f), start=1):
                if row["patient_id"] in op_set:
                    rx_by_pid[row["patient_id"]].append((row_num, row))

        # 3. Authentic v1.1 Insurance records + deterministic synthetic supplement for uninsured operational members
        inm_to_pid: dict[str, str] = {}
        for pid, entry in patients_by_pid.items():
            inm = _clean_str(entry["row"].get("insurance_member_id"))
            if inm is not None:
                inm_to_pid[inm] = pid

        v11_members_by_pid: dict[str, dict[str, Any]] = {}
        with (self._v1_1_root / "Insurance/insurance_members.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row in csv.DictReader(f):
                pid = inm_to_pid.get(row["insurance_member_id"])
                if pid is not None:
                    v11_members_by_pid[pid] = dict(row)

        v11_policies_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with (self._v1_1_root / "Insurance/insurance_policies.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row in csv.DictReader(f):
                pid = inm_to_pid.get(row["insurance_member_id"])
                if pid is not None:
                    v11_policies_by_pid[pid].append(dict(row))

        v11_claims_by_pid: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with (self._v1_1_root / "Insurance/insurance_claims.csv").open(
            "r", encoding="utf-8", newline=""
        ) as f:
            for row in csv.DictReader(f):
                pid = inm_to_pid.get(row["insurance_member_id"])
                if pid is not None:
                    v11_claims_by_pid[pid].append(dict(row))

        # Load or generate deterministic supplement ONLY for operational members without authentic v1.1 insurance
        uninsured_pids = [pid for pid in ordered_pids if pid not in v11_members_by_pid]
        supplement_by_pid: dict[str, dict[str, Any]] = {}
        if self._supplement_path.exists():
            try:
                raw_supp = json.loads(self._supplement_path.read_text(encoding="utf-8"))
                by_pid = raw_supp.get("members_by_patient_id", {})
                if set(by_pid.keys()) == set(uninsured_pids):
                    supplement_by_pid = by_pid
            except Exception:
                supplement_by_pid = {}

        if set(supplement_by_pid.keys()) != set(uninsured_pids):
            supplement_by_pid = {
                pid: _generate_synthetic_insurance_for_member(
                    patients_by_pid[pid]["row"],
                    confirmed_ckd_stage=stage_by_pid.get(pid),
                )
                for pid in uninsured_pids
            }
            self._supplement_path.parent.mkdir(parents=True, exist_ok=True)
            self._supplement_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0.0",
                        "generated_at_utc": now_iso,
                        "purpose": (
                            "Deterministic synthetic administrative insurance records generated ONLY "
                            "for Module 18.5 operational members lacking insurance_member_id in Dataset v1.1."
                        ),
                        "clinical_disclaimer": "SYNTHETIC_ADMINISTRATIVE_DATA_ONLY — NO_MEDICAL_DIAGNOSES_OR_LABS_GENERATED",
                        "authentic_v1_1_insured_count": len(v11_members_by_pid),
                        "synthetic_supplement_count": len(supplement_by_pid),
                        "members_by_patient_id": supplement_by_pid,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

        # 4. Assemble normalized per-patient payloads
        patient_details: dict[str, dict[str, Any]] = {}
        patient_summaries: list[dict[str, Any]] = []
        clinical_by_pid: dict[str, list[dict[str, Any]]] = {}
        kidney_by_pid: dict[str, list[dict[str, Any]]] = {}
        insurance_by_pid: dict[str, list[dict[str, Any]]] = {}
        mapping_entries: list[dict[str, Any]] = []

        for pid in ordered_pids:
            p_entry = patients_by_pid[pid]
            p_row = p_entry["row"]
            p_row_num = p_entry["row_number"]

            # Clinical events
            clin_events: list[dict[str, Any]] = []
            for row_num, row in encounters_by_pid[pid]:
                enc_id = row["encounter_id"]
                raw_dt = _clean_str(row.get("encounter_date"))
                dt = _parse_dt(raw_dt)
                enc_type = _clean_str(row.get("encounter_type")) or "Encounter"
                dept = _clean_str(row.get("department")) or "Clinic"
                clin_events.append(
                    {
                        "event_id": f"enc:{enc_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Encounter",
                        "event_date": _to_iso_dt(dt),
                        "event_date_raw": raw_dt,
                        "date_precision": "datetime" if dt else "missing",
                        "source_table": "encounters",
                        "source_record_id": enc_id,
                        "source_file": "Hospital/encounters.csv",
                        "source_row_number": row_num,
                        "encounter_id": enc_id,
                        "title": f"{enc_type} encounter ({dept})",
                        "description": _clean_str(row.get("visit_reason")) or "",
                        "structured_data": {
                            "encounter_type": _clean_str(row.get("encounter_type")),
                            "department": _clean_str(row.get("department")),
                            "doctor_id": _clean_str(row.get("doctor_id")),
                            "visit_reason": _clean_str(row.get("visit_reason")),
                            "clinical_notes": _clean_str(row.get("clinical_notes")),
                            "encounter_date": raw_dt,
                            "discharge_date": _clean_str(row.get("discharge_date")),
                        },
                        "original_values": dict(row),
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

            for row_num, row in diagnoses_by_pid[pid]:
                dx_id = row["diagnosis_id"]
                raw_dt = _clean_str(row.get("diagnosis_date"))
                dt = _parse_dt(raw_dt)
                dx_status = _clean_str(row.get("diagnosis_status")) or "Unspecified"
                dx_code = _clean_str(row.get("diagnosis_code")) or ""
                dx_name = _clean_str(row.get("diagnosis_name")) or "Diagnosis"
                clin_events.append(
                    {
                        "event_id": f"dx:{dx_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Diagnosis",
                        "event_date": _to_iso_dt(dt),
                        "event_date_raw": raw_dt,
                        "date_precision": "date" if dt else "missing",
                        "source_table": "diagnoses",
                        "source_record_id": dx_id,
                        "source_file": "Hospital/diagnoses.csv",
                        "source_row_number": row_num,
                        "encounter_id": _clean_str(row.get("encounter_id")),
                        "title": f"[{dx_status}] {dx_code} - {dx_name}".strip(),
                        "description": _clean_str(row.get("notes")) or "",
                        "structured_data": {
                            "diagnosis_code": dx_code,
                            "diagnosis_name": dx_name,
                            "diagnosis_status": dx_status,
                            "diagnosis_date": raw_dt,
                            "ckd_stage": _clean_str(row.get("ckd_stage")),
                            "diabetes_type": _clean_str(row.get("diabetes_type")),
                            "source_type": _clean_str(row.get("source_type")),
                            "notes": _clean_str(row.get("notes")),
                        },
                        "original_values": dict(row),
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

            for row_num, row in vitals_by_pid[pid]:
                vit_id = row["vital_id"]
                raw_dt = _clean_str(row.get("measured_at"))
                dt = _parse_dt(raw_dt)
                sbp = _clean_float(row.get("systolic_bp"))
                dbp = _clean_float(row.get("diastolic_bp"))
                hr = _clean_float(row.get("heart_rate"))
                bp_text = (
                    f"BP {row['systolic_bp']}/{row['diastolic_bp']} mmHg"
                    if sbp is not None and dbp is not None
                    else "Vitals recorded"
                )
                clin_events.append(
                    {
                        "event_id": f"vit:{vit_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Vital",
                        "event_date": _to_iso_dt(dt),
                        "event_date_raw": raw_dt,
                        "date_precision": "datetime" if dt else "missing",
                        "source_table": "vitals",
                        "source_record_id": vit_id,
                        "source_file": "Hospital/vitals.csv",
                        "source_row_number": row_num,
                        "encounter_id": _clean_str(row.get("encounter_id")),
                        "title": f"Vitals ({bp_text})",
                        "description": f"Heart rate: {row['heart_rate']} bpm" if hr is not None else "",
                        "structured_data": {
                            "measured_at": raw_dt,
                            "systolic_bp": sbp,
                            "diastolic_bp": dbp,
                            "heart_rate": hr,
                            "respiratory_rate": _clean_float(row.get("respiratory_rate")),
                            "temperature": _clean_float(row.get("temperature")),
                            "spo2": _clean_float(row.get("spo2")),
                            "height_cm": _clean_float(row.get("height_cm")),
                            "weight_kg": _clean_float(row.get("weight_kg")),
                            "bmi": _clean_float(row.get("bmi")),
                        },
                        "original_values": dict(row),
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

            for row_num, row in lab_reports_by_pid[pid]:
                rep_id = row["lab_report_id"]
                enc_id = _clean_str(row.get("encounter_id"))
                raw_dt = _clean_str(row.get("collection_datetime"))
                dt = _parse_dt(raw_dt)
                specimen = _clean_str(row.get("specimen_type")) or "Specimen"
                status = _clean_str(row.get("report_status")) or "Unknown"
                clin_events.append(
                    {
                        "event_id": f"labrep:{rep_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Laboratory Report",
                        "event_date": _to_iso_dt(dt),
                        "event_date_raw": raw_dt,
                        "date_precision": "datetime" if dt else "missing",
                        "source_table": "lab_reports",
                        "source_record_id": rep_id,
                        "source_file": "Hospital/lab_reports.csv",
                        "source_row_number": row_num,
                        "encounter_id": enc_id,
                        "title": f"Lab Report ({specimen}, {status})",
                        "description": f"Order {_clean_str(row.get('lab_order_id')) or '—'} / Sample {_clean_str(row.get('sample_id')) or '—'}",
                        "structured_data": {
                            "lab_report_id": rep_id,
                            "lab_order_id": _clean_str(row.get("lab_order_id")),
                            "sample_id": _clean_str(row.get("sample_id")),
                            "laboratory_name": _clean_str(row.get("laboratory_name")),
                            "referring_doctor": _clean_str(row.get("referring_doctor")),
                            "specimen_type": specimen,
                            "collection_datetime": raw_dt,
                            "received_datetime": _clean_str(row.get("received_datetime")),
                            "report_datetime": _clean_str(row.get("report_datetime")),
                            "report_status": status,
                            "standalone_report": enc_id is None,
                        },
                        "original_values": dict(row),
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

            kidney_rows: list[dict[str, Any]] = []
            for row_num, row in lab_results_by_pid[pid]:
                res_id = row["result_id"]
                rep_id = row["lab_report_id"]
                _, rep_row = report_to_meta[rep_id]
                enc_id = _clean_str(rep_row.get("encounter_id"))
                raw_coll = _clean_str(rep_row.get("collection_datetime"))
                coll_dt = _parse_dt(raw_coll)
                raw_rep = _clean_str(rep_row.get("report_datetime"))
                rep_dt = _parse_dt(raw_rep)

                test_code = str(row["test_code"]).strip()
                test_name = _clean_str(row.get("test_name")) or test_code
                num_val = _clean_float(row.get("result_value"))
                text_val = _clean_str(row.get("result_text"))
                unit = _clean_str(row.get("unit"))
                ref_range = _clean_str(row.get("reference_range"))
                res_flag = _clean_str(row.get("result_flag"))
                method = _clean_str(row.get("test_method"))

                if num_val is not None:
                    val_summary = f"{row['result_value']} {unit}".strip() if unit else str(row["result_value"])
                elif text_val is not None:
                    val_summary = text_val
                else:
                    val_summary = "Missing result"

                clin_events.append(
                    {
                        "event_id": f"labres:{res_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Laboratory Result",
                        "event_date": _to_iso_dt(coll_dt),
                        "event_date_raw": raw_coll,
                        "date_precision": "datetime" if coll_dt else "missing",
                        "source_table": "lab_results",
                        "source_record_id": res_id,
                        "source_file": "Hospital/lab_results.csv",
                        "source_row_number": row_num,
                        "encounter_id": enc_id,
                        "title": f"{test_name} ({test_code}): {val_summary}",
                        "description": f"Report {rep_id}; flag={res_flag}",
                        "structured_data": {
                            "result_id": res_id,
                            "lab_report_id": rep_id,
                            "test_code": test_code,
                            "test_name": test_name,
                            "result_value": num_val,
                            "result_text": text_val,
                            "unit": unit,
                            "reference_range": ref_range,
                            "result_flag": res_flag,
                            "test_method": method,
                            "collection_datetime": raw_coll,
                            "report_datetime": raw_rep,
                        },
                        "original_values": {**row, "collection_datetime": raw_coll},
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

                if test_code in OPERATIONAL_KIDNEY_TEST_CODES:
                    kidney_rows.append(
                        {
                            "result_id": res_id,
                            "event_id": f"labres:{res_id}",
                            "patient_id": pid,
                            "lab_report_id": rep_id,
                            "encounter_id": enc_id,
                            "observed_at": _to_iso_dt(coll_dt),
                            "observed_at_raw": raw_coll,
                            "report_datetime": _to_iso_dt(rep_dt),
                            "test_code": test_code,
                            "test_name": test_name,
                            "result_value": num_val,
                            "result_text": text_val,
                            "unit": unit,
                            "unit_normalized": normalize_unit_text(unit),
                            "reference_range": ref_range,
                            "result_flag": res_flag,
                            "test_method": method,
                            "source_table": "lab_results",
                            "source_file": "Hospital/lab_results.csv",
                            "source_row_number": row_num,
                            "ingestion_source": "v1.1_canonical_batch",
                            "ingested_at": now_iso,
                        }
                    )

            for row_num, row in rx_by_pid[pid]:
                rx_id = row["prescription_id"]
                raw_dt = _clean_str(row.get("prescription_date"))
                dt = _parse_dt(raw_dt)
                med = _clean_str(row.get("medication_name")) or "Medication"
                dosage = _clean_str(row.get("dosage")) or ""
                status = _clean_str(row.get("medication_status")) or ""
                clin_events.append(
                    {
                        "event_id": f"rx:{rx_id}",
                        "patient_id": pid,
                        "event_type": "clinical",
                        "event_category": "Prescription",
                        "event_date": _to_iso_dt(dt),
                        "event_date_raw": raw_dt,
                        "date_precision": "date" if dt else "missing",
                        "source_table": "prescriptions",
                        "source_record_id": rx_id,
                        "source_file": "Hospital/prescriptions.csv",
                        "source_row_number": row_num,
                        "encounter_id": _clean_str(row.get("encounter_id")),
                        "title": f"{med} {dosage}".strip(),
                        "description": f"{row.get('frequency') or ''} ({row.get('route') or ''}, {row.get('duration') or ''}) - {status}".strip(),
                        "structured_data": {
                            "prescription_date": raw_dt,
                            "doctor_id": _clean_str(row.get("doctor_id")),
                            "medication_name": med,
                            "dosage": dosage,
                            "frequency": _clean_str(row.get("frequency")),
                            "route": _clean_str(row.get("route")),
                            "duration": _clean_str(row.get("duration")),
                            "medication_status": status,
                        },
                        "original_values": dict(row),
                        "ingestion_source": "v1.1_canonical_batch",
                        "ingested_at": now_iso,
                    }
                )

            clin_events.sort(key=lambda row: _chronological_event_key(row, "event_date", "event_id"))
            kidney_rows.sort(key=lambda row: _chronological_event_key(row, "observed_at", "result_id"))

            # Insurance linkage (authentic v1.1 vs deterministic synthetic supplement)
            if pid in v11_members_by_pid:
                inm_id = _clean_str(p_row.get("insurance_member_id"))
                provider = _clean_str(p_row.get("insurance_provider"))
                policy_num = _clean_str(p_row.get("policy_number"))
                ins_events = _build_insurance_events_for_patient(
                    patient_id=pid,
                    member_row=v11_members_by_pid[pid],
                    policies=v11_policies_by_pid[pid],
                    claims=v11_claims_by_pid[pid],
                    ingestion_source="v1.1_canonical_batch",
                    source_file_prefix="",
                    now_iso=now_iso,
                )
                insurance_origin = "v1.1_authentic_source"
            else:
                supp = supplement_by_pid[pid]
                inm_id = supp["insurance_member_id"]
                provider = supp["insurance_provider"]
                policy_num = supp["policy_number"]
                ins_events = _build_insurance_events_for_patient(
                    patient_id=pid,
                    member_row=supp["member"],
                    policies=supp["policies"],
                    claims=supp["claims"],
                    ingestion_source="synthetic_admin_supplement_module18_7_5",
                    source_file_prefix="synthetic:",
                    now_iso=now_iso,
                )
                insurance_origin = "synthetic_admin_supplement"

            dated_clin = [e["event_date"] for e in clin_events if e["event_date"] is not None]
            undated_cnt = sum(1 for e in clin_events if e["event_date"] is None)
            first_dt = min(dated_clin) if dated_clin else None
            last_dt = max(dated_clin) if dated_clin else None
            warnings: list[str] = []
            if insurance_origin == "synthetic_admin_supplement":
                warnings.append(
                    "Insurance administrative records use deterministic synthetic supplement (Module 18.7.5)."
                )

            summary_item = {
                "patient_id": pid,
                "patient_name": _clean_str(p_row.get("patient_name")) or pid,
                "date_of_birth": _clean_str(p_row.get("date_of_birth")) or "1970-01-01",
                "gender": _clean_str(p_row.get("gender")) or "Unknown",
                "phone_number": _clean_str(p_row.get("phone_number")) or "",
                "blood_group": _clean_str(p_row.get("blood_group")),
                "registration_date": _clean_str(p_row.get("registration_date")) or "2020-01-01",
                "insurance_member_id": inm_id,
                "insurance_provider": provider,
                "policy_number": policy_num,
                "clinical_event_count": len(clin_events),
                "insurance_event_count": len(ins_events),
                "undated_event_count": undated_cnt,
                "first_event_date": first_dt,
                "last_event_date": last_dt,
                "data_quality_warnings_count": len(warnings),
            }
            patient_summaries.append(summary_item)

            patient_details[pid] = {
                **summary_item,
                "address": _clean_str(p_row.get("address")) or "",
                "data_quality_warnings": warnings,
                "source_traceability": {
                    "encounters": [row["encounter_id"] for _, row in encounters_by_pid[pid]],
                    "lab_reports": [row["lab_report_id"] for _, row in lab_reports_by_pid[pid]],
                },
                "source_file": "Hospital/patients.csv",
                "source_row_number": p_row_num,
                "updated_at": now_iso,
            }
            clinical_by_pid[pid] = clin_events
            kidney_by_pid[pid] = kidney_rows
            insurance_by_pid[pid] = ins_events
            mapping_entries.append(
                {
                    "canonical_patient_id": pid,
                    "source_patient_id": pid,
                    "source_namespace": "predictmed_v1_1",
                    "insurance_origin": insurance_origin,
                    "kidney_observation_count": len(kidney_rows),
                    "clinical_event_count": len(clin_events),
                    "insurance_event_count": len(ins_events),
                }
            )

        bundle = {
            "schema_version": "1.0.0",
            "cohort_sha256": cohort_raw["cohort_sha256"],
            "selection_rule": cohort_raw["selection_rule"],
            "dataset_version": cohort_raw["dataset_version"],
            "ordered_pids": ordered_pids,
            "authentic_insurance_members": len(v11_members_by_pid),
            "synthetic_insurance_members": len(supplement_by_pid),
            "mapping": mapping_entries,
            "patient_summaries": patient_summaries,
            "patient_details": patient_details,
            "clinical_events": clinical_by_pid,
            "kidney_observations": kidney_by_pid,
            "insurance_events": insurance_by_pid,
        }

        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(self._cache_path, "wt", encoding="utf-8") as gz_f:
            json.dump(bundle, gz_f)

        return bundle

    def is_operational_patient(self, patient_id: str) -> bool:
        bundle = self._load_or_build()
        return patient_id.strip() in bundle["patient_details"]

    def list_operational_patients(self) -> list[dict[str, Any]]:
        bundle = self._load_or_build()
        return list(bundle["patient_summaries"])

    def get_cohort_metadata(self) -> dict[str, Any]:
        bundle = self._load_or_build()
        return {
            "cohort_sha256": bundle["cohort_sha256"],
            "selection_rule": bundle["selection_rule"],
            "dataset_version": bundle["dataset_version"],
            "total": len(bundle["ordered_pids"]),
            "authentic_insurance_members": bundle["authentic_insurance_members"],
            "synthetic_insurance_members": bundle["synthetic_insurance_members"],
            "mapping": bundle["mapping"],
        }

    def get_patient(self, patient_id: str) -> dict[str, Any] | None:
        bundle = self._load_or_build()
        return bundle["patient_details"].get(patient_id.strip())

    def get_clinical_events(self, patient_id: str) -> list[dict[str, Any]]:
        bundle = self._load_or_build()
        return list(bundle["clinical_events"].get(patient_id.strip(), []))

    def get_kidney_observations(self, patient_id: str) -> list[dict[str, Any]]:
        bundle = self._load_or_build()
        return list(bundle["kidney_observations"].get(patient_id.strip(), []))

    def get_insurance_events(self, patient_id: str) -> list[dict[str, Any]]:
        bundle = self._load_or_build()
        return list(bundle["insurance_events"].get(patient_id.strip(), []))

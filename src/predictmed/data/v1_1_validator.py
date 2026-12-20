"""Independent structural, clinical, outcome, and split validator for Dataset v1.1."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
import json
from pathlib import Path
import statistics
from typing import Any

import numpy as np
import pandas as pd

from predictmed.data.loader import TABLE_SPECS

DEFAULT_V1_1_ROOT = Path(
    "data/processed/v1.1/PredictMed_Expanded_Longitudinal_CKD_Dataset_v1.1"
)

HOSPITAL_TABLES: tuple[str, ...] = (
    "patients",
    "encounters",
    "diagnoses",
    "vitals",
    "lab_reports",
    "lab_results",
    "prescriptions",
)

INSURANCE_TABLES: tuple[str, ...] = (
    "insurance_members",
    "insurance_policies",
    "insurance_claims",
)

STAGES: tuple[str, ...] = ("G1", "G2", "G3a", "G3b", "G4", "G5")
CKD_STAGE_ICD10: dict[str, str] = {
    "N18.1": "G1",
    "N18.2": "G2",
    "N18.31": "G3a",
    "N18.32": "G3b",
    "N18.4": "G4",
    "N18.5": "G5",
}

# Reference ranges (low, high) and critical bounds (crit_low, crit_high)
LAB_REFERENCE_CATALOG: dict[str, dict[str, Any]] = {
    "CREAT": {"rng": {"M": (0.70, 1.30), "F": (0.55, 1.10)}, "crit": (None, None)},
    "EGFR": {"rng": (60, None), "crit": (15, None)},
    "BUN": {"rng": (7, 20), "crit": (None, 100)},
    "UREA": {"rng": (15, 43), "crit": (None, 214)},
    "UACR": {"rng": (None, 29.9), "crit": (None, None)},
    "UALB": {"rng": (None, 20), "crit": (None, None)},
    "UCREAT": {"rng": (20, 320), "crit": (None, None)},
    "UPROT": {"rng": (None, 15), "crit": (None, None)},
    "UPCR": {"rng": (None, 150), "crit": (None, None)},
    "URINE_PRO": {"rng": None, "crit": (None, None)},
    "URINE_GLU": {"rng": None, "crit": (None, None)},
    "URINE_BLOOD": {"rng": None, "crit": (None, None)},
    "URINE_RBC": {"rng": (0, 3), "crit": (None, None)},
    "URINE_WBC": {"rng": (0, 5), "crit": (None, None)},
    "URINE_CAST": {"rng": None, "crit": (None, None)},
    "NA": {"rng": (135, 145), "crit": (125, 155)},
    "K": {"rng": (3.5, 5.1), "crit": (2.8, 6.0)},
    "CL": {"rng": (98, 107), "crit": (None, None)},
    "HCO3": {"rng": (22, 29), "crit": (12, None)},
    "CA": {"rng": (8.6, 10.2), "crit": (7.0, 12.0)},
    "PHOS": {"rng": (2.5, 4.5), "crit": (None, 9.0)},
    "MG": {"rng": (1.7, 2.4), "crit": (None, None)},
    "ALB": {"rng": (3.5, 5.0), "crit": (None, None)},
    "URIC": {"rng": {"M": (3.4, 7.0), "F": (2.4, 6.0)}, "crit": (None, None)},
    "FBG": {"rng": (70, 99), "crit": (54, 400)},
    "RBG": {"rng": (70, 139), "crit": (54, 500)},
    "PPBG": {"rng": (70, 139), "crit": (54, 500)},
    "HBA1C": {"rng": (4.0, 5.6), "crit": (None, None)},
    "EAG": {"rng": (68, 114), "crit": (None, None)},
    "HB": {"rng": {"M": (13.0, 17.0), "F": (12.0, 15.5)}, "crit": (7.0, 20.0)},
    "HCT": {"rng": {"M": (40, 50), "F": (36, 46)}, "crit": (None, None)},
    "RBC": {"rng": {"M": (4.5, 5.9), "F": (4.0, 5.2)}, "crit": (None, None)},
    "WBC": {"rng": (4.0, 11.0), "crit": (2.0, 30.0)},
    "PLT": {"rng": (150, 410), "crit": (50, 1000)},
    "MCV": {"rng": (80, 100), "crit": (None, None)},
    "MCH": {"rng": (27, 33), "crit": (None, None)},
    "MCHC": {"rng": (31.5, 35.7), "crit": (None, None)},
    "FERRITIN": {"rng": {"M": (30, 400), "F": (15, 200)}, "crit": (None, None)},
    "IRON": {"rng": (60, 170), "crit": (None, None)},
    "TIBC": {"rng": (250, 450), "crit": (None, None)},
    "TSAT": {"rng": (20, 50), "crit": (None, None)},
    "PTH": {"rng": (15, 65), "crit": (None, None)},
    "VITD": {"rng": (30, 100), "crit": (None, None)},
}

RASI_AGENTS: frozenset[str] = frozenset(
    {"Losartan", "Telmisartan", "Ramipril", "Enalapril"}
)
SGLT2_AGENTS: frozenset[str] = frozenset({"Dapagliflozin", "Empagliflozin"})
GLUCOSE_LOWERING_AGENTS: frozenset[str] = frozenset(
    {"Metformin", "Linagliptin", "Glipizide", "Semaglutide", "Insulin glargine", "Insulin aspart"}
)


@dataclass(slots=True)
class ValidationCheckResult:
    section: str
    check: str
    records_checked: int
    passed: int
    failed: int
    flagged: int
    status: str  # PASS, FAIL, FLAG
    note: str = ""
    sample_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "check": self.check,
            "records_checked": self.records_checked,
            "passed": self.passed,
            "failed": self.failed,
            "flagged": self.flagged,
            "status": self.status,
            "note": self.note,
            "sample_ids": self.sample_ids,
        }


def _gcat(egfr: float) -> int:
    if egfr >= 90.0:
        return 0
    if egfr >= 60.0:
        return 1
    if egfr >= 45.0:
        return 2
    if egfr >= 30.0:
        return 3
    if egfr >= 15.0:
        return 4
    return 5


def _acat(uacr: float) -> str:
    if uacr < 30.0:
        return "A1"
    if uacr <= 300.0:
        return "A2"
    return "A3"


def _ref_text(code: str, sex: str) -> str:
    rng = LAB_REFERENCE_CATALOG[code]["rng"]
    if rng is None:
        return "Negative/None"
    lo, hi = rng[sex] if isinstance(rng, dict) else rng
    if lo is None and hi is None:
        return "Negative/None"
    if lo is None:
        return f"<= {hi}"
    if hi is None:
        return f">= {lo}"
    return f"{lo} - {hi}"


def _read_csv_raw(path: Path) -> pd.DataFrame:
    return pd.read_csv(
        path,
        keep_default_na=False,
        na_values=[""],
        low_memory=False,
    )


def validate_v1_1_dataset(
    dataset_root: Path | str = DEFAULT_V1_1_ROOT,
    expected_patients: int = 10_000,
    min_positive_90d: int = 1_000,
    validate_ml_artifacts: bool = True,
) -> dict[str, Any]:
    """Run independent structural, clinical, outcome, and split checks on v1.1."""
    root = Path(dataset_root)
    if not root.exists():
        raise FileNotFoundError(f"v1.1 dataset directory not found: {root}")

    checks: list[ValidationCheckResult] = []
    missing_values_summary: dict[str, dict[str, int]] = {}
    table_row_counts: dict[str, int] = {}

    def record(
        section: str,
        check: str,
        total: int,
        bad: int,
        note: str = "",
        severity: str = "error",
        ids: list[Any] | None = None,
    ) -> None:
        bad_i = int(bad)
        total_i = int(total)
        if bad_i == 0:
            status = "PASS"
        elif severity == "review":
            status = "FLAG"
        else:
            status = "FAIL"
        checks.append(
            ValidationCheckResult(
                section=section,
                check=check,
                records_checked=total_i,
                passed=max(0, total_i - bad_i),
                failed=bad_i if status == "FAIL" else 0,
                flagged=bad_i if status == "FLAG" else 0,
                status=status,
                note=note,
                sample_ids=[str(x) for x in (ids or [])[:25]],
            )
        )

    def mask_check(
        section: str,
        check: str,
        bad_mask: Any,
        id_series: pd.Series | np.ndarray | None = None,
        note: str = "",
        severity: str = "error",
    ) -> None:
        arr = np.asarray(bad_mask, dtype=bool)
        bad_ids: list[Any] = []
        if arr.any() and id_series is not None:
            bad_ids = np.asarray(id_series)[arr][:25].tolist()
        record(section, check, len(arr), int(arr.sum()), note=note, severity=severity, ids=bad_ids)

    # 1. Load tables (lab_results is read efficiently via pandas/pyarrow-backed types or column reads)
    tables: dict[str, pd.DataFrame] = {}
    for t in HOSPITAL_TABLES:
        p = root / "Hospital" / f"{t}.csv"
        if not p.exists():
            raise FileNotFoundError(f"Missing canonical CSV: {p}")
        tables[t] = _read_csv_raw(p)
        table_row_counts[t] = len(tables[t])
    for t in INSURANCE_TABLES:
        p = root / "Insurance" / f"{t}.csv"
        if not p.exists():
            raise FileNotFoundError(f"Missing canonical CSV: {p}")
        tables[t] = _read_csv_raw(p)
        table_row_counts[t] = len(tables[t])

    for t, df in tables.items():
        null_counts = {col: int(c) for col, c in df.isna().sum().items() if int(c) > 0}
        missing_values_summary[t] = null_counts

    pat = tables["patients"]
    enc = tables["encounters"]
    dx = tables["diagnoses"]
    vit = tables["vitals"]
    rep = tables["lab_reports"]
    res = tables["lab_results"]
    rx = tables["prescriptions"]
    mem = tables["insurance_members"]
    pol = tables["insurance_policies"]
    clm = tables["insurance_claims"]

    # 2. Structural Integrity Checks
    sec = "Structural"
    n_unique_pat = int(pat["patient_id"].nunique())
    record(
        sec,
        f"Unique patients equals {expected_patients}",
        expected_patients,
        abs(expected_patients - n_unique_pat),
        note=f"Observed unique patient_id count: {n_unique_pat}",
    )

    for t, df in tables.items():
        expected_cols = list(TABLE_SPECS[t].required_columns)
        col_mismatch = 0 if list(df.columns) == expected_cols else len(expected_cols)
        record(sec, f"{t}: exact canonical column names and order", len(expected_cols), col_mismatch)
        pk = TABLE_SPECS[t].primary_key
        mask_check(
            sec,
            f"{t}: primary key '{pk}' present and unique",
            df[pk].isna() | df[pk].duplicated(),
            df[pk],
        )

    def fk_check(child: str, col: str, parent: str, pcol: str, nullable: bool = False) -> None:
        s = tables[child][col]
        bad = ~s.isin(tables[parent][pcol])
        if nullable:
            bad &= s.notna()
        pk_col = TABLE_SPECS[child].primary_key
        mask_check(sec, f"FK {child}.{col} -> {parent}.{pcol}", bad, tables[child][pk_col])

    for t in ("encounters", "diagnoses", "vitals", "lab_reports", "prescriptions"):
        fk_check(t, "patient_id", "patients", "patient_id")
    for t in ("diagnoses", "vitals", "lab_reports", "prescriptions"):
        fk_check(t, "encounter_id", "encounters", "encounter_id")
    fk_check("lab_results", "lab_report_id", "lab_reports", "lab_report_id")
    fk_check("patients", "insurance_member_id", "insurance_members", "insurance_member_id", nullable=True)
    fk_check("insurance_policies", "insurance_member_id", "insurance_members", "insurance_member_id")
    fk_check("insurance_claims", "insurance_member_id", "insurance_members", "insurance_member_id")
    fk_check("insurance_claims", "policy_id", "insurance_policies", "policy_id")

    enc_owner = enc.set_index("encounter_id")["patient_id"]
    for t in ("diagnoses", "vitals", "lab_reports", "prescriptions"):
        df = tables[t]
        pk = TABLE_SPECS[t].primary_key
        mask_check(
            sec,
            f"{t}: patient_id matches encounter's patient_id",
            df["encounter_id"].map(enc_owner) != df["patient_id"],
            df[pk],
        )

    pol_owner = pol.set_index("policy_id")["insurance_member_id"]
    mask_check(
        sec,
        "insurance_claims: member matches policy's member",
        clm["policy_id"].map(pol_owner) != clm["insurance_member_id"],
        clm["claim_id"],
    )
    mask_check(
        sec,
        "lab_reports: at least one lab_result row",
        ~rep["lab_report_id"].isin(res["lab_report_id"]),
        rep["lab_report_id"],
    )
    mask_check(
        sec,
        "patients: at least one encounter row",
        ~pat["patient_id"].isin(enc["patient_id"]),
        pat["patient_id"],
    )

    numeric_checks = (
        ("vitals", "systolic_bp"),
        ("vitals", "diastolic_bp"),
        ("vitals", "heart_rate"),
        ("vitals", "respiratory_rate"),
        ("vitals", "temperature"),
        ("vitals", "spo2"),
        ("vitals", "height_cm"),
        ("vitals", "weight_kg"),
        ("vitals", "bmi"),
        ("lab_results", "result_value"),
        ("insurance_policies", "sum_insured"),
        ("insurance_policies", "premium_amount"),
        ("insurance_claims", "bill_amount"),
    )
    for t, col in numeric_checks:
        s = tables[t][col]
        bad_num = s.notna() & pd.to_numeric(s, errors="coerce").isna()
        mask_check(sec, f"{t}.{col}: numeric parseability", bad_num, tables[t][TABLE_SPECS[t].primary_key])

    mask_check(
        sec,
        "lab_results: exactly one of result_value or result_text populated",
        res["result_value"].notna() == res["result_text"].notna(),
        res["result_id"],
    )

    def _dt(s: pd.Series, fmt: str = "%Y-%m-%d") -> pd.Series:
        return pd.to_datetime(s, format=fmt, errors="coerce")

    dt_fmt = "%Y-%m-%d %H:%M:%S"
    date_checks = (
        ("patients", "date_of_birth", "%Y-%m-%d"),
        ("patients", "registration_date", "%Y-%m-%d"),
        ("encounters", "encounter_date", "%Y-%m-%d"),
        ("diagnoses", "diagnosis_date", "%Y-%m-%d"),
        ("vitals", "measured_at", dt_fmt),
        ("lab_reports", "collection_datetime", dt_fmt),
        ("lab_reports", "received_datetime", dt_fmt),
        ("lab_reports", "report_datetime", dt_fmt),
        ("prescriptions", "prescription_date", "%Y-%m-%d"),
        ("insurance_members", "enrollment_date", "%Y-%m-%d"),
        ("insurance_policies", "policy_start_date", "%Y-%m-%d"),
        ("insurance_policies", "policy_end_date", "%Y-%m-%d"),
        ("insurance_claims", "admission_date", "%Y-%m-%d"),
        ("insurance_claims", "discharge_date", "%Y-%m-%d"),
        ("insurance_claims", "claim_submission_date", "%Y-%m-%d"),
    )
    for t, col, fmt in date_checks:
        parsed = _dt(tables[t][col], fmt)
        mask_check(
            sec,
            f"{t}.{col}: valid datetime format ({fmt})",
            tables[t][col].notna() & parsed.isna(),
            tables[t][TABLE_SPECS[t].primary_key],
        )

    # 3. Chronology & Insurance Integrity
    c_sec = "Chronology"
    coll = _dt(rep["collection_datetime"], dt_fmt)
    recv = _dt(rep["received_datetime"], dt_fmt)
    rept = _dt(rep["report_datetime"], dt_fmt)
    mask_check(
        c_sec,
        "lab_reports: report_datetime >= received_datetime >= collection_datetime",
        ~((rept >= recv) & (recv >= coll)),
        rep["lab_report_id"],
    )

    edate = _dt(enc["encounter_date"])
    ddate = _dt(enc["discharge_date"])
    mask_check(c_sec, "encounters: discharge_date >= encounter_date", ddate.notna() & (ddate < edate), enc["encounter_id"])
    mask_check(
        c_sec,
        "encounters: discharge_date present iff encounter_type == Inpatient",
        (enc["encounter_type"] == "Inpatient") != enc["discharge_date"].notna(),
        enc["encounter_id"],
    )
    emap = pd.Series(edate.values, index=enc["encounter_id"])
    xmap = pd.Series(ddate.fillna(edate).values, index=enc["encounter_id"])
    rep_day = coll.dt.normalize()
    mask_check(
        c_sec,
        "lab_reports: collection date within encounter dates",
        (rep_day < rep["encounter_id"].map(emap)) | (rep_day > rep["encounter_id"].map(xmap)),
        rep["lab_report_id"],
    )
    vit_day = _dt(vit["measured_at"], dt_fmt).dt.normalize()
    mask_check(
        c_sec,
        "vitals: measured_at date within encounter dates",
        (vit_day < vit["encounter_id"].map(emap)) | (vit_day > vit["encounter_id"].map(xmap)),
        vit["vital_id"],
    )
    mask_check(
        c_sec,
        "prescriptions: prescription_date matches encounter_date",
        _dt(rx["prescription_date"]) != rx["encounter_id"].map(emap),
        rx["prescription_id"],
    )
    mask_check(
        c_sec,
        "diagnoses: diagnosis_date matches encounter_date",
        _dt(dx["diagnosis_date"]) != dx["encounter_id"].map(emap),
        dx["diagnosis_id"],
    )
    first_enc = enc.groupby("patient_id")["encounter_date"].min()
    mask_check(
        c_sec,
        "patients: registration_date equals earliest encounter_date",
        pat["registration_date"] != pat["patient_id"].map(first_enc),
        pat["patient_id"],
    )

    pol_idx = pol.set_index("policy_id")
    mask_check(
        c_sec,
        "insurance_policies: policy_end_date > policy_start_date",
        _dt(pol["policy_end_date"]) <= _dt(pol["policy_start_date"]),
        pol["policy_id"],
    )
    adm = _dt(clm["admission_date"])
    dis = _dt(clm["discharge_date"])
    sub = _dt(clm["claim_submission_date"])
    stl = _dt(clm["settlement_date"])
    mask_check(
        c_sec,
        "insurance_claims: admission <= discharge <= submission <= settlement",
        (dis < adm) | (sub < dis) | (stl.notna() & (stl < sub)),
        clm["claim_id"],
    )
    mask_check(
        c_sec,
        "insurance_claims: admission within policy period",
        (adm < clm["policy_id"].map(_dt(pol_idx["policy_start_date"])))
        | (adm > clm["policy_id"].map(_dt(pol_idx["policy_end_date"]))),
        clm["claim_id"],
    )
    settled = clm["claim_status"] != "Pending"
    mask_check(
        "Insurance",
        "insurance_claims: approved + rejected == bill_amount when settled",
        settled & (np.abs(clm["approved_amount"] + clm["rejected_amount"] - clm["bill_amount"]) > 0.011),
        clm["claim_id"],
    )
    mask_check(
        "Insurance",
        "insurance_claims: pending claims have null approved_amount and settlement_date",
        ~settled & (clm["approved_amount"].notna() | clm["settlement_date"].notna()),
        clm["claim_id"],
    )
    m2 = pat.dropna(subset=["insurance_member_id"]).merge(
        mem, on="insurance_member_id", suffixes=("", "_m")
    )
    mask_check(
        "Insurance",
        "patient/insurance_member demographics match (name, dob, gender)",
        (m2["patient_name"] != m2["customer_name"])
        | (m2["date_of_birth"] != m2["date_of_birth_m"])
        | (m2["gender"] != m2["gender_m"]),
        m2["patient_id"],
    )

    # 4. Clinical Consistency Checks
    rep_sub = rep[
        [
            "lab_report_id",
            "patient_id",
            "encounter_id",
            "collection_datetime",
            "report_datetime",
            "specimen_type",
        ]
    ]
    labs = res.merge(rep_sub, on="lab_report_id", how="left")
    labs["coll_date"] = labs["collection_datetime"].str[:10]
    pat_idx = pat.set_index("patient_id")
    sex_map = pat_idx["gender"].str[0]
    labs["sex"] = labs["patient_id"].map(sex_map)

    wide = labs[labs["result_value"].notna()].pivot(
        index="lab_report_id", columns="test_code", values="result_value"
    )
    head = rep.set_index("lab_report_id").loc[wide.index]

    r_sec = "Clinical: Renal & Albuminuria"
    egfr_reports = wide[wide["EGFR"].notna()]
    h_egfr = head.loc[egfr_reports.index]
    dob = _dt(h_egfr["patient_id"].map(pat_idx["date_of_birth"]))
    cd = _dt(h_egfr["collection_datetime"].str[:10])
    age = (
        cd.dt.year
        - dob.dt.year
        - ((cd.dt.month * 100 + cd.dt.day) < (dob.dt.month * 100 + dob.dt.day))
    )
    female = (h_egfr["patient_id"].map(sex_map) == "F").values
    kappa = np.where(female, 0.7, 0.9)
    alpha = np.where(female, -0.241, -0.302)
    scr = egfr_reports["CREAT"].values
    calc_egfr = (
        142.0
        * np.minimum(scr / kappa, 1.0) ** alpha
        * np.maximum(scr / kappa, 1.0) ** -1.200
        * (0.9938 ** age.values)
        * np.where(female, 1.012, 1.0)
    )
    mask_check(
        r_sec,
        "eGFR matches CKD-EPI 2021 (race-free) from paired CREAT, age, sex (tol <= 0.06)",
        np.isnan(scr) | (np.abs(calc_egfr - egfr_reports["EGFR"].values) > 0.06),
        egfr_reports.index,
    )

    dial_start = dx[dx["diagnosis_code"] == "N18.6"].groupby("patient_id")["diagnosis_date"].min()
    egfr_rows = labs[labs["test_code"] == "EGFR"]
    mask_check(
        r_sec,
        "No eGFR reported on or after maintenance dialysis start",
        egfr_rows["coll_date"] >= egfr_rows["patient_id"].map(dial_start).fillna("9999"),
        egfr_rows["result_id"],
    )

    u_rows = wide[wide["UACR"].notna()]
    mask_check(
        r_sec,
        "UACR = UALB (mg/L) / (UCREAT (mg/dL) / 100) (tol <= 0.11)",
        np.abs(u_rows["UALB"] / (u_rows["UCREAT"] / 100.0) - u_rows["UACR"]) > 0.11,
        u_rows.index,
    )
    upcr_rows = wide[wide["UPCR"].notna()]
    mask_check(
        r_sec,
        "UPCR = UPROT / UCREAT * 1000 (tol <= 0.6)",
        np.abs(upcr_rows["UPROT"] / upcr_rows["UCREAT"] * 1000.0 - upcr_rows["UPCR"]) > 0.6,
        upcr_rows.index,
    )
    mask_check(
        r_sec,
        "Urine total protein >= urine albumin (UPROT*10 + 0.51 >= UALB)",
        upcr_rows["UPROT"] * 10.0 + 0.51 < upcr_rows["UALB"],
        upcr_rows.index,
    )
    bun_rows = wide[wide["UREA"].notna() & wide["BUN"].notna()]
    mask_check(
        r_sec,
        "UREA = BUN * 2.14 (tol <= 0.16)",
        np.abs(bun_rows["BUN"] * 2.14 - bun_rows["UREA"]) > 0.16,
        bun_rows.index,
    )

    # Diabetes & HbA1c / Glucose / eAG
    d_sec = "Clinical: Diabetes & Glycemia"
    a1c_rows = wide[wide["HBA1C"].notna()]
    mask_check(
        d_sec,
        "eAG = 28.7 * HbA1c - 46.7 (tol <= 0.51)",
        np.abs(28.7 * a1c_rows["HBA1C"] - 46.7 - a1c_rows["EAG"]) > 0.51,
        a1c_rows.index,
    )
    diab_pids = set(dx[dx["diabetes_type"].notna()]["patient_id"])
    diab_types = dx[dx["diabetes_type"].notna()].groupby("patient_id")["diabetes_type"].nunique()
    record(
        d_sec,
        "Single diabetes type per patient",
        len(diab_types),
        int((diab_types > 1).sum()),
    )
    treated_dm = set(rx[rx["medication_name"].isin(GLUCOSE_LOWERING_AGENTS)]["patient_id"])
    max_by_test = {
        c: labs[labs["test_code"] == c].groupby("patient_id")["result_value"].max()
        for c in ("HBA1C", "FBG", "RBG")
    }
    non_dm = pat["patient_id"][~pat["patient_id"].isin(diab_pids)]
    mask_check(
        d_sec,
        "Non-diabetics: HbA1c < 6.5, FBG < 126, RBG < 200",
        (non_dm.map(max_by_test["HBA1C"]).fillna(0) >= 6.5)
        | (non_dm.map(max_by_test["FBG"]).fillna(0) >= 126)
        | (non_dm.map(max_by_test["RBG"]).fillna(0) >= 200),
        non_dm,
    )
    dm_series = pd.Series(sorted(diab_pids))
    mask_check(
        d_sec,
        "Diabetics: HbA1c >= 6.5 on record or glucose-lowering therapy",
        (dm_series.map(max_by_test["HBA1C"]).fillna(0) < 6.5) & ~dm_series.isin(treated_dm),
        dm_series,
    )
    mask_check(
        d_sec,
        "Glucose-lowering therapy only in diagnosed diabetics",
        rx["medication_name"].isin(GLUCOSE_LOWERING_AGENTS) & ~rx["patient_id"].isin(diab_pids),
        rx["prescription_id"],
    )

    # Anemia & Hematology
    h_sec = "Clinical: Anemia & Hematology"
    cbc = wide[wide["HB"].notna()]
    mask_check(h_sec, "MCHC = Hb / Hct * 100 (tol <= 0.06)", np.abs(cbc["HB"] / cbc["HCT"] * 100.0 - cbc["MCHC"]) > 0.06, cbc.index)
    mask_check(h_sec, "MCH = Hb * 10 / RBC (tol <= 0.06)", np.abs(cbc["HB"] * 10.0 / cbc["RBC"] - cbc["MCH"]) > 0.06, cbc.index)
    mask_check(h_sec, "MCV = Hct * 10 / RBC (tol <= 0.06)", np.abs(cbc["HCT"] * 10.0 / cbc["RBC"] - cbc["MCV"]) > 0.06, cbc.index)
    mask_check(
        h_sec,
        "MCHC (30-36.5) and MCV (68-102) physiologically plausible",
        ~cbc["MCHC"].between(30, 36.5) | ~cbc["MCV"].between(68, 102),
        cbc.index,
    )
    iron = wide[wide["TSAT"].notna()]
    mask_check(
        h_sec,
        "TSAT = Serum Iron / TIBC * 100 (tol <= 0.06)",
        np.abs(iron["IRON"] / iron["TIBC"] * 100.0 - iron["TSAT"]) > 0.06,
        iron.index,
    )

    # Electrolytes
    e_sec = "Clinical: Electrolytes"
    electrolyte_bounds = (
        ("NA", 125.0, 150.0),
        ("K", 2.8, 7.0),
        ("CL", 88.0, 116.0),
        ("HCO3", 10.0, 33.0),
        ("CA", 6.5, 11.8),
        ("PHOS", 1.8, 9.0),
        ("MG", 1.3, 3.2),
        ("ALB", 2.0, 5.3),
        ("URIC", 2.0, 12.0),
    )
    for code, lo, hi in electrolyte_bounds:
        sub_l = labs[labs["test_code"] == code]
        mask_check(
            e_sec,
            f"{code} within physiological bounds [{lo}, {hi}]",
            ~sub_l["result_value"].between(lo, hi),
            sub_l["result_id"],
        )
    ion = wide[wide["CL"].notna()]
    mask_check(
        e_sec,
        "Anion gap (Na - Cl - HCO3) between 5 and 22 mmol/L",
        ~(ion["NA"] - ion["CL"] - ion["HCO3"]).between(5, 22),
        ion.index,
    )

    # Blood Pressure & Vitals
    bp_sec = "Clinical: Blood Pressure & Vitals"
    htn_pids = set(dx[dx["diagnosis_code"].isin(["I10", "I12.9"])]["patient_id"])
    med_sbp = vit.groupby("patient_id")["systolic_bp"].median()
    non_htn = pat["patient_id"][~pat["patient_id"].isin(htn_pids)]
    mask_check(bp_sec, "Non-hypertensives: median SBP < 140 mmHg", non_htn.map(med_sbp) >= 140, non_htn)
    mask_check(
        bp_sec,
        "Pulse pressure SBP - DBP >= 25 mmHg",
        (vit["systolic_bp"] - vit["diastolic_bp"]) < 25,
        vit["vital_id"],
    )
    mask_check(
        bp_sec,
        "Vitals physiological ranges (SBP 80-220, HR 45-130, Temp 35.5-39, SpO2 90-100)",
        ~vit["systolic_bp"].between(80, 220)
        | ~vit["heart_rate"].between(45, 130)
        | ~vit["temperature"].between(35.5, 39.0)
        | ~vit["spo2"].between(90, 100),
        vit["vital_id"],
    )
    mask_check(
        bp_sec,
        "BMI = weight_kg / (height_cm/100)^2 (tol <= 0.06)",
        np.abs(vit["weight_kg"] / ((vit["height_cm"] / 100.0) ** 2) - vit["bmi"]) > 0.06,
        vit["vital_id"],
    )

    # Reference Ranges & Abnormal Flags (all 3.79M rows)
    ref_sec = "Clinical: Reference Ranges & Flags"
    exp_range = np.array([_ref_text(c, s) for c, s in zip(labs["test_code"], labs["sex"])])
    mask_check(
        ref_sec,
        "Reference range string matches test and patient sex",
        labs["reference_range"].values != exp_range,
        labs["result_id"],
    )
    bad_flag = np.zeros(len(labs), dtype=bool)
    vals = labs["result_value"].values
    texts = labs["result_text"].astype(str).values
    flags_arr = labs["result_flag"].values
    for (code, sx), idx_arr in labs.groupby(["test_code", "sex"]).indices.items():
        cat_info = LAB_REFERENCE_CATALOG[code]
        if cat_info["rng"] is None:
            tx = texts[idx_arr]
            want = np.where((tx == "Negative") | (tx == "None seen"), "N", "A")
        else:
            lo, hi = (
                cat_info["rng"][sx] if isinstance(cat_info["rng"], dict) else cat_info["rng"]
            )
            clo, chi = cat_info["crit"]
            x = vals[idx_arr]
            want = np.full(len(idx_arr), "N", dtype=object)
            if lo is not None:
                want[x < lo] = "L"
            if hi is not None:
                want[x > hi] = "H"
            if clo is not None:
                want[x < clo] = "LL"
            if chi is not None:
                want[x > chi] = "HH"
        bad_flag[idx_arr] = flags_arr[idx_arr] != want
    mask_check(ref_sec, "Result abnormal flag matches value, sex, and reference/critical range", bad_flag, labs["result_id"])

    # Per-patient longitudinal structures for CKD stage, Anemia, Rx, Dialysis, and Outcome checks
    inpatient_encs = set(enc[enc["encounter_type"] != "Outpatient"]["encounter_id"])
    aki_windows: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for row in dx[dx["notes"].fillna("").str.contains("episode_window=", regex=False)].itertuples():
        a0, a1 = row.notes.split("episode_window=")[1][:22].split("..")
        aki_windows[row.patient_id].append((a0, a1))

    egfr_sorted = labs[labs["test_code"] == "EGFR"].sort_values(["patient_id", "report_datetime"])
    egfr_obs_by_pat: dict[str, list[tuple[str, float, str, bool]]] = defaultdict(list)
    for pid, d_str, val, rt_str, enc_id in zip(
        egfr_sorted["patient_id"],
        egfr_sorted["coll_date"],
        egfr_sorted["result_value"],
        egfr_sorted["report_datetime"],
        egfr_sorted["encounter_id"],
    ):
        is_eligible = (
            enc_id not in inpatient_encs
            and not any(a0 <= d_str <= a1 for a0, a1 in aki_windows.get(pid, ()))
        )
        egfr_obs_by_pat[pid].append((d_str, float(val), rt_str, is_eligible))

    uacr_by_pat: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for row in labs[labs["test_code"] == "UACR"].sort_values(["patient_id", "collection_datetime"]).itertuples():
        uacr_by_pat[row.patient_id].append((row.coll_date, float(row.result_value)))

    # CKD Stage & Persistence
    ckd_sec = "Clinical: CKD Staging & Persistence"
    stage_dx = dx[dx["diagnosis_code"].isin(CKD_STAGE_ICD10)].sort_values(
        ["patient_id", "diagnosis_date"]
    )
    stage_idx = {code: STAGES.index(st) for code, st in CKD_STAGE_ICD10.items()}
    bad_win, bad_dmg, bad_alb_note, bad_stage_col = [], [], [], []
    prev_stage: dict[str, int] = {}
    for row in stage_dx.itertuples():
        s_idx = stage_idx[row.diagnosis_code]
        old_s = prev_stage.get(row.patient_id)
        prev_stage[row.patient_id] = s_idx
        a0, a1 = row.notes.split("evidence_window=")[1][:22].split("..")
        seg = [
            (d_str, _gcat(v))
            for d_str, v, _, ok in egfr_obs_by_pat.get(row.patient_id, [])
            if ok and a0 <= d_str <= a1
        ]
        same_side = (
            all(g >= s_idx for _, g in seg)
            if (old_s is None or s_idx > old_s)
            else all(g <= s_idx for _, g in seg)
        )
        if not seg or (date.fromisoformat(a1) - date.fromisoformat(a0)).days < 90 or a1 != row.diagnosis_date or not same_side:
            bad_win.append(row.diagnosis_id)
        if STAGES[s_idx] != row.ckd_stage:
            bad_stage_col.append(row.diagnosis_id)
        if s_idx < 2:
            hist_uacr = [x for d_str, x in uacr_by_pat.get(row.patient_id, []) if d_str <= row.diagnosis_date]
            if not ((hist_uacr and hist_uacr[-1] >= 30.0) or "structural/pathological marker" in str(row.notes)):
                bad_dmg.append(row.diagnosis_id)
        if "; albuminuria A" in str(row.notes):
            cat_txt = row.notes.split("; albuminuria ")[1][:2]
            u_val = float(row.notes.split("(UACR ")[1].split(" ")[0])
            hist_uacr = [y for d_str, y in uacr_by_pat.get(row.patient_id, []) if d_str <= row.diagnosis_date]
            if _acat(u_val) != cat_txt or not hist_uacr or abs(hist_uacr[-1] - u_val) > 0.05:
                bad_alb_note.append(row.diagnosis_id)

    record(ckd_sec, "CKD stage diagnosis backed by >= 90-day persistent eligible eGFR", len(stage_dx), len(bad_win), ids=bad_win)
    record(ckd_sec, "diagnoses.ckd_stage matches ICD-10 stage code", len(stage_dx), len(bad_stage_col), ids=bad_stage_col)
    record(ckd_sec, "G1/G2 CKD diagnoses have kidney damage evidence", int(stage_dx["ckd_stage"].isin(["G1", "G2"]).sum()), len(bad_dmg), ids=bad_dmg)
    record(ckd_sec, "Documented albuminuria A category matches latest UACR", len(stage_dx), len(bad_alb_note), ids=bad_alb_note)

    # Dialysis chronology
    dial_sec = "Clinical: Dialysis Chronology"
    hd_rx = rx[rx["medication_name"] == "Haemodialysis session (4 hours)"].groupby("patient_id")["prescription_date"].min()
    dial_mismatch = sum(hd_rx.get(p) != d for p, d in dial_start.items()) + len(set(hd_rx.index) - set(dial_start.index))
    record(dial_sec, "N18.6 diagnosis date aligns with Haemodialysis prescription start", len(dial_start), dial_mismatch)
    dr_enc = enc[enc["encounter_type"] == "Dialysis Review"]
    mask_check(
        dial_sec,
        "Dialysis Review encounters only after dialysis initiation",
        ~(dr_enc["encounter_date"] > dr_enc["patient_id"].map(dial_start).fillna("9999")),
        dr_enc["encounter_id"],
    )
    dial_spec = rep[rep["specimen_type"].str.contains("dialysis", regex=False)]
    mask_check(
        dial_sec,
        "Pre/post-dialysis lab reports only on/after dialysis start",
        ~(dial_spec["collection_datetime"].str[:10] >= dial_spec["patient_id"].map(dial_start).fillna("9999")),
        dial_spec["lab_report_id"],
    )
    last_egfr_before_dial = {
        p: ([v for d_str, v, _, _ in egfr_obs_by_pat.get(p, []) if d_str < start] or [None])[-1]
        for p, start in dial_start.items()
    }
    bad_pre_dial_egfr = [p for p, v in last_egfr_before_dial.items() if v is None or v >= 15.0]
    record(dial_sec, "Last eGFR prior to dialysis initiation < 15", len(last_egfr_before_dial), len(bad_pre_dial_egfr), ids=bad_pre_dial_egfr)

    pp_creat = wide[["CREAT"]].join(rep.set_index("lab_report_id")[["encounter_id", "specimen_type"]])
    pre_c = pp_creat[pp_creat["specimen_type"] == "Serum (pre-dialysis)"].set_index("encounter_id")["CREAT"]
    post_c = pp_creat[pp_creat["specimen_type"] == "Serum (post-dialysis)"].set_index("encounter_id")["CREAT"]
    record(dial_sec, "Post-dialysis creatinine lower than pre-dialysis creatinine", len(pre_c), int((post_c.reindex(pre_c.index) >= pre_c).sum()))

    # Medication chronology & safety + anemia Hb link
    med_sec = "Clinical: Medication Chronology & Safety"
    series: dict[tuple[str, str], list[tuple[str, float]]] = defaultdict(list)
    for code in ("HB", "EGFR", "K", "FERRITIN", "TSAT"):
        sub_c = labs[labs["test_code"] == code].sort_values(["patient_id", "collection_datetime"])
        for row in sub_c.itertuples():
            series[(row.patient_id, code)].append((row.coll_date, float(row.result_value)))

    def _latest_val(pid: str, code: str, d_str: str) -> float | None:
        arr = series.get((pid, code))
        if not arr:
            return None
        pos = bisect_right(arr, (d_str, float("inf")))
        return arr[pos - 1][1] if pos else None

    anemia_dx = dx[dx["diagnosis_code"].isin(["D63.1", "D50.9"])]
    bad_anemia = [
        row.diagnosis_id
        for row in anemia_dx.itertuples()
        if (_latest_val(row.patient_id, "HB", row.diagnosis_date) or 99.0)
        >= (13.0 if sex_map.get(row.patient_id) == "M" else 12.0)
    ]
    record(h_sec, "Anemia diagnosis supported by low prior hemoglobin", len(anemia_dx), len(bad_anemia), ids=bad_anemia)

    rx_sorted = rx.sort_values(["patient_id", "prescription_date", "prescription_id"]).copy()
    last_stat = rx_sorted.groupby(["patient_id", "medication_name"])["medication_status"].shift()
    rx_sorted["new_start"] = last_stat.isna() | (last_stat == "Discontinued")
    dx_codes_by_pat: dict[str, set[str]] = defaultdict(set)
    for row in dx.itertuples():
        dx_codes_by_pat[row.patient_id].add(row.diagnosis_code)
    t1_pids = set(dx[dx["diabetes_type"] == "Type 1"]["patient_id"])
    t2_pids = set(dx[dx["diabetes_type"] == "Type 2"]["patient_id"])
    staged_pids = set(stage_dx["patient_id"])

    med_rule_counts: Counter[str] = Counter()
    med_rule_bad: dict[str, list[str]] = defaultdict(list)
    for row in rx_sorted.itertuples():
        d_str, pid, drug = row.prescription_date, row.patient_id, row.medication_name
        eg_v, k_v = _latest_val(pid, "EGFR", d_str), _latest_val(pid, "K", d_str)
        on_dial = pid in dial_start.index and d_str >= dial_start[pid]

        def _rx_rule(label: str, cond_bad: bool) -> None:
            med_rule_counts[label] += 1
            if cond_bad:
                med_rule_bad[label].append(row.prescription_id)

        if drug == "Metformin":
            _rx_rule("Metformin: T2D, non-dialysis, eGFR >= 30", pid not in t2_pids or on_dial or (eg_v or 99.0) < 30.0)
        if drug in SGLT2_AGENTS:
            _rx_rule("SGLT2i: not T1D and non-dialysis", pid in t1_pids or on_dial)
            if row.new_start:
                _rx_rule("SGLT2i initiation: eGFR >= 20", (eg_v or 99.0) < 20.0)
        if drug == "Finerenone" and row.new_start:
            _rx_rule("Finerenone initiation: T2D, eGFR >= 25, K <= 4.8", pid not in t2_pids or (eg_v or 0.0) < 25.0 or (k_v or 4.0) > 4.8)
        if drug == "Spironolactone":
            _rx_rule("Spironolactone: Heart failure (I50.9), eGFR >= 30, non-dialysis", "I50.9" not in dx_codes_by_pat[pid] or (eg_v or 99.0) < 30.0 or on_dial)
        if drug in RASI_AGENTS and row.new_start:
            _rx_rule("RASi initiation: K <= 5.0", (k_v or 4.0) > 5.0)
        if drug in ("Epoetin alfa", "Darbepoetin alfa") and row.new_start:
            _rx_rule("ESA initiation: Hb < 10 and confirmed CKD", (_latest_val(pid, "HB", d_str) or 99.0) >= 10.0 or pid not in staged_pids)
        if drug in ("Iron sucrose", "Heparin (unfractionated)", "Haemodialysis session (4 hours)"):
            _rx_rule("Dialysis-only treatment: only on/after dialysis initiation", not on_dial)

    for label in sorted(med_rule_counts):
        record(med_sec, label, med_rule_counts[label], len(med_rule_bad[label]), ids=med_rule_bad[label])
    rasi_per_pat = rx[rx["medication_name"].isin(RASI_AGENTS)].groupby("patient_id")["medication_name"].nunique()
    record(med_sec, "At most one ACEi/ARB agent per patient", len(rasi_per_pat), int((rasi_per_pat > 1).sum()))
    mask_check(
        med_sec,
        "No contraindicated nephrotoxic agents (NSAIDs/nitrofurantoin/glyburide)",
        rx["medication_name"].str.contains("Ibuprofen|Diclofenac|Naproxen|Nitrofurantoin|Glibenclamide|Glyburide", case=False, regex=True),
        rx["prescription_id"],
    )

    # 5. Outcome & Split Validation (Step 5)
    ml_summary: dict[str, Any] = {}
    if validate_ml_artifacts and (root / "ML_Dataset").exists():
        ml_sec = "ML Outcomes & Splits"
        splits_df = _read_csv_raw(root / "ML_Dataset" / "patient_split_assignments.csv")
        ex_df = _read_csv_raw(root / "ML_Dataset" / "prediction_examples.csv")
        lab_df = _read_csv_raw(root / "ML_Dataset" / "synthetic_outcome_labels.csv")

        split_counts = {str(k): int(v) for k, v in splits_df["split"].value_counts().items()}
        mask_check(ml_sec, "Each patient assigned to exactly one split", splits_df["patient_id"].duplicated(), splits_df["patient_id"])
        expected_splits = {
            "train": int(round(expected_patients * 0.70)),
            "validation": int(round(expected_patients * 0.15)),
            "test": int(round(expected_patients * 0.15)),
        }
        split_diff = sum(abs(split_counts.get(k, 0) - v) for k, v in expected_splits.items())
        record(ml_sec, "70/15/15 patient-level split counts", expected_patients, split_diff, note=str(split_counts))

        pat_split_map = splits_df.set_index("patient_id")["split"]
        mask_check(ml_sec, "Example split matches patient split", ex_df["split"] != ex_df["patient_id"].map(pat_split_map), ex_df["example_id"])
        mask_check(ml_sec, "No duplicate (patient_id, index_datetime, horizon)", lab_df.duplicated(["patient_id", "index_datetime", "prediction_horizon_days"]), lab_df["example_id"])
        mask_check(ml_sec, "Eligibility flag consistent with non-null outcome_label", lab_df["eligible_for_training"].astype(bool) != lab_df["outcome_label"].notna(), lab_df["example_id"])
        mask_check(
            ml_sec,
            "t0 strictly before dialysis initiation",
            ex_df["index_datetime"].str[:10] >= ex_df["patient_id"].map(dial_start).fillna("9999"),
            ex_df["example_id"],
        )

        # Independently re-derive ALL eligible 90d and 180d outcome labels from canonical tables
        conf_stages: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for row in stage_dx.itertuples():
            conf_stages[row.patient_id].append((row.diagnosis_date, row.ckd_stage))

        label_mismatches: list[str] = []
        eligible_rows = lab_df[lab_df["eligible_for_training"].astype(bool)]
        for row in eligible_rows.itertuples():
            t0 = row.index_datetime
            t0d = t0[:10]
            horizon_end = (date.fromisoformat(t0d) + timedelta(days=int(row.prediction_horizon_days))).isoformat()
            pat_egfr = egfr_obs_by_pat.get(row.patient_id, [])
            known = [(d_str, v) for d_str, v, rt_str, ok in pat_egfr if ok and rt_str <= t0]
            if not known:
                label_mismatches.append(row.example_id)
                continue
            last_d = date.fromisoformat(known[-1][0])
            recent = [v for d_str, v in known if (last_d - date.fromisoformat(d_str)).days <= 180][-3:]
            base = round(statistics.median(recent), 1)
            stgs = [s for d_str, s in conf_stages.get(row.patient_id, []) if d_str <= t0d]
            c0 = STAGES.index(stgs[-1]) if stgs else None
            fut = [(d_str, v) for d_str, v, _, ok in pat_egfr if ok and d_str > t0d]
            d_dial = dial_start.get(row.patient_id)
            hit = d_dial is not None and t0d < d_dial <= horizon_end
            for i, (d_str, v) in enumerate(fut):
                if d_str > horizon_end or hit:
                    break
                crit_preds = (
                    lambda val: base >= 15 and val < 15 and val <= 0.75 * base,
                    lambda val: val <= 0.70 * base,
                    lambda val: c0 is not None and _gcat(val) > c0 and val <= 0.75 * base,
                )
                for pred in crit_preds:
                    if not pred(v):
                        continue
                    confirmed = None
                    for d2, v2 in fut[i + 1 :]:
                        if not pred(v2):
                            confirmed = False
                            break
                        if (date.fromisoformat(d2) - date.fromisoformat(d_str)).days >= 90:
                            confirmed = True
                            break
                    if confirmed is None and d_dial is not None and d_dial > d_str:
                        confirmed = True
                    if confirmed:
                        hit = True
                        break
            if int(hit) != int(row.outcome_label):
                label_mismatches.append(row.example_id)

        record(
            ml_sec,
            "All eligible 90d & 180d outcome labels independently re-derived from canonical CSVs",
            len(eligible_rows),
            len(label_mismatches),
            ids=label_mismatches,
        )

        # Positive / negative / ineligibility counts
        pos_90 = int(((lab_df["prediction_horizon_days"] == 90) & (lab_df["outcome_label"] == 1)).sum())
        neg_90 = int(((lab_df["prediction_horizon_days"] == 90) & (lab_df["outcome_label"] == 0)).sum())
        inelig_90 = int(((lab_df["prediction_horizon_days"] == 90) & (~lab_df["eligible_for_training"].astype(bool))).sum())
        pos_180 = int(((lab_df["prediction_horizon_days"] == 180) & (lab_df["outcome_label"] == 1)).sum())
        neg_180 = int(((lab_df["prediction_horizon_days"] == 180) & (lab_df["outcome_label"] == 0)).sum())
        inelig_180 = int(((lab_df["prediction_horizon_days"] == 180) & (~lab_df["eligible_for_training"].astype(bool))).sum())
        record(
            ml_sec,
            f"At least {min_positive_90d} eligible positive 90-day prediction examples",
            1,
            int(pos_90 < min_positive_90d),
            note=f"90d eligible: pos={pos_90}, neg={neg_90}, inelig={inelig_90}; 180d eligible: pos={pos_180}, neg={neg_180}, inelig={inelig_180}",
        )

        ml_summary = {
            "total_prediction_examples": int(len(ex_df)),
            "split_patient_counts": split_counts,
            "horizon_90d": {
                "positive": pos_90,
                "negative": neg_90,
                "ineligible": inelig_90,
                "ineligibility_reasons": {
                    str(k): int(v)
                    for k, v in lab_df[
                        (lab_df["prediction_horizon_days"] == 90) & (~lab_df["eligible_for_training"].astype(bool))
                    ]["ineligibility_reason"].value_counts().items()
                },
                "outcome_types": {
                    str(k): int(v)
                    for k, v in lab_df[
                        (lab_df["prediction_horizon_days"] == 90) & (lab_df["eligible_for_training"].astype(bool))
                    ]["outcome_type"].value_counts().items()
                },
            },
            "horizon_180d": {
                "positive": pos_180,
                "negative": neg_180,
                "ineligible": inelig_180,
                "ineligibility_reasons": {
                    str(k): int(v)
                    for k, v in lab_df[
                        (lab_df["prediction_horizon_days"] == 180) & (~lab_df["eligible_for_training"].astype(bool))
                    ]["ineligibility_reason"].value_counts().items()
                },
                "outcome_types": {
                    str(k): int(v)
                    for k, v in lab_df[
                        (lab_df["prediction_horizon_days"] == 180) & (lab_df["eligible_for_training"].astype(bool))
                    ]["outcome_type"].value_counts().items()
                },
            },
        }

    summary_counts = Counter(c.status for c in checks)
    return {
        "dataset_root": str(root),
        "table_row_counts": table_row_counts,
        "total_canonical_rows": int(sum(table_row_counts.values())),
        "missing_values_summary": missing_values_summary,
        "summary": {
            "total_checks": len(checks),
            "passed": int(summary_counts.get("PASS", 0)),
            "failed": int(summary_counts.get("FAIL", 0)),
            "flagged": int(summary_counts.get("FLAG", 0)),
        },
        "ml_summary": ml_summary,
        "checks": [c.to_dict() for c in checks],
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Validate Dataset v1.1 independently.")
    parser.add_argument("--root", type=Path, default=DEFAULT_V1_1_ROOT)
    parser.add_argument("--out-json", type=Path, default=Path("docs/v1_1_validation_results.json"))
    args = parser.parse_args()

    result = validate_v1_1_dataset(args.root)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    print("ML summary:", json.dumps(result["ml_summary"], indent=2))
    for item in result["checks"]:
        if item["status"] != "PASS":
            print(f"[{item['status']}] {item['section']} :: {item['check']} -> failed={item['failed']} flagged={item['flagged']} {item['note']}")

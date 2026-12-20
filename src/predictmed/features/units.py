"""Deterministic unit normalization and safe conversion for PredictMed."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from predictmed.schemas.lab_event import LabEvent
from predictmed.schemas.renal import normalize_unit_text


ConversionStatus = Literal[
    "exact",
    "converted",
    "qualitative_unconverted",
    "null_value",
    "missing_unit",
    "unsupported_unit",
]


CANONICAL_UNITS: dict[str, str | None] = {
    # Primary kidney
    "EGFR": "mL/min/1.73 m2",
    "CREAT": "mg/dL",
    "UACR": "mg/g",
    # Other renal
    "UALB": "mg/L",
    "UCREAT": "mg/dL",
    "UPROT": "mg/dL",
    "UPCR": "mg/g",
    "UPROT_DS": None,
    "URINE_PRO": None,
    "URINE_GLU": None,
    "URINE_BLOOD": None,
    "URINE_CAST": None,
    "URINE_RBC": "/HPF",
    "URINE_WBC": "/HPF",
    "BUN": "mg/dL",
    "UREA": "mg/dL",
    "NA": "mmol/L",
    "K": "mmol/L",
    "CL": "mmol/L",
    "HCO3": "mmol/L",
    "PHOS": "mg/dL",
    "CA": "mg/dL",
    "MG": "mg/dL",
    "ALB": "g/dL",
    "URIC": "mg/dL",
    "UPH": "pH",
    "USG": "ratio",
    # Glycemic
    "HBA1C": "%",
    "FBS": "mg/dL",
    "FBG": "mg/dL",
    "RBG": "mg/dL",
    "PPBS": "mg/dL",
    "PPBG": "mg/dL",
    "EAG": "mg/dL",
    # Hematology & CKD-MBD / Iron
    "HB": "g/dL",
    "HCT": "%",
    "RBC": "million/uL",
    "WBC": "10^3/uL",
    "PLT": "10^3/uL",
    "MCV": "fL",
    "MCH": "pg",
    "MCHC": "g/dL",
    "FERRITIN": "ng/mL",
    "IRON": "ug/dL",
    "TIBC": "ug/dL",
    "TSAT": "%",
    "PTH": "pg/mL",
    "VITD": "ng/mL",
    # Vitals
    "SYSTOLIC_BP": "mmHg",
    "DIASTOLIC_BP": "mmHg",
    "HEART_RATE": "bpm",
    "RESPIRATORY_RATE": "breaths/min",
    "TEMPERATURE": "C",
    "SPO2": "%",
    "HEIGHT_CM": "cm",
    "WEIGHT_KG": "kg",
    "BMI": "kg/m2",
}

QUALITATIVE_TEST_CODES: frozenset[str] = frozenset(
    {"UPROT_DS", "URINE_PRO", "URINE_GLU", "URINE_BLOOD", "URINE_CAST"}
)

# Explicit deterministic linear conversion factors: (test_code, normalized_unit) -> multiplier
_CONVERSION_FACTORS: dict[tuple[str, str], float] = {
    # eGFR equivalence formatting
    ("EGFR", "ml/min/1.73 m2"): 1.0,
    ("EGFR", "ml/min/1.73m2"): 1.0,
    # Serum creatinine: MW = 113.12 g/mol -> 1 mg/dL = 88.42 umol/L
    ("CREAT", "mg/dl"): 1.0,
    ("CREAT", "umol/l"): 1.0 / 88.42,
    ("CREAT", "micromol/l"): 1.0 / 88.42,
    # UACR: 1 mg/mmol = 8.84 mg/g
    ("UACR", "mg/g"): 1.0,
    ("UACR", "mg/mmol"): 8.84,
    # Urine albumin -> mg/L
    ("UALB", "mg/l"): 1.0,
    ("UALB", "mg/dl"): 10.0,
    ("UALB", "g/l"): 1000.0,
    # Urine creatinine -> mg/dL (MW = 113.12 g/mol -> 1 mmol/L = 11.312 mg/dL)
    ("UCREAT", "mg/dl"): 1.0,
    ("UCREAT", "mmol/l"): 11.312,
    # Urine protein concentration -> mg/dL (refuses 24h mass units like mg/24h)
    ("UPROT", "mg/dl"): 1.0,
    ("UPROT", "mg/l"): 0.1,
    ("UPROT", "g/l"): 100.0,
    ("UPROT", "g/dl"): 1000.0,
    # BUN -> mg/dL (urea nitrogen 28.01 mg/mmol)
    ("BUN", "mg/dl"): 1.0,
    ("BUN", "mmol/l"): 2.801,
    # Urea -> mg/dL (MW = 60.06 g/mol)
    ("UREA", "mg/dl"): 1.0,
    ("UREA", "mmol/l"): 6.006,
    # Electrolytes (monovalent: 1 mEq/L == 1 mmol/L)
    ("NA", "mmol/l"): 1.0,
    ("NA", "meq/l"): 1.0,
    ("K", "mmol/l"): 1.0,
    ("K", "meq/l"): 1.0,
    ("CL", "mmol/l"): 1.0,
    ("CL", "meq/l"): 1.0,
    ("HCO3", "mmol/l"): 1.0,
    ("HCO3", "meq/l"): 1.0,
    # Phosphorus -> mg/dL (MW = 30.97 g/mol)
    ("PHOS", "mg/dl"): 1.0,
    ("PHOS", "mmol/l"): 3.097,
    # Calcium -> mg/dL (MW = 40.08 g/mol)
    ("CA", "mg/dl"): 1.0,
    ("CA", "mmol/l"): 4.008,
    # Serum albumin -> g/dL
    ("ALB", "g/dl"): 1.0,
    ("ALB", "g/l"): 0.1,
    # Uric acid -> mg/dL (MW = 168.11 -> 1 mg/dL = 59.48 umol/L)
    ("URIC", "mg/dl"): 1.0,
    ("URIC", "umol/l"): 1.0 / 59.48,
    ("URIC", "micromol/l"): 1.0 / 59.48,
    # Urine pH & specific gravity
    ("UPH", "ph"): 1.0,
    ("USG", "ratio"): 1.0,
    ("USG", "1"): 1.0,
    # Glycemic parameters (glucose MW = 180.18 -> 1 mmol/L = 18.0182 mg/dL)
    ("HBA1C", "%"): 1.0,
    ("FBS", "mg/dl"): 1.0,
    ("FBS", "mmol/l"): 18.0182,
    ("FBG", "mg/dl"): 1.0,
    ("FBG", "mmol/l"): 18.0182,
    ("RBG", "mg/dl"): 1.0,
    ("RBG", "mmol/l"): 18.0182,
    ("PPBS", "mg/dl"): 1.0,
    ("PPBS", "mmol/l"): 18.0182,
    ("PPBG", "mg/dl"): 1.0,
    ("PPBG", "mmol/l"): 18.0182,
    ("EAG", "mg/dl"): 1.0,
    ("EAG", "mmol/l"): 18.0182,
    # Extended v1.1 renal / urinalysis / electrolyte / hematology / CKD-MBD parameters
    ("UPCR", "mg/g"): 1.0,
    ("UPCR", "mg/mmol"): 8.84,
    ("UPCR", "g/g"): 1000.0,
    ("URINE_RBC", "/hpf"): 1.0,
    ("URINE_RBC", "cells/hpf"): 1.0,
    ("URINE_WBC", "/hpf"): 1.0,
    ("URINE_WBC", "cells/hpf"): 1.0,
    ("MG", "mg/dl"): 1.0,
    ("MG", "mmol/l"): 2.4305,
    ("MG", "meq/l"): 1.21525,
    ("HB", "g/dl"): 1.0,
    ("HB", "g/l"): 0.1,
    ("HCT", "%"): 1.0,
    ("RBC", "million/ul"): 1.0,
    ("RBC", "10^6/ul"): 1.0,
    ("RBC", "10^12/l"): 1.0,
    ("WBC", "10^3/ul"): 1.0,
    ("WBC", "10^9/l"): 1.0,
    ("PLT", "10^3/ul"): 1.0,
    ("PLT", "10^9/l"): 1.0,
    ("MCV", "fl"): 1.0,
    ("MCH", "pg"): 1.0,
    ("MCHC", "g/dl"): 1.0,
    ("MCHC", "g/l"): 0.1,
    ("FERRITIN", "ng/ml"): 1.0,
    ("FERRITIN", "ug/l"): 1.0,
    ("IRON", "ug/dl"): 1.0,
    ("IRON", "umol/l"): 5.5845,
    ("TIBC", "ug/dl"): 1.0,
    ("TIBC", "umol/l"): 5.5845,
    ("TSAT", "%"): 1.0,
    ("PTH", "pg/ml"): 1.0,
    ("PTH", "ng/l"): 1.0,
    ("VITD", "ng/ml"): 1.0,
    ("VITD", "nmol/l"): 0.4006,
    # Vitals
    ("SYSTOLIC_BP", "mmhg"): 1.0,
    ("DIASTOLIC_BP", "mmhg"): 1.0,
    ("HEART_RATE", "bpm"): 1.0,
    ("RESPIRATORY_RATE", "breaths/min"): 1.0,
    ("TEMPERATURE", "c"): 1.0,
    ("TEMPERATURE", "°c"): 1.0,
    ("SPO2", "%"): 1.0,
    ("HEIGHT_CM", "cm"): 1.0,
    ("WEIGHT_KG", "kg"): 1.0,
    ("BMI", "kg/m2"): 1.0,
}


class UnitConversionResult(BaseModel):
    """Result of standardizing one measurement while preserving original values."""

    model_config = ConfigDict(extra="forbid")

    test_code: str
    original_value: float | None
    original_unit: str | None
    standardized_value: float | None = None
    standardized_unit: str | None = None
    conversion_applied: bool = False
    conversion_status: ConversionStatus
    error_message: str | None = None


def standardize_measurement(
    test_code: str,
    value: float | None,
    unit: str | None,
) -> UnitConversionResult:
    """Safely convert a numeric value to its canonical unit without guessing.

    Original value and unit are always preserved verbatim on the result object.
    Unsupported, ambiguous, or missing units on numeric tests return
    ``standardized_value=None`` with an explicit error message.
    """
    code = test_code.strip().upper()

    if code in QUALITATIVE_TEST_CODES:
        return UnitConversionResult(
            test_code=code,
            original_value=value,
            original_unit=unit,
            standardized_value=None,
            standardized_unit=None,
            conversion_applied=False,
            conversion_status="qualitative_unconverted",
        )

    canonical_unit = CANONICAL_UNITS.get(code)
    if value is None:
        return UnitConversionResult(
            test_code=code,
            original_value=None,
            original_unit=unit,
            standardized_value=None,
            standardized_unit=canonical_unit,
            conversion_applied=False,
            conversion_status="null_value",
        )

    if canonical_unit is None and code not in CANONICAL_UNITS:
        return UnitConversionResult(
            test_code=code,
            original_value=value,
            original_unit=unit,
            standardized_value=None,
            standardized_unit=None,
            conversion_applied=False,
            conversion_status="unsupported_unit",
            error_message=f"Unsupported test_code {code!r} for unit standardization.",
        )

    norm_unit = normalize_unit_text(unit)
    if norm_unit is None:
        return UnitConversionResult(
            test_code=code,
            original_value=value,
            original_unit=unit,
            standardized_value=None,
            standardized_unit=None,
            conversion_applied=False,
            conversion_status="missing_unit",
            error_message=f"Missing unit for numeric test_code={code!r}; refusing to guess.",
        )

    factor = _CONVERSION_FACTORS.get((code, norm_unit))
    if factor is None:
        return UnitConversionResult(
            test_code=code,
            original_value=value,
            original_unit=unit,
            standardized_value=None,
            standardized_unit=None,
            conversion_applied=False,
            conversion_status="unsupported_unit",
            error_message=(
                f"Unsupported or ambiguous unit {unit!r} for test_code={code!r} "
                f"(expected compatible with {canonical_unit!r})."
            ),
        )

    converted = float(value) * factor
    canonical_norm = normalize_unit_text(canonical_unit)
    was_converted = factor != 1.0 or (norm_unit != canonical_norm) or (unit != canonical_unit)
    return UnitConversionResult(
        test_code=code,
        original_value=float(value),
        original_unit=unit,
        standardized_value=converted,
        standardized_unit=canonical_unit,
        conversion_applied=was_converted,
        conversion_status="converted" if factor != 1.0 else "exact",
    )


def standardize_lab_event(event: LabEvent) -> UnitConversionResult:
    """Apply the canonical unit-standardization rules to a streaming Kafka LabEvent."""
    return standardize_measurement(
        test_code=event.test_code,
        value=event.value,
        unit=event.unit,
    )

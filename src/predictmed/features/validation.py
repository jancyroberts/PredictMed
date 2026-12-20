"""Laboratory data validation, qualitative encoding, and duplicate handling."""

from __future__ import annotations

import math
from statistics import median
from typing import Iterable

from pydantic import BaseModel, ConfigDict


# Conservative biological sanity bounds in canonical standardized units.
# Values outside these bounds are flagged and excluded from trend math,
# while raw records remain untouched in Iceberg.
PLAUSIBILITY_BOUNDS: dict[str, tuple[float, float, bool, bool]] = {
    # code: (min_val, max_val, min_inclusive, max_inclusive)
    "EGFR": (0.0, 200.0, False, True),
    "CREAT": (0.0, 30.0, False, True),
    "UACR": (0.0, 20000.0, True, True),
    "UALB": (0.0, 50000.0, True, True),
    "UCREAT": (0.0, 1000.0, False, True),
    "UPROT": (0.0, 10000.0, True, True),
    "BUN": (0.0, 250.0, False, True),
    "UREA": (0.0, 500.0, False, True),
    "NA": (90.0, 200.0, True, True),
    "K": (1.5, 10.0, True, True),
    "CL": (50.0, 150.0, True, True),
    "HCO3": (3.0, 55.0, True, True),
    "PHOS": (0.0, 20.0, False, True),
    "CA": (2.0, 20.0, True, True),
    "ALB": (0.0, 8.0, False, True),
    "URIC": (0.0, 30.0, True, True),
    "UPH": (3.5, 9.5, True, True),
    "USG": (1.000, 1.060, True, True),
    "HBA1C": (2.0, 25.0, True, True),
    "FBS": (10.0, 1500.0, True, True),
    "FBG": (10.0, 1500.0, True, True),
    "RBG": (10.0, 1500.0, True, True),
    "PPBS": (10.0, 1500.0, True, True),
    "PPBG": (10.0, 1500.0, True, True),
    "EAG": (10.0, 1000.0, True, True),
    "UPCR": (0.0, 50000.0, True, True),
    "URINE_RBC": (0.0, 1000.0, True, True),
    "URINE_WBC": (0.0, 1000.0, True, True),
    "MG": (0.4, 8.0, True, True),
    "HB": (2.0, 25.0, True, True),
    "HCT": (8.0, 75.0, True, True),
    "RBC": (1.0, 10.0, True, True),
    "WBC": (0.1, 200.0, True, True),
    "PLT": (5.0, 2500.0, True, True),
    "MCV": (40.0, 150.0, True, True),
    "MCH": (10.0, 60.0, True, True),
    "MCHC": (20.0, 45.0, True, True),
    "FERRITIN": (1.0, 10000.0, True, True),
    "IRON": (5.0, 1000.0, True, True),
    "TIBC": (50.0, 1000.0, True, True),
    "TSAT": (1.0, 100.0, True, True),
    "PTH": (1.0, 3000.0, True, True),
    "VITD": (2.0, 250.0, True, True),
    "SYSTOLIC_BP": (40.0, 300.0, True, True),
    "DIASTOLIC_BP": (20.0, 200.0, True, True),
    "HEART_RATE": (20.0, 260.0, True, True),
    "RESPIRATORY_RATE": (4.0, 70.0, True, True),
    "TEMPERATURE": (25.0, 45.0, True, True),
    "SPO2": (30.0, 100.0, True, True),
    "HEIGHT_CM": (40.0, 260.0, True, True),
    "WEIGHT_KG": (10.0, 350.0, True, True),
    "BMI": (8.0, 100.0, True, True),
}

UPROT_DS_ORDINAL_MAP: dict[str, float] = {
    "negative": 0.0,
    "neg": 0.0,
    "nil": 0.0,
    "trace": 0.5,
    "1+": 1.0,
    "+1": 1.0,
    "2+": 2.0,
    "+2": 2.0,
    "3+": 3.0,
    "+3": 3.0,
    "4+": 4.0,
    "+4": 4.0,
}


class PlausibilityCheckResult(BaseModel):
    """Outcome of biological/numerical plausibility validation."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    reason: str | None = None


def validate_plausible_value(test_code: str, value: float | None) -> PlausibilityCheckResult:
    """Validate that a standardized numeric value is finite and within sanity bounds."""
    if value is None:
        return PlausibilityCheckResult(is_valid=False, reason="Value is null")
    if not math.isfinite(value):
        return PlausibilityCheckResult(is_valid=False, reason="Non-finite float value")

    code = test_code.strip().upper()
    bounds = PLAUSIBILITY_BOUNDS.get(code)
    if bounds is None:
        return PlausibilityCheckResult(is_valid=True)

    low, high, low_inc, high_inc = bounds
    too_low = value < low if low_inc else value <= low
    too_high = value > high if high_inc else value >= high
    if too_low or too_high:
        return PlausibilityCheckResult(
            is_valid=False,
            reason=f"Value {value} for {code} outside plausible bounds ({low}, {high}).",
        )
    return PlausibilityCheckResult(is_valid=True)


def encode_uprot_ds_ordinal(result_text: str | None) -> float | None:
    """Map qualitative dipstick urine protein strings to an explicit ordinal scale."""
    if result_text is None:
        return None
    key = " ".join(result_text.strip().lower().split())
    return UPROT_DS_ORDINAL_MAP.get(key)


def aggregate_duplicate_timestamp_values(values: Iterable[float]) -> float:
    """Deterministically resolve distinct replicates at the same collection timestamp."""
    sorted_vals = sorted(float(v) for v in values)
    if not sorted_vals:
        raise ValueError("Cannot aggregate empty duplicate values")
    return float(median(sorted_vals))

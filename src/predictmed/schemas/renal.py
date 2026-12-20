"""Shared dependency-neutral kidney test codes and unit text normalization."""

from __future__ import annotations


CORE_KIDNEY_TEST_CODES: tuple[str, ...] = (
    "EGFR",
    "CREAT",
    "UACR",
    "UALB",
    "UCREAT",
    "UPROT",
    "UPROT_DS",
)

RENAL_PANEL_TEST_CODES: frozenset[str] = frozenset(
    {
        *CORE_KIDNEY_TEST_CODES,
        "BUN",
        "UREA",
        "NA",
        "K",
        "CL",
        "HCO3",
        "PHOS",
        "CA",
        "ALB",
        "URIC",
        "UPH",
        "USG",
    }
)


def normalize_unit_text(unit: str | None) -> str | None:
    """Normalize unit whitespace, superscript '²', and case for comparison."""
    if unit is None:
        return None
    stripped = unit.strip()
    if not stripped:
        return None
    normalized = stripped.replace("²", "2").replace("µ", "u").replace("μ", "u")
    return " ".join(normalized.split()).lower()

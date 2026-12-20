"""FastAPI router package."""

from predictmed.api.routers import (
    agents,
    care_management,
    experiments,
    forecast,
    health,
    insurance,
    kidney,
    ml,
    patients,
    timelines,
)

__all__ = [
    "agents",
    "care_management",
    "experiments",
    "forecast",
    "health",
    "insurance",
    "kidney",
    "ml",
    "patients",
    "timelines",
]

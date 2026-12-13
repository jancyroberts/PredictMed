"""FastAPI router package."""

from predictmed.api.routers import health, insurance, kidney, patients, timelines

__all__ = ["health", "insurance", "kidney", "patients", "timelines"]

"""PredictMed Stage 2 read-only FastAPI backend package."""

from predictmed.api.app import app, create_app

__all__ = ["app", "create_app"]

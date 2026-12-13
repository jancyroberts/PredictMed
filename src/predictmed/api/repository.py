"""Read-only Iceberg lakehouse repository backed by PyIceberg REST + PyArrowFileIO."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any, Protocol

from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.expressions import EqualTo

from predictmed.api.config import ApiSettings
from predictmed.api.errors import LakehouseUnavailableError

logger = logging.getLogger(__name__)


class PatientLakehouseRepository(Protocol):
    """Read-only contract for querying patient timelines and kidney observations."""

    @property
    def namespace(self) -> str:
        """Configured Iceberg namespace."""

    def check_health(self) -> tuple[bool, list[str]]:
        """Check catalog connectivity and list available table names."""

    def list_patients(self) -> list[dict[str, Any]]:
        """Return all patient summary rows ordered by patient_id."""

    def get_patient(self, patient_id: str) -> dict[str, Any] | None:
        """Return a single patient row from patient_timeline, or None if missing."""

    def get_clinical_events(self, patient_id: str) -> list[dict[str, Any]]:
        """Return chronologically ordered clinical_events rows for patient_id."""

    def get_kidney_observations(self, patient_id: str) -> list[dict[str, Any]]:
        """Return chronologically ordered kidney_observations rows for patient_id."""

    def get_insurance_events(self, patient_id: str) -> list[dict[str, Any]]:
        """Return chronologically ordered insurance_events rows for patient_id."""


def _chronological_key(dt_field: str, tie_field: str):
    def _key(row: dict[str, Any]) -> tuple[bool, datetime, str]:
        dt_val = row.get(dt_field)
        return (dt_val is None, dt_val if dt_val is not None else datetime.max, str(row.get(tie_field, "")))

    return _key


class PyIcebergRepository:
    """Thread-safe, strictly read-only PyIceberg REST catalog repository."""

    def __init__(self, settings: ApiSettings) -> None:
        self._settings = settings
        self._catalog: Catalog | None = None
        self._lock = threading.Lock()

    @property
    def namespace(self) -> str:
        return self._settings.iceberg_namespace

    def _get_catalog(self) -> Catalog:
        if self._catalog is not None:
            return self._catalog

        with self._lock:
            if self._catalog is not None:
                return self._catalog

            if self._settings.s3_access_key is None or self._settings.s3_secret_key is None:
                logger.warning("Missing MinIO/S3 credentials in API configuration.")
                raise LakehouseUnavailableError(
                    "Iceberg storage credentials are not configured."
                )

            try:
                self._catalog = load_catalog(
                    self._settings.iceberg_catalog,
                    **self._settings.to_pyiceberg_catalog_properties(),
                )
            except Exception as exc:
                logger.warning(
                    "Failed to initialize PyIceberg REST catalog client (%s).",
                    type(exc).__name__,
                )
                raise LakehouseUnavailableError() from exc

        return self._catalog

    def _table_identifier(self, table_name: str) -> str:
        return f"{self._settings.iceberg_namespace}.{table_name}"

    def _scan_table(
        self,
        table_name: str,
        *,
        patient_id: str | None = None,
    ) -> list[dict[str, Any]]:
        try:
            catalog = self._get_catalog()
            table = catalog.load_table(self._table_identifier(table_name))
            scan = (
                table.scan(row_filter=EqualTo("patient_id", patient_id))
                if patient_id is not None
                else table.scan()
            )
            return scan.to_arrow().to_pylist()
        except LakehouseUnavailableError:
            raise
        except Exception as exc:
            logger.warning(
                "Iceberg read failed for table '%s' (%s).",
                table_name,
                type(exc).__name__,
            )
            raise LakehouseUnavailableError() from exc

    def check_health(self) -> tuple[bool, list[str]]:
        """List namespace tables read-only; returns (reachable, table_names)."""
        try:
            catalog = self._get_catalog()
            identifiers = catalog.list_tables(self._settings.iceberg_namespace)
            table_names = sorted(ident[-1] for ident in identifiers)
            return True, table_names
        except Exception as exc:
            logger.warning("Iceberg health check failed (%s).", type(exc).__name__)
            return False, []

    def list_patients(self) -> list[dict[str, Any]]:
        rows = self._scan_table("patient_timeline")
        return sorted(rows, key=lambda row: str(row.get("patient_id", "")))

    def get_patient(self, patient_id: str) -> dict[str, Any] | None:
        rows = self._scan_table("patient_timeline", patient_id=patient_id)
        return rows[0] if rows else None

    def get_clinical_events(self, patient_id: str) -> list[dict[str, Any]]:
        rows = self._scan_table("clinical_events", patient_id=patient_id)
        return sorted(rows, key=_chronological_key("event_date", "event_id"))

    def get_kidney_observations(self, patient_id: str) -> list[dict[str, Any]]:
        rows = self._scan_table("kidney_observations", patient_id=patient_id)
        return sorted(rows, key=_chronological_key("observed_at", "result_id"))

    def get_insurance_events(self, patient_id: str) -> list[dict[str, Any]]:
        rows = self._scan_table("insurance_events", patient_id=patient_id)
        return sorted(rows, key=_chronological_key("event_date", "event_id"))

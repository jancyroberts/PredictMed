"""Environment-driven settings for the PredictMed FastAPI backend."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    """Configuration for read-only Iceberg REST Catalog, MinIO, and durable workflow state."""

    app_name: str = "PredictMed Clinical Timeline API"
    app_version: str = "0.1.0"

    workflow_store_backend: Literal["json", "memory"] = Field(
        default="json",
        validation_alias=AliasChoices("PREDICTMED_WORKFLOW_STORE_BACKEND", "WORKFLOW_STORE_BACKEND"),
    )
    workflow_storage_dir: str = Field(
        default="data/orchestration/workflows",
        validation_alias=AliasChoices("PREDICTMED_WORKFLOW_STORAGE_DIR", "WORKFLOW_STORAGE_DIR"),
    )
    experiment_storage_dir: str = Field(
        default="data/orchestration/experiments",
        validation_alias=AliasChoices("PREDICTMED_EXPERIMENT_STORAGE_DIR", "EXPERIMENT_STORAGE_DIR"),
    )
    care_management_cache_dir: str = Field(
        default="data/care_management",
        validation_alias=AliasChoices("PREDICTMED_CARE_MANAGEMENT_CACHE_DIR", "CARE_MANAGEMENT_CACHE_DIR"),
    )
    care_management_cache_ttl_seconds: int = Field(
        default=3600,
        ge=0,
        validation_alias=AliasChoices("PREDICTMED_CARE_MANAGEMENT_CACHE_TTL", "CARE_MANAGEMENT_CACHE_TTL"),
    )
    mlflow_tracking_uri: str = Field(
        default="http://127.0.0.1:5000",
        validation_alias=AliasChoices("PREDICTMED_MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_URI"),
    )

    iceberg_rest_uri: str = Field(
        default="http://localhost:8181",
        validation_alias=AliasChoices("PREDICTMED_ICEBERG_REST_URI", "ICEBERG_REST_URI"),
    )
    iceberg_catalog: str = Field(
        default="lakehouse",
        validation_alias=AliasChoices("PREDICTMED_ICEBERG_CATALOG", "ICEBERG_CATALOG"),
    )
    iceberg_namespace: str = Field(
        default="predictmed",
        validation_alias=AliasChoices("PREDICTMED_ICEBERG_NAMESPACE", "ICEBERG_NAMESPACE"),
    )
    iceberg_warehouse: str = Field(
        default="s3://predictmed-warehouse/",
        validation_alias=AliasChoices("PREDICTMED_ICEBERG_WAREHOUSE", "ICEBERG_WAREHOUSE"),
    )
    s3_endpoint: str = Field(
        default="http://localhost:9000",
        validation_alias=AliasChoices("PREDICTMED_S3_ENDPOINT", "S3_ENDPOINT"),
    )
    s3_path_style_access: bool = Field(
        default=True,
        validation_alias=AliasChoices("PREDICTMED_S3_PATH_STYLE_ACCESS", "S3_PATH_STYLE_ACCESS"),
    )
    aws_region: str = Field(
        default="us-east-1",
        validation_alias=AliasChoices("PREDICTMED_AWS_REGION", "AWS_REGION"),
    )
    cors_allowed_origins: list[str] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
        validation_alias=AliasChoices("PREDICTMED_CORS_ORIGINS", "CORS_ALLOWED_ORIGINS"),
    )
    s3_access_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "PREDICTMED_S3_ACCESS_KEY",
            "MINIO_ROOT_USER",
            "AWS_ACCESS_KEY_ID",
        ),
    )
    s3_secret_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "PREDICTMED_S3_SECRET_KEY",
            "MINIO_ROOT_PASSWORD",
            "AWS_SECRET_ACCESS_KEY",
        ),
    )

    model_config = SettingsConfigDict(
        env_file=(".env", "infra/phase5/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    def to_pyiceberg_catalog_properties(self) -> dict[str, str]:
        """Build PyIceberg REST catalog connection properties cleanly."""
        props: dict[str, str] = {
            "type": "rest",
            "uri": self.iceberg_rest_uri,
            "warehouse": self.iceberg_warehouse,
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "s3.endpoint": self.s3_endpoint,
            "s3.path-style-access": "true" if self.s3_path_style_access else "false",
            "s3.region": self.aws_region,
        }
        if self.s3_access_key is not None:
            props["s3.access-key-id"] = self.s3_access_key.get_secret_value()
        if self.s3_secret_key is not None:
            props["s3.secret-access-key"] = self.s3_secret_key.get_secret_value()
        return props


@lru_cache(maxsize=1)
def get_settings() -> ApiSettings:
    """Return cached API settings loaded from environment / local .env."""
    return ApiSettings()

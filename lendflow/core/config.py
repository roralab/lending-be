"""Application configuration.

All configuration — including every secret — comes from the environment (or a `.env` file in
development). Nothing sensitive is hard-coded. Required secrets are validated at startup so a
misconfigured production deployment fails fast instead of serving with an insecure default.
"""

from __future__ import annotations

import secrets
from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["dev", "prod"]
OtpMode = Literal["random", "fixed", "off"]
StorageMode = Literal["local", "s3"]


class Settings(BaseSettings):
    """Typed, validated view of the process environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Runtime
    app_env: Environment = "dev"
    service_name: str = "lendflow-api"
    log_level: str = "INFO"

    # Database. Non-secret local default; real connection strings come from the environment
    # (DATABASE_URL) or a .env file. Never hard-code a live credential here — this repo is public.
    database_url: str = "postgresql+asyncpg://lendflow:lendflow@localhost:5432/lendflow"

    # Auth
    jwt_secret: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "lendflow"
    jwt_audience: str = "lendflow-web"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 14
    # Shared password for the fixed staff test directory. Non-secret default (empty); the real
    # value comes from STAFF_PASSWORD. resolved_staff_password() supplies a dev fallback and
    # fails fast in prod, so a production deploy can never silently accept the dev credential.
    staff_password: str = ""

    # Business date
    business_date_initial: date | None = None

    # OTP
    otp_mode: OtpMode = "random"
    otp_code: str = "123456"

    # Email
    mail_host: str = "localhost"
    mail_port: int = 1025
    mail_from: str = "no-reply@lendflow.test"

    # Object storage
    storage_mode: StorageMode = "local"
    storage_dir: str = "./storage-data"
    storage_endpoint: str = "http://localhost:9000"
    storage_public_endpoint: str = "http://localhost:9000"
    storage_access_key: SecretStr = SecretStr("")
    storage_secret_key: SecretStr = SecretStr("")
    storage_bucket: str = "lendflow"
    storage_region: str = "us-east-1"

    # Rate limiting
    rate_limit_default: str = "120/minute"
    rate_limit_auth: str = "10/minute"

    # Events
    events_relay_enabled: bool = True
    # The relay runs when an event is committed. This is only its safety-net poll, and every poll
    # wakes a suspended Neon database, so keep it well above Neon's 5 minute suspend delay.
    events_idle_poll_seconds: float = Field(default=3600, gt=0)

    # The business date moves with the calendar and the end of day runs for each new date. Turn it
    # off to hold the date still, as the tests do.
    business_date_follows_clock: bool = True

    # Test lab
    test_lab_enabled: bool = True

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5101"],
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept a comma-separated string from the environment."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    def resolved_jwt_secret(self) -> str:
        """The signing secret, failing fast in prod when it is not configured.

        In development an ephemeral random key is generated so `fastapi dev` works out of the
        box; tokens then do not survive a restart, which is acceptable only outside production.
        """
        configured = self.jwt_secret.get_secret_value()
        if configured:
            return configured
        if self.is_prod:
            raise RuntimeError("JWT_SECRET must be set in production.")
        return _ephemeral_dev_secret()

    def resolved_staff_password(self) -> str:
        """The staff sign-in password, failing fast in prod when it is not configured.

        In development it falls back to a fixed, documented test credential so the staff
        directory works out of the box; that default must never be relied on in production.
        """
        if self.staff_password:
            return self.staff_password
        if self.is_prod:
            raise RuntimeError("STAFF_PASSWORD must be set in production.")
        return "Lendflow1"  # documented dev test credential, not a secret


@lru_cache(maxsize=1)
def _ephemeral_dev_secret() -> str:
    """One stable random secret per process, so dev tokens verify within a single run."""
    return secrets.token_urlsafe(48)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings instance; the environment is read once per process."""
    return Settings()

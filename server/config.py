"""Typed application configuration powered by pydantic-settings."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def default_state_dir() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return base / "supplier-catalog"


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    catalog_port: int = Field(default=8080, alias="CATALOG_PORT")
    catalog_state_dir: Path = Field(default_factory=default_state_dir, alias="CATALOG_STATE_DIR")
    catalog_cors_origins: str = Field(default="", alias="CATALOG_CORS_ORIGINS")
    catalog_systemd_timer: bool = Field(default=False, alias="CATALOG_SYSTEMD_TIMER")

    catalog_session_secret: str = Field(default="", alias="CATALOG_SESSION_SECRET")
    catalog_session_ttl_seconds: int = Field(default=60 * 60 * 24 * 14, alias="CATALOG_SESSION_TTL_SECONDS")
    catalog_cookie_secure: bool = Field(default=False, alias="CATALOG_COOKIE_SECURE")

    catalog_admin_username: str = Field(default="admin", alias="CATALOG_ADMIN_USERNAME")
    catalog_admin_password: str = Field(default="", alias="CATALOG_ADMIN_PASSWORD")
    catalog_admin_display_name: str = Field(default="Администратор", alias="CATALOG_ADMIN_DISPLAY_NAME")

    catalog_demo_username: str = Field(default="", alias="CATALOG_DEMO_USERNAME")
    catalog_demo_password: str = Field(default="", alias="CATALOG_DEMO_PASSWORD")
    catalog_demo_display_name: str = Field(default="Закупщик (демо)", alias="CATALOG_DEMO_DISPLAY_NAME")

    catalog_buyer_daily_llm_limit: int = Field(default=5, alias="CATALOG_BUYER_DAILY_LLM_LIMIT")

    supplier_llm_endpoint: str = Field(default="", alias="SUPPLIER_LLM_ENDPOINT")
    supplier_llm_model: str = Field(default="", alias="SUPPLIER_LLM_MODEL")
    supplier_llm_key: str = Field(default="", alias="SUPPLIER_LLM_KEY")
    supplier_llm_timeout: int = Field(default=40, alias="SUPPLIER_LLM_TIMEOUT")
    supplier_llm_max_tokens: int = Field(default=1600, alias="SUPPLIER_LLM_MAX_TOKENS")

    @field_validator("catalog_cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        for item in value.split(","):
            origin = item.strip()
            if not origin:
                continue
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"https", "http"}
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
                or "*" in origin
            ):
                raise ValueError("CATALOG_CORS_ORIGINS must contain explicit HTTP origins")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.catalog_cors_origins.split(",") if item.strip()]

    def resolve_session_secret(self) -> str:
        """Return configured secret or a persistent random secret in the state directory."""
        if self.catalog_session_secret.strip():
            return self.catalog_session_secret.strip()
        self.catalog_state_dir.mkdir(mode=0o750, parents=True, exist_ok=True)
        secret_file = self.catalog_state_dir / ".session_secret"
        if secret_file.is_file():
            existing = secret_file.read_text(encoding="utf-8").strip()
            if len(existing) >= 32:
                return existing
        generated = secrets.token_urlsafe(48)
        fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, (generated + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        return generated


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()

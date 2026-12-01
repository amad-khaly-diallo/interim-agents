"""Application settings, read from the environment and from the repository-level `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve `.env` relative to this file (repo root), not to the current working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATABASE_URL = "postgresql+psycopg://interim:change-me@localhost:5432/interim"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Development defaults; refused in production by `_check_production_safety`.
    database_url: str = DEFAULT_DATABASE_URL
    app_env: str = "development"
    cors_origins: list[str] = ["http://localhost:5173"]

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.app_env.lower() != "production":
            return self
        if "change-me" in self.database_url:
            raise ValueError("DATABASE_URL still uses the 'change-me' placeholder in production")
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain '*' in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

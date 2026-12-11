"""Application settings, read from the environment and from the repository-level `.env`."""

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve `.env` relative to this file (repo root), not to the current working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_DATABASE_URL = "postgresql+psycopg://interim:change-me@localhost:5432/interim"

PLACEHOLDER = "change-me"
MIN_SECRET_LENGTH = 32
MIN_ADMIN_PASSWORD_LENGTH = 12
# `n8n` is a service account, not an LLM: same token mechanism, allow-list and journal.
AGENT_NAMES = ("orchestrator", "recruiter", "scheduler", "followup", "n8n")


logger = logging.getLogger(__name__)


def is_unset(secret: str) -> bool:
    """An empty secret or one still containing the `change-me` placeholder is disabled."""
    return not secret or PLACEHOLDER in secret


def is_strong_secret(secret: str) -> bool:
    """JWT secret and agent tokens: set, not a placeholder, at least MIN_SECRET_LENGTH chars.

    Applies in every environment: a weaker value disables the feature (warning at startup in
    development, startup error in production).
    """
    return not is_unset(secret) and len(secret) >= MIN_SECRET_LENGTH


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

    # Dashboard login (single human admin). Empty or placeholder password -> login disabled.
    dashboard_admin_email: str = ""
    dashboard_admin_password: str = ""
    # HS256 signing key of the dashboard JWTs. Empty, placeholder or < 32 chars -> login disabled.
    jwt_secret: str = ""
    jwt_ttl_minutes: int = 8 * 60

    # One service token per agent (Bearer). Empty, placeholder or < 32 chars -> agent disabled.
    agent_token_orchestrator: str = ""
    agent_token_recruiter: str = ""
    agent_token_scheduler: str = ""
    agent_token_followup: str = ""
    agent_token_n8n: str = ""

    # API -> n8n, when the portal receives an application. Empty or weak token -> disabled.
    n8n_cv_webhook_url: str = ""
    n8n_webhook_token: str = ""

    # Reception kiosk (`/kiosk/*`, header `X-Kiosk-Token`). Empty or weak token -> kiosk disabled.
    kiosk_token: str = ""

    def agent_tokens(self) -> dict[str, str]:
        """Enabled agents only: {agent name: token}."""
        tokens = {name: getattr(self, f"agent_token_{name}") for name in AGENT_NAMES}
        return {name: token for name, token in tokens.items() if is_strong_secret(token)}

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    def weak_secret_warnings(self) -> list[str]:
        """Secrets that are set but too weak, hence disabled (development only)."""
        found = []
        named = {"JWT_SECRET": self.jwt_secret} | {
            f"AGENT_TOKEN_{name.upper()}": getattr(self, f"agent_token_{name}")
            for name in AGENT_NAMES
        }
        named["N8N_WEBHOOK_TOKEN"] = self.n8n_webhook_token
        named["KIOSK_TOKEN"] = self.kiosk_token
        for env_name, value in named.items():
            if value and not is_strong_secret(value):
                found.append(
                    f"{env_name} is a placeholder or shorter than {MIN_SECRET_LENGTH} characters: "
                    "the matching feature is disabled"
                )
        found.extend(self.kiosk_token_reuse())
        return found

    def kiosk_token_reuse(self) -> list[str]:
        """KIOSK_TOKEN must not equal JWT_SECRET nor DASHBOARD_ADMIN_PASSWORD (values never
        logged): a leaked kiosk (a device in a public hall) must not open the dashboard."""
        if not self.kiosk_token:
            return []
        reused = {
            "JWT_SECRET": self.jwt_secret,
            "DASHBOARD_ADMIN_PASSWORD": self.dashboard_admin_password,
        }
        return [
            f"KIOSK_TOKEN must be different from {name}"
            for name, value in reused.items()
            if value and value == self.kiosk_token
        ]

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if not self.is_production:
            for warning in self.weak_secret_warnings():
                logger.warning(warning)
            return self
        if PLACEHOLDER in self.database_url:
            raise ValueError("DATABASE_URL still uses the 'change-me' placeholder in production")
        if "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS must not contain '*' in production")
        if not is_strong_secret(self.jwt_secret):
            raise ValueError(
                f"JWT_SECRET must be set (not 'change-me') and at least {MIN_SECRET_LENGTH} "
                "characters long in production"
            )
        if self.dashboard_admin_password and (
            PLACEHOLDER in self.dashboard_admin_password
            or len(self.dashboard_admin_password) < MIN_ADMIN_PASSWORD_LENGTH
        ):
            raise ValueError(
                "DASHBOARD_ADMIN_PASSWORD must not be 'change-me' and must be at least "
                f"{MIN_ADMIN_PASSWORD_LENGTH} characters long in production"
            )
        for name in AGENT_NAMES:
            token = getattr(self, f"agent_token_{name}")
            # Empty = agent disabled (allowed). Anything else must be a real, long secret.
            if token and not is_strong_secret(token):
                raise ValueError(
                    f"AGENT_TOKEN_{name.upper()} must be empty (agent disabled) or a random "
                    f"secret of at least {MIN_SECRET_LENGTH} characters in production"
                )
        if self.n8n_webhook_token and not is_strong_secret(self.n8n_webhook_token):
            raise ValueError(
                "N8N_WEBHOOK_TOKEN must be empty (disabled) or a random secret of at least "
                f"{MIN_SECRET_LENGTH} characters in production"
            )
        if self.kiosk_token and not is_strong_secret(self.kiosk_token):
            raise ValueError(
                "KIOSK_TOKEN must be empty (kiosk disabled) or a random secret of at least "
                f"{MIN_SECRET_LENGTH} characters in production"
            )
        reuse = self.kiosk_token_reuse()
        if reuse:
            raise ValueError(reuse[0] + " in production")
        tokens = list(self.agent_tokens().values())
        for extra in (self.n8n_webhook_token, self.kiosk_token):
            if extra:
                tokens.append(extra)
        if len(set(tokens)) != len(tokens):
            raise ValueError(
                "Each AGENT_TOKEN_* (and N8N_WEBHOOK_TOKEN, KIOSK_TOKEN) must be different in "
                "production"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

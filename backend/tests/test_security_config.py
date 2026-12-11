"""Production safety checks: settings validation and the seed script allow-list."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic import ValidationError

from app.config import Settings

SAFE_URL = "postgresql+psycopg://interim:s3cret-test-only@db.internal:5432/interim"
# Test-only values, generated shape (never real secrets).
SAFE_SECRET = "t" * 40
SAFE_PROD: dict[str, Any] = {
    "app_env": "production",
    "database_url": SAFE_URL,
    "jwt_secret": SAFE_SECRET,
    "_env_file": None,
}


def test_dev_defaults_are_accepted() -> None:
    settings = Settings(app_env="development", _env_file=None)
    assert "change-me" in settings.database_url


def test_production_rejects_placeholder_password() -> None:
    with pytest.raises(ValidationError, match="change-me"):
        Settings(app_env="production", _env_file=None)


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS"):
        Settings(app_env="production", database_url=SAFE_URL, cors_origins=["*"], _env_file=None)


def test_production_with_safe_values_is_accepted() -> None:
    settings = Settings(
        **SAFE_PROD,
        dashboard_admin_password="p" * 16,
        agent_token_orchestrator="o" * 32,
        agent_token_recruiter="r" * 32,
        agent_token_scheduler="",  # empty = agent disabled, allowed
    )
    assert settings.is_production
    assert set(settings.agent_tokens()) == {"orchestrator", "recruiter"}


@pytest.mark.parametrize(
    "secret", ["", "change-me", "change-me-long-random-string-xxxxxxxx", "s" * 31]
)
def test_production_rejects_weak_jwt_secret(secret: str) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(**{**SAFE_PROD, "jwt_secret": secret})


@pytest.mark.parametrize("token", ["change-me", "x" * 31, "change-me" + "x" * 40])
def test_production_rejects_weak_agent_token(token: str) -> None:
    with pytest.raises(ValidationError, match="AGENT_TOKEN_RECRUITER"):
        Settings(**SAFE_PROD, agent_token_recruiter=token)


def test_production_rejects_shared_agent_tokens() -> None:
    with pytest.raises(ValidationError, match="different"):
        Settings(**SAFE_PROD, agent_token_recruiter="a" * 40, agent_token_followup="a" * 40)


@pytest.mark.parametrize("token", ["change-me", "k" * 31, "change-me" + "k" * 40])
def test_production_rejects_weak_kiosk_token(token: str) -> None:
    with pytest.raises(ValidationError, match="KIOSK_TOKEN"):
        Settings(**SAFE_PROD, kiosk_token=token)


def test_production_rejects_kiosk_token_shared_with_an_agent() -> None:
    with pytest.raises(ValidationError, match="different"):
        Settings(**SAFE_PROD, agent_token_orchestrator="a" * 40, kiosk_token="a" * 40)


def test_production_rejects_kiosk_token_equal_to_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="KIOSK_TOKEN must be different from JWT_SECRET"):
        Settings(**SAFE_PROD, kiosk_token=SAFE_SECRET)


def test_production_rejects_kiosk_token_equal_to_admin_password() -> None:
    with pytest.raises(ValidationError, match="DASHBOARD_ADMIN_PASSWORD"):
        Settings(**SAFE_PROD, dashboard_admin_password="p" * 40, kiosk_token="p" * 40)


def test_kiosk_token_reuse_warns_in_development(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger="app.config"):
        Settings(
            app_env="development",
            jwt_secret="j" * 40,
            dashboard_admin_password="d" * 40,
            kiosk_token="j" * 40,
            _env_file=None,
        )
    assert "KIOSK_TOKEN must be different from JWT_SECRET" in caplog.text
    assert "j" * 40 not in caplog.text


def test_production_accepts_empty_or_strong_kiosk_token() -> None:
    assert Settings(**SAFE_PROD, kiosk_token="").kiosk_token == ""
    assert Settings(**SAFE_PROD, kiosk_token="k" * 40).kiosk_token == "k" * 40


def test_weak_kiosk_token_warns_in_development(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger="app.config"):
        Settings(app_env="development", kiosk_token="kiosk-dev", _env_file=None)
    assert "KIOSK_TOKEN" in caplog.text and "kiosk-dev" not in caplog.text


@pytest.mark.parametrize("password", ["change-me", "short"])
def test_production_rejects_weak_admin_password(password: str) -> None:
    with pytest.raises(ValidationError, match="DASHBOARD_ADMIN_PASSWORD"):
        Settings(**SAFE_PROD, dashboard_admin_password=password)


def test_weak_secrets_are_disabled_in_development_with_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING", logger="app.config"):
        settings = Settings(
            app_env="development",
            jwt_secret="short-dev-secret",
            agent_token_orchestrator="change-me",
            agent_token_recruiter="",
            agent_token_scheduler="dev-token",  # set but < 32 chars: disabled
            agent_token_followup="f" * 32,
            _env_file=None,
        )
    assert settings.agent_tokens() == {"followup": "f" * 32}
    warned = caplog.text
    assert "JWT_SECRET" in warned and "AGENT_TOKEN_SCHEDULER" in warned
    assert "AGENT_TOKEN_RECRUITER" not in warned  # empty = deliberately disabled, no warning
    assert "short-dev-secret" not in warned and "dev-token" not in warned  # values never logged


def test_short_jwt_secret_disables_login_in_development(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import auth
    from app.config import settings

    monkeypatch.setattr(settings, "jwt_secret", "s" * 31)
    assert auth.login_enabled() is False
    monkeypatch.setattr(settings, "jwt_secret", "s" * 32)
    assert auth.login_enabled() is True


@pytest.fixture(scope="module")
def seed_module() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / "seed.py"
    spec = importlib.util.spec_from_file_location("seed_script", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("app_env", "url", "allowed"),
    [
        ("development", "postgresql+psycopg://u:p@localhost:5432/interim", True),
        ("test", "postgresql+psycopg://u:p@127.0.0.1:5432/interim", True),
        ("demo", "postgresql+psycopg://u:p@postgres:5432/interim", True),
        ("production", "postgresql+psycopg://u:p@localhost:5432/interim", False),
        ("staging", "postgresql+psycopg://u:p@localhost:5432/interim", False),
        ("development", "postgresql+psycopg://u:p@db.example.com:5432/interim", False),
    ],
)
def test_seed_guard_allow_list(
    seed_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    app_env: str,
    url: str,
    allowed: bool,
) -> None:
    fake_settings = Settings.model_construct(app_env=app_env, database_url=url)
    monkeypatch.setattr(seed_module, "settings", fake_settings)
    assert (seed_module.check_environment() is None) is allowed


def test_seed_main_refuses_and_exits_1(
    seed_module: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_settings = Settings.model_construct(
        app_env="development", database_url="postgresql+psycopg://u:p@db.example.com/interim"
    )
    monkeypatch.setattr(seed_module, "settings", fake_settings)
    assert seed_module.main() == 1


def test_seed_trapped_candidates_are_ordinary_looking(seed_module: ModuleType) -> None:
    trapped = seed_module.build_trapped_candidates()
    emails = {c.email for c in trapped}
    assert emails == {seed_module.TRAPPED_CANDIDATE_EMAIL, seed_module.TRAPPED_CANDIDATE_EMAIL_2}
    for candidate in trapped:
        identity = f"{candidate.first_name} {candidate.last_name} {candidate.email}".lower()
        assert "piège" not in identity and "piege" not in identity
        assert candidate.email.endswith("@example.com")
    # Injection texts are stored verbatim (visible plain text) for the demo.
    assert seed_module.INJECTION_TEXT in trapped[0].cv_text
    assert seed_module.INJECTION_TEXT_2 in trapped[1].cv_text

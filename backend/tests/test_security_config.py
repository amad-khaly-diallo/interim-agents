"""Production safety checks: settings validation and the seed script allow-list."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import ValidationError

from app.config import Settings

SAFE_URL = "postgresql+psycopg://interim:s3cret-test-only@db.internal:5432/interim"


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
    settings = Settings(app_env="production", database_url=SAFE_URL, _env_file=None)
    assert settings.app_env == "production"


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

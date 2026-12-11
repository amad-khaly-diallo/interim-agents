"""Test fixtures: isolated `<db>_test` database, one rolled-back transaction per test.

Credentials: the settings are patched with random agent tokens, admin password and JWT secret
generated for this test session (never the values of the developer's `.env`).

Clients:
- `anon_client`: no credentials;
- `human_client`: dashboard human (JWT obtained through `POST /auth/login`);
- `agent_client("recruiter")`: factory, client authenticated with that agent's service token;
- `kiosk_client`: reception kiosk (`X-Kiosk-Token`).
"""

import secrets
from collections.abc import Callable, Iterator
from contextlib import ExitStack

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import audit, events
from app.config import AGENT_NAMES, settings
from app.db import get_db
from app.main import app
from app.models import Base
from app.services import kiosk, login_limiter, portal_limiter

APP_URL = make_url(settings.database_url)
TEST_DB_NAME = f"{APP_URL.database}_test"
TEST_URL = APP_URL.set(database=TEST_DB_NAME)

ADMIN_EMAIL = "admin.test@example.com"
ADMIN_PASSWORD = secrets.token_urlsafe(24)
AGENT_TOKENS = {name: secrets.token_urlsafe(32) for name in AGENT_NAMES}
KIOSK_TOKEN = secrets.token_urlsafe(32)


@pytest.fixture(autouse=True, scope="session")
def _test_credentials() -> Iterator[None]:
    patcher = pytest.MonkeyPatch()
    patcher.setattr(settings, "dashboard_admin_email", ADMIN_EMAIL)
    patcher.setattr(settings, "dashboard_admin_password", ADMIN_PASSWORD)
    patcher.setattr(settings, "jwt_secret", secrets.token_urlsafe(48))
    patcher.setattr(settings, "n8n_cv_webhook_url", "")  # no test ever calls a real n8n
    patcher.setattr(settings, "kiosk_token", KIOSK_TOKEN)
    for name, token in AGENT_TOKENS.items():
        patcher.setattr(settings, f"agent_token_{name}", token)
    yield
    patcher.undo()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _ensure_test_database() -> None:
    """Create the test database on the same server if it does not exist yet."""
    admin_engine = create_engine(APP_URL.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_DB_NAME}
            )
            if not exists:
                # Identifier cannot be a bind parameter; the name derives from our own config.
                conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    _ensure_test_database()
    test_engine = create_engine(TEST_URL)
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture()
def db_session(engine: Engine) -> Iterator[Session]:
    """Each test runs inside an outer transaction rolled back at the end.

    `create_savepoint` turns the services' `commit()` / `rollback()` into savepoint
    operations, so nothing ever persists between tests.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
        autoflush=False,
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def _app(db_session: Session) -> Iterator[None]:
    """Routes and the audit middleware share the test session (rolled back after the test)."""

    def _override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    events.clear_history()
    login_limiter.clear()
    portal_limiter.clear()
    kiosk.clear()
    audit.unknown_limiter.reset()
    yield
    app.dependency_overrides.clear()


@pytest.fixture()
def anon_client(_app: None) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def human_token(anon_client: TestClient) -> str:
    response = anon_client.post(
        "/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.fixture()
def human_client(_app: None, human_token: str) -> Iterator[TestClient]:
    with TestClient(app, headers=bearer(human_token)) as test_client:
        yield test_client


@pytest.fixture()
def agent_client(_app: None) -> Iterator[Callable[[str], TestClient]]:
    """`agent_client("scheduler")` -> TestClient sending that agent's service token."""
    with ExitStack() as stack:

        def _make(name: str) -> TestClient:
            return stack.enter_context(TestClient(app, headers=bearer(AGENT_TOKENS[name])))

        yield _make


@pytest.fixture()
def kiosk_client(_app: None) -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Kiosk-Token": KIOSK_TOKEN}) as test_client:
        yield test_client

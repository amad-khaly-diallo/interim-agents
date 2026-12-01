"""Test fixtures: isolated `<db>_test` database, one rolled-back transaction per test."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import events
from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Base

APP_URL = make_url(settings.database_url)
TEST_DB_NAME = f"{APP_URL.database}_test"
TEST_URL = APP_URL.set(database=TEST_DB_NAME)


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
def client(db_session: Session) -> Iterator[TestClient]:
    def _override_get_db() -> Iterator[Session]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    events.clear_history()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()

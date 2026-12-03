"""Authentication: dashboard login (JWT) and agent service tokens. Fictitious credentials."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.config import settings
from app.permissions import PUBLIC_ROUTES
from app.services import login_limiter
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, AGENT_TOKENS, bearer
from tests.routes import api_routes, concrete

PROTECTED = "/candidates"


def login(client: TestClient, email: str = ADMIN_EMAIL, password: str = ADMIN_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


# --- login --------------------------------------------------------------------


def test_login_returns_a_bearer_jwt(anon_client: TestClient) -> None:
    response = login(anon_client)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 8 * 3600
    claims = jwt.decode(
        body["access_token"], settings.jwt_secret, algorithms=["HS256"], issuer="interim-agents"
    )
    assert claims["sub"] == ADMIN_EMAIL and claims["kind"] == "human"
    me = anon_client.get("/auth/me", headers=bearer(body["access_token"]))
    assert me.json() == {"kind": "human", "name": ADMIN_EMAIL}


def test_login_email_is_case_insensitive(anon_client: TestClient) -> None:
    assert login(anon_client, email=ADMIN_EMAIL.upper()).status_code == 200


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (ADMIN_EMAIL, "wrong-password"),
        ("someone.else@example.com", ADMIN_PASSWORD),
        (ADMIN_EMAIL, ADMIN_PASSWORD + " "),
    ],
)
def test_login_with_bad_credentials_returns_401(
    anon_client: TestClient, email: str, password: str
) -> None:
    response = login(anon_client, email, password)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password"}


@pytest.mark.parametrize("password", ["", "change-me"])
def test_login_disabled_with_placeholder_password(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    monkeypatch.setattr(settings, "dashboard_admin_password", password)
    response = login(anon_client, password=password or "x")
    assert response.status_code == 503
    assert "disabled" in response.json()["detail"]


@pytest.mark.parametrize("secret", ["", "change-me-long-random-string"])
def test_login_disabled_with_placeholder_jwt_secret(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, secret: str
) -> None:
    monkeypatch.setattr(settings, "jwt_secret", secret)
    assert login(anon_client).status_code == 503


def test_login_payload_is_validated(anon_client: TestClient) -> None:
    assert anon_client.post("/auth/login", json={"email": ADMIN_EMAIL}).status_code == 422
    too_long = {"email": ADMIN_EMAIL, "password": "p" * 201}
    assert anon_client.post("/auth/login", json=too_long).status_code == 422


# --- protected routes -----------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer not-a-valid-token"},
        {"Authorization": "Basic YWRtaW46YWRtaW4="},
        {"Authorization": "Bearer change-me"},
        {"Authorization": "Bearer "},
    ],
)
def test_protected_route_without_valid_credentials_returns_401(
    anon_client: TestClient, headers: dict[str, str]
) -> None:
    response = anon_client.get(PROTECTED, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or missing credentials"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_every_non_public_route_requires_credentials(anon_client: TestClient) -> None:
    routes = api_routes()
    assert len(routes) > 40
    for method, template in routes:
        if (method, template) in PUBLIC_ROUTES:
            continue
        response = anon_client.request(method, concrete(template))
        assert response.status_code == 401, (method, template)


def test_public_routes(anon_client: TestClient) -> None:
    assert anon_client.get("/health").status_code == 200
    assert anon_client.get("/openapi.json").status_code == 200  # development only


def _jwt(**overrides: object) -> str:
    now = datetime.now(UTC)
    claims: dict[str, object] = {
        "sub": ADMIN_EMAIL,
        "kind": "human",
        "iss": "interim-agents",
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    claims.update(overrides)
    key = str(claims.pop("_key", settings.jwt_secret))
    alg = str(claims.pop("_alg", "HS256"))
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=alg)


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=5)},  # expired
        {"_key": "another-secret-of-sufficient-length-123456"},  # forged
        {"_alg": "HS512"},  # algorithm not allowed
        {"iss": "someone-else"},
        {"kind": "agent"},
        {"sub": "intruder@example.com"},  # not the configured admin
        {"exp": None},  # no expiry
    ],
)
def test_invalid_jwt_returns_401(anon_client: TestClient, overrides: dict[str, object]) -> None:
    token = _jwt(**overrides)
    assert anon_client.get(PROTECTED, headers=bearer(token)).status_code == 401


def test_unsigned_jwt_is_refused(anon_client: TestClient) -> None:
    token = jwt.encode({"sub": ADMIN_EMAIL, "kind": "human"}, key=None, algorithm="none")
    assert anon_client.get(PROTECTED, headers=bearer(token)).status_code == 401


def test_jwt_revoked_when_admin_email_changes(
    human_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert human_client.get(PROTECTED).status_code == 200
    monkeypatch.setattr(settings, "dashboard_admin_email", "new.admin@example.com")
    assert human_client.get(PROTECTED).status_code == 401


# --- agents ---------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(set(AGENT_TOKENS) - {"n8n"}))  # n8n: one route only
def test_agent_me(agent_client: Callable[[str], TestClient], name: str) -> None:
    response = agent_client(name).get("/auth/me")
    assert response.status_code == 200
    assert response.json() == {"kind": "agent", "name": name}


@pytest.mark.parametrize("value", ["", "change-me"])
def test_disabled_agent_token_is_never_accepted(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setattr(settings, "agent_token_recruiter", value)
    response = anon_client.get("/auth/me", headers=bearer(value or "x"))
    assert response.status_code == 401


def test_agent_token_of_another_value_is_refused(anon_client: TestClient) -> None:
    token = AGENT_TOKENS["recruiter"]
    for candidate in (token[:-1], token + "x", token.upper(), f" {token}x"):
        assert anon_client.get("/auth/me", headers=bearer(candidate)).status_code == 401


def test_shared_agent_token_is_ambiguous_and_refused(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "agent_token_followup", AGENT_TOKENS["recruiter"])
    assert anon_client.get("/auth/me", headers=bearer(AGENT_TOKENS["recruiter"])).status_code == 401


def test_non_ascii_bearer_does_not_crash(anon_client: TestClient) -> None:
    assert auth.agent_from_token("jeton-éèà") is None
    assert auth.authenticate("Bearer jeton-éèà") is None


# --- login rate limiting ------------------------------------------------------


def test_five_failures_block_the_email_with_retry_after(anon_client: TestClient) -> None:
    for _ in range(login_limiter.MAX_FAILURES):
        assert login(anon_client, password="mauvais").status_code == 401
    blocked = login(anon_client)  # even the right password is refused while blocked
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Too many failed login attempts: retry later"}
    assert 0 < int(blocked.headers["retry-after"]) <= login_limiter.WINDOW_SECONDS + 1


def test_failures_are_counted_per_ip_across_emails(anon_client: TestClient) -> None:
    for n in range(login_limiter.MAX_FAILURES):
        login(anon_client, email=f"essai{n}@example.com", password="mauvais")
    assert login(anon_client).status_code == 429  # same IP ("testclient")


def test_success_resets_the_counters(anon_client: TestClient) -> None:
    for _ in range(login_limiter.MAX_FAILURES - 1):
        login(anon_client, password="mauvais")
    assert login(anon_client).status_code == 200
    for _ in range(login_limiter.MAX_FAILURES - 1):
        assert login(anon_client, password="mauvais").status_code == 401
    assert login(anon_client).status_code == 200


def test_limiter_window_expires() -> None:
    ip, email = "203.0.113.7", "fenetre@example.com"  # documentation IP range
    for _ in range(login_limiter.MAX_FAILURES):
        login_limiter.record_failure(ip, email, now=1000.0)
    assert login_limiter.retry_after(ip, email, now=1001.0) is not None
    later = 1000.0 + login_limiter.WINDOW_SECONDS + 1
    assert login_limiter.retry_after(ip, email, now=later) is None

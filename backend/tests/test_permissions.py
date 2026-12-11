"""Least privilege: exhaustive agent x route matrix.

The expected matrix is written here independently of `app.permissions`, so that any change of
the allow-list must be mirrored consciously in this file.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.permissions import AGENT_PERMISSIONS, PUBLIC_ROUTES, agent_may_call
from tests.conftest import AGENT_TOKENS
from tests.routes import api_routes, concrete

ME = {("GET", "/auth/me")}


def reads(*collections: str) -> set[tuple[str, str]]:
    rules = set()
    for c in collections:
        rules |= {("GET", f"/{c}"), ("GET", f"/{c}/{{{c[:-1]}_id}}")}
    return rules


EXPECTED: dict[str, set[tuple[str, str]]] = {
    "orchestrator": ME
    | reads("candidates", "clients", "missions", "applications", "slots", "interviews")
    | {
        ("GET", "/candidates/{candidate_id}/messages"),
        ("POST", "/missions"),
        ("POST", "/missions/{mission_id}/proposals"),
        ("POST", "/robot/commands"),
    },
    "recruiter": ME
    | reads("candidates", "missions", "applications")
    | {("POST", "/applications"), ("PATCH", "/applications/{application_id}")},
    "scheduler": ME | reads("applications", "slots", "interviews") | {("POST", "/interviews")},
    "followup": ME
    | reads("candidates", "applications", "interviews")
    | {
        ("GET", "/candidates/{candidate_id}/messages"),
        ("POST", "/candidates/{candidate_id}/messages"),
    },
    "n8n": {("GET", "/applications/{application_id}")},
}

ROUTES = api_routes()

# Public, but they need a candidate or kiosk token: 401 for everyone else, whatever the
# Authorization.
PORTAL_TOKEN_ROUTES = {
    ("GET", "/portal/application"),
    ("GET", "/portal/slots"),
    ("POST", "/portal/interviews"),
    ("GET", "/kiosk/commands"),
    ("GET", "/kiosk/stream"),
    ("POST", "/kiosk/commands/{command_id}/status"),
}
EXPECTED_PUBLIC = PORTAL_TOKEN_ROUTES | {
    ("GET", "/health"),
    ("POST", "/auth/login"),
    ("GET", "/portal/missions"),
    ("POST", "/portal/applications"),
}
INVITATION = "/applications/{application_id}/booking-invitation"


def test_public_routes_are_exactly_the_expected_ones() -> None:
    assert set(PUBLIC_ROUTES) == EXPECTED_PUBLIC


def test_allow_list_matches_expected_matrix() -> None:
    assert {name: set(rules) for name, rules in AGENT_PERMISSIONS.items()} == EXPECTED
    assert set(AGENT_PERMISSIONS) == set(AGENT_TOKENS)


def test_every_allowed_rule_is_a_real_route() -> None:
    for name, rules in AGENT_PERMISSIONS.items():
        assert rules <= set(ROUTES), name
    assert set(PUBLIC_ROUTES) <= set(ROUTES)


@pytest.mark.parametrize("name", sorted(AGENT_PERMISSIONS))
def test_invariants(name: str) -> None:
    for method, template in AGENT_PERMISSIONS[name]:
        assert method != "DELETE"
        assert "booking-invitation" not in template
        assert not template.startswith(("/portal", "/kiosk"))
        if template.startswith("/robot"):
            assert (name, method, template) == ("orchestrator", "POST", "/robot/commands")
        assert not template.startswith(("/approvals", "/agent-actions", "/events"))
        assert not (template.startswith("/auth") and template != "/auth/me")
        if template.startswith(("/clients", "/slots")):
            assert method == "GET"


def test_booking_invitation_routes_exist_and_are_closed_to_every_agent() -> None:
    for method in ("POST", "DELETE"):
        assert (method, INVITATION) in ROUTES
        assert not any(agent_may_call(name, method, INVITATION) for name in AGENT_PERMISSIONS)


def test_unknown_agent_has_no_permission() -> None:
    assert not agent_may_call("intruder", "GET", "/candidates")


@pytest.mark.parametrize("name", sorted(EXPECTED))
@pytest.mark.parametrize(("method", "template"), ROUTES)
def test_agent_route_matrix(
    agent_client: Callable[[str], TestClient], name: str, method: str, template: str
) -> None:
    """Allowed -> anything but 401/403 (404/422 on fake ids is fine); otherwise 403."""
    response = agent_client(name).request(method, concrete(template), json={})
    if (method, template) in PORTAL_TOKEN_ROUTES:
        assert response.status_code == 401, response.text
        return
    allowed = (method, template) in EXPECTED[name] or (method, template) in PUBLIC_ROUTES
    if allowed:
        assert response.status_code not in (401, 403), response.text
    else:
        assert response.status_code == 403, response.text
        assert response.json() == {"detail": "This action is not allowed for this caller"}


@pytest.mark.parametrize(("method", "template"), ROUTES)
def test_human_is_never_forbidden(human_client: TestClient, method: str, template: str) -> None:
    if template == "/events/stream":
        pytest.skip("endless stream: covered in test_events.py")
    response = human_client.request(method, concrete(template), json={})
    if (method, template) in PORTAL_TOKEN_ROUTES:
        assert response.status_code == 401, response.text
        return
    assert response.status_code not in (401, 403), (method, template, response.text)

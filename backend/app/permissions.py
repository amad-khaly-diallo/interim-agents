"""Least privilege: the only place listing which routes each agent may call.

Rules are (HTTP method, route template) pairs, matched exactly against the FastAPI route that
served the request (e.g. `/candidates/{candidate_id}`), never against the raw URL.
Anything not listed here is refused to agents (403). Humans (dashboard) may call every route.

Invariants checked by `tests/test_permissions.py`:
- no agent has any DELETE;
- no agent may invite a candidate to book (`booking-invitation`);
- no agent may decide an approval, read the approvals queue, the agent journal or the event
  stream, or write clients or slots;
- no agent may call the kiosk routes (`/kiosk/...`) nor read the robot commands list; only the
  orchestrator may create robot commands;
- every listed pair is a real route of the application.

Some routes also behave differently for agents (see `app.services.approvals`): booking an
interview, messaging a candidate, proposing candidates to a client, accepting or rejecting an
application, having the kiosk announce a free text create a pending approval (202) instead of
acting.
"""

Rule = tuple[str, str]

# Callable without credentials. /docs and /openapi.json are not API routes: they are disabled
# in production by `app.main`.
# The candidate portal has its own per-application token (`X-Portal-Token`), checked by its router;
# the reception kiosk has a shared token (`X-Kiosk-Token`), checked by its router.
PUBLIC_ROUTES: frozenset[Rule] = frozenset(
    {
        ("GET", "/health"),
        ("POST", "/auth/login"),
        ("GET", "/portal/missions"),
        ("POST", "/portal/applications"),
        ("GET", "/portal/application"),
        ("GET", "/portal/slots"),
        ("POST", "/portal/interviews"),
        ("GET", "/kiosk/commands"),
        ("GET", "/kiosk/stream"),
        ("POST", "/kiosk/commands/{command_id}/status"),
    }
)
PORTAL_PREFIX = "/portal/"
KIOSK_PREFIX = "/kiosk/"
# Routes with their own token: `Authorization` is ignored there and they are never journaled.
OWN_TOKEN_PREFIXES = (PORTAL_PREFIX, KIOSK_PREFIX)

_ME: frozenset[Rule] = frozenset({("GET", "/auth/me")})


def _read(*collections: str) -> frozenset[Rule]:
    """GET on the list route and on the detail route of each collection."""
    rules: set[Rule] = set()
    for collection in collections:
        singular = collection.removesuffix("s")
        rules.add(("GET", f"/{collection}"))
        rules.add(("GET", f"/{collection}/{{{singular}_id}}"))
    return frozenset(rules)


AGENT_PERMISSIONS: dict[str, frozenset[Rule]] = {
    # Understands the request, creates missions, proposes shortlists to clients.
    "orchestrator": _ME
    | _read("candidates", "clients", "missions", "applications", "slots", "interviews")
    | {
        ("GET", "/candidates/{candidate_id}/messages"),
        ("POST", "/missions"),
        ("POST", "/missions/{mission_id}/proposals"),  # -> approval
        ("POST", "/robot/commands"),  # greet/guide/idle direct; announce -> approval; 20/h
    },
    # Searches and scores candidates (score + explanation, shortlists; recommends rejections).
    "recruiter": _ME
    | _read("candidates", "missions", "applications")
    | {
        ("POST", "/applications"),
        # score + 'shortlisted' direct; 'accepted' / 'rejected' -> approval
        ("PATCH", "/applications/{application_id}"),
    },
    # Finds free slots and asks to book interviews.
    "scheduler": _ME
    | _read("applications", "slots", "interviews")
    | {("POST", "/interviews")},  # -> approval
    # Follows candidates up.
    "followup": _ME
    | _read("candidates", "applications", "interviews")
    | {
        ("GET", "/candidates/{candidate_id}/messages"),
        ("POST", "/candidates/{candidate_id}/messages"),  # -> approval
    },
    # Workflow `01-cv-received`: checks that the score was really saved. Nothing else.
    "n8n": frozenset({("GET", "/applications/{application_id}")}),
}

# PATCH /applications: statuses an agent may set directly. `accepted` and `rejected` decide
# about a person: an agent's request becomes an approval (`accept_application` /
# `reject_application`). Any other status is refused (403).
AGENT_SETTABLE_APPLICATION_STATUSES = frozenset({"shortlisted"})


def is_public(method: str, template: str) -> bool:
    return (method.upper(), template) in PUBLIC_ROUTES


def agent_may_call(agent: str, method: str, template: str) -> bool:
    return (method.upper(), template) in AGENT_PERMISSIONS.get(agent, frozenset())

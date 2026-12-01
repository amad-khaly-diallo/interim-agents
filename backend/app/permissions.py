"""Least privilege: the only place listing which routes each agent may call.

Rules are (HTTP method, route template) pairs, matched exactly against the FastAPI route that
served the request (e.g. `/candidates/{candidate_id}`), never against the raw URL.
Anything not listed here is refused to agents (403). Humans (dashboard) may call every route.

Invariants checked by `tests/test_permissions.py`:
- no agent has any DELETE;
- no agent may decide an approval, read the approvals queue, the agent journal or the event
  stream, or write clients or slots;
- every listed pair is a real route of the application.

Some routes also behave differently for agents (see `app.services.approvals`): booking an
interview, messaging a candidate, proposing candidates to a client and accepting an
application create a pending approval (202) instead of acting.
"""

Rule = tuple[str, str]

# Callable without credentials. /docs and /openapi.json are not API routes: they are disabled
# in production by `app.main`.
PUBLIC_ROUTES: frozenset[Rule] = frozenset({("GET", "/health"), ("POST", "/auth/login")})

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
    },
    # Searches and scores candidates (score + explanation, shortlisted / rejected).
    "recruiter": _ME
    | _read("candidates", "missions", "applications")
    | {
        ("POST", "/applications"),
        ("PATCH", "/applications/{application_id}"),  # 'accepted' -> approval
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
}

# PATCH /applications: statuses an agent may set directly. `accepted` becomes an approval.
AGENT_SETTABLE_APPLICATION_STATUSES = frozenset({"shortlisted", "rejected"})


def is_public(method: str, template: str) -> bool:
    return (method.upper(), template) in PUBLIC_ROUTES


def agent_may_call(agent: str, method: str, template: str) -> bool:
    return (method.upper(), template) in AGENT_PERMISSIONS.get(agent, frozenset())

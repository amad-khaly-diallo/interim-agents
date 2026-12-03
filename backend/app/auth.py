"""Authentication: who is calling the API?

Two kinds of principals:
- **agents** (orchestrator, recruiter, scheduler, followup), through the MCP server, and the
  `n8n` service account, with a static service token each:
  `Authorization: Bearer <AGENT_TOKEN_...>`;
- **the human** of the dashboard, who logs in with `POST /auth/login` and then sends the
  returned JWT (HS256, `JWT_SECRET`, 8 h by default) as `Authorization: Bearer <jwt>`.

Secrets are compared in constant time (`secrets.compare_digest`). An empty secret, or one still
containing the `change-me` placeholder, is disabled: it never matches anything.

Authorization (what each agent may call) lives in `app.permissions`; the FastAPI dependencies
enforcing both are at the bottom of this module.
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import permissions
from app.config import AGENT_NAMES, is_strong_secret, is_unset, settings

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "interim-agents"
HUMAN = "human"
AGENT = "agent"

STATE_PRINCIPAL = "principal"
STATE_RESOLVED = "principal_resolved"

INVALID_CREDENTIALS = "Invalid or missing credentials"
FORBIDDEN = "This action is not allowed for this caller"
HUMAN_ONLY = "Only a human user can do this"


@dataclass(frozen=True)
class Principal:
    kind: Literal["agent", "human"]
    name: str  # agent name, or the human's email
    # Expiry of the dashboard JWT (humans); None for agents (static service tokens).
    expires_at: datetime | None = None

    @property
    def is_agent(self) -> bool:
        return self.kind == AGENT

    @property
    def actor(self) -> str:
        """Value stored in `created_by` / `sent_by` columns: `human` or `agent:<name>`."""
        return f"agent:{self.name}" if self.is_agent else HUMAN


def _same(given: str, expected: str) -> bool:
    # Bytes: `compare_digest` refuses non-ASCII str.
    return secrets.compare_digest(given.encode(), expected.encode())


def agent_from_token(token: str) -> str | None:
    """Return the agent owning this service token, or None.

    Every enabled token is compared (no early exit). Two agents sharing a token is a
    misconfiguration: the token is then refused rather than attributed to either agent.
    """
    configured = settings.agent_tokens()
    matches = [
        name for name in AGENT_NAMES if name in configured and _same(token, configured[name])
    ]
    return matches[0] if len(matches) == 1 else None


def login_enabled() -> bool:
    return bool(settings.dashboard_admin_email) and not (
        is_unset(settings.dashboard_admin_password) or not is_strong_secret(settings.jwt_secret)
    )


def check_admin_credentials(email: str, password: str) -> bool:
    """Constant-time check of the dashboard admin credentials (both always compared)."""
    if not login_enabled():
        return False
    email_ok = _same(email.strip().lower(), settings.dashboard_admin_email.strip().lower())
    password_ok = _same(password, settings.dashboard_admin_password)
    return email_ok and password_ok


def create_access_token(email: str, *, now: datetime | None = None) -> tuple[str, int]:
    """Return (JWT, lifetime in seconds) for the dashboard human."""
    now = now or datetime.now(UTC)
    lifetime = timedelta(minutes=settings.jwt_ttl_minutes)
    claims = {
        "sub": email.strip().lower(),
        "kind": HUMAN,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + lifetime,
    }
    token = jwt.encode(claims, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    return token, int(lifetime.total_seconds())


def human_from_token(token: str) -> tuple[str, datetime] | None:
    """Return (email, expiry) of a valid dashboard JWT, or None (bad signature, expired...)."""
    if not login_enabled():
        return None
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],  # pinned: no `alg=none`, no algorithm confusion
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
    except jwt.PyJWTError:
        return None
    subject = claims.get("sub")
    # Tokens die with the admin account: changing DASHBOARD_ADMIN_EMAIL revokes them.
    if claims.get("kind") != HUMAN or not isinstance(subject, str):
        return None
    if not _same(subject, settings.dashboard_admin_email.strip().lower()):
        return None
    return subject, datetime.fromtimestamp(claims["exp"], UTC)


def bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def looks_like_jwt(token: str) -> bool:
    """Structurally a JWT (used to tell a stale dashboard session from a bad agent token)."""
    try:
        jwt.get_unverified_header(token)
    except jwt.PyJWTError:
        return False
    return True


def authenticate(authorization: str | None) -> Principal | None:
    token = bearer_token(authorization)
    if token is None:
        return None
    agent = agent_from_token(token)
    if agent is not None:
        return Principal(kind=AGENT, name=agent)
    human = human_from_token(token)
    if human is not None:
        email, expires_at = human
        return Principal(kind=HUMAN, name=email, expires_at=expires_at)
    return None


def resolve_principal(request: Request) -> Principal | None:
    """Authenticate once per request; the audit middleware may already have done it."""
    state = request.scope.setdefault("state", {})
    if not state.get(STATE_RESOLVED):
        state[STATE_PRINCIPAL] = authenticate(request.headers.get("authorization"))
        state[STATE_RESOLVED] = True
    return state[STATE_PRINCIPAL]


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, INVALID_CREDENTIALS, headers={"WWW-Authenticate": "Bearer"}
    )


# Declared for OpenAPI ("Authorize" button in /docs); the header is parsed by `authenticate`.
_bearer_scheme = HTTPBearer(auto_error=False, description="Agent service token or dashboard JWT")


def authorize(
    request: Request,
    _credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> Principal | None:
    """App-wide dependency: 401 without a valid principal, 403 outside the agent allow-list.

    Public routes (`permissions.PUBLIC_ROUTES`) return None. Route templates come from the
    matched route, so the allow-list is written with templates such as `/candidates/{candidate_id}`.
    """
    route = request.scope.get("route")
    template = getattr(route, "path", request.url.path)
    if permissions.is_public(request.method, template):
        return resolve_principal(request)
    principal = resolve_principal(request)
    if principal is None:
        raise _unauthorized()
    if principal.is_agent and not permissions.agent_may_call(
        principal.name, request.method, template
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, FORBIDDEN)
    return principal


def current_principal(request: Request) -> Principal:
    principal = resolve_principal(request)
    if principal is None:
        raise _unauthorized()
    return principal


def require_human(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
    """Defense in depth on human-only routers (the allow-list already excludes them)."""
    if principal.is_agent:
        raise HTTPException(status.HTTP_403_FORBIDDEN, HUMAN_ONLY)
    return principal


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]
HumanPrincipal = Annotated[Principal, Depends(require_human)]

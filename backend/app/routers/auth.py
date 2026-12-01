"""Authentication routes: dashboard login and "who am I"."""

from fastapi import APIRouter, HTTPException, Request, status

from app import auth
from app.auth import CurrentPrincipal
from app.schemas.auth import LoginRequest, PrincipalRead, TokenRead
from app.services import login_limiter

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_LOGIN = "Invalid email or password"
TOO_MANY_ATTEMPTS = "Too many failed login attempts: retry later"
LOGIN_DISABLED = (
    "Dashboard login is disabled: set DASHBOARD_ADMIN_EMAIL, DASHBOARD_ADMIN_PASSWORD and "
    "JWT_SECRET"
)


@router.post("/login", response_model=TokenRead)
def login(payload: LoginRequest, request: Request) -> TokenRead:
    """Public. Returns a JWT to send as `Authorization: Bearer <token>` (no cookie).

    5 failures in 15 min (per IP or per email) -> 429 with `Retry-After`; a success resets.
    """
    if not auth.login_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, LOGIN_DISABLED)
    ip = request.client.host if request.client else "unknown"
    wait = login_limiter.retry_after(ip, payload.email)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, TOO_MANY_ATTEMPTS, headers={"Retry-After": str(wait)}
        )
    if not auth.check_admin_credentials(payload.email, payload.password):
        login_limiter.record_failure(ip, payload.email)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, INVALID_LOGIN, headers={"WWW-Authenticate": "Bearer"}
        )
    login_limiter.reset(ip, payload.email)
    token, expires_in = auth.create_access_token(payload.email)
    return TokenRead(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=PrincipalRead)
def me(principal: CurrentPrincipal) -> PrincipalRead:
    return PrincipalRead(kind=principal.kind, name=principal.name)

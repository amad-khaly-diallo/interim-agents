"""Authentication routes: dashboard login and "who am I"."""

from fastapi import APIRouter, HTTPException, status

from app import auth
from app.auth import CurrentPrincipal
from app.schemas.auth import LoginRequest, PrincipalRead, TokenRead

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_LOGIN = "Invalid email or password"
LOGIN_DISABLED = (
    "Dashboard login is disabled: set DASHBOARD_ADMIN_EMAIL, DASHBOARD_ADMIN_PASSWORD and "
    "JWT_SECRET"
)


@router.post("/login", response_model=TokenRead)
def login(payload: LoginRequest) -> TokenRead:
    """Public. Returns a JWT to send as `Authorization: Bearer <token>` (no cookie)."""
    if not auth.login_enabled():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, LOGIN_DISABLED)
    if not auth.check_admin_credentials(payload.email, payload.password):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, INVALID_LOGIN, headers={"WWW-Authenticate": "Bearer"}
        )
    token, expires_in = auth.create_access_token(payload.email)
    return TokenRead(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=PrincipalRead)
def me(principal: CurrentPrincipal) -> PrincipalRead:
    return PrincipalRead(kind=principal.kind, name=principal.name)

"""Pydantic schemas for authentication (`/auth`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.common import CleanStr

EMAIL_MAX_LENGTH = 255
PASSWORD_MAX_LENGTH = 200


class LoginRequest(BaseModel):
    email: Annotated[CleanStr, Field(min_length=1, max_length=EMAIL_MAX_LENGTH)]
    # Not cleaned: a password is compared byte for byte.
    password: Annotated[str, Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)]


class TokenRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds


class PrincipalRead(BaseModel):
    kind: Literal["agent", "human"]
    name: str

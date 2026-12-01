"""Pydantic schemas for the `clients` resource."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.client import Sector
from app.schemas.common import CleanStr, reject_explicit_nulls

NAME_MAX_LENGTH = 150
ADDRESS_MAX_LENGTH = 255
CONTACT_MAX_LENGTH = 150

NON_NULLABLE_FIELDS = frozenset({"name", "sector"})

ClientName = Annotated[CleanStr, Field(min_length=1, max_length=NAME_MAX_LENGTH)]
Address = Annotated[CleanStr, Field(max_length=ADDRESS_MAX_LENGTH)]
ContactName = Annotated[CleanStr, Field(max_length=CONTACT_MAX_LENGTH)]


class ClientCreate(BaseModel):
    name: ClientName
    sector: Sector
    address: Address | None = None
    contact_name: ContactName | None = None


class ClientUpdate(BaseModel):
    """Partial update: only fields explicitly sent are applied."""

    name: ClientName | None = None
    sector: Sector | None = None
    address: Address | None = None
    contact_name: ContactName | None = None

    @model_validator(mode="after")
    def _reject_null_on_required(self) -> "ClientUpdate":
        reject_explicit_nulls(self, NON_NULLABLE_FIELDS)
        return self


class ClientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sector: Sector
    address: str | None
    contact_name: str | None
    created_at: datetime
    updated_at: datetime

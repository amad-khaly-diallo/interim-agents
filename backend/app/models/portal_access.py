"""PortalAccess model (table `portal_accesses`): a candidate's access to their own application.

Only the SHA-256 of the token is stored: a database leak does not give access to the portal.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PortalAccess(Base):
    __tablename__ = "portal_accesses"

    id: Mapped[int] = mapped_column(primary_key=True)
    # CASCADE: erasing a candidate (GDPR) goes through deleting their applications.
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), unique=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # What the person agreed to, and when (`portal.CONSENT_VERSION`).
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consent_version: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

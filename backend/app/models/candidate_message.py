"""CandidateMessage model (table `candidate_messages`): messages "sent" to a candidate.

Demo: sending = storing the row and publishing an event; no SMS or email leaves the system.
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CandidateMessage(Base):
    __tablename__ = "candidate_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    # CASCADE: erasing a candidate (GDPR) erases the messages sent to them.
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    text: Mapped[str] = mapped_column(Text)
    sent_by: Mapped[str] = mapped_column(String(50))  # "human" or "agent:<name>"
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

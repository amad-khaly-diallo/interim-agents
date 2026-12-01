"""Import every model here so `Base.metadata` (and Alembic autogenerate) sees them."""

from app.models.base import Base
from app.models.candidate import Candidate, CandidateStatus

__all__ = ["Base", "Candidate", "CandidateStatus"]

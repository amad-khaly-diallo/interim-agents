"""Import every model here so `Base.metadata` (and Alembic autogenerate) sees them."""

from app.models.application import Application, ApplicationStatus
from app.models.base import Base
from app.models.candidate import Candidate, CandidateStatus
from app.models.client import Client, Sector
from app.models.interview import BookedVia, Interview, InterviewStatus
from app.models.mission import Mission, MissionStatus
from app.models.slot import Slot

__all__ = [
    "Application",
    "ApplicationStatus",
    "Base",
    "BookedVia",
    "Candidate",
    "CandidateStatus",
    "Client",
    "Interview",
    "InterviewStatus",
    "Mission",
    "MissionStatus",
    "Sector",
    "Slot",
]

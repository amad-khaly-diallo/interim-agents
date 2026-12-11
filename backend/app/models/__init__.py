"""Import every model here so `Base.metadata` (and Alembic autogenerate) sees them."""

from app.models.agent_action import AgentAction, AgentActionStatus
from app.models.application import Application, ApplicationStatus
from app.models.approval import Approval, ApprovalActionType, ApprovalStatus
from app.models.base import Base
from app.models.candidate import Candidate, CandidateStatus
from app.models.candidate_message import CandidateMessage
from app.models.client import Client, Sector
from app.models.interview import BookedVia, Interview, InterviewStatus
from app.models.mission import Mission, MissionStatus
from app.models.portal_access import PortalAccess
from app.models.robot_command import RobotCommand, RobotCommandStatus, RobotCommandType
from app.models.slot import Slot

__all__ = [
    "AgentAction",
    "AgentActionStatus",
    "Application",
    "ApplicationStatus",
    "Approval",
    "ApprovalActionType",
    "ApprovalStatus",
    "Base",
    "BookedVia",
    "Candidate",
    "CandidateMessage",
    "CandidateStatus",
    "Client",
    "Interview",
    "InterviewStatus",
    "Mission",
    "MissionStatus",
    "PortalAccess",
    "RobotCommand",
    "RobotCommandStatus",
    "RobotCommandType",
    "Sector",
    "Slot",
]

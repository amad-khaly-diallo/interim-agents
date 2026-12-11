"""Tool catalogue and least privilege: which agent sees which tool.

`AGENT_TOOLS` must stay aligned with `backend/app/permissions.py` (checked by
`tests/test_exposure.py` through `TOOL_ROUTES`).
"""

from server.tools.applications import SCORE_APPLICATION
from server.tools.base import Route, ToolSpec
from server.tools.candidates import GET_CANDIDATE, SEARCH_CANDIDATES
from server.tools.clients import LIST_CLIENTS
from server.tools.interviews import LIST_TODAY_INTERVIEWS
from server.tools.messages import SEND_CANDIDATE_MESSAGE
from server.tools.missions import (
    CREATE_MISSION,
    LIST_OPEN_MISSIONS,
    PROPOSE_CANDIDATES_TO_CLIENT,
)
from server.tools.robot import ROBOT_COMMAND
from server.tools.scheduling import BOOK_INTERVIEW, LIST_FREE_SLOTS

TOOLS: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in (
        SEARCH_CANDIDATES,
        GET_CANDIDATE,
        LIST_OPEN_MISSIONS,
        SCORE_APPLICATION,
        LIST_FREE_SLOTS,
        BOOK_INTERVIEW,
        LIST_CLIENTS,
        CREATE_MISSION,
        PROPOSE_CANDIDATES_TO_CLIENT,
        SEND_CANDIDATE_MESSAGE,
        ROBOT_COMMAND,
        LIST_TODAY_INTERVIEWS,
    )
}

AGENT_TOOLS: dict[str, tuple[str, ...]] = {
    "recruiter": ("search_candidates", "get_candidate", "list_open_missions", "score_application"),
    "scheduler": ("list_free_slots", "book_interview"),
    "orchestrator": (
        "search_candidates",
        "get_candidate",
        "list_open_missions",
        "list_free_slots",
        "list_clients",
        "create_mission",
        "propose_candidates_to_client",
        "robot_command",
        "list_today_interviews",
    ),
    "followup": ("get_candidate", "send_candidate_message"),
}

# API routes called by each tool, as (method, FastAPI route template).
TOOL_ROUTES: dict[str, tuple[Route, ...]] = {name: spec.routes for name, spec in TOOLS.items()}

__all__ = ["AGENT_TOOLS", "TOOLS", "TOOL_ROUTES", "ToolSpec"]
